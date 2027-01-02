# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""High-level per-shape import.

Resolves the transform and bitmap table for a single ShapeGroup, then
delegates the actual mesh build to geometry.build_mesh. Handles the
orphan-shape policy. Geometry always comes from the shape stored
inline in the RIF being imported: the game runtime renders exactly
that copy, and SHPEXTFL only contributes its local bitmap table
(BMPLSTST) to the texture mapping - its external filename is never
followed.

ImportContext carries `cull_backfaces` (default True), forwarded
verbatim to geometry.build_mesh. The operator exposes this as a
checkbox in the Materials section.

Character RIFs store OBJHEAD1.pos / .quat as ABSOLUTE (world) values,
not bone-local. When ctx.character_mode is True, process_shape keeps
vertices in raw bone-local space (scaled only) and puts the absolute
transform on the Blender object, with the AvP->Blender axis
conversion applied uniformly to every bone. Stage 1c then sets
matrix_parent_inverse to the parent's world inverse so the child's
world position stays exactly where process_shape put it - the
Outliner hierarchy becomes purely navigational.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import bpy
from mathutils import Vector, Quaternion, Matrix

from .chunks import ShapeGroup
from .config import (
    OBJECT_FLAG_PLACED_OBJECT,
    PivotMode,
)
from .geometry import build_mesh, quat_to_mat, is_identity_quat
from .utils import sanitize, apply_axis, log
from .parsers.shapes import (
    ShpHead, ObjHead, parse_shphead1, parse_objhead1, parse_shpextfl,
    parse_shppnorm, parse_shpvnorm,
)
from .rif_loader import count_verts


# AvP -> Blender axis conversion as a 3x3 matrix: rotate -90 deg about X.
# Equivalent to apply_axis(x, y, z) = (x, z, -y). Used in character mode
# to convert the absolute bone rotation: q_b = R_axis * q_avp.
_R_AXIS_MAT3 = Matrix.Rotation(-math.pi / 2.0, 3, 'X')


@dataclass
class ImportContext:
    """Everything the per-shape importer needs beyond the shape itself."""
    base: str
    scale: float
    bmp_names: dict
    tex_idx: tuple
    uv_int16_mode: bool
    mat_cache: dict
    matchimg_index: dict
    # Texture resolution counters (textures.TextureStats), shared by every
    # shape of the import; None disables counting.
    tex_stats: object | None = None
    pivot_mode: PivotMode = PivotMode.GAME_PIVOT
    use_rotation: bool = True
    clrlookp_table: list | None = None
    # Scale for shapes without a placed object (named runtime
    # resources): the game loads those at the global scale only,
    # without the level's ENVSDSCL (Projload.cpp:2121-2130). None
    # falls back to `scale`.
    resource_scale: float | None = None
    # Gate for Stage 1e inline fragment meshes (named fragment
    # resources are imported regardless - they replace lost geometry).
    import_fragments: bool = False
    # Gates for virtual switch/kill-zone objects and placed-switch
    # routing/props. Default off (cosmetic default), DEBUG preset on.
    import_switches: bool = False
    import_kill_zones: bool = False
    import_objectives: bool = False
    import_alt_locations: bool = False
    import_particle_generators: bool = False
    import_decals: bool = True
    import_normals: bool = True
    bake_morphs: bool = True
    animation_fps: int = 60
    placed_positions: dict = field(default_factory=dict)
    all_objects: list = field(default_factory=list)   # list[ObjHead]
    warnings: list = field(default_factory=list)
    level_hint: str = ""
    import_materials: bool = True
    # Enable backface culling on materials - matches the AvP engine,
    # hides designer geometry with inverted normals (Lockdown4
    # VAULTLEVELS, Colony floor signs). Set False to inspect that
    # geometry in Blender.
    cull_backfaces: bool = True
    # Per-use counter: shapes carrying SHPEXTFL (all imported inline).
    extfl_inline_count: int = 0
    # Character RIF mode: OBJHEAD1.pos / .quat are ABSOLUTE (world)
    # values. Vertices stay in raw bone-local space (scaled only) and
    # the absolute transform goes on the object with the AvP->Blender
    # axis conversion applied uniformly. Stage 1c then sets
    # matrix_parent_inverse = parent.matrix_world.inverted() so each
    # child's world stays exactly where process_shape put it; the
    # Outliner hierarchy is decorative.
    character_mode: bool = False


def _resolve_transform(obj: ObjHead | None, header: ShpHead | None,
                       ctx: ImportContext, shape: ShapeGroup, idx: int):
    """Resolve the world transform for a shape; None means skip the shape."""
    if obj:
        ox, oy, oz = obj.pos
        quat = obj.quat
        # Placed objects override the header transform with PLACHIDT data.
        if ctx.placed_positions and (obj.flags & OBJECT_FLAG_PLACED_OBJECT):
            hit = None
            if obj.tag:
                hit = ctx.placed_positions.get(("tag", obj.tag.lower()))
            if hit is None:
                hit = ctx.placed_positions.get(("id", obj.shape_id))
            if hit is not None:
                ox, oy, oz = hit["location"]
                quat = hit["orientation"]
        return ox, oy, oz, quat

    # No associated object: the caller decides the destination
    # (fragment resource / named resource collections). Geometry stays
    # in local space at the origin - these are unplaced resources,
    # not level placements.
    return 0, 0, 0, (0.0, 0.0, 0.0, 1.0)


def _effective_bitmaps(shape: ShapeGroup, ctx: ImportContext) -> dict:
    """Level bitmap table with the shape's SHPEXTFL overrides on top."""
    bm = dict(ctx.bmp_names)
    if shape.ext_fl is not None:
        parsed = parse_shpextfl(shape.ext_fl)
        if parsed.bitmaps:
            bm.update(parsed.bitmaps)
    return bm


def process_shape(shape: ShapeGroup, obj: ObjHead | None, idx: int,
                  ctx: ImportContext, target_collection,
                  timings: dict | None = None):
    """Import a single shape; returns the object name or None if skipped."""
    t0 = time.perf_counter() if timings is not None else 0.0

    header = parse_shphead1(shape.head) if shape.head else None

    # Name priority: object tag > shape tag > generated index name.
    name = f"{ctx.base}_{idx:03d}"
    t_shape = header.tag if header and header.tag else ""
    t_obj = obj.tag if obj and obj.tag else ""
    if t_obj and t_obj.lower() != "player":
        chosen = t_obj
    elif t_shape and t_shape.lower() != "player":
        chosen = t_shape
    else:
        chosen = t_obj
    if chosen:
        c = sanitize(chosen)
        if c:
            name = f"{ctx.base}_{c}"

    if shape.ext_fl is not None:
        ctx.extfl_inline_count += 1
    if count_verts(shape) == 0:
        ctx.warnings.append(
            f"shape '{name}': empty inline geometry (no SHPRAWVT verts)")

    resolved = _resolve_transform(obj, header, ctx, shape, idx)
    if resolved is None:
        if timings is not None:
            timings["parse"] = timings.get("parse", 0.0) + (
                time.perf_counter() - t0)
        return None
    ox, oy, oz, quat = resolved

    # Character mode and GAME_PIVOT use object-level transforms; the
    # legacy pivot modes bake the world transform into the vertices.
    char_loc: tuple[float, float, float] | None = None
    char_quat: Quaternion | None = None
    game_loc: tuple[float, float, float] | None = None
    game_quat: Quaternion | None = None
    # Linear part of the vertex transform, for source normals:
    # axis conversion only (object rotation is separate), composed
    # with the baked rotation in the legacy branch below.
    normal_matrix = _R_AXIS_MAT3

    # Unplaced resources use the global-only resource scale (see the
    # ImportContext field); everything else uses the combined scale.
    eff_scale = ctx.scale
    if obj is None and ctx.resource_scale is not None:
        eff_scale = ctx.resource_scale

    if ctx.character_mode and obj is not None:
        # Character RIF: OBJHEAD1.pos / .quat are ABSOLUTE (world) in
        # the RIF, not bone-local. Keep vertices in raw bone-local
        # space (scaled only) and put the absolute transform on the
        # object with the AvP->Blender axis conversion applied
        # uniformly.
        #
        # Stage 1c will set matrix_parent_inverse = parent.matrix_world
        # inverse so this object's world stays exactly what we compute
        # here, regardless of parenting; the Outliner hierarchy
        # becomes purely navigational.
        #
        #     loc_b = apply_axis(loc_avp) * scale
        #     q_b   = R_axis_quat * q_avp
        def xform(v):
            vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
            return (vx * eff_scale, vy * eff_scale, vz * eff_scale)

        do_center = False
        normal_matrix = Matrix.Identity(3)

        vx, vy, vz = apply_axis(ox, oy, oz)
        char_loc = (vx * ctx.scale, vy * ctx.scale, vz * ctx.scale)
        q_avp = Quaternion((quat[3], quat[0], quat[1], quat[2]))
        char_quat = (_R_AXIS_MAT3 @ q_avp.to_matrix()).to_quaternion()
    elif ctx.pivot_mode == PivotMode.GAME_PIVOT:
        # Game pivot: vertices stay in the shape's local space (axis
        # conversion + scale only); the OBJHEAD1 transform goes on the
        # object, exactly as the game places it (PVISIBLE.C:1388-1400).
        # World position is unchanged vs the baked path:
        #   loc_b + R_b * v_b
        #   = S*A*t + (A*R*A^-1) * (S*A*v) = S*A*(R*v + t)
        # with A the axis-conversion rotation and S the scalar scale.
        def xform(v):
            vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
            ax, ay, az = apply_axis(vx, vy, vz)
            return (ax * eff_scale, ay * eff_scale, az * eff_scale)

        do_center = False

        vx, vy, vz = apply_axis(ox, oy, oz)
        game_loc = (vx * eff_scale, vy * eff_scale, vz * eff_scale)
        if ctx.use_rotation and not is_identity_quat(quat):
            q_avp = Quaternion((quat[3], quat[0], quat[1], quat[2]))
            game_quat = (_R_AXIS_MAT3 @ q_avp.to_matrix()
                         @ _R_AXIS_MAT3.transposed()).to_quaternion()
        else:
            game_quat = Quaternion((1.0, 0.0, 0.0, 0.0))
    else:
        has_rot = not is_identity_quat(quat)
        rot_mat = (quat_to_mat(*quat)
                   if (ctx.use_rotation and has_rot) else None)
        if rot_mat is not None:
            normal_matrix = _R_AXIS_MAT3 @ rot_mat

        # Transform vertices to world space: rotate, translate, axis-
        # swap, scale.
        def xform(v):
            vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
            if rot_mat:
                vec = rot_mat @ Vector((vx, vy, vz))
                vx, vy, vz = vec.x, vec.y, vec.z
            vx += ox
            vy += oy
            vz += oz
            vx, vy, vz = apply_axis(vx, vy, vz)
            return (vx * eff_scale, vy * eff_scale, vz * eff_scale)

        do_center = (ctx.pivot_mode == PivotMode.ALL
                     or (ctx.pivot_mode == PivotMode.ROTATED_ONLY
                         and has_rot))

    bitmaps = _effective_bitmaps(shape, ctx)

    # Parse phase done - the rest is mesh + materials.
    if timings is not None:
        timings["parse"] = timings.get("parse", 0.0) + (
            time.perf_counter() - t0)
        t0 = time.perf_counter()

    mat_t = [0.0] if timings is not None else None

    result = build_mesh(
        shape, ctx.base, name, ctx.scale,
        bitmaps, ctx.tex_idx, ctx.mat_cache,
        xform, do_center, ctx.clrlookp_table, ctx.matchimg_index,
        uv_int16_mode=ctx.uv_int16_mode,
        level_hint=ctx.level_hint,
        mat_timing=mat_t,
        import_materials=ctx.import_materials,
        cull_backfaces=ctx.cull_backfaces,
        tex_stats=ctx.tex_stats,
        vnrm=(parse_shpvnorm(shape.vnrm)
              if ctx.import_normals and shape.vnrm else None),
        pnrm=(parse_shppnorm(shape.pnrm)
              if ctx.import_normals and shape.pnrm else None),
        normal_matrix=normal_matrix)
    if timings is not None:
        elapsed = time.perf_counter() - t0
        mat_elapsed = mat_t[0]
        timings["mesh"] = timings.get("mesh", 0.0) + (elapsed - mat_elapsed)
        timings["mat"] = timings.get("mat", 0.0) + mat_elapsed

    if result is None:
        return None
    mesh, _, loc = result
    o = bpy.data.objects.new(name, mesh)
    target_collection.objects.link(o)
    if char_loc is not None and char_quat is not None:
        o.location = char_loc
        o.rotation_mode = 'QUATERNION'
        o.rotation_quaternion = char_quat
    elif game_loc is not None and game_quat is not None:
        o.location = game_loc
        o.rotation_mode = 'QUATERNION'
        o.rotation_quaternion = game_quat
    else:
        o.location = loc
    # Blender adds a number to a name that is taken, and the caller finds the
    # object by its name.
    return o.name

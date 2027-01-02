# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Stage 1 (geometry), Stage 1c (character hierarchy), Stage 1d (morphs),
Stage 1e (inline fragments).

Stage 1 iterates RBOBJECTS placements, then the shapes without a placed
object, classified by classify_unplaced_shapes: FRGTYPSC-referenced
shapes become fragment resources, other named shapes become named
resources (ammo/pickups/weapons the game fetches by name), and unnamed
shapes are skipped (the game can never register or reach them).
Stage 1c parents the resulting mesh objects according to the OBJCHIER
tree and installs matrix_parent_inverse = M_abs[parent].inverted() using
matrices computed locally - never reads Blender's lazy
parent.matrix_world.

Stage 1d imports the morph targets (SHPMORPH > SUBSHAPE), which are
alternate geometry the game blends to and never draws on its own. They
share the parent shape's local coordinates, so each target is placed
with the parent's OBJHEAD1 transform and linked into a dedicated
`<level>_Morphs` collection; the option is off by default.

Stage 1e imports inline fragment subshapes (SHPFRAGS > SUBSHAPE) of
placed shapes the same way, into `<level>_Fragments`. Shapes carrying a
fragment TYPE (SHPFRGTP) keep their inline subshapes unimported - the
game ignores them in that case (chnkload.cpp:859-866).

Virtual bones: a bone in the OBJCHIER tree with no matching OBJHEAD1
is legal - attachment points, pivots and rigs for throwable items
(Mdisk has 2 bones but 1 shape) rely on them. They are counted
separately as "virtual bones" and not logged as unresolved. Likewise
a bone whose parent is virtual is placed at its absolute rest
transform without parenting - Blender keeps it at the scene root and
the world position stays correct.

Neither run_stage_geometry nor run_stage_char_hierarchy reads any
operator property - they operate purely on the scan, the ImportContext
and the collection they write into, so the stages are independent of
IMPORT_OT_avp_rif.
"""

from __future__ import annotations

import math
import time
from dataclasses import replace

import bpy
from mathutils import Matrix, Quaternion, Vector

from dataclasses import dataclass

from .config import OBJECT_FLAG_MODULE_OBJECT, PICKUP_IOT_TYPES, PivotMode
from .empties import (
    frag_sound_props, placed_strategy_props, plobjlit_props, switch_props,
)
from .parsers.fragments import registered_shape_name
from .parsers.shapes import (
    parse_shpmrgdt, parse_shppcinf, parse_subshphead, parse_textanim,
)
from .parsers.strategies import (
    AreaSwitch, BinSwitch, DeathVolume, LinkSwitch, MultiSwitch, SwitchDoor,
)

_SWITCH_TYPES = (BinSwitch, LinkSwitch, MultiSwitch, AreaSwitch, SwitchDoor)
from .props import AVP_PROP_MORPH_INDEX, AVP_PROP_MORPH_PARENT, AVP_PROP_TYPE
from .props import (
    AVP_PROP_FRAG_COUNT, AVP_PROP_FRAG_INDEX, AVP_PROP_FRAG_LOC,
    AVP_PROP_ACOUSTIC_ENV, AVP_PROP_ACOUSTIC_REVERB, AVP_PROP_AIMOD_MASTER,
    AVP_PROP_ADJACENT_ENTRIES, AVP_PROP_ADJACENT_FLAGS,
    AVP_PROP_ADJACENT_MODULES,
    AVP_PROP_AIMOD_SLAVE, AVP_PROP_ALTLOCATIONS, AVP_PROP_ALTLOC_GROUP,
    AVP_PROP_ALTLOC_QUATS, AVP_PROP_CENTRE, AVP_PROP_CENTRE_RADIUS,
    AVP_PROP_FRAG_NAME, AVP_PROP_FRAG_PARENT, AVP_PROP_FRAG_TYPE,
    AVP_PROP_INDEX,
    AVP_PROP_MOD_FLAGS, AVP_PROP_NOTES, AVP_PROP_OBJ_FLAGS,
    AVP_PROP_MRGDT, AVP_PROP_PICKUP_TYPE, AVP_PROP_POLY_CHANGES,
    AVP_PROP_POLY_ORIG_VERTS, AVP_PROP_TEXTANIM_COUNT,
    AVP_PROP_TEXTANIM_PREFIX, AVP_PROP_MORPH_FLAGS_F, AVP_PROP_MORPH_SPEED,
    AVP_PROP_MORPH_SEGMENTS, AVP_PROP_MORPH_TARGET_COUNT,
    AVP_PROP_RESOURCE_NAME,
    AVP_PROP_SHAPE_ID, AVP_PROP_SHAPE_FLAGS, AVP_PROP_SHAPE_LOCK_USER,
    AVP_PROP_SHAPE_VERSION, AVP_PROP_STRAT_TYPE,
    AVP_PROP_VISIBLE_BRANCHES, AVP_PROP_VISIBLE_FLAGS,
    AVP_PROP_VISIBLE_MODULES,
    AVP_TYPE_FRAGMENT, AVP_TYPE_MORPH, AVP_TYPE_NAMED_RESOURCE,
)
from .geometry import (
    DEFAULT_TEX_SIZE, extract_polygons, extract_vertices, is_identity_quat,
    png_dimensions, polygon_triangles, quat_to_mat, uv_to_blender,
)
from .materials import resolve_texture
from .shape_processor import _effective_bitmaps, process_shape
from .utils import log, apply_axis, world_pos


# AvP -> Blender axis conversion as a 3x3 rotation about X by -90 deg.
_R_AXIS_MAT3 = Matrix.Rotation(-math.pi / 2.0, 3, 'X')


@dataclass
class UnplacedClassification:
    """Partition of the shapes that have no placed object.

    frag_indices:   referenced by a FRGTYPSC (fragment resources)
    named_indices:  other shapes with a runtime name (named resources)
    unnamed_indices: no runtime name - the game can never register
                    or reach them, so they are always skipped
    frag_info:      shape index -> (frag type name, FragRefResolution)
                    of the first reference that resolved to it
    """
    frag_indices: set
    named_indices: set
    unnamed_indices: set
    frag_info: dict


def classify_unplaced_shapes(scan) -> UnplacedClassification:
    """Classify shapes without a placed object from scan data only."""
    frag_info: dict = {}
    for res in scan.frag_resolutions:
        for ref in res.refs:
            for idx in ref.shape_indices:
                frag_info.setdefault(idx, (res.frag_type_name, ref))

    frag_indices: set = set()
    named_indices: set = set()
    unnamed_indices: set = set()
    for idx, g in enumerate(scan.shapes):
        h = scan.shape_headers[idx] if idx < len(scan.shape_headers) else None
        placed = (h is not None and h.file_id_num >= 0
                  and h.file_id_num in scan.id_to_objs)
        if placed:
            continue
        if idx in frag_info:
            frag_indices.add(idx)
        elif registered_shape_name(g) is not None:
            named_indices.add(idx)
        else:
            unnamed_indices.add(idx)
    return UnplacedClassification(frag_indices, named_indices,
                                  unnamed_indices, frag_info)


def _set_prop(obj, key, value) -> None:
    try:
        obj[key] = value
    except (TypeError, ValueError):
        pass


def module_list_props(visible, adjacent, scale) -> dict:
    """Properties for a module's two lists of other modules. A list the
    file does not have (None) gives none; an empty one stays empty,
    because the game treats the two differently."""
    props = {}
    if visible is not None:
        props[AVP_PROP_VISIBLE_MODULES] = [m.object_index for m in visible]
        props[AVP_PROP_VISIBLE_BRANCHES] = [m.branch for m in visible]
        props[AVP_PROP_VISIBLE_FLAGS] = [m.flags for m in visible]
    if adjacent is not None:
        props[AVP_PROP_ADJACENT_MODULES] = [m.object_index for m in adjacent]
        props[AVP_PROP_ADJACENT_FLAGS] = [m.flags for m in adjacent]
        props[AVP_PROP_ADJACENT_ENTRIES] = [
            c for m in adjacent for c in world_pos(m.entry_point, scale)]
    return props


def _frag_count_for_parent(scan, shape_frags) -> int:
    """Fragment count recorded on a placed parent object."""
    if shape_frags.frag_type_name:
        total = 0
        for res in scan.frag_resolutions:
            if res.frag_type_name.lower() == shape_frags.frag_type_name.lower():
                total += sum(r.num_fragments for r in res.refs)
        return total
    return sum(s.num_fragments for s in shape_frags.subshapes)


def _apply_parent_frag_props(scan, shp_idx: int, obj) -> None:
    """Record SHPFRAGS linkage on a placed parent object (always,
    independent of whether inline fragment meshes are imported)."""
    sf = scan.shape_frags.get(shp_idx)
    if sf is None or obj is None:
        return
    _set_prop(obj, AVP_PROP_FRAG_TYPE, sf.frag_type_name or "")
    _set_prop(obj, AVP_PROP_FRAG_COUNT, _frag_count_for_parent(scan, sf))
    sound = sf.sound
    if sound is None and sf.frag_type_name:
        for ft in scan.frag_types:
            if ft.name.lower() == sf.frag_type_name.lower():
                sound = ft.sound
                break
    for k, v in frag_sound_props(sound).items():
        _set_prop(obj, k, v)


def _apply_pcinf_props(obj, pcinfo) -> None:
    """Record SHPPCINF poly-change summary on a mesh."""
    if obj is None or pcinfo is None:
        return
    _set_prop(obj, AVP_PROP_POLY_ORIG_VERTS, pcinfo.original_num_verts)
    flat: list[int] = []
    for poly_no, before, after in pcinfo.changes:
        flat.extend((poly_no, before, after))
    _set_prop(obj, AVP_PROP_POLY_CHANGES, tuple(flat))


def _apply_textanim_props(obj, textanim, mrgdt) -> None:
    """Record TEXTANIM control data and SHPMRGDT merge IDs on a mesh
    (phase A: props only; UV layers are phase B)."""
    if obj is None:
        return
    if textanim:
        _set_prop(obj, AVP_PROP_TEXTANIM_COUNT, len(textanim))
        for i, entry in enumerate(textanim):
            pre = f"{AVP_PROP_TEXTANIM_PREFIX}_{i}"
            _set_prop(obj, f"{pre}_poly", entry.poly)
            _set_prop(obj, f"{pre}_id", entry.tex_id)
            _set_prop(obj, f"{pre}_flags", entry.anim_flags)
            _set_prop(obj, f"{pre}_identifier", entry.identifier)
            _set_prop(obj, f"{pre}_num_verts", entry.num_verts)
            _set_prop(obj, f"{pre}_seq_count", len(entry.sequences))
            for j, seq in enumerate(entry.sequences):
                spre = f"{pre}_seq{j}"
                _set_prop(obj, f"{spre}_speed", seq.speed)
                _set_prop(obj, f"{spre}_flags", seq.flags)
                _set_prop(obj, f"{spre}_frame_count", len(seq.textures))
                _set_prop(obj, f"{spre}_textures", tuple(seq.textures))
                _set_prop(obj, f"{spre}_uvcoords", tuple(seq.uvcoords))
    if mrgdt:
        _set_prop(obj, AVP_PROP_MRGDT, tuple(mrgdt))


def _poly_conv(mrgdt, merged_is_quad):
    """Replicate the game's PolyConv (chnkload.cpp:1990-2019):
    unmerged poly index -> merged poly index using merge data.

    Returns dict or None when the merge data does not fit the
    merged poly list (caller then skips UV layers)."""
    if mrgdt is None:
        return None
    conv: dict[int, int] = {}
    j = 0
    n_merged = len(merged_is_quad)
    for i, mg in enumerate(mrgdt):
        if mg == -1:
            if j >= n_merged:
                return None
            conv[i] = j
            j += 1
        elif mg > i:
            if j >= n_merged:
                return None
            if not merged_is_quad[j]:
                conv[i] = j
                j += 1
                if j >= n_merged:
                    return None
                conv[mg] = j
                j += 1
            else:
                conv[i] = j
                conv[mg] = j
                j += 1
    return conv


def _apply_textanim_uv_layers(obj, entries, mrgdt, shape, ctx) -> int:
    """Create extra UV layers per TEXTANIM animation pattern.

    Entries sharing a (textures, speed, flags) signature are the
    same animation cloned over many polygons, so one layer per
    (signature, frame) is shared by all member entries. Each layer
    copies the base UVMap and replaces the animated polygons' UVs
    with that frame's UVCoords (converted with the frame texture's
    size), mirroring SetupAnimatedTextures. Returns layers created."""
    if obj is None or not entries or obj.type != 'MESH' or obj.data is None:
        return 0
    mesh = obj.data
    if not mesh.uv_layers or shape is None or shape.polys is None \
            or shape.raw_verts is None:
        return 0
    try:
        verts = extract_vertices(shape.raw_verts)
        polys = extract_polygons(shape.polys)
    except Exception:
        return 0
    nv = len(verts)
    valid = [p for p in polys
             if p["num_verts"] >= 3
             and all(0 <= x < nv for x in p["verts"])]
    if not valid:
        return 0
    # The face of a polygon's first triangle, and of a quad's second one; None
    # where that triangle is empty and build_mesh made no face of it.
    face_starts, second_faces = [], []
    _acc = 0
    for p in valid:
        made = polygon_triangles(p["verts"])
        face_starts.append(_acc if (0, 1, 2) in made else None)
        _acc += len(made)
        second_faces.append(_acc - 1 if (0, 2, 3) in made else None)
    if _acc != len(mesh.polygons):
        # Mesh was built with different skip rules; do not guess.
        return 0
    quad_flags = [p["num_verts"] == 4 for p in valid]
    conv = _poly_conv(mrgdt, quad_flags) if mrgdt is not None else None
    if mrgdt is not None and conv is None:
        return 0
    by_poly = {e.poly: e for e in entries}
    bitmaps = _effective_bitmaps(shape, ctx)

    def _targets(entry):
        """(face_index, uv_vert_count) list this entry animates."""
        if mrgdt is None or conv is None:
            j = entry.poly
            if not (0 <= j < len(valid)):
                return []
            return [(face_starts[j], min(entry.num_verts, 3))]
        if entry.poly >= len(mrgdt):
            return []
        mg = mrgdt[entry.poly]
        if mg == -1:
            j = conv.get(entry.poly)
            if j is None:
                return []
            return [(face_starts[j], min(entry.num_verts, 3))]
        if mg > entry.poly:
            partner = by_poly.get(mg)
            j = conv.get(entry.poly)
            if j is None:
                return []
            if partner is not None and conv.get(mg) == j and quad_flags[j]:
                # Merged quad: first entry -> first tri, partner ->
                # second tri (created when the partner is processed).
                return [(face_starts[j], min(entry.num_verts, 3))]
            if partner is not None and conv.get(mg) != j:
                return [(face_starts[j], min(entry.num_verts, 3))]
            if partner is None and conv.get(mg) != j:
                return [(face_starts[j], min(entry.num_verts, 3))]
            return []
        # mg < entry.poly: second half of a pair; the quad case is
        # handled from the first entry, separate tris when unmerged.
        j = conv.get(entry.poly)
        if j is None:
            return []
        first = by_poly.get(mg)
        if first is not None and conv.get(mg) == j and quad_flags[j]:
            return [(second_faces[j], min(entry.num_verts, 3))]
        return [(face_starts[j], min(entry.num_verts, 3))]

    base_layer = mesh.uv_layers.active or mesh.uv_layers[0]
    base_uv = [tuple(d.uv) for d in base_layer.data]

    # Group (entry, sequence) pairs by animation signature in
    # first-appearance order; one layer per (signature, frame).
    groups: dict[tuple, list] = {}
    for entry in entries:
        targets = _targets(entry)
        if not targets:
            continue
        for seq in entry.sequences:
            sig = (seq.textures, seq.speed, seq.flags)
            groups.setdefault(sig, []).append((entry, seq, targets))

    created = 0
    for gi, (sig, members) in enumerate(groups.items()):
        textures = sig[0]
        for fi in range(len(textures)):
            tex_w = tex_h = DEFAULT_TEX_SIZE
            if ctx.import_materials:
                bm = bitmaps.get(textures[fi]) if bitmaps else None
                if bm is not None:
                    res = resolve_texture(ctx.tex_idx, bm.name,
                                          bm.raw_name, ctx.level_hint)
                    dims = png_dimensions(res.png) if res else None
                    if dims:
                        tex_w, tex_h = float(dims[0]), float(dims[1])
            # Blender caps meshes at 8 UV layers (incl. the base
            # UVMap): stop at the cap; props still carry all data.
            if len(mesh.uv_layers) >= 8:
                return created
            layer = mesh.uv_layers.new(name=f"texanim_g{gi}_{fi}")
            if layer is None:
                return created
            data = layer.data
            for li in range(len(data)):
                data[li].uv = base_uv[li]
            for entry, seq, targets in members:
                off = fi * 2 * entry.num_verts
                for face_idx, n_uv in targets:
                    if face_idx is None or face_idx >= len(mesh.polygons):
                        continue
                    poly = mesh.polygons[face_idx]
                    for vi, loop_idx in enumerate(poly.loop_indices):
                        if vi >= n_uv:
                            break
                        u = seq.uvcoords[off + vi * 2]
                        v = seq.uvcoords[off + vi * 2 + 1]
                        data[loop_idx].uv = uv_to_blender(
                            float(u), float(v), tex_w, tex_h)
            created += 1
    return created


def _apply_shape_header_props(obj, header) -> None:
    """Record SHPHEAD1 leftovers (version/flags/lock_user) on a mesh."""
    if obj is None or header is None:
        return
    _set_prop(obj, AVP_PROP_SHAPE_VERSION, header.version_no)
    _set_prop(obj, AVP_PROP_SHAPE_FLAGS, header.flags)
    if header.lock_user:
        _set_prop(obj, AVP_PROP_SHAPE_LOCK_USER, header.lock_user)


def classify_placement(flags: int, is_morph_parent: bool,
                       is_pickup: bool, is_switch: bool = False,
                       is_deathvolume: bool = False) -> str:
    """Geometry-split category of one placement.

    Priority: Doors (morph parent) > KillZones (placed death volume)
    > Switches (AVPSTRAT switch) > Pickups (AVPSTRAT pickup type)
    > Modules (MODULE flag) > Shapes (everything else). Retail
    counts (1.4.1 categories, switches carved out of Shapes):
    Doors 760, Pickups 999, Modules 12049, Shapes ~7087 + Switches 204.
    Toggle gating happens at the call site (is_switch/is_deathvolume
    are passed already gated by the import options).
    """
    if is_morph_parent:
        return "doors"
    if is_deathvolume:
        return "killzones"
    if is_switch:
        return "switches"
    if is_pickup:
        return "pickups"
    if flags & OBJECT_FLAG_MODULE_OBJECT:
        return "modules"
    return "shapes"


def run_stage_geometry(scan, ctx, stats, geometry_collection,
                       frag_collection=None, orphan_collection=None,
                       modules_collection=None, doors_collection=None,
                       pickups_collection=None, shapes_collection=None,
                       switches_collection=None, killzones_collection=None):
    """Import every placement, then unplaced shapes; returns sub-timings.

    Unplaced shapes follow classify_unplaced_shapes: fragment
    resources go to frag_collection, other named shapes to
    orphan_collection, unnamed shapes are skipped (counted).
    """
    shapes = scan.shapes
    placements = scan.all_obj_headers

    log.info("")
    log.info(f"--- Stage 1: Geometry "
             f"({len(shapes)} shapes, {len(placements)} placements) ---")

    sub_timings = {"parse": 0.0, "mesh": 0.0, "mat": 0.0}

    shape_by_id: dict[int, int] = {}
    for i, g in enumerate(shapes):
        h = scan.shape_headers[i]
        if h is not None and h.file_id_num >= 0:
            if h.file_id_num in shape_by_id:
                log.warning(f"  Duplicate shape file_id_num="
                            f"{h.file_id_num} (indices "
                            f"{shape_by_id[h.file_id_num]} and {i})")
            shape_by_id[h.file_id_num] = i

    # Geometry split routing (level imports only; character imports
    # keep everything directly in the Geometry collection because
    # Stage 1c / char_baker look bones up there).
    morph_shape_ids = {mg.parent_shape_id for mg in scan.morph_groups}
    morph_parent_idx = {
        i for i, h in enumerate(scan.shape_headers)
        if h is not None and h.file_id_num in morph_shape_ids}
    cat_collections = {
        "modules": modules_collection or geometry_collection,
        "doors": doors_collection or geometry_collection,
        "pickups": pickups_collection or geometry_collection,
        "shapes": shapes_collection or geometry_collection,
        "switches": switches_collection or geometry_collection,
        "killzones": killzones_collection or geometry_collection,
    }
    cat_counter = {
        "modules": "placements_modules",
        "doors": "placements_doors",
        "pickups": "placements_pickups",
        "shapes": "placements_shapes",
        "switches": "placements_switches",
        "killzones": "placements_killzones",
    }

    wm = bpy.context.window_manager
    use_progress = hasattr(wm, "progress_begin") and placements
    if use_progress:
        wm.progress_begin(0, max(1, len(placements)))
    try:
        for i, oh in enumerate(placements):
            if use_progress and (i % 8 == 0):
                wm.progress_update(i)

            shp_idx = shape_by_id.get(oh.shape_id)
            if shp_idx is None:
                stats.skipped_no_shape += 1
                log.debug(f"  [{i:03d}] no shape for "
                          f"shape_id={oh.shape_id} (tag='{oh.tag}')")
                continue

            g = shapes[shp_idx]
            parsed_strat = scan.switch_info.get(i)
            is_death = isinstance(parsed_strat, DeathVolume)
            if ctx.character_mode:
                cat_key = "geometry"
                target = geometry_collection
            else:
                cat_key = classify_placement(
                    oh.flags, shp_idx in morph_parent_idx,
                    i in scan.pickup_types,
                    is_switch=(isinstance(parsed_strat, _SWITCH_TYPES)
                               and ctx.import_switches),
                    is_deathvolume=is_death and ctx.import_kill_zones)
                target = cat_collections[cat_key]
            try:
                name = process_shape(g, oh, i, ctx, target,
                                     sub_timings)
                if name:
                    stats.ok += 1
                    stats.placements_ok += 1
                    if cat_key in cat_counter:
                        attr = cat_counter[cat_key]
                        setattr(stats, attr, getattr(stats, attr) + 1)
                    # Double-import safety: fetch from the collection we
                    # just linked into, not from bpy.data.objects by
                    # name. On a second import the object name gets a
                    # ".001" suffix and bpy.data.objects.get(name) would
                    # return the FIRST import's object - the avp_tag
                    # would land on the wrong mesh and Stage 1c (which
                    # matches by avp_tag) would silently find only the
                    # first-import copies.
                    obj = target.objects.get(name)
                    if obj is not None and oh.tag:
                        obj["avp_tag"] = oh.tag
                    if obj is not None:
                        _set_prop(obj, AVP_PROP_INDEX, oh.index_num)
                        _set_prop(obj, AVP_PROP_SHAPE_ID, oh.shape_id)
                        _set_prop(obj, AVP_PROP_OBJ_FLAGS, oh.flags)
                        if i in scan.notes:
                            _set_prop(obj, AVP_PROP_NOTES, scan.notes[i])
                        if i in scan.modflags:
                            _set_prop(obj, AVP_PROP_MOD_FLAGS,
                                      scan.modflags[i])
                    if obj is not None:
                        _apply_parent_frag_props(scan, shp_idx, obj)
                        if cat_key == "pickups":
                            _set_prop(obj, AVP_PROP_PICKUP_TYPE,
                                      PICKUP_IOT_TYPES.get(
                                          scan.pickup_types.get(i), ""))
                        if parsed_strat is not None and (
                                (is_death and ctx.import_kill_zones)
                                or (not is_death and ctx.import_switches)):
                            for k, v in switch_props(parsed_strat,
                                                     ctx.scale).items():
                                _set_prop(obj, k, v)
                        if i in scan.plobjlit_info:
                            for k, v in plobjlit_props(
                                    scan.plobjlit_info[i]).items():
                                _set_prop(obj, k, v)
                        if i in scan.strategy_ids:
                            _set_prop(obj, AVP_PROP_STRAT_TYPE,
                                      scan.strategy_ids[i])
                        if i in scan.strategy_info:
                            for k, v in placed_strategy_props(
                                    scan.strategy_info[i],
                                    scan.strategy_ids.get(i, -1)).items():
                                _set_prop(obj, k, v)
                        _apply_shape_header_props(
                            obj, scan.shape_headers[shp_idx]
                            if shp_idx < len(scan.shape_headers) else None)
                        _apply_pcinf_props(
                            obj, scan.shape_pcinfo[shp_idx]
                            if shp_idx < len(scan.shape_pcinfo) else None)
                        _apply_textanim_props(
                            obj,
                            scan.shape_textanim[shp_idx]
                            if shp_idx < len(scan.shape_textanim) else None,
                            scan.shape_mrgdt[shp_idx]
                            if shp_idx < len(scan.shape_mrgdt) else None)
                        _apply_textanim_uv_layers(
                            obj,
                            scan.shape_textanim[shp_idx]
                            if shp_idx < len(scan.shape_textanim) else None,
                            scan.shape_mrgdt[shp_idx]
                            if shp_idx < len(scan.shape_mrgdt) else None,
                            shapes[shp_idx], ctx)
                        if shp_idx < len(scan.shape_centres) \
                                and scan.shape_centres[shp_idx] is not None:
                            _sc = scan.shape_centres[shp_idx]
                            _set_prop(obj, AVP_PROP_CENTRE,
                                      world_pos(_sc.centre, ctx.scale))
                            _set_prop(obj, AVP_PROP_CENTRE_RADIUS,
                                      _sc.radius * ctx.scale)
                        if i in scan.modacous_info:
                            _mac = scan.modacous_info[i]
                            _set_prop(obj, AVP_PROP_ACOUSTIC_ENV,
                                      _mac.env_index)
                            _set_prop(obj, AVP_PROP_ACOUSTIC_REVERB,
                                      _mac.reverb)
                        if i in scan.aimod_master:
                            _set_prop(obj, AVP_PROP_AIMOD_MASTER, True)
                        if i in scan.aimod_slave:
                            _set_prop(obj, AVP_PROP_AIMOD_SLAVE,
                                      scan.aimod_slave[i])
                        for k, v in module_list_props(
                                scan.visible_modules.get(i),
                                scan.adjacent_modules.get(i),
                                ctx.scale).items():
                            _set_prop(obj, k, v)
                        if i in scan.altlocat_info:
                            _alt = scan.altlocat_info[i]
                            _set_prop(obj, AVP_PROP_ALTLOC_GROUP, _alt.group)
                            _flat_pos = []
                            _flat_quat = []
                            for _loc in _alt.locations:
                                _flat_pos.extend(
                                    world_pos(_loc.position, ctx.scale))
                                _flat_quat.extend(_loc.orientation)
                            _set_prop(obj, AVP_PROP_ALTLOCATIONS,
                                      tuple(_flat_pos))
                            _set_prop(obj, AVP_PROP_ALTLOC_QUATS,
                                      tuple(_flat_quat))
                else:
                    stats.skipped_nogeom += 1
                    log.warning(f"  [{i:03d}] no geometry "
                                f"(shape_id={oh.shape_id}, "
                                f"tag='{oh.tag}')")
            except (ValueError, RuntimeError, KeyError) as e:
                log.error(f"  [{i:03d}] ERR: {type(e).__name__}: {e}")
    finally:
        if use_progress:
            wm.progress_end()

    classification = classify_unplaced_shapes(scan)
    res_scale = ctx.resource_scale if ctx.resource_scale is not None else ctx.scale

    for i in sorted(classification.frag_indices):
        target = frag_collection or geometry_collection
        type_name, ref = classification.frag_info[i]
        try:
            nm = process_shape(shapes[i], None, i, ctx, target, sub_timings)
            if nm:
                stats.ok += 1
                stats.frag_resource_ok += 1
                obj = target.objects.get(nm)
                if obj is not None:
                    _set_prop(obj, AVP_PROP_TYPE, AVP_TYPE_FRAGMENT)
                    _set_prop(obj, AVP_PROP_FRAG_TYPE, type_name)
                    _set_prop(obj, AVP_PROP_FRAG_COUNT, ref.num_fragments)
                    _ft_sound = next(
                        (ft.sound for ft in scan.frag_types
                         if ft.name.lower() == type_name.lower()), None)
                    for k, v in frag_sound_props(_ft_sound).items():
                        _set_prop(obj, k, v)
                    _apply_shape_header_props(
                        obj, scan.shape_headers[i]
                        if i < len(scan.shape_headers) else None)
                    _apply_pcinf_props(
                        obj, scan.shape_pcinfo[i]
                        if i < len(scan.shape_pcinfo) else None)
                    _apply_textanim_props(
                        obj,
                        scan.shape_textanim[i]
                        if i < len(scan.shape_textanim) else None,
                        scan.shape_mrgdt[i]
                        if i < len(scan.shape_mrgdt) else None)
                    _apply_textanim_uv_layers(
                        obj,
                        scan.shape_textanim[i]
                        if i < len(scan.shape_textanim) else None,
                        scan.shape_mrgdt[i]
                        if i < len(scan.shape_mrgdt) else None,
                        shapes[i], ctx)
                    lx, ly, lz = ref.location
                    ax, ay, az = apply_axis(lx, ly, lz)
                    _set_prop(obj, AVP_PROP_FRAG_LOC,
                              (ax * res_scale, ay * res_scale, az * res_scale))
        except (ValueError, RuntimeError, KeyError) as e:
            log.error(f"  [frag-resource {i:03d}] ERR: {type(e).__name__}: {e}")

    for i in sorted(classification.named_indices):
        target = orphan_collection or geometry_collection
        try:
            nm = process_shape(shapes[i], None, i, ctx, target, sub_timings)
            if nm:
                stats.ok += 1
                stats.named_resource_ok += 1
                obj = target.objects.get(nm)
                if obj is not None:
                    _set_prop(obj, AVP_PROP_TYPE, AVP_TYPE_NAMED_RESOURCE)
                    _set_prop(obj, AVP_PROP_RESOURCE_NAME,
                              registered_shape_name(shapes[i]) or "")
                    _apply_shape_header_props(
                        obj, scan.shape_headers[i]
                        if i < len(scan.shape_headers) else None)
                    _apply_pcinf_props(
                        obj, scan.shape_pcinfo[i]
                        if i < len(scan.shape_pcinfo) else None)
                    _apply_textanim_props(
                        obj,
                        scan.shape_textanim[i]
                        if i < len(scan.shape_textanim) else None,
                        scan.shape_mrgdt[i]
                        if i < len(scan.shape_mrgdt) else None)
                    _apply_textanim_uv_layers(
                        obj,
                        scan.shape_textanim[i]
                        if i < len(scan.shape_textanim) else None,
                        scan.shape_mrgdt[i]
                        if i < len(scan.shape_mrgdt) else None,
                        shapes[i], ctx)
        except (ValueError, RuntimeError, KeyError) as e:
            log.error(f"  [named-resource {i:03d}] ERR: {type(e).__name__}: {e}")

    stats.unnamed_skipped += len(classification.unnamed_indices)
    if classification.unnamed_indices or classification.frag_indices \
            or classification.named_indices:
        log.info(f"  Unplaced shapes: {stats.frag_resource_ok} fragment "
                 f"resource(s), {stats.named_resource_ok} named resource(s), "
                 f"{stats.unnamed_skipped} unnamed skipped")

    return sub_timings


def _morph_xform(oh, ctx):
    """Vertex transform mirroring process_shape branches, for placing
    morph-target vertices into the parent mesh's local space."""
    scale = ctx.scale
    if ctx.character_mode:
        return lambda v: (float(v[0]) * scale, float(v[1]) * scale,
                          float(v[2]) * scale)
    if ctx.pivot_mode == PivotMode.GAME_PIVOT:
        def xf(v):
            ax, ay, az = apply_axis(float(v[0]), float(v[1]), float(v[2]))
            return (ax * scale, ay * scale, az * scale)
        return xf
    quat = oh.quat if oh is not None else (0.0, 0.0, 0.0, 1.0)
    pos = oh.pos if oh is not None else (0, 0, 0)
    rot_mat = (quat_to_mat(*quat)
               if (ctx.use_rotation and not is_identity_quat(quat)) else None)

    def xf(v):
        vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
        if rot_mat is not None:
            vec = rot_mat @ Vector((vx, vy, vz))
            vx, vy, vz = vec.x, vec.y, vec.z
        vx += pos[0]
        vy += pos[1]
        vz += pos[2]
        ax, ay, az = apply_axis(vx, vy, vz)
        return (ax * scale, ay * scale, az * scale)
    return xf


def _resolve_morph_segments(frames_data, subs):
    """Resolve FRMMORPH segment file-id pairs to sub indices
    (-1 = parent shape). Unresolvable segments are dropped."""
    id_to_idx: dict[int, int] = {}
    for i, sub in enumerate(subs):
        hdr = parse_subshphead(sub.head) if sub.head else None
        if hdr is not None:
            id_to_idx[hdr.file_id_num] = i
    out = []
    for s1, s2, spare in frames_data.segments:
        a = -1 if s1 == -1 else id_to_idx.get(s1)
        b = -1 if s2 == -1 else id_to_idx.get(s2)
        if a is not None and b is not None:
            out.append((a, b, spare))
    return out


def _apply_morph_frame_props(obj, frames_data, resolved, target_count):
    """Record FRMMORPH control data on the parent mesh."""
    _set_prop(obj, AVP_PROP_MORPH_FLAGS_F, frames_data.a_flags)
    _set_prop(obj, AVP_PROP_MORPH_SPEED, frames_data.a_speed)
    flat: list[int] = []
    for a, b, spare in resolved:
        flat.extend((a, b, spare))
    _set_prop(obj, AVP_PROP_MORPH_SEGMENTS, tuple(flat))
    _set_prop(obj, AVP_PROP_MORPH_TARGET_COUNT, target_count)


def _bake_parent_morph(obj, grp, frames_data, resolved, xform, fps) -> bool:
    """Bake morph targets as shape keys on the parent mesh and
    animate their values along the FRMMORPH segments.

    Targets whose vertex count differs from the parent mesh are
    skipped (none exist in retail). Segment duration follows the
    game's fixed-point speed (65536 == 1 segment/second nominal).
    """
    mesh = obj.data
    if mesh is None or not resolved:
        return False
    if mesh.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    keys: dict[int, object] = {}
    for idx, sub in enumerate(grp.subs):
        if not sub.raw_verts:
            continue
        verts = extract_vertices(sub.raw_verts)
        if len(verts) != len(mesh.vertices):
            continue
        kb = obj.shape_key_add(name=f"morph{idx}", from_mix=False)
        kb.name = f"morph{idx}"
        for i, v in enumerate(verts):
            kb.data[i].co = xform(v)
        keys[idx] = kb
    if not keys:
        return False
    speed_norm = (frames_data.a_speed / 65536.0
                  if frames_data.a_speed and frames_data.a_speed > 0 else 1.0)
    seg_frames = max(1, int(round(fps / speed_norm)))

    def _state_keyframe(frame_no, active):
        for i, kb in keys.items():
            kb.value = 1.0 if i == active else 0.0
            kb.keyframe_insert("value", frame=frame_no)

    frame = 1
    for a, b, _spare in resolved:
        _state_keyframe(frame, a)
        frame += seg_frames
        _state_keyframe(frame, b)
    try:
        from .char_baker import _iter_action_fcurves
        _sk = mesh.shape_keys
        ad = _sk.animation_data if _sk is not None else None
        if ad is not None and ad.action is not None:
            for fc in _iter_action_fcurves(ad.action):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'LINEAR'
    except Exception:
        pass
    scene = bpy.context.scene
    if scene.frame_end < frame:
        scene.frame_end = frame
    return True


def run_stage_morph(scan, ctx, counters, morph_collection):
    """Morph targets (SHPMORPH > SUBSHAPE) and FRMMORPH bake.

    Reference meshes: only when the operator's "Import Morph"
    option (Data section) is on - the targets are alternate
    geometry the game blends to (door and hatch states), never
    drawn as objects on their own, so importing them by default
    would add hidden duplicates to every level. They reuse the
    parent placement and land in `<level>_Morphs`.

    Regardless of that option, placed parents receive the
    FRMMORPH data as properties and (with Bake Morphs on) an
    animated shape-key bake of the targets.
    """
    if not scan.morph_groups:
        return

    log.info("")
    log.info(f"--- Stage 1d: Morph Targets "
             f"({len(scan.morph_groups)} shape(s)) ---")

    by_tag: dict[str, object] = {
        oh.tag.lower(): oh for oh in scan.all_obj_headers if oh.tag
    }
    objs_by_tag: dict[str, object] = {}
    for _o in bpy.data.objects:
        _t = _o.get("avp_tag")
        if _t is not None:
            objs_by_tag.setdefault(_t, _o)

    n_ok = 0
    n_skipped = 0
    n_failed = 0
    n_baked = 0
    idx = 0
    for grp in scan.morph_groups:
        placement = None
        placed_list = scan.id_to_objs.get(grp.parent_shape_id) or []
        if placed_list:
            placement = placed_list[0]
        elif grp.parent_tag:
            placement = by_tag.get(grp.parent_tag.lower())
        placements_all = placed_list or ([placement] if placement else [])

        # Parent props + bake (independent of reference meshes).
        if grp.frames is not None:
            resolved = _resolve_morph_segments(grp.frames, grp.subs)
            for oh in placements_all:
                parent_obj = objs_by_tag.get(oh.tag) if oh.tag else None
                if parent_obj is None or parent_obj.type != 'MESH':
                    continue
                _apply_morph_frame_props(parent_obj, grp.frames, resolved,
                                         len(grp.subs))
                if ctx.bake_morphs and resolved and _bake_parent_morph(
                        parent_obj, grp, grp.frames, resolved,
                        _morph_xform(oh, ctx), ctx.animation_fps):
                    n_baked += 1

        if morph_collection is None:
            continue
        if placement is None:
            n_skipped += len(grp.subs)
            log.debug(f"  [{grp.parent_tag or grp.parent_shape_id}] "
                      f"skipped {len(grp.subs)} morph target(s): "
                      f"parent shape is not placed in this level")
            continue

        stem = grp.parent_tag or f"shape{grp.parent_shape_id}"
        for sub_index, sub in enumerate(grp.subs):
            tag = f"{stem}_morph{sub_index}"
            # A synthetic ObjHead carries the parent's transform while
            # giving the mesh its own name and custom properties.
            oh = replace(placement, tag=tag)
            try:
                name = process_shape(sub, oh, idx, ctx, morph_collection)
            except (ValueError, RuntimeError, KeyError) as e:
                n_failed += 1
                log.error(f"  morph {tag}: {type(e).__name__}: {e}")
                idx += 1
                continue
            idx += 1
            if not name:
                n_failed += 1
                continue
            obj = morph_collection.objects.get(name)
            if obj is not None:
                obj["avp_tag"] = tag
                try:
                    obj[AVP_PROP_TYPE] = AVP_TYPE_MORPH
                    obj[AVP_PROP_MORPH_PARENT] = grp.parent_tag
                    obj[AVP_PROP_MORPH_INDEX] = sub_index
                except (TypeError, ValueError):
                    pass
                _apply_pcinf_props(
                    obj, parse_shppcinf(sub.pcinf) if sub.pcinf else None)
                _apply_textanim_props(
                    obj,
                    parse_textanim(sub.textanim) if sub.textanim else None,
                    parse_shpmrgdt(sub.mrgdt) if sub.mrgdt else None)
            n_ok += 1

    counters.morph = n_ok
    counters.morph_skipped = n_skipped
    counters.morph_baked += n_baked
    if morph_collection is not None:
        log.info(f"  Imported {n_ok} morph target(s) into "
                 f"{morph_collection.name}")
    if n_baked:
        log.info(f"  Baked morph animation on {n_baked} parent(s)")
    if n_skipped:
        log.info(f"  Skipped: {n_skipped} (parent shape not placed)")
    if n_failed:
        log.info(f"  Failed:  {n_failed}")


def run_stage_fragments(scan, ctx, counters, frag_collection):
    """Import inline fragment subshapes (SHPFRAGS > SUBSHAPE), Stage 1e.

    Each target reuses its parent shape's placement, like morph targets,
    and lands in the `<level>_Fragments` collection. Shapes carrying a
    fragment TYPE keep their inline subshapes unimported - the game
    resolves the type instead and ignores the subshapes
    (chnkload.cpp:859-866), so they count as skipped here too. Targets
    whose parent shape is not placed are skipped.
    """
    total_inline = sum(len(sf.subshapes) for sf in scan.shape_frags.values()
                       if not sf.frag_type_name)
    if not ctx.import_fragments or frag_collection is None:
        counters.frag_inline_skipped += total_inline
        return

    log.info("")
    log.info(f"--- Stage 1e: Inline Fragments "
             f"({total_inline} subshape(s) in "
             f"{sum(1 for sf in scan.shape_frags.values() if sf.subshapes and not sf.frag_type_name)} shape(s)) ---")

    n_ok = 0
    n_skipped = 0
    n_failed = 0
    idx = 0
    for shp_idx in sorted(scan.shape_frags):
        sf = scan.shape_frags[shp_idx]
        if sf.frag_type_name:
            n_skipped += len(sf.subshapes)
            continue
        header = scan.shape_headers[shp_idx] if shp_idx < len(scan.shape_headers) else None
        placement = None
        placed_list = scan.id_to_objs.get(header.file_id_num) if header else None
        if placed_list:
            placement = placed_list[0]
        if placement is None:
            n_skipped += len(sf.subshapes)
            log.debug(f"  [shape {shp_idx}] skipped {len(sf.subshapes)} fragment "
                      f"subshape(s): parent shape is not placed in this level")
            continue

        stem = placement.tag or (header.tag if header else "") or f"shape{shp_idx}"
        for sub_index, sub in enumerate(sf.subshapes):
            tag = f"{stem}_frag{sub_index}"
            oh = replace(placement, tag=tag)
            try:
                name = process_shape(sub.shape, oh, idx, ctx, frag_collection)
            except (ValueError, RuntimeError, KeyError) as e:
                n_failed += 1
                log.error(f"  frag {tag}: {type(e).__name__}: {e}")
                idx += 1
                continue
            idx += 1
            if not name:
                n_failed += 1
                continue
            obj = frag_collection.objects.get(name)
            if obj is not None:
                obj["avp_tag"] = tag
                _set_prop(obj, AVP_PROP_TYPE, AVP_TYPE_FRAGMENT)
                _set_prop(obj, AVP_PROP_FRAG_PARENT, stem)
                _set_prop(obj, AVP_PROP_FRAG_INDEX, sub_index)
                if sub.shape.shape_name:
                    _set_prop(obj, AVP_PROP_FRAG_NAME, sub.shape.shape_name)
                _set_prop(obj, AVP_PROP_FRAG_COUNT, sub.num_fragments)
                lx, ly, lz = sub.frag_loc
                ax, ay, az = apply_axis(lx, ly, lz)
                _set_prop(obj, AVP_PROP_FRAG_LOC,
                          (ax * ctx.scale, ay * ctx.scale, az * ctx.scale))
                _apply_pcinf_props(
                    obj, parse_shppcinf(sub.shape.pcinf)
                    if sub.shape.pcinf else None)
                _apply_textanim_props(
                    obj,
                    parse_textanim(sub.shape.textanim)
                    if sub.shape.textanim else None,
                    parse_shpmrgdt(sub.shape.mrgdt)
                    if sub.shape.mrgdt else None)
            n_ok += 1

    counters.frag_inline += n_ok
    counters.frag_inline_skipped += n_skipped + n_failed
    log.info(f"  Imported {n_ok} inline fragment(s) into "
             f"{frag_collection.name}")
    if n_skipped:
        log.info(f"  Skipped: {n_skipped} (typed parent or parent not placed)")
    if n_failed:
        log.info(f"  Failed:  {n_failed}")


def run_stage_char_hierarchy(scan, base, cols, counters, scale):
    """Parent imported mesh objects according to the OBJCHIER tree.

    Rest pose positions in OBJHEAD1 are ABSOLUTE (world) in the AvP
    frame - verified from a raw dump: adjacent finger bones are exactly
    128 AvP units apart.

    Algorithm (no reliance on Blender's lazy matrix_world):

      1. For every bone, build M_abs[tag] = T(apply_axis(pos)*scale)
         @ R(R_axis * q_avp). scan.char_bones is in DFS pre-order,
         so a single linear pass suffices.
      2. Set obj.parent for each bone and install
         matrix_parent_inverse = M_abs[parent].inverted(). Blender
         then evaluates matrix_world = parent.matrix_world @
         M_abs[parent].inverted() @ matrix_basis, which - since
         parent.matrix_world resolves to M_abs[parent] after the
         final view_layer.update() - reduces to matrix_basis =
         M_abs[bone]. The Outliner hierarchy is decorative.

    Virtual bones / parents: a bone (or its parent) that has no
    OBJHEAD1 entry is a legal rig construct - attachment points,
    pivots, throwable-item rigs (Mdisk: 2 bones, 1 shape). Such bones
    are placed at their absolute rest transform without parenting; the
    Outliner simply shows them at the scene root. They are logged as
    "virtual" and never confused with real missing-mesh errors.
    """
    if not scan.char_bones:
        return
    log.info("")
    log.info(f"--- Stage 1c: Character Hierarchy "
             f"({len(scan.char_bones)} bones) ---")

    oh_by_tag: dict[str, object] = {
        oh.tag.lower(): oh for oh in scan.all_obj_headers if oh.tag
    }
    geometry_col = cols["geometry"]
    by_tag: dict[str, object] = {}
    for obj in geometry_col.objects:
        tag = obj.get("avp_tag")
        if tag:
            by_tag[str(tag).lower()] = obj

    M_abs: dict[str, Matrix] = {}
    for bone in scan.char_bones:
        oh = oh_by_tag.get(bone.name.lower())
        if oh is None:
            continue
        vx, vy, vz = apply_axis(oh.pos[0], oh.pos[1], oh.pos[2])
        loc_b = Vector((vx * scale, vy * scale, vz * scale))
        q_avp = Quaternion((oh.quat[3], oh.quat[0],
                            oh.quat[1], oh.quat[2]))
        q_b = (_R_AXIS_MAT3 @ q_avp.to_matrix()).to_quaternion()
        M_abs[bone.name.lower()] = (
            Matrix.Translation(loc_b) @ q_b.to_matrix().to_4x4())

    n_parented = 0
    n_roots = 0
    # Real problems (something expected is missing from the scene):
    n_no_child_mesh = 0    # own OBJHEAD1 exists but no mesh in the scene
    n_no_parent_mesh = 0   # parent OBJHEAD1 exists but no mesh in the scene
    # Legal rig constructs (attachment points / pivots):
    n_virtual_bones = 0    # bone has no OBJHEAD1 at all
    n_virtual_parent = 0   # parent has no OBJHEAD1 (child placed absolute)

    for bone in scan.char_bones:
        tag = bone.name.lower()
        obj = by_tag.get(tag)
        M = M_abs.get(tag)

        # Virtual bone: the OBJCHIER tree lists this bone but the RIF
        # has no matching OBJHEAD1. Legal for attachment points and
        # pivots (Mdisk disc rig).
        if M is None:
            n_virtual_bones += 1
            log.debug(f"  virtual bone '{bone.name}' (no OBJHEAD1)")
            continue

        # Real problem: OBJHEAD1 exists but Stage 1 produced no mesh.
        if obj is None:
            n_no_child_mesh += 1
            log.debug(f"  no mesh for '{bone.name}' (OBJHEAD1 present)")
            continue

        if bone.parent_name is None:
            n_roots += 1
            obj.parent = None
            loc, rot, _ = M.decompose()
            obj.rotation_mode = 'QUATERNION'
            obj.location = loc
            obj.rotation_quaternion = rot
            continue

        parent_tag = bone.parent_name.lower()
        parent_obj = by_tag.get(parent_tag)
        M_parent = M_abs.get(parent_tag)

        # Virtual parent: parent has no OBJHEAD1. The child keeps its
        # absolute rest position; Blender simply has no parent to
        # attach it to. Correct for pivots and attachment rigs.
        if M_parent is None:
            n_virtual_parent += 1
            obj.parent = None
            loc, rot, _ = M.decompose()
            obj.rotation_mode = 'QUATERNION'
            obj.location = loc
            obj.rotation_quaternion = rot
            log.debug(f"  virtual parent '{bone.parent_name}' for "
                      f"'{bone.name}' - placed absolute, no parent")
            continue

        if parent_obj is None:
            n_no_parent_mesh += 1
            log.debug(f"  no mesh for parent '{bone.parent_name}' "
                      f"(child='{bone.name}')")
            continue

        obj.parent = parent_obj
        obj.matrix_parent_inverse = M_parent.inverted()
        loc, rot, _ = M.decompose()
        obj.rotation_mode = 'QUATERNION'
        obj.location = loc
        obj.rotation_quaternion = rot
        n_parented += 1

    try:
        bpy.context.view_layer.update()
    except (AttributeError, RuntimeError) as e:
        log.warning(f"  view_layer.update() failed: "
                    f"{type(e).__name__}: {e}")

    counters.hier_bones = len(scan.char_bones)
    counters.hier_parented = n_parented
    log.info(f"  Root bones: {n_roots}")
    log.info(f"  Parented:   {n_parented} bone(s)")
    if n_virtual_bones or n_virtual_parent:
        log.info(f"  Virtual:    {n_virtual_bones} bone(s), "
                 f"{n_virtual_parent} parent(s) "
                 f"(no OBJHEAD1, attachment rigs - OK)")
    if n_no_child_mesh or n_no_parent_mesh:
        log.info(f"  Unresolved: child_missing={n_no_child_mesh}, "
                 f"parent_missing={n_no_parent_mesh}")
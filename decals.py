# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""AVPDECAL pre-placed decals as textured quads.

The game stores fixed decals (scorch marks, blood pools, bullet
holes) as world-space quads in the SPECLOBJ > AVPDECAL chunk.
Rendering samples the shared special-FX atlas (`Common\partclfx.RIM`,
`SpecialFXImageNumber` in d3d_hud.cpp) at a per-type UV rectangle
from the `DecalDescription` table (decal.c), shifted by the record's
UOffset (DecalPolygon_Construct, Kshape.c:5205-5220). This module
recreates those quads with the atlas material and the source data
as custom properties.
"""

from __future__ import annotations

import bpy

from .materials import find_tex, get_material
from .parsers.shapes import parse_objhead1
from .props import (
    AVP_PROP_DECAL_ID, AVP_PROP_DECAL_MODULE, AVP_PROP_DECAL_NAME,
    AVP_PROP_DECAL_OBJECT_INDEX, AVP_PROP_DECAL_U_OFFSET,
)
from .utils import apply_axis, log

# DECAL_ID enum names (decal.h:6-21).
DECAL_NAMES = (
    "DECAL_FMV", "DECAL_SCORCHED", "DECAL_BULLETHOLE",
    "DECAL_PREDATOR_BLOOD", "DECAL_ALIEN_BLOOD", "DECAL_HUMAN_BLOOD",
    "DECAL_ANDROID_BLOOD", "DECAL_LASERTARGET", "DECAL_SHAFTOFLIGHT",
    "DECAL_SHAFTOFLIGHT_OUTER",
)

# UV rectangles (StartU, StartV, EndU, EndV) in the 256x256 atlas,
# from DecalDescription (decal.c:49-459), in DECAL_ID order.
DECAL_UV_RECTS = (
    (0, 0, 127, 95),        # DECAL_FMV
    (0, 64, 63, 127),       # DECAL_SCORCHED
    (224, 224, 255, 255),   # DECAL_BULLETHOLE
    (0, 224, 31, 255),      # DECAL_PREDATOR_BLOOD
    (0, 64, 63, 127),       # DECAL_ALIEN_BLOOD
    (0, 224, 31, 255),      # DECAL_HUMAN_BLOOD
    (0, 224, 31, 255),      # DECAL_ANDROID_BLOOD
    (0, 0, 63, 63),         # DECAL_LASERTARGET
    (0, 0, 0, 0),           # DECAL_SHAFTOFLIGHT
    (0, 0, 0, 0),           # DECAL_SHAFTOFLIGHT_OUTER
)

DECAL_ATLAS_RIM = "Common\\partclfx.RIM"
DECAL_ATLAS_NAME = "partclfx"
_ATLAS_SIZE = 256.0
_FIXED16 = 65536.0


def decal_uv_rect(decal) -> tuple[tuple[float, float], ...]:
    """Blender UVs (bottom-left origin) for one decal record, in
    vertex order 0-3 as in DecalPolygon_Construct: U is the rect
    U shifted by UOffset (both 16.16 fixed point in the game),
    V is flipped for Blender's UV origin."""
    if 0 <= decal.decal_id < len(DECAL_UV_RECTS):
        su, sv, eu, ev = DECAL_UV_RECTS[decal.decal_id]
        if (su, sv, eu, ev) != (0, 0, 0, 0):
            uoff_px = decal.u_offset / _FIXED16
            u0 = (su + uoff_px) / _ATLAS_SIZE
            u1 = (eu + uoff_px) / _ATLAS_SIZE
            return (((u0, 1.0 - sv / _ATLAS_SIZE),
                     (u1, 1.0 - sv / _ATLAS_SIZE),
                     (u1, 1.0 - ev / _ATLAS_SIZE),
                     (u0, 1.0 - ev / _ATLAS_SIZE)))
    # Unknown/degenerate type: sample the whole atlas.
    return ((0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0))


def decal_material(tex_idx, mat_cache, import_materials: bool):
    """Shared decal material: partclfx atlas texture when materials
    are imported and the atlas is found, else a plain grey material
    (quads stay visible/recognizable in both cases)."""
    png = None
    if import_materials and tex_idx is not None:
        png = find_tex(tex_idx, DECAL_ATLAS_NAME,
                       raw_name=DECAL_ATLAS_RIM)
    if png:
        mat = get_material("avp_decal_partclfx", png, mat_cache,
                           tex_path=DECAL_ATLAS_RIM)
    else:
        mat = get_material("avp_decal_plain", None, mat_cache,
                           color=(0.45, 0.45, 0.45, 1.0),
                           tex_path=DECAL_ATLAS_RIM)
    # Decals are surface overlays; never cull their back faces.
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = False
    if hasattr(mat, "blend_method"):
        try:
            mat.blend_method = 'BLEND'
        except TypeError:
            pass
    return mat


def _set(obj, key, value) -> None:
    try:
        obj[key] = value
    except (TypeError, ValueError):
        pass


def create_decal_quads(records, base: str, scale: float, collection,
                       objects, material) -> tuple[int, int]:
    """Create one quad mesh per decal record.

    `objects` is the RBOBJECT list aligned with the game's
    `get_object_by_index` order (scan.objects); records whose
    object_index has no module are skipped, as in the game
    (Projload.cpp:3312-3314). Returns (created, skipped).
    """
    module_tags: list[str] = []
    for og in objects:
        tag = ""
        if og.head:
            oh = parse_objhead1(og.head)
            if oh is not None:
                tag = oh.tag or ""
        module_tags.append(tag)

    created = 0
    skipped = 0
    for i, rec in enumerate(records):
        oi = rec.object_index
        if not (0 <= oi < len(objects)):
            skipped += 1
            continue
        verts = []
        for (x, y, z) in rec.vertices:
            bx, by, bz = apply_axis(x, y, z)
            verts.append((bx * scale, by * scale, bz * scale))
        mesh = bpy.data.meshes.new(f"{base}_decal_{i:04d}")
        mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
        mesh.update()
        if material is not None:
            mesh.materials.append(material)
        uv_layer = mesh.uv_layers.new(name="UVMap")
        rect = decal_uv_rect(rec)
        for loop in mesh.loops:
            uv_layer.data[loop.index].uv = rect[loop.vertex_index]
        obj = bpy.data.objects.new(f"{base}_decal_{i:04d}", mesh)
        collection.objects.link(obj)
        _set(obj, AVP_PROP_DECAL_ID, rec.decal_id)
        _set(obj, AVP_PROP_DECAL_NAME,
             DECAL_NAMES[rec.decal_id]
             if 0 <= rec.decal_id < len(DECAL_NAMES)
             else f"unknown_{rec.decal_id}")
        _set(obj, AVP_PROP_DECAL_U_OFFSET, rec.u_offset)
        _set(obj, AVP_PROP_DECAL_OBJECT_INDEX, oi)
        _set(obj, AVP_PROP_DECAL_MODULE, module_tags[oi])
        created += 1
    if skipped:
        log.info(f"  Decals skipped (no module): {skipped}")
    return created, skipped

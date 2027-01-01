# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Geometry extraction and mesh construction.

Turns the raw SHPRAWVT / SHPPOLYS / SHPUVCRD payloads of a ShapeGroup
into a Blender mesh with materials, UVs and optional pivot centering.
The bit layout of poly_colour is non-obvious - see bitmap_index_from_poly
and uv_index_from_poly for the two decoders and their gotchas.

UVs are stored as integer texel indices of the bitmap they belong to and
the engine maps them as `(u + 0.5) / width`, `(v + 0.5) / height` with v
measured from the top of the image (Kshape.c shifts the texel index into
16.16 and d3d_render.cpp divides by the loaded image size). Blender's v
axis points up, so the imported UVs are `1 - (v + 0.5) / height`; see
uv_to_blender.
"""

from __future__ import annotations

import struct
import time

import bpy
from mathutils import Matrix, Vector

from .chunks import ShapeGroup
from .config import (
    POLY_SIZE, POLY_BITMAP_MASK, POLY_UV_HI_MASK, POLY_COLOR_MASK,
    CLRLOOKP_MAX,
)
from .props import AVP_ATTR_POLY_FLAGS
from .utils import log
from .materials import get_material, apply_matchimg_rule
from .textures import resolve_texture, material_name, logical_rim_name


# Precompiled struct parsers - 20-30% faster than unpack_from per call.
_STRUCT_VERT = struct.Struct("<iii")
# One polygon record is 36 bytes (SHPCHUNK.HPP:540): four header words and
# five corner slots. A polygon has three or four corners, and the slot after
# the last corner holds -1 (CHNKTYPE.HPP:135-147 keeps four corner indices in
# memory, so a fifth corner is never valid).
_STRUCT_POLY = struct.Struct("<iiIIiiiii")
_STRUCT_UV_F = struct.Struct("<ff")
_STRUCT_UV_I = struct.Struct("<hh")
_STRUCT_I    = struct.Struct("<i")

# Fallback texture size when the bitmap cannot be resolved to a file. The
# retail levels use 128x128 level textures almost exclusively.
DEFAULT_TEX_SIZE = 128.0

# PNG dimensions, keyed by absolute path; the same file is queried once
# per build_mesh call for every polygon that uses it.
_PNG_DIM_CACHE: dict[str, tuple[int, int] | None] = {}


def extract_vertices(data: bytes):
    """Parse a SHPRAWVT payload into a list of (x, y, z) tuples."""
    n = len(data) // _STRUCT_VERT.size
    return list(_STRUCT_VERT.iter_unpack(data[:n * _STRUCT_VERT.size]))


def _polygon_corners(slots) -> list | None:
    """Return the corner indices of one polygon record, or None if malformed.

    A valid record has three or four non-negative corners and a -1 terminator
    in the slot after them. Anything else is a shifted or damaged record: the
    caller names it instead of turning it into a distorted face.
    """
    verts = []
    for v in slots:
        if v == -1:
            break
        if v < 0:
            return None
        verts.append(v)
    if len(verts) not in (3, 4):
        return None
    if slots[len(verts)] != -1:
        return None
    return verts


def extract_polygons(data: bytes):
    """Parse a SHPPOLYS payload into a list of polygon dictionaries.

    Records are 36 bytes; a record that does not hold a 3- or 4-corner
    polygon with a -1 terminator is logged with its index and skipped, so a
    damaged shape cannot silently deform the mesh (retail levels hold none -
    see the polygon census in the project notes).
    """
    out = []
    n = len(data) // POLY_SIZE
    unpack = _STRUCT_POLY.unpack_from
    for i in range(n):
        base = i * POLY_SIZE
        (engine_type, normal_index, poly_flags, poly_colour,
         v0, v1, v2, v3, v4) = unpack(data, base)
        verts = _polygon_corners((v0, v1, v2, v3, v4))
        if verts is None:
            log.warning(f"SHPOLYS: polygon {i}: expected 3-4 corners and a -1 "
                        f"terminator, got {(v0, v1, v2, v3, v4)}; skipped")
            continue
        out.append({
            "num_verts": len(verts), "verts": verts,
            "engine_type": engine_type, "normal_index": normal_index,
            "poly_flags": poly_flags, "poly_colour": poly_colour,
            "poly_idx": i,
        })
    return out


def extract_uvs(data: bytes, int16_mode: bool = False):
    """Parse a SHPUVCRD payload into a list of per-poly UV lists.

    Values are returned in the texture's texel space (the engine treats
    them as texel indices); `uv_to_blender` turns them into Blender UVs
    once the texture they belong to is known.
    """
    out = []
    pos = 4
    unpack_i = _STRUCT_I.unpack_from
    unpack_uv = (_STRUCT_UV_I if int16_mode else _STRUCT_UV_F).unpack_from
    while pos + 4 <= len(data):
        nv = unpack_i(data, pos)[0]
        pos += 4
        if nv < 1 or nv > 4:
            break
        uvs = []
        for _ in range(nv):
            if pos + 8 > len(data):
                return out
            a, b = unpack_uv(data, pos)
            uvs.append((a, b))
            pos += 8
        out.append(uvs)
    return out


def uv_to_blender(u: float, v: float, width: float,
                  height: float) -> tuple[float, float]:
    """Convert one engine UV (texel index, v from top) to a Blender UV.

    The engine draws the texel centres: `tu = (u + 0.5) / width` with
    `tv` measured from the top of the image (Kshape.c shifts the index
    into 16.16 and d3d_render.cpp divides by the loaded texture size).
    Blender's v axis points up, hence the flip.
    """
    if width <= 0:
        width = DEFAULT_TEX_SIZE
    if height <= 0:
        height = DEFAULT_TEX_SIZE
    return ((u + 0.5) / width, 1.0 - (v + 0.5) / height)


def png_dimensions(path: str) -> tuple[int, int] | None:
    """Return (width, height) of a PNG file, or None when unreadable.

    Reads the IHDR chunk directly so a texture's size is available
    without loading the image or depending on Pillow: the UV scale of a
    polygon is derived from the bitmap it uses, exactly like the game.
    """
    if not path:
        return None
    hit = _PNG_DIM_CACHE.get(path)
    if hit is not None or path in _PNG_DIM_CACHE:
        return hit
    result: tuple[int, int] | None = None
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        if len(head) >= 24 and head[:8] == b"\x89PNG\r\n\x1a\n":
            width, height = struct.unpack(">II", head[16:24])
            if width and height:
                result = (width, height)
    except OSError:
        result = None
    _PNG_DIM_CACHE[path] = result
    return result


def bitmap_index_from_poly(poly_colour: int) -> int:
    """Extract the bitmap table index from the packed poly_colour field."""
    return poly_colour & POLY_BITMAP_MASK


def uv_index_from_poly(poly_colour: int) -> int:
    """Extract the UV record index from the packed poly_colour field."""
    # Do not "simplify": poly_colour MUST be unsigned and the flagged
    # path shifts the hi nibble up by 4 bits, giving large indices by
    # design.
    if poly_colour & POLY_UV_HI_MASK:
        return ((poly_colour & POLY_UV_HI_MASK) << 4) | (poly_colour >> 16)
    return poly_colour >> 16


def quat_to_mat(qx, qy, qz, qw):
    """Convert a quaternion (x, y, z, w) to a 3x3 rotation matrix."""
    xx, yy, zz = qx*qx, qy*qy, qz*qz
    xy, xz, yz = qx*qy, qx*qz, qy*qz
    wx, wy, wz = qw*qx, qw*qy, qw*qz
    return Matrix(((1-2*(yy+zz), 2*(xy-wz), 2*(xz+wy)),
                   (2*(xy+wz), 1-2*(xx+zz), 2*(yz-wx)),
                   (2*(xz-wy), 2*(yz+wx), 1-2*(xx+yy))))


def is_identity_quat(q, eps: float = 1e-6) -> bool:
    """True if q represents the identity rotation (also accepts -identity)."""
    qx, qy, qz, qw = q
    return (abs(qx) < eps and abs(qy) < eps and abs(qz) < eps
            and abs(abs(qw) - 1.0) < eps)


def build_mesh(shape: ShapeGroup, base, name, scale, bitmaps, tex_index,
               mat_cache,
               transform=None, do_center=False, clrlookp_table=None,
               matchimg_index=None, uv_int16_mode=False,
               level_hint: str = "",
               mat_timing: list | None = None,
               import_materials: bool = True,
               cull_backfaces: bool = True,
               tex_stats=None, vnrm=None, pnrm=None, normal_matrix=None):
    """Build a Blender mesh from a ShapeGroup; returns (mesh, mats, loc) or None."""
    if mat_timing is not None:
        mat_timing[0] = 0.0

    if shape.raw_verts is None or shape.polys is None:
        return None
    verts = extract_vertices(shape.raw_verts)
    polys = extract_polygons(shape.polys)
    if not verts or not polys:
        return None
    nv = len(verts)

    uvs = []
    if shape.uvcrds is not None:
        uvs = extract_uvs(shape.uvcrds, int16_mode=uv_int16_mode)

    new_verts = [transform(v) for v in verts] if transform else \
                [(float(v[0]), float(v[1]), float(v[2])) for v in verts]

    faces, fmat, fuv, fflags = [], [], [], []
    mat_lookup, mat_names, mat_objs = {}, [], []

    # Source normals (SHPVNORM per-vertex, SHPPNORM per-polygon),
    # transformed by the same linear part as the vertices. Vertex
    # normals win per loop; polygon normals are the fallback.
    _want_normals = vnrm is not None or pnrm is not None
    fnorm: list = []

    def _loop_normal(vert_idx, p_idx):
        n = None
        if vnrm is not None and 0 <= vert_idx < len(vnrm):
            n = vnrm[vert_idx]
        elif pnrm is not None and 0 <= p_idx < len(pnrm):
            n = pnrm[p_idx]
        if n is None:
            return None
        vec = Vector(n)
        if normal_matrix is not None:
            vec = normal_matrix @ vec
        ln = vec.length
        return tuple(vec / ln) if ln > 1e-12 else None

    for poly_idx, poly in enumerate(polys):
        if poly["num_verts"] < 3:
            continue
        v = poly["verts"]
        if not all(0 <= x < nv for x in v):
            continue

        poly_colour = poly["poly_colour"]
        bmp_idx = bitmap_index_from_poly(poly_colour)
        uv_idx = uv_index_from_poly(poly_colour)

        slot = 0
        png = None
        if import_materials:
            entry = bitmaps.get(bmp_idx) if bitmaps else None
            tex_base = entry.name if entry is not None else None
            tex_raw = entry.raw_name if entry is not None else ""
            if tex_base:
                # MATCHIMG may redirect this bitmap to another image; when
                # it does, its own path is authoritative (the engine uses
                # the rule's descriptor verbatim).
                sub = apply_matchimg_rule(tex_base, tex_raw, matchimg_index)
                if sub is not None:
                    tex_base, tex_raw = sub

            # Resolution runs for every polygon (a dict lookup) but the
            # stats behind it count each bitmap once per import.
            # Untextured polygons get a CLRLOOKP debug tint, if available.
            debug_color = None
            if not tex_base and clrlookp_table:
                color_idx = poly_colour & POLY_COLOR_MASK
                if color_idx < len(clrlookp_table):
                    ci = clrlookp_table[color_idx]
                    debug_color = ((ci & 0x1F) / CLRLOOKP_MAX,
                                   ((ci >> 5) & 0x1F) / CLRLOOKP_MAX,
                                   ((ci >> 10) & 0x1F) / CLRLOOKP_MAX, 1.0)

            res = (resolve_texture(tex_index, tex_base, tex_raw, level_hint,
                                   tex_stats)
                   if tex_base else None)
            png = res.png if res else None

            # The material is identified and named by the texture's game-side
            # RIM path (as in BlendAvP), so two textures sharing a file name
            # stay apart and a repeated import reuses what is already there.
            source = tex_raw or (res.source_path if res else "")
            logical = logical_rim_name(source)
            if logical:
                mat_name = material_name(logical, tex_base or "")
            else:
                mat_name = (f"{base}_{tex_base}" if tex_base
                            else f"{base}_unknown_{bmp_idx}")
            if mat_name not in mat_lookup:
                if mat_timing is not None:
                    _t_mat = time.perf_counter()
                if debug_color:
                    m = get_material(mat_name, None, mat_cache,
                                     color=debug_color,
                                     cull_backfaces=cull_backfaces)
                else:
                    m = get_material(mat_name, png, mat_cache,
                                     raw_name=tex_raw, level_hint=level_hint,
                                     cull_backfaces=cull_backfaces,
                                     tex_path=logical)
                if mat_timing is not None:
                    mat_timing[0] += time.perf_counter() - _t_mat
                mat_lookup[mat_name] = len(mat_names)
                mat_names.append(m.name)
                mat_objs.append(m)
            slot = mat_lookup[mat_name]

        puv_raw = uvs[uv_idx] if 0 <= uv_idx < len(uvs) else []
        # Scale belongs to the texture this polygon uses: the engine
        # divides the texel index by the loaded image size, so a 256px
        # bitmap is not stretched like a 128px one.
        dims = png_dimensions(png) if png else None
        tex_w = float(dims[0]) if dims else DEFAULT_TEX_SIZE
        tex_h = float(dims[1]) if dims else DEFAULT_TEX_SIZE
        puv = [uv_to_blender(u, v, tex_w, tex_h) for (u, v) in puv_raw]

        flags = poly["poly_flags"]
        if flags >= 0x80000000:
            flags -= 0x100000000   # attributes hold signed integers

        # Triangles stay as one face; quads become two triangles.
        fflags.extend([flags] * (poly["num_verts"] - 2))
        if poly["num_verts"] == 3:
            faces.append((v[0], v[1], v[2]))
            fmat.append(slot)
            fuv.append(puv[:3] if len(puv) >= 3 else [])
            if _want_normals:
                fnorm.extend(_loop_normal(v[k], poly_idx) for k in range(3))
        elif poly["num_verts"] == 4:
            faces.append((v[0], v[1], v[2]))
            fmat.append(slot)
            fuv.append([puv[0], puv[1], puv[2]] if len(puv) >= 4 else
                       (puv[:3] if len(puv) >= 3 else []))
            if _want_normals:
                fnorm.extend(_loop_normal(v[k], poly_idx) for k in range(3))
            faces.append((v[0], v[2], v[3]))
            fmat.append(slot)
            fuv.append([puv[0], puv[2], puv[3]] if len(puv) >= 4 else
                       (puv[:3] if len(puv) >= 3 else []))
            if _want_normals:
                fnorm.extend(_loop_normal(v[k], poly_idx) for k in (0, 2, 3))

    if not faces:
        return None
    mesh = bpy.data.meshes.new(name)
    try:
        mesh.from_pydata(new_verts, [], faces)
        mesh.update()
    except (ValueError, RuntimeError) as e:
        log.error(f"    from_pydata FAILED: {e}")
        bpy.data.meshes.remove(mesh)
        return None

    if import_materials:
        for m in mat_objs:
            mesh.materials.append(m)
        for p, s in zip(mesh.polygons, fmat):
            if s < len(mesh.materials):
                p.material_index = s

    # The flags belong to the polygon, not to its texture: polygons sharing a
    # bitmap can differ in being drawn, lit, transparent or two-sided.
    flags_attr = mesh.attributes.new(AVP_ATTR_POLY_FLAGS, 'INT', 'FACE')
    flags_attr.data.foreach_set("value", fflags)

    if mesh.polygons:
        uv_layer = mesh.uv_layers.new(name="UVMap")
        flat_uvs = []
        ext = flat_uvs.extend
        for puv in fuv:
            if len(puv) == 3:
                u0, v0 = puv[0]
                u1, v1 = puv[1]
                u2, v2 = puv[2]
                ext((u0, v0, u1, v1, u2, v2))
            else:
                ext((0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
        uv_layer.data.foreach_set("uv", flat_uvs)

    if _want_normals and fnorm:
        # Fill gaps (missing/zero source normals) with the geometric
        # face normal Blender computed, then set custom split normals.
        _flat_normals: list = []
        _fi = 0
        for _poly in mesh.polygons:
            _fn = tuple(_poly.normal)
            for _li in _poly.loop_indices:
                _n = fnorm[_fi] if _fi < len(fnorm) else None
                _fi += 1
                _flat_normals.append(_n if _n is not None else _fn)
        if vnrm:
            for _poly in mesh.polygons:
                _poly.use_smooth = True
        try:
            mesh.normals_split_custom_set(_flat_normals)
        except (AttributeError, TypeError, ValueError) as _e:
            log.debug(f"    custom normals not applied: {_e}")

    # Optional pivot centering: move the geometry's center to the object origin.
    obj_loc = (0.0, 0.0, 0.0)
    if do_center and mesh.vertices:
        xs = [v.co.x for v in mesh.vertices]
        ys = [v.co.y for v in mesh.vertices]
        zs = [v.co.z for v in mesh.vertices]
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0
        cz = (min(zs) + max(zs)) / 2.0
        for v in mesh.vertices:
            v.co.x -= cx
            v.co.y -= cy
            v.co.z -= cz
        mesh.update()
        obj_loc = (cx, cy, cz)

    return mesh, mat_names, obj_loc

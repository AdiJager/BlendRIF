# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Materials and MATCHIMG substitution.

Which PNG a bitmap resolves to is decided in textures.py (path first,
bare name only as a unique last resort). This module turns the resolved
path into a Blender material and guarantees one material per texture
path: the material name is derived from that path
(`Stat101_Common_Lights`, `Stat101_Envrnmts_Towers03_Lights`), so two
textures that share a file name under different directories never alias
onto the same material. If a name is ever already taken by a material
bound to a different texture, a short hash of the path is appended
instead of silently rebinding (see textures.disambiguate_name).

Every material produced by get_material carries the backface-culling
flag requested by the caller. AvP culls back-facing polygons like
every id-tech derivative, so designer geometry with inverted normals
(Lockdown4's VAULTLEVELS room copy, Colony signs) is invisible
in-game; enabling the same cull in Blender hides it in the viewport
too and stops Z-fighting on coincident surfaces. The option lives in
the operator's Materials section (default ON) and is threaded through
build_mesh -> get_material as `cull_backfaces`.

`TEX_PATH_PROP` records the texture's tree-relative path on every
material, so a material can be traced back to the file it came from
without guessing from its name.
"""

from __future__ import annotations

import os

import bpy

from .config import MAGENTA, MAT_ROUGHNESS, MAT_SPECULAR
from .utils import log
from .parsers.bitmaps import MatchImgRule
from .textures import (
    build_texture_index, resolve_texture, material_name, disambiguate_name,
)


# Custom property on materials: the tree-relative texture path.
TEX_PATH_PROP = "avp_tex_path"
# The game-side RIM name every material carries (BlendAvP's property), so both
# add-ons recognise each other's materials instead of creating duplicates.
RIM_PATH_PROP = "RIM_PATH"


# ---------------------------------------------------------------------------
# BSDF helpers
# ---------------------------------------------------------------------------

def _get_bsdf(mat):
    """Return the Principled BSDF node of a material, or None."""
    if not mat.use_nodes or not mat.node_tree:
        return None
    for n in mat.node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            return n
    return None


def _apply_material_defaults(bsdf):
    """Force our preferred roughness / specular values on a BSDF."""
    if bsdf is None:
        return
    if "Roughness" in bsdf.inputs:
        bsdf.inputs["Roughness"].default_value = MAT_ROUGHNESS
    # Blender renamed "Specular" to "Specular IOR Level" in 4.0.
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = MAT_SPECULAR
    elif "Specular" in bsdf.inputs:
        bsdf.inputs["Specular"].default_value = MAT_SPECULAR


def _new_principled(mat, cull_backfaces: bool = True):
    """Clear a material's node tree and rebuild it with a fresh Principled BSDF."""
    mat.use_nodes = True
    # use_backface_culling exists on every Blender 3.0+ material and
    # controls Eevee viewport / render visibility of back-facing
    # polygons. When True, designer geometry with inverted normals
    # (Lockdown4's VAULTLEVELS room copy, Colony floor signs) is hidden
    # the same way AvP hides it. Cycles ignores this flag; users who
    # render with Cycles can add a Geometry > Backfacing mix node
    # manually.
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = cull_backfaces
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _apply_material_defaults(bsdf)
    return nodes, links, bsdf


def _current_image_path(mat) -> str | None:
    """Absolute filepath of the first image node on the material, or None."""
    if not mat.use_nodes or not mat.node_tree:
        return None
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image:
            fp = n.image.filepath
            if fp:
                return bpy.path.abspath(fp)
    return None


def _mat_has_image_at(mat, png: str | None) -> bool:
    """True iff the material's current texture matches `png` (or None)."""
    if png is None:
        return _current_image_path(mat) is not None
    current = _current_image_path(mat)
    if current is None:
        return False
    return os.path.normcase(os.path.normpath(current)) == \
           os.path.normcase(os.path.normpath(bpy.path.abspath(png)))


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def _identity_key(value: str) -> str:
    """Normalise a stored texture path so two identities compare equal.

    Both a `BMPNAMES` name (`Envrnmts\\Battle\\Cliff04.RIM`) and an extracted
    file path (`graphics/envrnmts/battle/cliff04.rim.png`) reduce to the same
    key, so materials made by earlier versions and by BlendAvP are recognised.
    """
    text = (value or "").strip().replace("/", "\\")
    while text.startswith("\\"):
        text = text[1:]
    if text.lower().startswith("graphics\\"):
        text = text[len("graphics\\"):]
    if text.lower().endswith(".png"):
        text = text[:-4]
    return text.casefold()


def _material_identity(mat) -> str:
    """Return the texture identity a material carries, or an empty string."""
    for prop in (RIM_PATH_PROP, TEX_PATH_PROP):
        value = mat.get(prop)
        if value:
            return str(value)
    return ""


def _find_by_identity(identity_key: str):
    """Return a material already bound to the same texture, or None."""
    if not identity_key:
        return None
    for mat in bpy.data.materials:
        stored = _material_identity(mat)
        if stored and _identity_key(stored) == identity_key:
            return mat
    return None


def _has_any_image(mat) -> bool:
    """True when the material already shows a texture (packed or on disk)."""
    if mat.node_tree is None:
        return False
    return any(node.type == 'TEX_IMAGE' and node.image
               for node in mat.node_tree.nodes)


def _wire_image(mat, png: str) -> None:
    """Add an image texture node for `png` and link it to the Base Color."""
    bsdf = _get_bsdf(mat)
    if bsdf is None:
        return
    try:
        image = bpy.data.images.load(png, check_existing=True)
    except (OSError, RuntimeError):
        bsdf.inputs["Base Color"].default_value = MAGENTA
        return
    texture = mat.node_tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.extension = 'REPEAT'
    mat.node_tree.links.new(texture.outputs["Color"],
                            bsdf.inputs["Base Color"])


def get_material(name, png, cache, color=None,
                 raw_name: str = "", level_hint: str = "",
                 cull_backfaces: bool = True, tex_path: str = ""):
    """Return the material for one texture, reusing one that already exists.

    The material is identified by the texture's game-side RIM path, not by its
    Blender name: the `RIM_PATH` property (BlendAvP's) and the older
    `avp_tex_path` are both searched, so importing a level next to materials
    made by either add-on adds no duplicate. A name that is already taken by a
    *different* texture gets a hashed suffix instead of being rebound, which
    would flip every earlier user of that material to the wrong image.

    `cull_backfaces` mirrors the game engine's polygon culling: with True
    (default) every material produced here - new, reused or disambiguated -
    gets `use_backface_culling = True`.
    """
    identity = tex_path or raw_name or ""
    identity_key = _identity_key(identity) if identity else ""
    key = (name, identity_key, png, color)
    if key in cache:
        return cache[key]

    ex = _find_by_identity(identity_key)
    if ex is None:
        ex = bpy.data.materials.get(name)
        if ex is not None and identity_key:
            stored = _material_identity(ex)
            if stored and _identity_key(stored) != identity_key:
                ex = None             # the name belongs to another texture
    if ex is not None:
        if hasattr(ex, "use_backface_culling"):
            ex.use_backface_culling = cull_backfaces
        bsdf = _get_bsdf(ex)
        if bsdf is not None:
            _apply_material_defaults(bsdf)
        if png and not _has_any_image(ex):
            _wire_image(ex, png)
        _set_tex_path(ex, identity)
        cache[key] = ex
        return ex

    if identity_key:
        name = _unique_name(name, identity_key)
    m = bpy.data.materials.new(name)
    nodes, links, bsdf = _new_principled(m, cull_backfaces=cull_backfaces)
    if color:
        bsdf.inputs["Base Color"].default_value = color
    elif png and os.path.exists(png):
        try:
            img = bpy.data.images.load(png, check_existing=True)
            t = nodes.new("ShaderNodeTexImage")
            t.image = img
            t.extension = 'REPEAT'
            links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
        except (OSError, RuntimeError):
            bsdf.inputs["Base Color"].default_value = MAGENTA
    else:
        bsdf.inputs["Base Color"].default_value = MAGENTA
    _set_tex_path(m, identity)
    cache[key] = m
    return m


def _unique_name(name: str, identity_key: str) -> str:
    """Return a material name free for this identity, hashing on a clash."""
    existing = bpy.data.materials.get(name)
    if existing is None or _identity_key(_material_identity(existing)) == identity_key:
        return name
    base = disambiguate_name(name, identity_key)
    candidate = base
    suffix = 1
    while True:
        existing = bpy.data.materials.get(candidate)
        if existing is None or _identity_key(_material_identity(existing)) == identity_key:
            return candidate
        suffix += 1
        candidate = f"{base}.{suffix:03d}"


def _set_tex_path(mat, tex_path: str) -> None:
    """Record the texture's identity on a material, in both properties."""
    if not tex_path:
        return
    for prop in (RIM_PATH_PROP, TEX_PATH_PROP):
        try:
            mat[prop] = tex_path
        except (TypeError, ValueError):
            pass


# ---------------------------------------------------------------------------
# Compatibility shims
# ---------------------------------------------------------------------------

def build_tex_index(root: str):
    """Legacy 2-tuple view of textures.build_texture_index."""
    return build_texture_index(root)


def find_tex(tex_idx, name: str, raw_name: str = "",
             level_hint: str = "") -> str | None:
    """Legacy wrapper around textures.resolve_texture (path only, no stats)."""
    res = resolve_texture(tex_idx, name, raw_name, level_hint)
    return res.png


# ---------------------------------------------------------------------------
# MATCHIMG
# ---------------------------------------------------------------------------
#
# The engine builds an ImageDescriptor for every bitmap (filename + the
# RIM the bitmap belongs to) and replaces it with a rule's `load`
# descriptor when a rule's `insteadof` descriptor compares equal
# (BMPNAMES.CPP Matching_Images_Chunk::GetLoadImage, applied in
# CHNKTEXI.CPP / CHNKIMAG.CPP). The importer keeps a basename lookup and
# prefers the rule whose `rifname` matches the bitmap's own RIM, which is
# how the shipped rules are written.

def _basename_no_ext(path: str) -> str:
    """Basename of a path with the extension stripped."""
    return os.path.splitext(os.path.basename(path.replace('\\', '/')))[0]


def build_matchimg_index(rules: list[MatchImgRule]) -> dict[str, list]:
    """Map 'insteadof' basenames (lower case) to their rules.

    A list per name, because a name can carry several rules differing in
    the RIM they apply to; `apply_matchimg_index` picks between them.
    """
    idx: dict[str, list] = {}
    for r in rules:
        io_name = _basename_no_ext(r.insteadof.filename)
        load_name = r.load.filename
        if io_name and load_name:
            idx.setdefault(io_name.lower(), []).append(r)
    return idx


def _rule_matches_rim(rule, raw_name: str, name: str) -> int:
    """Score how well a rule's `insteadof` describes this bitmap (higher first).

    3 = its RIM name appears in the bitmap's path, 2 = the rule does not
    restrict the RIM, 1 = some other RIM (kept as a last resort so a
    substitution still happens when nothing better is on offer).
    """
    want = (rule.insteadof.rifname or "").replace('\\', '/').lower().strip('/')
    have = (raw_name or "").replace('\\', '/').lower()
    if not want:
        return 2
    if want in have:
        return 3
    if want == (name or "").lower():
        return 3
    return 1


def apply_matchimg_index(name: str | None, index: dict) -> str | None:
    """Substitute a bitmap name through the MATCHIMG rules.

    Returns the *basename* of the bitmap to load instead (the rule's
    `load` name), or `name` unchanged when no rule applies. Callers that
    need the exact file should use `apply_matchimg_rule`, which also
    returns the load descriptor's own path.
    """
    res = apply_matchimg_rule(name, "", index)
    return res[0] if res else name


def apply_matchimg_rule(name: str | None, raw_name: str, index: dict):
    """Resolve a bitmap through MATCHIMG; return (name, path) or None.

    `name` is the bitmap basename, `raw_name` its stored path (used to
    pick the rule whose RIM matches). The returned path is the `load`
    descriptor's filename, and the name its basename.
    """
    if not name or not index:
        return None
    rules = index.get(name.lower())
    if not rules:
        return None
    best = max(rules, key=lambda r: _rule_matches_rim(r, raw_name, name))
    load = best.load
    load_name = _basename_no_ext(load.filename)
    return (load_name or name), load.filename

# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Fragment-system parsers and name resolution.

Two mechanisms, mirroring the game (chnkload.cpp):

* Named types: a level's FRAGTYPE chunks (in the environment data) name
  the fragment shapes a destructible object breaks into. Each
  FRGTYPSC child references a shape BY NAME; the name is resolved
  against the runtime registry (build_name_registry) at load time.
  A shape joins a type via SHPFRAGS > SHPFRGTP (its frag_type_name).
* Inline fragments: a shape's SHPFRAGS holds SUBSHAPE children with
  FRAGDATA (how many fragments) and FRAGLOCN (spawn offset). When both
  a type name and subshapes are present the game uses the type and
  ignores the subshapes (chnkload.cpp:859-866) - consumers must apply
  the same precedence.

Layout sources: fragchnk.cpp (FRAGTYPE children) and SHPCHUNK.CPP
(SHPFRAGS children, FRAGDATA/FRAGLOCN/SHPFRGTP).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from ..chunk_ids import Chunk
from ..chunks import ShapeGroup, parse_chunks
from ..config import OBJECT_FLAG_PLACED_OBJECT
from ..utils import log
from .shapes import ShpHead, ObjHead, _subshape_group, parse_shpextfl


@dataclass
class FragSound:
    """FRGSOUND payload (fragchnk.cpp:201-219)."""
    inner_range: int
    outer_range: int
    max_volume: int
    pitch: int
    wav_name: str


@dataclass
class FragShapeRef:
    """One FRGTYPSC child: a shape name plus spawn parameters."""
    name: str
    num_fragments: int
    location: tuple[int, int, int]


@dataclass
class FragType:
    """One FRAGTYPE chunk: a named fragment type."""
    name: str
    shape_refs: list[FragShapeRef] = field(default_factory=list)
    sound: FragSound | None = None


@dataclass
class FragSubShape:
    """One inline fragment SUBSHAPE with its FRAGDATA/FRAGLOCN."""
    shape: ShapeGroup
    num_fragments: int = 1
    frag_loc: tuple[int, int, int] = (0, 0, 0)


@dataclass
class ShpFrags:
    """Parsed SHPFRAGS payload of one shape."""
    frag_type_name: str | None = None
    subshapes: list[FragSubShape] = field(default_factory=list)
    sound: FragSound | None = None


@dataclass
class FragRefResolution:
    """A FRGTYPSC reference resolved to shape indices in the scan."""
    name: str
    num_fragments: int
    location: tuple[int, int, int]
    shape_indices: list[int]


@dataclass
class FragTypeResolution:
    """Resolution outcome for one FragType."""
    frag_type_name: str
    refs: list[FragRefResolution] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)


def _strz(data: bytes, offset: int = 0) -> tuple[str, int]:
    """Read a NUL-terminated string; return (text, offset just past NUL)."""
    end = data.find(b"\x00", offset)
    if end < 0:
        return data[offset:].decode("ascii", errors="replace"), len(data)
    return data[offset:end].decode("ascii", errors="replace"), end + 1


def _align4(offset: int) -> int:
    return (offset + 3) & ~3


def _parse_frgsound(data: bytes) -> FragSound | None:
    """FRGSOUND: 5 int32 (inner, outer, volume, pitch, pad) then WAV name."""
    if len(data) < 20:
        return None
    try:
        inner, outer, volume, pitch = struct.unpack_from("<iiii", data, 0)
    except struct.error:
        return None
    wav, _ = _strz(data, 20)
    return FragSound(inner_range=inner, outer_range=outer,
                     max_volume=volume, pitch=pitch, wav_name=wav)


def _parse_frgtyspc(data: bytes) -> FragShapeRef | None:
    """FRGTYPSC: name (padded to 4), num_fragments i32, location 3xi32."""
    name, off = _strz(data, 0)
    off = _align4(off)
    if len(data) < off + 16:
        return None
    try:
        num, lx, ly, lz = struct.unpack_from("<iiii", data, off)
    except struct.error:
        return None
    return FragShapeRef(name=name, num_fragments=num, location=(lx, ly, lz))


def parse_fragtype(data: bytes) -> FragType | None:
    """Parse one FRAGTYPE payload; None when malformed or nameless.

    The type name comes from FRGTYPDC (fragchnk.cpp:41-55); a type
    without one cannot be matched to any shape, mirroring the game's
    SetupFragmentType returning early on a null name.
    """
    children = parse_chunks(data, quiet=True)
    if children is None:
        return None
    name: str | None = None
    refs: list[FragShapeRef] = []
    sound: FragSound | None = None
    for cid, cdata in children:
        if cid == Chunk.FRGTYPDC:
            text, _ = _strz(cdata, 0)
            name = text or None
        elif cid == Chunk.FRGTYPSC:
            ref = _parse_frgtyspc(cdata)
            if ref is not None and ref.name:
                refs.append(ref)
            else:
                log.warning("parse_fragtype: malformed FRGTYPSC skipped")
        elif cid == Chunk.FRGSOUND:
            sound = _parse_frgsound(cdata)
    if name is None:
        return None
    return FragType(name=name, shape_refs=refs, sound=sound)


def parse_shpfrags(data: bytes) -> ShpFrags | None:
    """Parse one SHPFRAGS payload; None when the chunk stream is garbage."""
    children = parse_chunks(data, quiet=True)
    if children is None:
        return None
    result = ShpFrags()
    for cid, cdata in children:
        if cid == Chunk.SHPFRGTP:
            text, _ = _strz(cdata, 0)
            result.frag_type_name = text or None
        elif cid == Chunk.FRGSOUND:
            result.sound = _parse_frgsound(cdata)
        elif cid == Chunk.SUBSHAPE:
            result.subshapes.append(_parse_frag_subshape(cdata))
    return result


def _parse_frag_subshape(data: bytes) -> FragSubShape:
    """One SUBSHAPE plus its FRAGDATA/FRAGLOCN children (game defaults:
    num_fragments=1, frag_loc=(0,0,0) - chnkload.cpp:900-932)."""
    sub = FragSubShape(shape=_subshape_group(data))
    children = parse_chunks(data, quiet=True)
    if children is None:
        return sub
    for cid, cdata in children:
        if cid == Chunk.FRAGDATA and len(cdata) >= 4:
            sub.num_fragments = struct.unpack_from("<i", cdata, 0)[0]
        elif cid == Chunk.FRAGLOCN and len(cdata) >= 12:
            sub.frag_loc = struct.unpack_from("<iii", cdata, 0)
    return sub


def registered_shape_name(shape: ShapeGroup) -> str | None:
    """The runtime registry name of an SHPEXTFL shape, or None.

    Format per retail measurement: ``EXTOBJNM@RIFFNAME`` when both are
    present, else whichever exists (chnkload.cpp:790-795 registers
    Shape_External_File_Chunk::get_shape_name()).
    """
    if shape.ext_fl is None:
        return None
    e = parse_shpextfl(shape.ext_fl)
    if e.ext_obj_name and e.riff_name:
        return f"{e.ext_obj_name}@{e.riff_name}"
    return e.riff_name or e.ext_obj_name


def build_name_registry(shapes: list[ShapeGroup],
                        headers: list[ShpHead | None],
                        id_to_objs: dict[int, list[ObjHead]]) -> dict[str, list[int]]:
    """Map lowercase runtime names to shape indices, like msl_shapes.

    Two registration sources (chnkload.cpp:786-807): shapes carrying
    SHPEXTFL register under their external name; other shapes register
    under their FIRST associated object's name, but only when that
    object is a placed object.
    """
    registry: dict[str, list[int]] = {}
    for idx, shape in enumerate(shapes):
        name = registered_shape_name(shape)
        if name is None:
            h = headers[idx] if idx < len(headers) else None
            if h is not None and h.file_id_num >= 0:
                objs = id_to_objs.get(h.file_id_num) or []
                if objs and (objs[0].flags & OBJECT_FLAG_PLACED_OBJECT) and objs[0].tag:
                    name = objs[0].tag
        if name:
            registry.setdefault(name.lower(), []).append(idx)
    return registry


def resolve_frag_types(frag_types: list[FragType],
                       registry: dict[str, list[int]]) -> list[FragTypeResolution]:
    """Resolve every FRGTYPSC reference against the runtime registry."""
    out: list[FragTypeResolution] = []
    for ft in frag_types:
        res = FragTypeResolution(frag_type_name=ft.name)
        for ref in ft.shape_refs:
            idxs = registry.get(ref.name.lower())
            if idxs:
                res.refs.append(FragRefResolution(
                    name=ref.name, num_fragments=ref.num_fragments,
                    location=ref.location, shape_indices=list(idxs)))
            else:
                res.unresolved.append(ref.name)
        out.append(res)
    return out


def build_frag_type_parents(shape_frags: dict[int, ShpFrags]) -> dict[str, list[int]]:
    """Map lowercase frag type names to the shape indices that join them
    via SHPFRGTP (ApplyFragTypeToShape, chnkload.cpp:160-173)."""
    parents: dict[str, list[int]] = {}
    for idx, sf in shape_frags.items():
        if sf is not None and sf.frag_type_name:
            parents.setdefault(sf.frag_type_name.lower(), []).append(idx)
    return parents

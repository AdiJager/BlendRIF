# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""SHPHEAD1 / OBJHEAD1 / SHPEXTFL / SHPMORPH parsers."""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass

from ..binary_reader import BinaryReader
from ..chunk_ids import Chunk
from ..chunks import ShapeGroup, parse_chunks
from ..utils import log
from .bitmaps import BitmapEntry, parse_bitmap_list


# Minimum payload sizes in bytes (parser bails below this).
SHPHEAD1_MIN_SIZE = 60
OBJHEAD1_MIN_SIZE = 60
# SUBSHPHD: flags, file_id_num, num_verts, num_polys, radius, 3x2 extents.
SUBSHPHD_SIZE = 44

# OBJHEAD1 field offsets (little-endian).
OBJHEAD_OFF_FLAGS   = 0     # int32 engine flags
OBJHEAD_OFF_POS     = 20    # int32 x3 world position
OBJHEAD_OFF_QUAT    = 32    # float x4 rotation quaternion
OBJHEAD_OFF_INDEX   = 48    # int32 index of this object
OBJHEAD_OFF_SHAPEID = 56    # int32 shape id (-1 for none)
OBJHEAD_OFF_NAME    = 60    # NUL-terminated ascii tag


@dataclass
class ShpHead:
    flags: int
    lock_user: str
    file_id_num: int
    num_verts: int
    num_polys: int
    radius: float
    version_no: int
    num_as_obj: int
    obj_names: list[str]
    tag: str


@dataclass
class ObjHead:
    flags: int
    pos: tuple[int, int, int]
    quat: tuple[float, float, float, float]
    index_num: int
    shape_id: int
    tag: str


@dataclass
class ShpExtFl:
    riff_name: str | None
    bitmaps: dict[int, BitmapEntry]
    # EXTOBJNM object name; the string starts at payload offset 4
    # (measured on retail data; the first 4 bytes are not part of it).
    ext_obj_name: str | None = None


def parse_shphead1(data: bytes) -> ShpHead | None:
    """Parse a SHPHEAD1 payload into a ShpHead, or None if malformed."""
    if len(data) < SHPHEAD1_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        flags = r.i32()
        lock_user = (r.data[4:20]
                     .split(b'\x00')[0]
                     .decode('ascii', errors='ignore'))
        r.seek(20)
        file_id_num = r.i32()
        num_verts   = r.i32()
        num_polys   = r.i32()
        radius      = r.f32()
        r.seek(60)
        version_no  = r.i32() if r.remaining() >= 4 else 0
        num_as_obj  = r.i32() if r.remaining() >= 4 else 0
        obj_names: list[str] = []
        # Cap at 32 names defensively - a corrupt count could be huge.
        for _ in range(min(num_as_obj, 32)):
            if r.remaining() <= 0:
                break
            nm = r.strz()
            if nm:
                obj_names.append(nm)
        tag = obj_names[0] if obj_names else ""
        return ShpHead(flags=flags, lock_user=lock_user,
                       file_id_num=file_id_num, num_verts=num_verts,
                       num_polys=num_polys, radius=radius,
                       version_no=version_no, num_as_obj=num_as_obj,
                       obj_names=obj_names, tag=tag)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_shphead1: {type(e).__name__}: {e}")
        return None


def parse_objhead1(data: bytes) -> ObjHead | None:
    """Parse an OBJHEAD1 payload into an ObjHead, or None if malformed."""
    if len(data) < OBJHEAD1_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        r.seek(OBJHEAD_OFF_FLAGS);   flags      = r.i32()
        r.seek(OBJHEAD_OFF_POS);     pos        = r.i32x3()
        r.seek(OBJHEAD_OFF_QUAT);    qx, qy, qz, qw = r.f32x4()
        r.seek(OBJHEAD_OFF_INDEX);   index_num  = r.i32()
        r.seek(OBJHEAD_OFF_SHAPEID); shape_id   = r.i32()
        r.seek(OBJHEAD_OFF_NAME);    name       = r.strz()

        # Normalize; a zero quaternion falls back to identity.
        n = math.sqrt(qx*qx + qy*qy + qz*qz + qw*qw)
        if n > 1e-10:
            qx, qy, qz, qw = qx/n, qy/n, qz/n, qw/n
        else:
            qx, qy, qz, qw = 0.0, 0.0, 0.0, 1.0

        return ObjHead(flags=flags, pos=pos, quat=(qx, qy, qz, qw),
                       index_num=index_num, shape_id=shape_id, tag=name)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_objhead1: {type(e).__name__}: {e}")
        return None


def parse_shpextfl(ext_fl_payload: bytes) -> ShpExtFl:
    """Parse a SHPEXTFL payload into a ShpExtFl (never None, may be empty)."""
    result = ShpExtFl(riff_name=None, bitmaps={})
    sub = parse_chunks(ext_fl_payload, quiet=True)
    if sub is None:
        return result
    for cid, cdata in sub:
        if cid == Chunk.RIFFNAME:
            result.riff_name = cdata.split(b'\x00')[0].decode(
                'ascii', errors='replace')
        elif cid == Chunk.EXTOBJNM:
            if len(cdata) >= 4:
                result.ext_obj_name = cdata[4:].split(b'\x00')[0].decode(
                    'ascii', errors='replace') or None
        elif cid == Chunk.BMPLSTST:
            parsed = parse_bitmap_list(cdata)
            if parsed:
                result.bitmaps.update(parsed)
    return result


# ---------------------------------------------------------------------------
# Morph targets (SHPMORPH > SUBSHAPE)
# ---------------------------------------------------------------------------

@dataclass
class ShapeCentre:
    """SHPCENTR payload: shape centre (3xi32) + radius_about_centre (f32).

    The game stores these in the parent ChunkShape (SHPCHUNK.CPP:982-1006);
    centre defaults to the bounds midpoint when the chunk is absent.
    """
    centre: tuple[int, int, int]
    radius: float


def parse_shpcentr(data: bytes) -> ShapeCentre | None:
    """Parse a 16-byte SHPCENTR payload."""
    if len(data) < 16:
        return None
    try:
        x, y, z = struct.unpack_from("<iii", data, 0)
        (radius,) = struct.unpack_from("<f", data, 12)
    except struct.error:
        return None
    return ShapeCentre(centre=(x, y, z), radius=radius)


@dataclass
class PolyChangeInfo:
    """SHPPCINF payload: original_num_verts + (poly, before, after) triples."""
    original_num_verts: int
    changes: tuple[tuple[int, int, int], ...] = ()


def parse_shppcinf(data: bytes) -> PolyChangeInfo | None:
    """Parse a SHPPCINF payload (SHPCHUNK.CPP:2868-2893)."""
    if len(data) < 8:
        return None
    try:
        orig, n = struct.unpack_from("<ii", data, 0)
        if n < 0 or n > 100000 or len(data) < 8 + 12 * n:
            return None
        changes = tuple(
            struct.unpack_from("<iii", data, 8 + 12 * i) for i in range(n))
    except struct.error:
        return None
    return PolyChangeInfo(original_num_verts=orig, changes=changes)


@dataclass
class TexAnimSequence:
    """One TEXTANIM sequence: speed/flags + per-frame texture indices
    and per-vertex UV coords (ANIMCHNK.CPP:39-68)."""
    speed: int
    flags: int
    textures: tuple[int, ...] = ()
    uvcoords: tuple[int, ...] = ()


@dataclass
class TextureAnimationEntry:
    """One TEXTANIM poly entry (ANIMCHNK.CPP:24-37)."""
    poly: int
    tex_id: int
    num_verts: int
    anim_flags: int
    identifier: int
    sequences: tuple[TexAnimSequence, ...] = ()


def parse_textanim(data: bytes) -> tuple[TextureAnimationEntry, ...] | None:
    """Parse a TEXTANIM payload; None when malformed/truncated."""
    if len(data) < 4:
        return None
    try:
        r = BinaryReader(data)
        num_polys = r.i32()
        if num_polys < 0 or num_polys > 100000:
            return None
        entries: list[TextureAnimationEntry] = []
        for _ in range(num_polys):
            if r.remaining() < 24:
                return None
            poly = r.i32()
            tex_id = r.i32()
            num_seq = r.i32()
            num_verts = r.i32()
            anim_flags = r.i32()
            identifier = r.i32()
            if num_seq < 0 or num_seq > 4096 or num_verts < 0 \
                    or num_verts > 100000:
                return None
            seqs: list[TexAnimSequence] = []
            for _j in range(num_seq):
                if r.remaining() < 20:
                    return None
                speed = r.i32()
                sflags = r.i32()
                num_frames = r.i32()
                r.i32()  # spare1
                r.i32()  # spare2
                if num_frames < 0 or num_frames > 4096:
                    return None
                need = 4 * num_frames + 8 * num_verts * num_frames
                if r.remaining() < need:
                    return None
                textures = tuple(r.i32() for _k in range(num_frames))
                uvcoords = tuple(
                    r.i32() for _k in range(2 * num_verts * num_frames))
                seqs.append(TexAnimSequence(speed=speed, flags=sflags,
                                            textures=textures,
                                            uvcoords=uvcoords))
            entries.append(TextureAnimationEntry(
                poly=poly, tex_id=tex_id, num_verts=num_verts,
                anim_flags=anim_flags, identifier=identifier,
                sequences=tuple(seqs)))
        return tuple(entries)
    except (struct.error, IndexError):
        return None


def parse_shpmrgdt(data: bytes) -> tuple[int, ...] | None:
    """Parse an SHPMRGDT payload: per-poly merge IDs (-1 alone,
    >i paired) as int32 array (SHPCHUNK.CPP:1519-1544)."""
    if len(data) < 4 or len(data) % 4 != 0 or len(data) > 4_000_000:
        return None
    try:
        return struct.unpack(f"<{len(data) // 4}i", data)
    except struct.error:
        return None


def _parse_vec3f_array(data: bytes) -> tuple[tuple[float, float, float], ...] | None:
    """Array of 3xfloat vectors (SHPVNORM/SHPPNORM payloads,
    SHPCHUNK.CPP:670-799). Incomplete trailing bytes are ignored,
    mirroring the game's size/12 count."""
    if len(data) < 12:
        return None
    n = len(data) // 12
    try:
        vals = struct.unpack(f"<{3 * n}f", data[:12 * n])
    except struct.error:
        return None
    return tuple((vals[3 * i], vals[3 * i + 1], vals[3 * i + 2])
                 for i in range(n))


def parse_shpvnorm(data: bytes) -> tuple[tuple[float, float, float], ...] | None:
    """Parse an SHPVNORM payload: per-vertex normals (game floats)."""
    return _parse_vec3f_array(data)


def parse_shppnorm(data: bytes) -> tuple[tuple[float, float, float], ...] | None:
    """Parse an SHPPNORM payload: per-polygon normals (game floats)."""
    return _parse_vec3f_array(data)


@dataclass
class MorphFrameData:
    """FRMMORPH payload (SHPCHUNK.CPP:2315-2338): morph controller
    flags/speed plus segments (from_id, to_id, spare); ids are
    subshape file_id_num values, -1 meaning the parent shape."""
    a_flags: int
    a_speed: int
    segments: tuple[tuple[int, int, int], ...] = ()


def parse_frmmorph(data: bytes) -> MorphFrameData | None:
    """Parse a FRMMORPH payload; None when malformed/truncated."""
    if len(data) < 12:
        return None
    try:
        a_flags, a_speed, num_frames = struct.unpack_from("<iii", data, 0)
    except struct.error:
        return None
    if num_frames < 0 or num_frames > 100000 \
            or len(data) < 12 + 12 * num_frames:
        return None
    segments = tuple(
        struct.unpack_from("<iii", data, 12 + 12 * i)
        for i in range(num_frames))
    return MorphFrameData(a_flags=a_flags, a_speed=a_speed,
                          segments=segments)


@dataclass
class SubShapeHead:
    """Header of one morph-target sub-shape (SUBSHPHD)."""
    flags: int
    file_id_num: int
    num_verts: int
    num_polys: int
    radius: float
    max_extents: tuple[int, int, int]
    min_extents: tuple[int, int, int]


def parse_subshphead(data: bytes) -> SubShapeHead | None:
    """Parse a SUBSHPHD payload into a SubShapeHead, or None if malformed.

    Layout (SHPCHUNK.CPP, Shape_Sub_Shape_Header_Chunk): int32 flags,
    int32 file_id_num, int32 num_verts, int32 num_polys, float radius,
    then max/min x, y, z as int32 pairs.
    """
    if len(data) < SUBSHPHD_SIZE:
        return None
    try:
        r = BinaryReader(data)
        flags = r.i32()
        file_id_num = r.i32()
        num_verts = r.i32()
        num_polys = r.i32()
        radius = r.f32()
        max_x = r.i32()
        min_x = r.i32()
        max_y = r.i32()
        min_y = r.i32()
        max_z = r.i32()
        min_z = r.i32()
        return SubShapeHead(flags=flags, file_id_num=file_id_num,
                            num_verts=num_verts, num_polys=num_polys,
                            radius=radius,
                            max_extents=(max_x, max_y, max_z),
                            min_extents=(min_x, min_y, min_z))
    except (struct.error, IndexError) as e:
        log.warning(f"parse_subshphead: {type(e).__name__}: {e}")
        return None


def _subshape_group(data: bytes) -> ShapeGroup:
    """Collect the geometry chunks of one SUBSHAPE payload."""
    head = raw = polys = uvs = None
    shape_name = None
    pcinf = None
    textanim = None
    mrgdt = None
    vnrm = None
    pnrm = None
    sub = parse_chunks(data, quiet=True)
    if sub is None:
        return ShapeGroup()
    for cid, cdata in sub:
        if cid == Chunk.SUBSHPHD:
            head = cdata
        elif cid == Chunk.SHPRAWVT:
            raw = cdata
        elif cid == Chunk.SHPPOLYS:
            polys = cdata
        elif cid == Chunk.SHPUVCRD:
            uvs = cdata
        elif cid == Chunk.SHPPCINF:
            pcinf = cdata
        elif cid == Chunk.TEXTANIM:
            textanim = cdata
        elif cid == Chunk.SHPMRGDT:
            mrgdt = cdata
        elif cid == Chunk.SHPVNORM:
            vnrm = cdata
        elif cid == Chunk.SHPPNORM:
            pnrm = cdata
        elif cid == Chunk.SHPFNAME:
            text = cdata.split(b"\x00")[0].decode("latin-1").strip()
            shape_name = text or None
    return ShapeGroup(head=head, raw_verts=raw, polys=polys,
                      uvcrds=uvs, ext_fl=None, shape_name=shape_name,
                      pcinf=pcinf, textanim=textanim, mrgdt=mrgdt,
                      vnrm=vnrm, pnrm=pnrm)


def parse_shpmorph(data: bytes) -> list[ShapeGroup]:
    """Parse an SHPMORPH payload into its morph-target ShapeGroups.

    SHPMORPH holds one SUBSHAPE per morph target plus a FRMMORPH frame
    list; only the geometry of the targets is returned (the frames refer
    to them by index and are not needed to display them). A malformed
    payload yields an empty list rather than raising.
    """
    result: list[ShapeGroup] = []
    sub = parse_chunks(data, quiet=True)
    if sub is None:
        return result
    for cid, cdata in sub:
        if cid == Chunk.SUBSHAPE:
            result.append(_subshape_group(cdata))
    return result
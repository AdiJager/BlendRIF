# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""DUMOBJ / PLACHIDT / AVPGENER / SOUNDOB2 / AVPSTART / CAMORIGN / AVPPATH2 parsers.

AVPPATH2 is the AI patrol-path system that replaced the ground half of
the waypoint data. A path is an ordered list of AI *modules*; the game
resolves the geometry at runtime from each module's world position, so
the importer does the same (see empties.create_path_curves).
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field

from ..binary_reader import BinaryReader
from ..chunks import parse_chunks
from ..utils import log


# Minimum payload sizes in bytes (parser bails below this).
DUMOBJDT_MIN_SIZE = 56
SOUNDOB2_MIN_SIZE = 40
AVPGENER_MIN_SIZE = 28
AVPSTART_MIN_SIZE = 56
CAMORIGN_MIN_SIZE = 60

# Field offsets within their payloads.
SOUNDOB_OFF_NAMES   = 40    # NUL-terminated sound name starts here
AVPGEN_OFF_NAME     = 28    # NUL-terminated generator name starts here
AVPSTART_OFF_MATRIX = 12    # int32 x9 rotation matrix
AVPSTART_OFF_MODULE = 48    # int32 x2 module id
CAMORIGN_OFF_MATRIX = 24    # int32 x9 rotation matrix

# Each AVPPATH2 point: module(4) + loc(12) + flags(4) + pad(4) = 24 bytes.
PATH_POINT_SIZE = 24

# Sanity cap on the declared point count. The longest shipped path has
# 80 points; a corrupt count must not make the parser loop forever.
MAX_PATH_POINTS = 4096

# Path flags (PathChnk.hpp). LoopPath makes the game walk straight back
# to the first module; BackAndForth mirrors the module list before
# walking it. The path point's own `loc` field is legacy: every one of
# the 1098 points in the retail levels stores (0, 0, 0) there and the
# game tracks patrols by module, not by coordinate (see Projload.cpp
# setup_paths / bh_ais.c modules_in_path).
PATH_FLAG_LOOP          = 0x00000001   # PathFlag_LoopPath
PATH_FLAG_BACK_AND_FORTH = 0x00000002  # PathFlag_BackAndForth
PATH_POINT_FLAG_INTERPOLATED = 0x00000001  # PathPointFlag_InterpolatedPoint
PATH_POINT_FLAG_LOCATION_VALID = 0x00000002  # PathPointFlag_LocationValid


@dataclass
class DumObj:
    name: str
    location: tuple[int, int, int]
    orientation: tuple[float, float, float, float]
    min_extents: tuple[int, int, int]
    max_extents: tuple[int, int, int]


@dataclass
class PlachId:
    name: str
    hierarchy_index: int
    location: tuple[int, int, int]
    orientation: tuple[float, float, float, float]
    id: tuple[int, int]
    num_extra: int


@dataclass
class AvpGener:
    location: tuple[int, int, int]
    orientation: int
    type: int
    flags: int
    texid: int
    subtype: int
    name: str


@dataclass
class GenExSet:
    """GENEXSET payload: spawn pacing plus per-type NPC weights.

    Layout (AVPCHUNK.CPP:319-339): GenerationRate i32, GenRateIncrease
    i32, GenLimit u8 (+3 pad), spare1/spare2 i32, then the weights
    block: data_size i32 followed by 15 weight ints (PulseMarine,
    FlameMarine, SmartMarine, SadarMarine, GrenadeMarine,
    MinigunMarine, ShotgunCiv, PistolCiv, FlameCiv, UnarmedCiv,
    MolotovCiv, Alien, PredAlien, Praetorian, PistolMarine).
    """
    generation_rate: int
    rate_increase: int
    limit: int
    weights: tuple[int, ...] = ()


@dataclass
class SoundOb2:
    position: tuple[int, int, int]
    inner: int
    outer: int
    max_volume: int
    pitch: int
    flags: int
    probability: int
    snd_name: str
    wav_name: str


@dataclass
class AvpStart:
    location: tuple[int, int, int]
    matrix: tuple[int, ...]
    module_id: tuple[int, int]


@dataclass
class CamOrign:
    location: tuple[float, float, float]
    matrix: tuple[int, ...]


@dataclass
class PathPoint:
    """One step of a patrol path: an AI module, not a coordinate.

    `loc` is the legacy per-point position. It is (0, 0, 0) in all 1098
    points of the retail levels, so callers should place the point at
    the referenced module's world position (OBJHEAD1 with this
    `module` as its index_num).
    """
    module: int
    loc: tuple[int, int, int]
    flags: int


@dataclass
class AvpPath2:
    name: str
    id: int
    flags: int
    points: list[PathPoint] = field(default_factory=list)
    path_length: int = 0


def _normalize_quat(qx, qy, qz, qw):
    """Normalize a quaternion; falls back to identity on zero length."""
    n = math.sqrt(qx*qx + qy*qy + qz*qz + qw*qw)
    if n > 1e-10:
        return qx/n, qy/n, qz/n, qw/n
    return 0.0, 0.0, 0.0, 1.0


def parse_dumobjdt(data: bytes) -> DumObj | None:
    """Parse a DUMOBJDT payload into a DumObj, or None if malformed."""
    if len(data) < DUMOBJDT_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        name = r.strz()
        r.align4()
        loc = r.i32x3()
        qx, qy, qz, qw = r.f32x4()
        min_ext = r.i32x3()
        max_ext = r.i32x3()
        qx, qy, qz, qw = _normalize_quat(qx, qy, qz, qw)
        return DumObj(name=name, location=loc, orientation=(qx, qy, qz, qw),
                      min_extents=min_ext, max_extents=max_ext)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_dumobjdt: {type(e).__name__}: {e}")
        return None


def parse_dumobjtx(data: bytes) -> str:
    """Extract the text field of a DUMOBJTX payload."""
    return data.split(b'\x00')[0].decode('ascii', errors='ignore')


def parse_plachidt(data: bytes) -> PlachId | None:
    """Parse a PLACHIDT payload into a PlachId, or None if malformed."""
    if len(data) < 4:
        return None
    try:
        r = BinaryReader(data)
        name = r.strz()
        if not name:
            return None
        r.align4()
        hier_index = r.i32()
        loc = r.i32x3()
        qx, qy, qz, qw = r.f32x4()
        obj_id1 = r.i32()
        obj_id2 = r.i32()
        n_extra = r.i32()
        qx, qy, qz, qw = _normalize_quat(qx, qy, qz, qw)
        return PlachId(name=name, hierarchy_index=hier_index,
                       location=loc, orientation=(qx, qy, qz, qw),
                       id=(obj_id1, obj_id2), num_extra=n_extra)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_plachidt: {type(e).__name__}: {e}")
        return None


def parse_avpgener(data: bytes) -> AvpGener | None:
    """Parse an AVPGENER payload into an AvpGener, or None if malformed."""
    if len(data) < AVPGENER_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        loc = r.i32x3()
        orient = r.i32()
        gtype = r.i32()
        flags = r.i32()
        texid = r.data[r.pos]; r.pos += 1
        subtype = r.data[r.pos]; r.pos += 1
        r.seek(AVPGEN_OFF_NAME)
        name = r.strz()
        return AvpGener(location=loc, orientation=orient, type=gtype,
                        flags=flags, texid=texid, subtype=subtype, name=name)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_avpgener: {type(e).__name__}: {e}")
        return None


def parse_genexset(data: bytes) -> GenExSet | None:
    """Parse a GENEXSET payload; weights beyond the payload stay empty."""
    if len(data) < 20:
        return None
    try:
        rate, inc = struct.unpack_from("<ii", data, 0)
        limit = data[8]
        weights: tuple[int, ...] = ()
        if len(data) >= 24:
            (data_size,) = struct.unpack_from("<i", data, 20)
            n = min(15, max(0, (data_size - 4) // 4),
                    (len(data) - 24) // 4)
            if n > 0:
                weights = struct.unpack_from(f"<{n}i", data, 24)
        return GenExSet(generation_rate=rate, rate_increase=inc,
                        limit=limit, weights=weights)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_genexset: {type(e).__name__}: {e}")
        return None


def parse_avpgenex(data: bytes) -> tuple[str | None, GenExSet | None]:
    """Parse an AVPGENEX payload -> (generator name, GenExSet|None).

    The name comes from the AVPGENNM child (the generator this extra
    data belongs to); GENEXSET carries the pacing/weights. Parsed with
    the generic chunk walker because AVPGENEX has no fixed header.
    """
    children = parse_chunks(data, quiet=True)
    if children is None:
        return None, None
    name: str | None = None
    settings: GenExSet | None = None
    for cid, cdata in children:
        if cid == "AVPGENNM":
            text = cdata.split(b"\x00")[0].decode("ascii", errors="replace")
            name = text or None
        elif cid == "GENEXSET":
            settings = parse_genexset(cdata)
    return name, settings


@dataclass
class ModuleAcoustics:
    """MODACOUS payload (OBCHUNK.CPP:1096-1104): env_index i32,
    reverb f32, spare i32. Negative env_index = default environment."""
    env_index: int
    reverb: float


def parse_modacous(data: bytes) -> ModuleAcoustics | None:
    """Parse a 12-byte MODACOUS payload."""
    if len(data) < 12:
        return None
    try:
        env_index, reverb = struct.unpack_from("<if", data, 0)
    except struct.error:
        return None
    return ModuleAcoustics(env_index=env_index, reverb=reverb)


@dataclass
class AltLocation:
    """One AltObjectLocation record (36 B): position 3xi32,
    orientation quat 4xf32, spares (OBCHUNK.HPP:475-480)."""
    position: tuple[int, int, int]
    orientation: tuple[float, float, float, float]


@dataclass
class AltLocat:
    """ALTLOCAT payload: group i32, spare i32, num_locations i32,
    then AltObjectLocation records (OBCHUNK.CPP:1353-1374)."""
    group: int
    locations: list[AltLocation] = field(default_factory=list)


ALTLOCAT_MAX = 1024


def parse_altlocat(data: bytes) -> AltLocat | None:
    """Parse an ALTLOCAT payload; None when malformed/implausible."""
    if len(data) < 12:
        return None
    try:
        group, _spare, num = struct.unpack_from("<iii", data, 0)
        if num < 0 or num > ALTLOCAT_MAX:
            return None
        locations: list[AltLocation] = []
        off = 12
        for _ in range(num):
            if len(data) < off + 36:
                return None
            pos = struct.unpack_from("<iii", data, off)
            quat = struct.unpack_from("<ffff", data, off + 12)
            locations.append(AltLocation(position=pos, orientation=quat))
            off += 36
        return AltLocat(group=group, locations=locations)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_altlocat: {type(e).__name__}: {e}")
        return None


def parse_aimodsla(data: bytes) -> int | None:
    """AIMODSLA payload: MasterModuleIndex i32 (wpchunk.cpp:500-505)."""
    if len(data) < 4:
        return None
    return struct.unpack_from("<i", data, 0)[0]


def parse_avpgenex_altlocat(data: bytes) -> AltLocat | None:
    """ALTLOCAT child of an AVPGENEX payload (generator alt locations)."""
    children = parse_chunks(data, quiet=True)
    if children is None:
        return None
    for cid, cdata in children:
        if cid == "ALTLOCAT":
            return parse_altlocat(cdata)
    return None


@dataclass
class ParticleGeneratorData:
    """PARGENDA payload (AVPCHUNK.CPP:827-844): type/flags i32,
    time/probability/speed/quantity u16 x4, spares, id/parent_id
    ObjectIDs, location 3xi32, orientation quat 4xf32, name string."""
    type: int
    flags: int
    time: int
    probability: int
    speed: int
    quantity: int
    id: tuple[int, int]
    parent_id: tuple[int, int]
    location: tuple[int, int, int]
    orientation: tuple[float, float, float, float]
    name: str


def parse_pargendata(data: bytes) -> ParticleGeneratorData | None:
    """Parse a PARGENDA payload; None when truncated."""
    if len(data) < 68:
        return None
    try:
        type_, flags = struct.unpack_from("<ii", data, 0)
        time_, prob, speed, quantity = struct.unpack_from("<HHHH", data, 8)
        oid = struct.unpack_from("<ii", data, 24)
        pid = struct.unpack_from("<ii", data, 32)
        loc = struct.unpack_from("<iii", data, 40)
        quat = struct.unpack_from("<ffff", data, 52)
        name, _ = _pargendata_name(data, 68)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_pargendata: {type(e).__name__}: {e}")
        return None
    return ParticleGeneratorData(
        type=type_, flags=flags, time=time_, probability=prob,
        speed=speed, quantity=quantity, id=oid, parent_id=pid,
        location=loc, orientation=quat, name=name)


def _pargendata_name(data: bytes, offset: int) -> tuple[str, int]:
    end = data.find(b"\x00", offset)
    if end < 0:
        return data[offset:].decode("ascii", errors="replace"), len(data)
    return data[offset:end].decode("ascii", errors="replace"), end + 1


@dataclass
class IndexedSound:
    """INDSOUND payload (SNDCHUNK.CPP:260-271): index, wav name,
    ranges/volume/pitch/flags, extra ints."""
    index: int
    wav_name: str
    inner_range: int
    outer_range: int
    max_volume: int
    pitch: int
    flags: int
    extra_data: tuple[int, ...] = ()


def parse_indsound(data: bytes) -> IndexedSound | None:
    """Parse an INDSOUND payload; None when malformed."""
    if len(data) < 4:
        return None
    try:
        (index,) = struct.unpack_from("<i", data, 0)
        wav, off = _pargendata_name(data, 4)
        off = (off + 3) & ~3
        vals = struct.unpack_from("<iiiii", data, off)
        off += 20
        extra: tuple[int, ...] = ()
        if len(data) >= off + 4:
            (n_extra,) = struct.unpack_from("<i", data, off)
            if n_extra < 0 or n_extra > 4096:
                return None
            if len(data) >= off + 4 + 4 * n_extra:
                extra = struct.unpack_from(f"<{n_extra}i", data, off + 4)
        return IndexedSound(index=index, wav_name=wav,
                            inner_range=vals[0], outer_range=vals[1],
                            max_volume=vals[2], pitch=vals[3],
                            flags=vals[4], extra_data=extra)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_indsound: {type(e).__name__}: {e}")
        return None


def parse_soundob2(data: bytes) -> SoundOb2 | None:
    """Parse a SOUNDOB2 payload into a SoundOb2, or None if malformed."""
    if len(data) < SOUNDOB2_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        pos_ = r.i32x3()
        inner = r.i32()
        outer = r.i32()
        max_vol = r.i32()
        pitch = r.i32()
        flags = r.i32()
        probability = r.i32()
        # The two names are stored back to back with no alignment between
        # them (SNDCHUNK.CPP:64-71); the warning is the only signal left when
        # the payload has no terminator.
        start = SOUNDOB_OFF_NAMES
        end = data.find(b"\0", start)
        if end < 0:
            log.warning("parse_soundob2: unterminated sound name")
            return None
        snd_name = data[start:end].decode("latin-1")
        wav_name = ""
        start = end + 1
        if start < len(data):
            end = data.find(b"\0", start)
            if end < 0:
                log.warning("parse_soundob2: unterminated wave name")
            else:
                wav_name = data[start:end].decode("latin-1")
        return SoundOb2(position=pos_, inner=inner, outer=outer,
                        max_volume=max_vol, pitch=pitch, flags=flags,
                        probability=probability, snd_name=snd_name,
                        wav_name=wav_name)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_soundob2: {type(e).__name__}: {e}")
        return None


def parse_avpstart(data: bytes) -> AvpStart | None:
    """Parse an AVPSTART payload into an AvpStart, or None if malformed."""
    if len(data) < AVPSTART_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        loc = r.i32x3()
        r.seek(AVPSTART_OFF_MATRIX)
        mat = r.i32x9()
        r.seek(AVPSTART_OFF_MODULE)
        module_id = (r.i32(), r.i32())
        return AvpStart(location=loc, matrix=mat, module_id=module_id)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_avpstart: {type(e).__name__}: {e}")
        return None


def parse_camorign(data: bytes) -> CamOrign | None:
    """Parse a CAMORIGN payload into a CamOrign, or None if malformed."""
    if len(data) < CAMORIGN_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        loc = r.f64x3()
        r.seek(CAMORIGN_OFF_MATRIX)
        mat = r.i32x9()
        return CamOrign(location=loc, matrix=mat)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_camorign: {type(e).__name__}: {e}")
        return None


def parse_avppath2(data: bytes) -> AvpPath2 | None:
    """Parse an AVPPATH2 payload into an AvpPath2, or None if malformed.

    An empty path name is legal: one retail path (a 9-point patrol in
    Nost03.RIF) is stored with a zeroed name field, so it is parsed and
    named by the caller instead of being dropped.
    """
    if len(data) < 4:
        return None
    try:
        r = BinaryReader(data)
        name = r.strz()
        r.align4()
        path_id = r.i32()
        flags = r.i32()
        r.i32()                       # spare2 - unused
        path_length = r.i32()
        if path_length < 0 or path_length > MAX_PATH_POINTS:
            log.warning(f"parse_avppath2: implausible point count {path_length}")
            return None
        points: list[PathPoint] = []
        for _ in range(path_length):
            if r.remaining() < PATH_POINT_SIZE:
                # The header promises more points than the payload holds.
                log.warning(f"parse_avppath2: truncated after "
                            f"{len(points)}/{path_length} point(s)")
                return None
            module_idx = r.i32()
            loc = r.i32x3()
            pflags = r.i32()
            r.skip(4)                 # trailing padding
            points.append(PathPoint(module=module_idx, loc=loc, flags=pflags))
        return AvpPath2(name=name, id=path_id, flags=flags,
                        points=points, path_length=path_length)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_avppath2: {type(e).__name__}: {e}")
        return None
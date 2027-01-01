# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Low-level chunk stream parsing and typed ShapeGroup / ObjectGroup views.

parse_chunks splits a byte stream into (id, payload) tuples, tolerating
a small amount of garbage between chunks. walk_chunks recursively
descends into nested chunks until a caller-supplied stop condition
matches, then groups the sibling chunks of each match. collect_rebshape
and collect_rbobject wrap walk_chunks into typed dataclasses so
downstream code does not have to juggle dicts of raw chunk payloads.

parse_chunks returns None (not []) for input that is entirely garbage,
unless at least one valid chunk was parsed first.

Chunk-size validation returns None on a bad size; diagnostics go
through log.debug rather than log.warning because walk_chunks and
find_all_chunks recurse into arbitrary nested payloads - shape data
can contain ASCII fragment names followed by non-chunk bytes, so
false-positive IDs with bogus sizes are expected during normal
parsing. Logging them at INFO would flood the console for every
import. Users who need to see them can enable the importer's
diagnostics mode, which raises the log level to DEBUG.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Callable

from .chunk_ids import Chunk
from .utils import log


# ---------------------------------------------------------------------------
# Typed views of one REBSHAPE / RBOBJECT
# ---------------------------------------------------------------------------

@dataclass
class ShapeGroup:
    """Raw payloads of the chunks that make up one RIF shape."""
    head: bytes | None = None       # SHPHEAD1
    raw_verts: bytes | None = None  # SHPRAWVT
    polys: bytes | None = None      # SHPPOLYS
    uvcrds: bytes | None = None     # SHPUVCRD
    ext_fl: bytes | None = None     # SHPEXTFL
    frags: bytes | None = None      # SHPFRAGS
    centr: bytes | None = None      # SHPCENTR
    shape_name: str | None = None   # SHPFNAME (subshape name)
    pcinf: bytes | None = None      # SHPPCINF payload
    textanim: bytes | None = None   # TEXTANIM payload
    mrgdt: bytes | None = None      # SHPMRGDT payload
    vnrm: bytes | None = None       # SHPVNORM payload
    pnrm: bytes | None = None       # SHPPNORM payload


@dataclass
class ObjectGroup:
    """Raw payloads of the chunks that make up one RBOBJECT."""
    head: bytes | None = None       # OBJHEAD1
    # AVPSTRAT (inside OBJPRJDT) fields, retail layout: strategy id at
    # payload offset 8, IOT type at offset 20 (see parse_avpstrat).
    avpstrat_strategy: int | None = None
    avpstrat_type: int | None = None
    avpstrat: bytes | None = None       # raw AVPSTRAT payload
    notes: str | None = None            # OBJNOTES designer note text
    modflags: int | None = None         # MODFLAGS flags (MODULEDT child)
    plobjlit: bytes | None = None       # raw PLOBJLIT payload
    modacous: bytes | None = None       # raw MODACOUS payload (MODULEDT)
    altlocat: bytes | None = None       # raw ALTLOCAT payload
    aimod_master: bool = False          # AIMODMAS marker present (MODULEDT)
    aimod_slave: int | None = None      # AIMODSLA master index (MODULEDT)
    visible_modules: bytes | None = None   # raw VMDARRAY payload (MODULEDT)
    adjacent_modules: bytes | None = None  # raw ADJMDLEP payload (MODULEDT)
    trak: bytes | None = None           # OBJTRAK2 payload (level track)
    traksoun: tuple[bytes, ...] = ()    # TRAKSOUN payloads (start/mid/end)


def parse_avpstrat(payload: bytes) -> tuple[int | None, int | None]:
    """Extract (StrategyType, IOT Type) from an AVPSTRAT payload.

    Retail layout measured on shipped levels: strategy id (62 =
    StratNewSimpleObject) at offset 8, SimpleStrategy Type at offset
    20. The game loader reads from a pointer 8 bytes before this
    payload (STRACHNK.CPP:36-37 hands over `data` with the chunk
    header included), which is why its offsets are 0 and 12 in source.
    Returns (None, None) for short payloads.
    """
    if len(payload) < 24:
        return None, None
    strategy = struct.unpack_from("<i", payload, 8)[0]
    iot_type = struct.unpack_from("<i", payload, 20)[0]
    return strategy, iot_type


def _first(lst: list[bytes] | None) -> bytes | None:
    """Return lst[0] or None - helper for the walker's grouped output."""
    return lst[0] if lst else None


# ---------------------------------------------------------------------------
# Chunk stream
# ---------------------------------------------------------------------------

def _is_valid_chunk_id(cid_bytes: bytes) -> bool:
    """True if the 8-byte ID field looks like a plausible chunk identifier."""
    cid = cid_bytes.split(b'\x00')[0]
    if len(cid) < 2 or len(cid) > 8:
        return False
    for b in cid:
        if not ((0x30 <= b <= 0x39) or (0x41 <= b <= 0x5A) or
                (0x61 <= b <= 0x7A) or b == 0x5F):
            return False
    return True


def parse_chunks(data: bytes, allow_trailing: int = 64,
                 resync_max: int = 64, quiet: bool = False):
    """Parse a chunk stream into a list of (id, payload) tuples or None."""
    if not data:
        return []

    chunks = []
    pos = 0
    while pos + 12 <= len(data):
        cid_bytes = data[pos:pos + 8]
        if not _is_valid_chunk_id(cid_bytes):
            # Scan forward a bounded distance to find the next real chunk.
            resynced = False
            max_skip = min(resync_max, len(data) - pos - 12)
            for skip in range(1, max_skip + 1):
                np = pos + skip
                if not _is_valid_chunk_id(data[np:np + 8]):
                    continue
                nsize = struct.unpack_from("<i", data, np + 8)[0]
                if nsize < 12 or np + nsize > len(data):
                    continue
                if not quiet:
                    log.info(f"    parse_chunks: resynced at offset {np} "
                             f"(skipped {skip} byte(s))")
                pos = np
                resynced = True
                break
            if not resynced:
                # Trailing garbage is only tolerable *after* a valid chunk.
                if chunks and allow_trailing > 0 and \
                        0 < len(data) - pos <= allow_trailing:
                    if not quiet:
                        log.info(f"    parse_chunks: {len(data) - pos} trailing "
                                 f"byte(s) ignored at offset {pos}")
                    return chunks
                return None

        cid = cid_bytes.split(b'\x00')[0].decode('ascii', errors='ignore')
        size = struct.unpack_from("<i", data, pos + 8)[0]
        # Two failure modes: a size below the 12-byte header, or a
        # size pointing past the end of the stream. Return None (the
        # caller decides whether the surrounding parse is
        # salvageable) and surface the reason only at DEBUG -
        # false-positive IDs from walk_chunks / find_all_chunks
        # recursion are expected during normal imports, so logging
        # these at WARNING would flood the console. Enable
        # diagnostics_mode to see them.
        if size < 12:
            log.debug(f"    parse_chunks: chunk {cid!r} at offset {pos} "
                      f"has invalid size {size} (< 12)")
            return None
        if pos + size > len(data):
            log.debug(f"    parse_chunks: chunk {cid!r} at offset {pos} "
                      f"size {size} exceeds stream "
                      f"({len(data) - pos} B left)")
            return None
        chunks.append((cid, data[pos + 12:pos + size]))
        pos += size

    if pos == len(data):
        return chunks
    if chunks and allow_trailing > 0 and 0 < len(data) - pos <= allow_trailing:
        if not quiet:
            log.info(f"    parse_chunks: {len(data) - pos} trailing byte(s) "
                     f"ignored at offset {pos}")
        return chunks
    return None


def find_all_chunks(data, target, max_depth=10, depth=0, results=None,
                    quiet=False, resync_max=64):
    """Recursively collect the payloads of every chunk with the given id."""
    if results is None:
        results = []
    if depth > max_depth:
        return results
    chunks = parse_chunks(data, quiet=(quiet or depth > 0),
                          resync_max=resync_max)
    if chunks is None:
        return results
    for cid, cdata in chunks:
        if cid == target:
            results.append(cdata)
        find_all_chunks(cdata, target, max_depth, depth + 1, results,
                        quiet=True, resync_max=resync_max)
    return results


def walk_chunks(blob: bytes,
                stop_when: Callable[[set[str]], bool],
                max_depth: int = 8,
                resync_max: int = 64):
    """Descend into nested chunks; group siblings wherever stop_when matches."""
    found: list[dict[str, list[bytes]]] = []

    def _walk(data: bytes, depth: int) -> None:
        if depth > max_depth:
            return
        chunks = parse_chunks(data, quiet=True, resync_max=resync_max)
        if chunks is None:
            return
        ids = {c[0] for c in chunks}
        if stop_when(ids):
            grp: dict[str, list[bytes]] = {}
            for cid, cdata in chunks:
                grp.setdefault(cid, []).append(cdata)
            found.append(grp)
            return
        for _, cdata in chunks:
            _walk(cdata, depth + 1)

    _walk(blob, 0)
    return found


# ---------------------------------------------------------------------------
# Typed collectors
# ---------------------------------------------------------------------------

def collect_rebshape(decoded: bytes,
                     resync_max: int = 64) -> list[ShapeGroup]:
    """Return every REBSHAPE in `decoded` as a typed ShapeGroup."""
    raw_groups = walk_chunks(
        decoded,
        lambda ids: Chunk.SHPRAWVT in ids or Chunk.SHPHEAD1 in ids,
        resync_max=resync_max)
    return [
        ShapeGroup(
            head=_first(g.get(Chunk.SHPHEAD1)),
            raw_verts=_first(g.get(Chunk.SHPRAWVT)),
            polys=_first(g.get(Chunk.SHPPOLYS)),
            uvcrds=_first(g.get(Chunk.SHPUVCRD)),
            ext_fl=_first(g.get(Chunk.SHPEXTFL)),
            frags=_first(g.get(Chunk.SHPFRAGS)),
            centr=_first(g.get(Chunk.SHPCENTR)),
            pcinf=_first(g.get(Chunk.SHPPCINF)),
            textanim=_first(g.get(Chunk.TEXTANIM)),
            mrgdt=_first(g.get(Chunk.SHPMRGDT)),
            vnrm=_first(g.get(Chunk.SHPVNORM)),
            pnrm=_first(g.get(Chunk.SHPPNORM)),
        )
        for g in raw_groups
    ]


def parse_modflags(payload: bytes) -> int | None:
    """MODFLAGS payload: Flags int32 at offset 0 (spare at 4).

    The game ORs Flags into the module's m_flags
    (Projload.cpp:2402-2404); bit meanings are not named in the
    headers, so the raw integer is kept.
    """
    if len(payload) < 4:
        return None
    return struct.unpack_from("<i", payload, 0)[0]


def _objnotes(group: dict) -> str | None:
    """Designer note text from OBINTDT > OBJNOTES, or None."""
    for pd in group.get(Chunk.OBINTDT) or []:
        for cid, cdata in parse_chunks(pd, quiet=True) or []:
            if cid == Chunk.OBJNOTES:
                text = cdata.split(b"\x00")[0].decode("latin-1").strip()
                return text or None
    return None


def _modflags(group: dict) -> int | None:
    """MODFLAGS int from MODULEDT children, or None."""
    for md in group.get(Chunk.MODULEDT) or []:
        for cid, cdata in parse_chunks(md, quiet=True) or []:
            if cid == Chunk.MODFLAGS:
                return parse_modflags(cdata)
    return None


def _moduledata_fields(group: dict):
    """(modacous_payload, aimod_master, aimod_slave_index,
    vmdarray_payload, adjmdlep_payload) from MODULEDT."""
    modacous = None
    aimod_master = False
    aimod_slave = None
    visible = None
    adjacent = None
    for md in group.get(Chunk.MODULEDT) or []:
        for cid, cdata in parse_chunks(md, quiet=True) or []:
            if cid == Chunk.MODACOUS and modacous is None:
                modacous = cdata
            elif cid == Chunk.AIMODMAS:
                aimod_master = True
            elif cid == Chunk.AIMODSLA and aimod_slave is None \
                    and len(cdata) >= 4:
                aimod_slave = struct.unpack_from("<i", cdata, 0)[0]
            elif cid == Chunk.VMDARRAY and visible is None:
                visible = cdata
            elif cid == Chunk.ADJMDLEP and adjacent is None:
                adjacent = cdata
    return modacous, aimod_master, aimod_slave, visible, adjacent


def _avpstrat_fields(group: dict) -> tuple[int | None, int | None, bytes | None]:
    """(strategy, iot_type, payload) from OBJPRJDT > AVPSTRAT."""
    for pd in group.get(Chunk.OBJPRJDT) or []:
        for cid, cdata in parse_chunks(pd, quiet=True) or []:
            if cid == Chunk.AVPSTRAT:
                strategy, iot_type = parse_avpstrat(cdata)
                return strategy, iot_type, cdata
    return None, None, None


def collect_rbobject(decoded: bytes,
                     resync_max: int = 64) -> list[ObjectGroup]:
    """Return every RBOBJECT in `decoded` as a typed ObjectGroup."""
    raw_groups = walk_chunks(decoded,
                             lambda ids: Chunk.OBJHEAD1 in ids,
                             resync_max=resync_max)
    out: list[ObjectGroup] = []
    for g in raw_groups:
        strategy, iot_type, payload = _avpstrat_fields(g)
        (modacous, aimod_master, aimod_slave,
         visible, adjacent) = _moduledata_fields(g)
        out.append(ObjectGroup(head=_first(g.get(Chunk.OBJHEAD1)),
                               avpstrat_strategy=strategy,
                               avpstrat_type=iot_type,
                               avpstrat=payload,
                               notes=_objnotes(g),
                               modflags=_modflags(g),
                               plobjlit=_first(g.get(Chunk.PLOBJLIT)),
                               modacous=modacous,
                               altlocat=_first(g.get(Chunk.ALTLOCAT)),
                               aimod_master=aimod_master,
                               aimod_slave=aimod_slave,
                               visible_modules=visible,
                               adjacent_modules=adjacent,
                               trak=_first(g.get(Chunk.OBJTRAK2)),
                               traksoun=tuple(g.get(Chunk.TRAKSOUN) or ())))
    return out
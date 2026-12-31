# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""BMPLSTST / MATCHIMG / CLRLOOKP parsers."""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field

from ..utils import log
from ._shared import read_cstr


BMP_HEADER_SIZE = 4
# Fixed part of a BMPLSTST record before the NUL-terminated name:
# flags(4) + index(4) + packed version/enum(4) + 8 bytes reserved.
BMP_RECORD_SIZE = 20

# Sanity cap on the MATCHIMG rule count; the shipped chunks hold a few
# dozen, so a corrupt count must not make the parser loop forever.
MATCHIMG_MAX_RULES = 4096


@dataclass
class BitmapEntry:
    name: str
    flags: int
    raw_name: str
    version: int
    enum_id: int


@dataclass
class ImageDescriptor:
    flags: int
    filename: str
    rifname: str
    fixrifname: str


@dataclass
class MatchImgRule:
    load: ImageDescriptor
    insteadof: ImageDescriptor


@dataclass
class MatchImg:
    flags: int
    rules: list[MatchImgRule] = field(default_factory=list)


@dataclass
class ClrLookp:
    flags: int
    filename: str
    table: list[int] = field(default_factory=list)


def parse_bitmap_list(data: bytes) -> dict[int, BitmapEntry]:
    """Parse a BMPLSTST payload; always returns a (possibly empty) dict."""
    result: dict[int, BitmapEntry] = {}
    if data is None or len(data) < BMP_HEADER_SIZE:
        return result
    try:
        header = struct.unpack_from("<I", data, 0)[0]
        # The low 16 bits are the entry count; the high 16 bits hold the chunk
        # version, which the engine keeps on the chunk and not on the entries
        # (BMPNAMES.CPP:124-128, 162-165).
        count = header & 0xFFFF
        chunk_version = header >> 16
        if chunk_version:
            log.debug(f"parse_bitmap_list: chunk version {chunk_version}")
        pos = BMP_HEADER_SIZE
        for _ in range(count):
            if pos + BMP_RECORD_SIZE > len(data):
                log.warning("parse_bitmap_list: entry count exceeds payload")
                break
            flags = struct.unpack_from("<I", data, pos)[0]
            index = struct.unpack_from("<i", data, pos + 4)[0]
            d1 = struct.unpack_from("<I", data, pos + 8)[0]
            end = data.find(b"\0", pos + BMP_RECORD_SIZE)
            if end < 0:
                log.warning("parse_bitmap_list: name has no terminator")
                break
            raw_name = data[pos + BMP_RECORD_SIZE:end].decode("latin-1")
            pos = end + 1
            # Names are padded so the next record starts on a 4-byte boundary;
            # the NUL counts toward the padding (BMPNAMES.CPP:148).
            while pos % 4 != 0:
                pos += 1
            if not 0 <= index <= 32767:
                log.warning(f"parse_bitmap_list: entry index {index} is "
                            f"outside 0..32767; skipped")
                continue
            version_num = d1 & 0x000fffff
            enum_id = (d1 >> 20) & 0xfff
            base = os.path.splitext(
                os.path.basename(raw_name.replace('\\', '/')))[0]
            result[index] = BitmapEntry(name=base, flags=flags,
                                        raw_name=raw_name,
                                        version=version_num, enum_id=enum_id)
    except (struct.error, IndexError, UnicodeDecodeError) as e:
        log.warning(f"parse_bitmap_list: {type(e).__name__}: {e}")
    return result


def parse_image_descriptor(data: bytes, offset: int):
    """Parse one ImageDescriptor at offset; returns (descriptor, new_offset).

    Layout (BMPNAMES.CPP): int32 flags, three int32 spares, then three
    NUL-terminated strings (filename, rifname, fixrifname), padded to a
    4-byte boundary. The strings live in the *strings* field names from
    the source: filename is "name.bmp", rifname the source RIM and
    fixrifname the fixed-palette variant.
    """
    if offset + 16 > len(data):
        return None, offset
    flags = struct.unpack_from("<i", data, offset)[0]
    pos = offset + 16                    # flags + 3 spares
    filename, pos = read_cstr(data, pos)
    rifname, pos = read_cstr(data, pos)
    fixrifname, pos = read_cstr(data, pos)
    # The record is 4-byte aligned; skip the pad bytes.
    while pos < len(data) and pos % 4 != 0:
        pos += 1
    return ImageDescriptor(flags=flags, filename=filename,
                           rifname=rifname, fixrifname=fixrifname), pos


def parse_matchimg(data: bytes) -> MatchImg | None:
    """Parse a MATCHIMG payload into a MatchImg, or None if malformed.

    Header (BMPNAMES.CPP): int32 spare, int32 spare, int32 flags,
    int32 rule count, then the rules. Each rule is 12 bytes of spares
    followed by the `load` and `insteadof` ImageDescriptors.
    """
    if len(data) < 16:
        return None
    try:
        flags = struct.unpack_from("<i", data, 8)[0]
        listsize = struct.unpack_from("<i", data, 12)[0]
        if listsize < 0 or listsize > MATCHIMG_MAX_RULES:
            log.warning(f"parse_matchimg: implausible rule count {listsize}")
            return None
        offset = 16
        rules: list[MatchImgRule] = []
        for i in range(listsize):
            if offset + 12 > len(data):
                log.warning(f"parse_matchimg: truncated before rule {i}"
                            f"/{listsize}")
                return None
            offset += 12                     # per-rule spares
            load, offset = parse_image_descriptor(data, offset)
            insteadof, offset = parse_image_descriptor(data, offset)
            if load is None or insteadof is None:
                log.warning(f"parse_matchimg: truncated inside rule {i}")
                return None
            rules.append(MatchImgRule(load=load, insteadof=insteadof))
        return MatchImg(flags=flags, rules=rules)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_matchimg: {type(e).__name__}: {e}")
        return None


@dataclass
class ExternalShapeBmps:
    """One SHBMPNAM entry (BMPNAMES.CPP:496-569): bitmap list of an
    external shape (rifname + shapename) from a GAMEMODE chunk."""
    rifname: str
    shapename: str
    flags: int
    version_num: int
    bitmaps: tuple[str, ...] = ()


def parse_shbmpnam(data: bytes) -> ExternalShapeBmps | None:
    """Parse an SHBMPNAM payload: Chunk_With_BMPs bitmap block
    (header word + 20-byte records), then rifname/shapename strings,
    flags, version_num and 12 reserved ints."""
    if len(data) < 4:
        return None
    try:
        header = struct.unpack_from("<I", data, 0)[0]
        count = header & 0xFFFF
        if count > 4096:
            return None
        pos = 4
        names: list[str] = []
        for _ in range(count):
            if pos + 20 > len(data):
                return None
            end = data.find(b"\x00", pos + 20)
            if end < 0:
                return None
            raw = data[pos + 20:end].decode("latin-1")
            names.append(raw)
            pos = end + 1
            while pos % 4 != 0:
                pos += 1
        rifname, pos = read_cstr(data, pos)
        shapename, pos = read_cstr(data, pos)
        # game pads once, jointly after both strings (BMPNAMES.CPP:559)
        pos = (pos + 3) & ~3
        if len(data) < pos + 8:
            return None
        flags, version_num = struct.unpack_from("<ii", data, pos)
        return ExternalShapeBmps(rifname=rifname, shapename=shapename,
                                 flags=flags, version_num=version_num,
                                 bitmaps=tuple(names))
    except (struct.error, IndexError) as e:
        log.warning(f"parse_shbmpnam: {type(e).__name__}: {e}")
        return None


@dataclass
class RifChild:
    """One RIFCHILD entry (CHUNKPAL.CPP:774-817): a game mode's
    reference to an external graphics RIF and its bitmaps."""
    flags: int
    rifname: str
    version_num: int
    filename: str
    bitmaps: tuple[str, ...] = ()


def parse_rifchild(data: bytes) -> RifChild | None:
    """Parse a RIFCHILD payload: reserved[2], flags, rifname,
    version_num, filename, bitmap count, then per-bitmap
    (flags, packed version/enum, filename). Strings align to 4."""
    if len(data) < 16:
        return None
    try:
        flags = struct.unpack_from("<i", data, 8)[0]

        def take_str(pos: int) -> tuple[str, int]:
            end = data.find(b"\x00", pos)
            if end < 0:
                raise struct.error("unterminated string")
            s = data[pos:end].decode("latin-1")
            # Game advance: (strlen+1 +3) &~3 from the string start;
            # every string here starts at a 4-aligned offset.
            return s, (end + 1 + 3) & ~3

        rifname, pos = take_str(12)
        if pos + 4 > len(data):
            return None
        version_num = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        filename, pos = take_str(pos)
        if pos + 4 > len(data):
            return None
        count = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        if count < 0 or count > 4096:
            return None
        bitmaps: list[str] = []
        for _ in range(count):
            if pos + 8 > len(data):
                return None
            pos += 8  # flags + packed version/enum (names only kept)
            name, pos = take_str(pos)
            bitmaps.append(name)
        return RifChild(flags=flags, rifname=rifname,
                        version_num=version_num, filename=filename,
                        bitmaps=tuple(bitmaps))
    except (struct.error, IndexError):
        return None


def parse_clrlookp(data: bytes) -> ClrLookp | None:
    """Parse a CLRLOOKP payload into a ClrLookp, or None if malformed."""
    if len(data) < 4:
        return None
    try:
        flags = struct.unpack_from("<i", data, 0)[0]
        offset = 4 + 28
        if flags & 0x01:
            filename = data[offset:].split(b'\x00')[0].decode(
                'ascii', errors='ignore')
            return ClrLookp(flags=flags, filename=filename, table=[])
        table_len = 1 << 15
        table = list(data[offset:offset + table_len])
        return ClrLookp(flags=flags, filename="", table=table)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_clrlookp: {type(e).__name__}: {e}")
        return None
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""STDLIGHT parser."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from ..binary_reader import BinaryReader
from ..utils import log


STDLIGHT_MIN_SIZE = 76

# STDLIGHT payload field offsets.
STDLIGHT_OFF_NUMBER     = 0     # int32 light index
STDLIGHT_OFF_LOC        = 4     # int32 x3 position
STDLIGHT_OFF_ORIENT     = 16    # int32 x9 orientation matrix (1.0 = 65536)
STDLIGHT_OFF_BRIGHTNESS = 52    # int32 brightness
STDLIGHT_OFF_SPREAD     = 56    # int32 spot cone angle (degrees)
STDLIGHT_OFF_RANGE      = 60    # int32 cutoff distance
STDLIGHT_OFF_COLOUR     = 64    # uint32 0x00RRGGBB
STDLIGHT_OFF_ENGFLAGS   = 68    # int32 engine flags
STDLIGHT_OFF_LOCFLAGS   = 72    # int32 local (per-light) flags


@dataclass
class StdLight:
    light_number: int
    location: tuple[int, int, int]
    brightness: int
    spread: int
    range: int
    colour: tuple[int, int, int]
    engine_flags: int
    local_flags: int
    orientation: tuple[int, ...] = ()  # 9x int32 matrix (ONE_FIXED=65536)


@dataclass
class PlacedObjectLight:
    """Placed_Object_Light_Data (LTCHUNK.HPP:55-80): 15 int32 fields.

    up_colour/down_colour are 0x00RRGGBB packed ints; fade/up/down/
    start times are milliseconds (game converts /1000 * ONE_FIXED).
    """
    brightness: int
    spread: int
    range: int
    up_colour: int
    down_colour: int
    engine_light_flags: int
    local_light_flags: int
    fade_up_time: int
    fade_down_time: int
    up_time: int
    down_time: int
    start_time: int
    light_type: int
    on_off_type: int
    flags: int
    extra_data: tuple[int, ...] = ()


def parse_plobjlit(data: bytes) -> PlacedObjectLight | None:
    """Parse a PLOBJLIT payload (60 B light data + count + extras)."""
    if len(data) < 64:
        return None
    try:
        vals = struct.unpack_from("<15i", data, 0)
        (num_extra,) = struct.unpack_from("<i", data, 60)
        if num_extra < 0 or num_extra > 4096:
            return None
        extra: tuple[int, ...] = ()
        if num_extra and len(data) >= 64 + 4 * num_extra:
            extra = struct.unpack_from(f"<{num_extra}i", data, 64)
        return PlacedObjectLight(
            brightness=vals[0], spread=vals[1], range=vals[2],
            up_colour=vals[3], down_colour=vals[4],
            engine_light_flags=vals[5], local_light_flags=vals[6],
            fade_up_time=vals[7], fade_down_time=vals[8],
            up_time=vals[9], down_time=vals[10], start_time=vals[11],
            light_type=vals[12], on_off_type=vals[13], flags=vals[14],
            extra_data=extra)
    except (struct.error, IndexError) as e:
        log.warning(f"parse_plobjlit: {type(e).__name__}: {e}")
        return None


def parse_stdlight(data: bytes) -> StdLight | None:
    """Parse a STDLIGHT payload into a StdLight, or None if malformed."""
    if len(data) < STDLIGHT_MIN_SIZE:
        return None
    try:
        r = BinaryReader(data)
        r.seek(STDLIGHT_OFF_NUMBER);     light_number = r.i32()
        r.seek(STDLIGHT_OFF_LOC);        loc          = r.i32x3()
        r.seek(STDLIGHT_OFF_ORIENT);     orient       = r.i32x9()
        r.seek(STDLIGHT_OFF_BRIGHTNESS); brightness   = r.i32()
        r.seek(STDLIGHT_OFF_SPREAD);     spread       = r.i32()
        r.seek(STDLIGHT_OFF_RANGE);      light_range  = r.i32()
        r.seek(STDLIGHT_OFF_COLOUR);     colour       = r.u32()
        r.seek(STDLIGHT_OFF_ENGFLAGS);   engine_flags = r.i32()
        r.seek(STDLIGHT_OFF_LOCFLAGS);   local_flags  = r.i32()

        # 0x00RRGGBB -> (R, G, B)
        rr = (colour >> 16) & 0xFF
        gg = (colour >> 8) & 0xFF
        bb = colour & 0xFF
        return StdLight(light_number=light_number, location=loc,
                        brightness=brightness, spread=spread,
                        range=light_range, colour=(rr, gg, bb),
                        engine_flags=engine_flags, local_flags=local_flags,
                        orientation=tuple(orient))
    except (struct.error, IndexError) as e:
        log.warning(f"parse_stdlight: {type(e).__name__}: {e}")
        return None
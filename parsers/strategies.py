# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""AVPSTRAT strategy parsers: switches and death volumes.

Retail payload layout (measured): the game loader reads from a pointer
8 bytes before this payload (STRACHNK.CPP:36-37 passes `data` with the
chunk header included), so in payload terms StrategyType sits at
offset 8 and the AvpStrat base fields (Type, ExtraData) at 12/16;
strategy-specific fields start at offset 20. All offsets below are
payload offsets.

Layouts (STRACHNK.CPP constructors):
  BinSwitch    52: flags, Mode, Time, Security, Target        (48 B)
  SwitchDoor   59: AssocDoor, spare1, spare2                  (36 B)
  LinkSwitch   61: Bin fields + NumLinks + LinkedSwitches     (52 B + 8*n)
  MultiSwitch  66: RestState, Mode, Time, Security, NumTargets,
                   Targets[], NumLinks, LinkedSwitches[], pad1, flags
  AreaSwitch   68: Multi fields + trigger_min/max, area pads
  DeathVolume  77: volume_min/max, flags, damage, pad2        (56 B)
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from ..chunks import parse_avpstrat
from ..utils import log
from .fragments import _align4, _strz

# Strategy ids (Strachnk.hpp:10-35).
STRAT_BIN_SWITCH = 52
STRAT_SWITCH_DOOR = 59
STRAT_LINK_SWITCH = 61
STRAT_MULTI_SWITCH = 66
STRAT_AREA_SWITCH = 68
STRAT_MISSION_OBJECTIVE = 70
STRAT_MESSAGE = 73
STRAT_DEATH_VOLUME = 77
STRAT_SELF_DESTRUCT = 78
STRAT_PLAT_LIFT = 54
STRAT_NEW_SIMPLE_OBJECT = 62
STRAT_LIGHTING = 64
STRAT_TRACK = 72
STRAT_FAN = 75
STRAT_TRACK_DESTRUCT = 80

MULTI_SWITCH_UPDATED_FLAG = 0x80000000

# Sanity caps for variable-length lists in switch payloads.
MAX_TARGETS = 512
MAX_LINKS = 512


@dataclass
class SwitchTarget:
    """One switch target: ObjectID (8 B, two int32) + request int."""
    id: tuple[int, int]
    request: int


@dataclass
class BinSwitch:
    flags: int
    mode: int
    time: int
    security: int
    target: SwitchTarget


@dataclass
class LinkSwitch:
    flags: int
    mode: int
    time: int
    security: int
    target: SwitchTarget
    linked_switches: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class MultiSwitch:
    rest_state: int
    mode: int
    time: int
    security: int
    targets: list[SwitchTarget] = field(default_factory=list)
    linked_switches: list[tuple[int, int]] = field(default_factory=list)
    flags: int = 0


@dataclass
class AreaSwitch:
    rest_state: int
    mode: int
    time: int
    security: int
    targets: list[SwitchTarget] = field(default_factory=list)
    linked_switches: list[tuple[int, int]] = field(default_factory=list)
    flags: int = 0
    trigger_min: tuple[int, int, int] = (0, 0, 0)
    trigger_max: tuple[int, int, int] = (0, 0, 0)


@dataclass
class SwitchDoor:
    assoc_door: tuple[int, int]


@dataclass
class DeathVolume:
    volume_min: tuple[int, int, int]
    volume_max: tuple[int, int, int]
    flags: int
    damage: int


def _ints(data: bytes, offset: int, count: int) -> tuple[int, ...] | None:
    if len(data) < offset + 4 * count:
        return None
    return struct.unpack_from(f"<{count}i", data, offset)


def _read_target(data: bytes, offset: int) -> SwitchTarget | None:
    vals = _ints(data, offset, 3)
    if vals is None:
        return None
    return SwitchTarget(id=(vals[0], vals[1]), request=vals[2])


def _read_targets(data: bytes, offset: int, count: int):
    targets: list[SwitchTarget] = []
    for i in range(count):
        t = _read_target(data, offset + 12 * i)
        if t is None:
            return None, offset
        targets.append(t)
    return targets, offset + 12 * count


def _read_links(data: bytes, offset: int, count: int):
    links: list[tuple[int, int]] = []
    for i in range(count):
        vals = _ints(data, offset + 8 * i, 2)
        if vals is None:
            return None, offset
        links.append((vals[0], vals[1]))
    return links, offset + 8 * count


def _parse_bin_common(data: bytes) -> tuple[int, int, int, int, SwitchTarget] | None:
    """flags/mode/time/security/target at payload offset 20 (48 B total)."""
    vals = _ints(data, 20, 4)
    target = _read_target(data, 36)
    if vals is None or target is None:
        return None
    return (*vals, target)


def parse_binswitch(data: bytes) -> BinSwitch | None:
    """Parse a StratBinSwitch (52) AVPSTRAT payload."""
    if len(data) < 48:
        return None
    common = _parse_bin_common(data)
    if common is None:
        return None
    flags, mode, time_, security, target = common
    return BinSwitch(flags=flags, mode=mode, time=time_,
                     security=security, target=target)


def parse_linkswitch(data: bytes) -> LinkSwitch | None:
    """Parse a StratLinkSwitch (61) AVPSTRAT payload: Bin fields plus
    NumLinks at offset 48 and that many 8-byte linked switch IDs."""
    if len(data) < 52:
        return None
    common = _parse_bin_common(data)
    if common is None:
        return None
    flags, mode, time_, security, target = common
    (num_links,) = _ints(data, 48, 1) or (None,)
    if num_links is None or num_links < 0 or num_links > MAX_LINKS:
        log.warning(f"parse_linkswitch: implausible NumLinks {num_links}")
        return None
    links, _ = _read_links(data, 52, num_links)
    if links is None:
        return None
    return LinkSwitch(flags=flags, mode=mode, time=time_, security=security,
                      target=target, linked_switches=links)


def parse_switchdoor(data: bytes) -> SwitchDoor | None:
    """Parse a StratSwitchDoor (59) AVPSTRAT payload (36 B)."""
    if len(data) < 36:
        return None
    vals = _ints(data, 20, 2)
    if vals is None:
        return None
    return SwitchDoor(assoc_door=(vals[0], vals[1]))


def _parse_multi_common(data: bytes):
    """Shared MultiSwitch/AreaSwitch body from offset 20.

    Returns (rest_state, mode, time, security, targets, links, flags,
    next_offset) or None. Applies the game's legacy-format conversion
    (STRACHNK.CPP:1092-1105): without the Updated flag, pad1 held
    UseRestStateAfter and target requests derive from it.
    """
    head = _ints(data, 20, 5)
    if head is None:
        return None
    rest_state, mode, time_, security, num_targets = head
    if num_targets < 0 or num_targets > MAX_TARGETS:
        log.warning(f"parse_multiswitch: implausible NumTargets {num_targets}")
        return None
    targets, off = _read_targets(data, 40, num_targets)
    if targets is None:
        return None
    vals = _ints(data, off, 1)
    if vals is None:
        return None
    (num_links,) = vals
    if num_links < 0 or num_links > MAX_LINKS:
        log.warning(f"parse_multiswitch: implausible NumLinks {num_links}")
        return None
    links, off = _read_links(data, off + 4, num_links)
    if links is None:
        return None
    tail = _ints(data, off, 2)
    if tail is None:
        return None
    pad1, flags = tail
    off += 8
    if not (flags & MULTI_SWITCH_UPDATED_FLAG):
        for i, t in enumerate(targets):
            t.request = 1 if i >= pad1 else 0
        flags |= MULTI_SWITCH_UPDATED_FLAG
    return rest_state, mode, time_, security, targets, links, flags, off


def parse_multiswitch(data: bytes) -> MultiSwitch | None:
    """Parse a StratMultiSwitch (66) AVPSTRAT payload."""
    parsed = _parse_multi_common(data)
    if parsed is None:
        return None
    rest_state, mode, time_, security, targets, links, flags, _off = parsed
    return MultiSwitch(rest_state=rest_state, mode=mode, time=time_,
                       security=security, targets=targets,
                       linked_switches=links, flags=flags)


def parse_areaswitch(data: bytes) -> AreaSwitch | None:
    """Parse a StratAreaSwitch (68) AVPSTRAT payload: MultiSwitch body
    followed by trigger_min/trigger_max (3×i32 each) and two pads."""
    parsed = _parse_multi_common(data)
    if parsed is None:
        return None
    rest_state, mode, time_, security, targets, links, flags, off = parsed
    tmin = _ints(data, off, 3)
    tmax = _ints(data, off + 12, 3)
    if tmin is None or tmax is None:
        return None
    return AreaSwitch(rest_state=rest_state, mode=mode, time=time_,
                      security=security, targets=targets,
                      linked_switches=links, flags=flags,
                      trigger_min=tmin, trigger_max=tmax)


def parse_deathvolume(data: bytes) -> DeathVolume | None:
    """Parse a StratDeathVolume (77) AVPSTRAT payload (56 B)."""
    if len(data) < 56:
        return None
    vmin = _ints(data, 20, 3)
    vmax = _ints(data, 32, 3)
    tail = _ints(data, 44, 2)
    if vmin is None or vmax is None or tail is None:
        return None
    return DeathVolume(volume_min=vmin, volume_max=vmax,
                       flags=tail[0], damage=tail[1])


def parse_textmessage(data: bytes) -> TextMessage | None:
    """Parse a StratMessage (73) payload: message_string@20, flags@24."""
    vals = _ints(data, 20, 2)
    if vals is None:
        return None
    return TextMessage(message_string=vals[0], flags=vals[1])


def parse_missionobjective(data: bytes) -> MissionObjective | None:
    """Parse a StratMissionObjective (70) payload."""
    head = _ints(data, 20, 6)
    if head is None:
        return None
    desc_s, complete_s, mission_no, flags, effect, n_mission = head
    if n_mission < 0 or n_mission > MAX_TARGETS:
        log.warning(f"parse_missionobjective: implausible mission targets {n_mission}")
        return None
    off = 44
    mission_targets: list[MissionMessageTarget] = []
    for _ in range(n_mission):
        vals = _ints(data, off, 3)
        if vals is None:
            return None
        mission_targets.append(MissionMessageTarget(
            target_mission=(vals[0], vals[1]), effect_on_target=vals[2]))
        off += 12
    vals = _ints(data, off, 1)
    if vals is None:
        return None
    (n_request,) = vals
    if n_request < 0 or n_request > MAX_TARGETS:
        log.warning(f"parse_missionobjective: implausible request targets {n_request}")
        return None
    off += 4
    request_targets: list[RequestTarget] = []
    for _ in range(n_request):
        vals = _ints(data, off, 3)
        if vals is None:
            return None
        request_targets.append(RequestTarget(target=(vals[0], vals[1]),
                                             request=vals[2]))
        off += 12
    return MissionObjective(
        description_string=desc_s, complete_string=complete_s,
        mission_number=mission_no, flags=flags, completion_effect=effect,
        mission_targets=mission_targets, request_targets=request_targets)


def parse_selfdestruct(data: bytes) -> SelfDestruct | None:
    """Parse a StratSelfDestruct (78) payload: timer@20 (40 B total)."""
    vals = _ints(data, 20, 1)
    if vals is None:
        return None
    return SelfDestruct(timer=vals[0])


def parse_simpleobject(data: bytes) -> SimpleObject | None:
    """Parse a StratNewSimpleObject (62) payload (52 B)."""
    vals = _ints(data, 20, 8)
    if vals is None:
        return None
    tid = _ints(data, 44, 2)
    if tid is None:
        return None
    return SimpleObject(iot_type=vals[0], extra_data=vals[1], mass=vals[2],
                        integrity=vals[3], flags=vals[4],
                        target_request=vals[5], target_id=(tid[0], tid[1]))


def parse_lightingstrategy(data: bytes) -> LightingStrategyData | None:
    """Parse a StratLighting (64) payload (56 B)."""
    vals = _ints(data, 20, 6)
    if vals is None:
        return None
    return LightingStrategyData(*vals)


def _parse_track_effects(data: bytes, off: int):
    """Track point effects from offset; returns (effects, next_off) | None pair."""
    vals = _ints(data, off, 1)
    if vals is None:
        return None, off
    (num_effects,) = vals
    if num_effects < 0 or num_effects > MAX_TARGETS:
        return None, off
    off += 4
    effects: list[TrackPointEffect] = []
    for _ in range(num_effects):
        head = _ints(data, off, 3)
        if head is None:
            return None, off
        point_no, _pad, num_targets = head
        if num_targets < 0 or num_targets > MAX_TARGETS:
            return None, off
        off += 12
        targets: list[TrackRequestTarget] = []
        for _j in range(num_targets):
            tv = _ints(data, off, 4)
            if tv is None:
                return None, off
            targets.append(TrackRequestTarget(
                target_id=(tv[0], tv[1]), request=tv[2], flags=tv[3]))
            off += 16
        effects.append(TrackPointEffect(point_no=point_no, targets=targets))
    return effects, off


def parse_trackstrategy(data: bytes) -> TrackStrategyData | None:
    """Parse a StratTrack (72) payload."""
    effects, off = _parse_track_effects(data, 20)
    if effects is None:
        return None
    return TrackStrategyData(point_effects=effects)


def parse_trackdestruct(data: bytes) -> TrackStrategyData | None:
    """Parse a StratTrackDestruct (80) payload: track effects then
    integrity, target_request, targetID (STRACHNK.CPP:1659-1671)."""
    effects, off = _parse_track_effects(data, 20)
    if effects is None:
        return None
    off += 8  # track pad1/pad2
    vals = _ints(data, off, 2)
    tid = _ints(data, off + 8, 2)
    if vals is None or tid is None:
        return None
    return TrackStrategyData(point_effects=effects, integrity=vals[0],
                             target_request=vals[1],
                             target_id=(tid[0], tid[1]))


def parse_fanstrategy(data: bytes) -> FanStrategy | None:
    """Parse a StratFan (75) payload (36 B)."""
    vals = _ints(data, 20, 3)
    if vals is None:
        return None
    return FanStrategy(speed_up_time=vals[0], slow_down_time=vals[1],
                       wind_strength=vals[2])


def parse_platlift(data: bytes) -> PlatLiftStrategy | None:
    """Parse a StratPlatLift (54) payload: flags@20 (44 B total)."""
    vals = _ints(data, 20, 1)
    if vals is None:
        return None
    return PlatLiftStrategy(flags=vals[0])


def parse_doorstrategy(data: bytes) -> DoorStrategy | None:
    """Parse a StratDoor (50) payload (28 B)."""
    vals = _ints(data, 20, 1)
    if vals is None or len(data) < 28:
        return None
    return DoorStrategy(door_flags=vals[0], time_to_open=data[24],
                        time_to_close=data[25])


_PLACED_STRATEGY_PARSERS = {
    50: parse_doorstrategy,
    STRAT_PLAT_LIFT: parse_platlift,
    STRAT_NEW_SIMPLE_OBJECT: parse_simpleobject,
    STRAT_LIGHTING: parse_lightingstrategy,
    STRAT_TRACK: parse_trackstrategy,
    STRAT_FAN: parse_fanstrategy,
    STRAT_TRACK_DESTRUCT: parse_trackdestruct,
}


def parse_strategy_placed(data: bytes):
    """Dispatching parser for placed-object strategies with props
    support (54/62/64/72/75/80); None for other strategies."""
    strategy, _iot = parse_avpstrat(data)
    parser = _PLACED_STRATEGY_PARSERS.get(strategy)
    if parser is None:
        return None
    return parser(data)


_SWITCH_PARSERS = {
    STRAT_BIN_SWITCH: parse_binswitch,
    STRAT_LINK_SWITCH: parse_linkswitch,
    STRAT_SWITCH_DOOR: parse_switchdoor,
    STRAT_MULTI_SWITCH: parse_multiswitch,
    STRAT_AREA_SWITCH: parse_areaswitch,
    STRAT_MISSION_OBJECTIVE: parse_missionobjective,
    STRAT_MESSAGE: parse_textmessage,
    STRAT_DEATH_VOLUME: parse_deathvolume,
    STRAT_SELF_DESTRUCT: parse_selfdestruct,
}


@dataclass
class TextMessage:
    """StratMessage (73): message_string index + flags (32 B payload).

    Layout (STRACHNK.CPP:1520-1534), payload offsets: message_string
    at 20, flags at 24, pad at 28.
    """
    message_string: int
    flags: int


@dataclass
class MissionMessageTarget:
    """MissionMessage entry: target_mission ObjectID + effect int (12 B)."""
    target_mission: tuple[int, int]
    effect_on_target: int


@dataclass
class RequestTarget:
    """RequestTarget entry: target ObjectID + request int (12 B)."""
    target: tuple[int, int]
    request: int


@dataclass
class MissionObjective:
    """StratMissionObjective (70) payload.

    Layout (STRACHNK.CPP:1358-1416): description/complete string
    indices, mission_number, flags, completion_effect, then
    MissionMessage[] and RequestTarget[] lists.
    """
    description_string: int
    complete_string: int
    mission_number: int
    flags: int
    completion_effect: int
    mission_targets: list[MissionMessageTarget] = field(default_factory=list)
    request_targets: list[RequestTarget] = field(default_factory=list)


@dataclass
class SelfDestruct:
    """StratSelfDestruct (78): timer seconds (40 B payload)."""
    timer: int


@dataclass
class SimpleObject:
    """StratNewSimpleObject (62) fields after the AvpStrat header.

    Payload offsets: Type (IOT) @20, ExtraData @24, mass @28,
    integrity @32 (low byte valid unless SparesDontContainJunk flag
    0x80000000 is set - game masks &0xff when reading integrity),
    flags @36, target_request @40, targetID @44 (8 B).
    """
    iot_type: int
    extra_data: int
    mass: int
    integrity: int
    flags: int
    target_request: int
    target_id: tuple[int, int]


@dataclass
class LightingStrategyData:
    """StratLighting (64): LightFXData six u32 fields @20..43."""
    light_type: int
    init_state: int
    fade_up_speed: int
    fade_down_speed: int
    post_fade_up_delay: int
    post_fade_down_delay: int


@dataclass
class TrackRequestTarget:
    """TrackRequestTarget record (16 B): ObjectID + request + flags."""
    target_id: tuple[int, int]
    request: int
    flags: int


@dataclass
class TrackPointEffect:
    """One track point effect: point_no, pad, targets."""
    point_no: int
    targets: list[TrackRequestTarget] = field(default_factory=list)


@dataclass
class TrackStrategyData:
    """StratTrack (72) / StratTrackDestruct (80) point effects."""
    point_effects: list[TrackPointEffect] = field(default_factory=list)
    integrity: int | None = None
    target_request: int | None = None
    target_id: tuple[int, int] | None = None


@dataclass
class FanStrategy:
    """StratFan (75): speed_up_time, slow_down_time, wind strength."""
    speed_up_time: int
    slow_down_time: int
    wind_strength: int


@dataclass
class PlatLiftStrategy:
    """StratPlatLift (54): flags only (rest spares)."""
    flags: int


@dataclass
class DoorStrategy:
    """StratDoor (50): DoorFlags i32 @20, TimeToOpen u8 @24,
    TimeToClose u8 @25, spare i16 @26 (28 B payload).
    Times are in tenths of a second (STRACHNK.CPP:806-817)."""
    door_flags: int
    time_to_open: int
    time_to_close: int


@dataclass
class VirtualObjectProps:
    """VOBJPROP payload of a virtual object (SPECLOBJ > VIOBJECT).

    Layout (STRACHNK.CPP:362-382): location 3xi32, size i32, name
    (NUL-terminated, padded to 4), ObjectID (2xi32), pads.
    """
    location: tuple[int, int, int]
    size: int
    name: str
    id: tuple[int, int]


def parse_vobjprop(data: bytes) -> VirtualObjectProps | None:
    """Parse one VOBJPROP payload; None when malformed or nameless."""
    if len(data) < 16:
        return None
    head = _ints(data, 0, 4)
    if head is None:
        return None
    name, off = _strz(data, 16)
    off = _align4(off)
    vals = _ints(data, off, 2)
    if vals is None:
        return None
    return VirtualObjectProps(location=(head[0], head[1], head[2]),
                              size=head[3], name=name, id=(vals[0], vals[1]))


def parse_strategy_switch(data: bytes):
    """Dispatching parser for switch/death-volume AVPSTRAT payloads.

    Returns the typed dataclass for strategies 52/59/61/66/68/77, or
    None for unknown strategies and malformed payloads.
    """
    strategy, _iot = parse_avpstrat(data)
    parser = _SWITCH_PARSERS.get(strategy)
    if parser is None:
        return None
    return parser(data)

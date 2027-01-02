# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Pure bytes->dataclass parsers.

Nothing here imports bpy. Each parser takes a bytes payload (the inside
of a chunk) and returns a dataclass, or None on malformed input. The one
exception is parse_bitmap_list, which always returns a dict (possibly
empty) so callers can safely call .update() on the result.

char_anim is deliberately NOT re-exported here: it is a large, deeply
nested tree-walker (OBJCHIER + OBANALLS) that callers import directly
via `from .parsers.char_anim import ...`, which keeps this module's
namespace small.
"""

from .shapes import (
    ShpHead, ObjHead, ShpExtFl, SubShapeHead, ShapeCentre, PolyChangeInfo,
    parse_shphead1, parse_objhead1, parse_shpextfl,
    parse_subshphead, parse_shpmorph, parse_shpcentr, parse_shppcinf,
    TexAnimSequence, TextureAnimationEntry, parse_textanim, parse_shpmrgdt,
    parse_shpvnorm, parse_shppnorm, MorphFrameData, parse_frmmorph,
)
from .bitmaps import (
    BitmapEntry, ImageDescriptor, MatchImgRule, MatchImg, ClrLookp,
    ExternalShapeBmps,
    parse_bitmap_list, parse_image_descriptor, parse_matchimg, parse_clrlookp,
    parse_shbmpnam, RifChild, parse_rifchild,
)
from .lights import StdLight, PlacedObjectLight, parse_stdlight, parse_plobjlit
from .level_track import (
    TrackSection, LevelTrack, parse_objtrak2, TrackSound, parse_traksoun,
)
from .markers import (
    DumObj, PlachId, AvpGener, SoundOb2, AvpStart, CamOrign,
    PathPoint, AvpPath2, GenExSet, ModuleAcoustics, AltLocation, AltLocat,
    ParticleGeneratorData, IndexedSound,
    parse_dumobjdt, parse_dumobjtx, parse_plachidt,
    parse_avpgener, parse_soundob2, parse_avpstart,
    parse_camorign, parse_avppath2, parse_genexset, parse_avpgenex,
    parse_modacous, parse_altlocat, parse_aimodsla, parse_avpgenex_altlocat,
    VisibleModule, AdjacentModule, parse_vmdarray, parse_adjmdlep,
    parse_pargendata, parse_indsound,
    AvpEnvir, GlogEndc, EnvAcous, RantExId, EnvPalet, EnvTxLit, TltConfg,
    GModHead, SetPalSt, PresetPaletteEntry, Decal, parse_avpdecal,
    TimedSoundDescription, HierarchySequence, HierarchyExtra, parse_plhisequ,
    parse_soundnam, parse_ltsethdr,
    parse_ambience, parse_sounddir, parse_avpenvir, parse_glogendc,
    parse_envacous, parse_rantexid, parse_envpalet, parse_envtxlit,
    parse_tltconfg, parse_gmodhead, parse_setpalst,
)
from .waypoints import (
    WaypointLink, Waypoint, ModuleWaypoints,
    parse_waypoint, first_ground_index, split_alien_waypoints,
)
from .fragments import (
    FragSound, FragShapeRef, FragType, FragSubShape, ShpFrags,
    FragRefResolution, FragTypeResolution,
    parse_fragtype, parse_shpfrags,
    registered_shape_name, build_name_registry,
    resolve_frag_types, build_frag_type_parents,
)
from .strategies import (
    BinSwitch, LinkSwitch, MultiSwitch, AreaSwitch, SwitchDoor,
    DeathVolume, SwitchTarget, VirtualObjectProps,
    TextMessage, MissionObjective, MissionMessageTarget, RequestTarget,
    SelfDestruct, SimpleObject, LightingStrategyData, TrackStrategyData,
    TrackPointEffect, TrackRequestTarget, FanStrategy, PlatLiftStrategy,
    DoorStrategy,
    parse_binswitch, parse_linkswitch, parse_multiswitch,
    parse_areaswitch, parse_switchdoor, parse_deathvolume,
    parse_textmessage, parse_missionobjective, parse_selfdestruct,
    parse_strategy_switch, parse_vobjprop,
    parse_simpleobject, parse_lightingstrategy, parse_trackstrategy,
    parse_trackdestruct, parse_fanstrategy, parse_platlift,
    parse_doorstrategy,
    parse_strategy_placed,
)

__all__ = [
    # shapes
    "ShpHead", "ObjHead", "ShpExtFl", "SubShapeHead", "ShapeCentre",
    "parse_shphead1", "parse_objhead1", "parse_shpextfl",
    "parse_subshphead", "parse_shpmorph", "parse_shpcentr",
    "PolyChangeInfo", "parse_shppcinf",
    "TexAnimSequence", "TextureAnimationEntry", "parse_textanim",
    "parse_shpmrgdt", "parse_shpvnorm", "parse_shppnorm",
    "MorphFrameData", "parse_frmmorph",
    # bitmaps
    "BitmapEntry", "ImageDescriptor", "MatchImgRule", "MatchImg", "ClrLookp",
    "parse_bitmap_list", "parse_image_descriptor", "parse_matchimg",
    "parse_clrlookp", "ExternalShapeBmps", "parse_shbmpnam",
    "RifChild", "parse_rifchild",
    # lights
    "StdLight", "PlacedObjectLight", "parse_stdlight", "parse_plobjlit",
    # level tracks
    "TrackSection", "LevelTrack", "parse_objtrak2",
    "TrackSound", "parse_traksoun",
    # markers
    "DumObj", "PlachId", "AvpGener", "SoundOb2", "AvpStart", "CamOrign",
    "PathPoint", "AvpPath2", "GenExSet", "ModuleAcoustics",
    "AltLocation", "AltLocat", "ParticleGeneratorData", "IndexedSound",
    "parse_dumobjdt", "parse_dumobjtx", "parse_plachidt",
    "parse_avpgener", "parse_soundob2", "parse_avpstart",
    "parse_camorign", "parse_avppath2", "parse_genexset", "parse_avpgenex",
    "parse_modacous", "parse_altlocat", "parse_aimodsla",
    "VisibleModule", "AdjacentModule", "parse_vmdarray", "parse_adjmdlep",
    "parse_avpgenex_altlocat", "parse_pargendata", "parse_indsound",
    "AvpEnvir", "GlogEndc", "EnvAcous", "RantExId", "EnvPalet", "EnvTxLit",
    "TltConfg", "GModHead", "SetPalSt", "PresetPaletteEntry", "Decal",
    "parse_avpdecal",
    "TimedSoundDescription", "HierarchySequence", "HierarchyExtra",
    "parse_plhisequ", "parse_soundnam", "parse_ltsethdr", "parse_rifverin",
    "parse_ambience", "parse_sounddir", "parse_avpenvir", "parse_glogendc",
    "parse_envacous", "parse_rantexid", "parse_envpalet", "parse_envtxlit",
    "parse_tltconfg", "parse_gmodhead", "parse_setpalst",
    # waypoints
    "WaypointLink", "Waypoint", "ModuleWaypoints",
    "parse_waypoint", "first_ground_index", "split_alien_waypoints",
    # fragments
    "FragSound", "FragShapeRef", "FragType", "FragSubShape", "ShpFrags",
    "FragRefResolution", "FragTypeResolution",
    "parse_fragtype", "parse_shpfrags",
    "registered_shape_name", "build_name_registry",
    "resolve_frag_types", "build_frag_type_parents",
    # strategies (switches / death volumes)
    "BinSwitch", "LinkSwitch", "MultiSwitch", "AreaSwitch", "SwitchDoor",
    "DeathVolume", "SwitchTarget", "VirtualObjectProps",
    "TextMessage", "MissionObjective", "MissionMessageTarget",
    "RequestTarget", "SelfDestruct",
    "parse_binswitch", "parse_linkswitch", "parse_multiswitch",
    "parse_areaswitch", "parse_switchdoor", "parse_deathvolume",
    "parse_textmessage", "parse_missionobjective", "parse_selfdestruct",
    "parse_strategy_switch", "parse_vobjprop",
    "SimpleObject", "LightingStrategyData", "TrackStrategyData",
    "TrackPointEffect", "TrackRequestTarget", "FanStrategy",
    "PlatLiftStrategy", "DoorStrategy",
    "parse_simpleobject", "parse_lightingstrategy", "parse_trackstrategy",
    "parse_trackdestruct", "parse_fanstrategy", "parse_platlift",
    "parse_doorstrategy",
    "parse_strategy_placed",
]
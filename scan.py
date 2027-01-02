# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Stage 0: parse a decoded RIF stream into a ScanResult.

Pure parsing + logging, no bpy, so it can be unit-tested outside
Blender. RifScanner collects every structure the later import stages
need in one pass over the chunk stream.

Level name is resolved by _find_level_name, which walks the chunk tree
but skips SHPEXTFL subtrees entirely. RIFFNAME appears in two places
with different meanings - at/near the root it is the level name,
inside SHPEXTFL it is the filename of an external shape RIF. A naive
DFS returns whichever comes first, which produces the wrong level
name for files whose first container is a SHAPES blob full of SHPEXTFL
refs. Files with no resolvable level RIFFNAME fall back to the caller-
supplied basename.

id_to_objs is a MULTI-map (shape_id -> list[ObjHead]). A level that
reuses one shape across N RBOBJECTS (e.g. corridor lamps, wall
lights) produces one Blender object per placement entry, each at its
own transform; the previous one-to-one map collapsed duplicates and
imported the shape only once.

_scan_char_hierarchy walks the recursive OBJCHIER tree inside
REBINFF2 and collects one CharBone per OBJHIERD leaf, each with its
own ObjAllSequences. Character RIFs (avp_huds/hnpc*.rif) are the only
ones with this structure; level RIFs return early. find_all_chunks is
not used here - it both drops real OBJHIERD chunks and picks up false
OBJCHIER matches from OBANALLS payloads (each frame is 36 B, so byte
patterns collide).

Level track animations (OBJTRAK2) are collected into objtrak_list;
the parser lives in parsers/level_track.py and the baker in
level_baker.py.
"""

from __future__ import annotations

import math
import struct

from dataclasses import dataclass, field

from .chunks import (
    parse_chunks, find_all_chunks, walk_chunks,
    collect_rebshape, collect_rbobject, parse_avpstrat,
)
from .chunk_ids import Chunk
from .config import PICKUP_IOT_TYPES, STRAT_NEW_SIMPLE_OBJECT
from .utils import log
from .materials import build_matchimg_index
from .parsers.bitmaps import (
    parse_bitmap_list, parse_matchimg, parse_clrlookp, parse_shbmpnam,
    parse_rifchild,
)
from .parsers.shapes import (
    parse_shphead1, parse_objhead1, parse_shpmorph, parse_shpmrgdt,
    parse_frmmorph, parse_shppcinf, parse_shppnorm, parse_shpvnorm,
    parse_textanim,
)
from .parsers.lights import parse_plobjlit
from .parsers.level_track import parse_traksoun
from .parsers.markers import (
    parse_altlocat, parse_ambience, parse_avpdecal, parse_avpenvir,
    parse_avpgenex,
    parse_avpgenex_altlocat, parse_envacous, parse_envpalet, parse_envtxlit,
    parse_glogendc, parse_gmodhead, parse_indsound, parse_modacous,
    parse_pargendata, parse_plachidt, parse_plhisequ, parse_rantexid,
    parse_ltsethdr, parse_rifverin, parse_setpalst, parse_sounddir,
    parse_soundnam, parse_tltconfg,
)
from .parsers.markers import HierarchyExtra, parse_adjmdlep, parse_vmdarray
from .parsers.shapes import parse_shpcentr
from .parsers.waypoints import parse_waypoint, split_alien_waypoints
from .parsers.fragments import (
    parse_fragtype, parse_shpfrags,
    build_name_registry, resolve_frag_types, build_frag_type_parents,
)
from .parsers.strategies import (
    parse_strategy_placed, parse_strategy_switch, parse_vobjprop,
)
from .parsers.char_anim import (
    parse_objchier_tree, CharBone, ObjAllSequences,
)


def _find_level_name(decoded: bytes, resync_max: int) -> str | None:
    """Return the level's own RIFFNAME, ignoring SHPEXTFL refs, or None."""
    # RIFFNAME appears twice with different meanings: at/near the root
    # it is the level name, inside SHPEXTFL it is the filename of an
    # external shape RIF. A naive DFS surfaces whichever comes first,
    # which is wrong for files whose first top-level chunk is a
    # container full of SHPEXTFL refs (hnpcmarine.RIF -> "missile").
    # Walk the tree but skip SHPEXTFL subtrees entirely; return the
    # first RIFFNAME found anywhere else.
    skip = {Chunk.SHPEXTFL}

    def _walk(data: bytes, depth: int) -> str | None:
        if depth > 6:
            return None
        chunks = parse_chunks(data, quiet=True, resync_max=resync_max)
        if chunks is None:
            return None
        # Prefer RIFFNAME at this level before descending.
        for cid, cdata in chunks:
            if cid == Chunk.RIFFNAME:
                name = cdata.split(b'\x00')[0].decode(
                    'ascii', errors='replace')
                if name:
                    return name
        # Then descend, skipping SHPEXTFL subtrees.
        for cid, cdata in chunks:
            if cid in skip:
                continue
            found = _walk(cdata, depth + 1)
            if found:
                return found
        return None

    return _walk(decoded, 0)


@dataclass
class VirtualObject:
    """One SPECLOBJ > VIOBJECT record: VOBJPROP + parsed AVPSTRAT.

    `strategy` holds the parsed switch/death-volume dataclass when the
    strategy is one of those (52/59/61/66/68/77), else None; the raw
    strategy id is kept either way for later stages/tasks.
    """
    props: object                 # VirtualObjectProps
    strategy_type: int | None
    strategy: object | None = None  # parsed switch/death strategy


@dataclass
class ParticleGenerator:
    """One SPECLOBJ > PARGENER record: PARGENDA data + optional
    INDSOUND and ALTLOCAT children."""
    data: object                 # ParticleGeneratorData
    sound: object | None = None  # IndexedSound
    altloc: object | None = None  # AltLocat


@dataclass
class ModuleWaypointGroup:
    """Alien waypoints of one AI module, with the module they belong to.

    One group is produced per module that stores a WAYPOINT chunk; the
    ground volumes the game records after the Alien ones are parsed but
    not imported (AVPPATH2 patrol paths replaced them before release),
    so `alien` holds the leading run and `n_ground` counts the rest.
    """
    module_index: int = -1               # OBJHEAD1 index_num of the module
    module_tag: str = ""                 # OBJHEAD1 name of the module
    alien: list = field(default_factory=list)    # list[Waypoint]
    n_ground: int = 0                    # ground volumes skipped
    n_total: int = 0                     # volumes in the chunk


@dataclass
class MorphGroup:
    """Morph targets of one shape, with the shape they belong to.

    A REBSHAPE that carries SHPMORPH stores one SUBSHAPE per morph
    target - alternate geometry the game blends to (doors, hatches).
    The targets use the parent shape's local coordinates, so they are
    placed with the parent's OBJHEAD1 transform.
    """
    parent_tag: str = ""                # SHPHEAD1 tag of the parent shape
    parent_shape_id: int = -1           # SHPHEAD1 file_id_num of the parent
    subs: list = field(default_factory=list)   # list[ShapeGroup]
    frames: object = None                      # MorphFrameData | None (FRMMORPH)


@dataclass
class ScanResult:
    """Everything the importer reads from a decoded RIF before bpy is touched."""
    level_name: str = "Unknown"
    # ENVSDSCL: the level's own scale, applied on top of the import option.
    # 1.0 when the level has no such chunk.
    environment_scale: float = 1.0
    bmp_names: dict = field(default_factory=dict)
    matchimg_index: dict = field(default_factory=dict)
    clrlookp_table: list | None = None
    shapes: list = field(default_factory=list)          # list[ShapeGroup]
    shape_headers: list = field(default_factory=list)   # list[ShpHead|None]
    objects: list = field(default_factory=list)         # list[ObjectGroup]
    # Placement index (into all_obj_headers) -> IOT type, for placements
    # whose AVPSTRAT is StratNewSimpleObject with a pickup IOT type.
    pickup_types: dict = field(default_factory=dict)    # int -> int
    # Placement index -> parsed switch/death-volume strategy (T1 parsers).
    switch_info: dict = field(default_factory=dict)     # int -> strategy dataclass
    strategy_info: dict = field(default_factory=dict)   # int -> placed strategy dataclass
    strategy_ids: dict = field(default_factory=dict)    # placement -> AVPSTRAT id
    # Placement index -> designer note text (OBJNOTES) / module flags.
    notes: dict = field(default_factory=dict)           # int -> str
    modflags: dict = field(default_factory=dict)        # int -> int
    plobjlit_info: dict = field(default_factory=dict)   # int -> PlacedObjectLight
    shape_centres: list = field(default_factory=list)   # per shape: ShapeCentre|None
    shape_pcinfo: list = field(default_factory=list)    # per shape: PolyChangeInfo|None
    shape_textanim: list = field(default_factory=list)  # per shape: tuple[TextureAnimationEntry,...]|None
    shape_mrgdt: list = field(default_factory=list)     # per shape: tuple[int,...]|None
    shape_vnrm: list = field(default_factory=list)      # per shape: tuple[vec3f,...]|None
    shape_pnrm: list = field(default_factory=list)      # per shape: tuple[vec3f,...]|None
    shmpnam_entries: list = field(default_factory=list)  # list[ExternalShapeBmps]
    # Flattened level-environment props for the main collection
    # (avp_env_<chunk>_<field> -> value); first occurrence per chunk.
    environment_props: dict = field(default_factory=dict)
    modacous_info: dict = field(default_factory=dict)   # placement -> ModuleAcoustics
    aimod_master: set = field(default_factory=set)      # placements with AIMODMAS
    aimod_slave: dict = field(default_factory=dict)     # placement -> master index
    visible_modules: dict = field(default_factory=dict)   # placement -> list[VisibleModule]
    adjacent_modules: dict = field(default_factory=dict)  # placement -> list[AdjacentModule]
    altlocat_info: dict = field(default_factory=dict)   # placement -> AltLocat
    generator_altlocs: dict = field(default_factory=dict)  # gen name -> AltLocat
    particle_generators: list = field(default_factory=list)  # list[ParticleGenerator]
    decals: list = field(default_factory=list)              # list[Decal] (AVPDECAL)
    # PLACHIER group index (into placed) -> HierarchyExtra: sequences,
    # first INDSOUND and AVPSTRAT strategy of that hierarchy.
    hier_extras: dict = field(default_factory=dict)         # int -> HierarchyExtra
    # Sound name -> ALTLOCAT extra data (SOUNDEXD > SOUNDNAM), first wins.
    sound_extras: dict = field(default_factory=dict)        # str -> AltLocat|None
    # File version from RIFVERIN (first occurrence) and all RIFCHILD
    # external-graphics references (GAMEMODE children).
    rif_version: object = None                              # int | None
    rif_children: list = field(default_factory=list)        # list[RifChild]
    # Virtual objects (SPECLOBJ > VIOBJECT) with their strategies.
    virtual_objects: list = field(default_factory=list)  # list[VirtualObject]
    # Multi-map, one entry per unique shape_id, each holding every
    # ObjHead that references it. All placements are preserved.
    id_to_objs: dict = field(default_factory=dict)      # int -> list[ObjHead]
    obj_by_tag: dict = field(default_factory=dict)      # str -> ObjHead
    all_obj_headers: list = field(default_factory=list) # list[ObjHead]
    dummies: list = field(default_factory=list)
    placed: list = field(default_factory=list)
    placed_positions: dict = field(default_factory=dict)
    n_plach_hit: int = 0
    avpgener_list: list = field(default_factory=list)
    # Generator name -> GenExSet (AVPGENEX extras, matched by AVPGENNM).
    generator_extras: dict = field(default_factory=dict)
    sound_list: list = field(default_factory=list)
    pstart_list: list = field(default_factory=list)
    camorign_list: list = field(default_factory=list)
    path_list: list = field(default_factory=list)
    # Alien navigation volumes, one entry per module that has them.
    # Parsed during the scan so Stage 3 and the log summary share one
    # parse (see parsers/waypoints.py).
    waypoint_groups: list = field(default_factory=list)  # list[ModuleWaypointGroup]
    # Morph targets (SHPMORPH > SUBSHAPE), one entry per shape that has
    # them. Parsed during the scan; Stage 1d imports them only when the
    # operator's "Import Morph" option is on.
    morph_groups: list = field(default_factory=list)     # list[MorphGroup]
    # Fragment system: FRAGTYPE types from the environment data, the
    # parsed SHPFRAGS of each shape that carries one (shape index ->
    # ShpFrags), the FRGTYPSC resolution against the runtime name
    # registry, and the type -> parent shapes map (via SHPFRGTP).
    frag_types: list = field(default_factory=list)       # list[FragType]
    shape_frags: dict = field(default_factory=dict)      # int -> ShpFrags
    frag_resolutions: list = field(default_factory=list) # list[FragTypeResolution]
    frag_type_parents: dict = field(default_factory=dict)  # str -> list[int]
    lightset_list: list = field(default_factory=list)
    # Per LIGHTSET group: its LTSETHDR light-set name ("" if absent).
    lightset_names: list = field(default_factory=list)    # list[str]
    # Level track system (doors / lifts / rotating fans / platforms).
    # Raw payloads as returned by find_all_chunks; parsing lives in
    # parsers/level_track.py (chunk id is OBJTRAK2, no "C").
    objtrak_list: list = field(default_factory=list)
    # Placement index -> (OBJTRAK2 payload | None, tuple[TrackSound, ...]):
    # the track bound to that placement and its TRAKSOUN sounds.
    # objtrak_list is kept for the baker's document-order iteration.
    track_info: dict = field(default_factory=dict)        # int -> tuple
    # Character skeleton + animation. char_bones is a flat list in DFS
    # pre-order (parent before child); each bone carries parent_name
    # and its own ObjAllSequences. char_bones_by_name is a lowercased
    # lookup used by Stage 1c to parent meshes. char_anims is a flat
    # list of every ObjAllSequences seen (one per animated bone), used
    # by Stage 4b for NLA baking.
    char_root_name: str = ""
    char_bones: list = field(default_factory=list)         # list[CharBone]
    char_anims: list = field(default_factory=list)         # list[ObjAllSequences]
    char_bones_by_name: dict = field(default_factory=dict) # str -> CharBone


class RifScanner:
    """Walk a decoded RIF buffer and collect every structure the importer needs."""

    def __init__(self, *, diagnostics_mode: bool = False,
                 apply_matchimg: bool = True,
                 use_clrlookp: bool = True,
                 import_materials: bool = True,
                 fallback_level_name: str | None = None):
        self.diagnostics_mode = diagnostics_mode
        self.apply_matchimg = apply_matchimg
        self.use_clrlookp = use_clrlookp
        self.import_materials = import_materials
        # Used only when the file has no resolvable level RIFFNAME at
        # all (some shape RIFs and hud RIFs omit it). Callers pass the
        # file's basename so the log / level_hint stay meaningful.
        self.fallback_level_name = fallback_level_name
        # Diagnostics: disable resync so unexpected separators surface.
        self._resync_max = 0 if diagnostics_mode else 64

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def scan(self, decoded: bytes) -> ScanResult:
        """Run every per-section scanner in order and return the ScanResult."""
        scan = ScanResult()
        rm = self._resync_max
        self._scan_header(decoded, scan, rm)
        self._scan_shapes(decoded, scan, rm)
        self._scan_markers(decoded, scan, rm)
        self._scan_specials(decoded, scan, rm)
        self._scan_waypoints(decoded, scan, rm)
        self._scan_morph(decoded, scan, rm)
        self._scan_fragments(decoded, scan, rm)
        self._scan_tracks(decoded, scan, rm)
        self._scan_char_hierarchy(decoded, scan, rm)
        self._log_scan_summary(scan)
        return scan

    # ------------------------------------------------------------------
    # Per-section scanners
    # ------------------------------------------------------------------

    def _scan_header(self, decoded, scan, resync_max):
        """Read RIFFNAME, ENVSDSCL, BMPNAMES, MATCHIMG and CLRLOOKP."""
        level = _find_level_name(decoded, resync_max)
        if level is not None:
            scan.level_name = level
            # The game derives object ids from this name, so it is kept as
            # written, and only when the file really has one.
            scan.environment_props["avp_env_level_name"] = level
            log.info(f"Level: {level}")
        elif self.fallback_level_name:
            scan.level_name = self.fallback_level_name
            log.info(f"Level: {scan.level_name} "
                     f"(fallback - no level RIFFNAME in file)")
        else:
            log.info(f"Level: {scan.level_name} "
                     f"(no level RIFFNAME; keeping default)")

        # A level may carry its own scale. The game multiplies the global
        # scale by it (Projload.cpp, set_local_scale), so a level with 0.8 is
        # built 20% smaller than the same geometry without the chunk. A
        # malformed value never stops an import: the level is loaded at 1.0
        # and the reason is logged.
        scales = find_all_chunks(decoded, Chunk.ENVSDSCL, max_depth=8,
                                 resync_max=resync_max)
        if len(scales) > 1:
            log.warning(f"ENVSDSCL: {len(scales)} chunks found - "
                        f"using the first")
        if scales:
            if len(scales[0]) < 8:
                log.warning("ENVSDSCL: payload shorter than 8 bytes - "
                            "level scale ignored")
            else:
                value = struct.unpack_from("<d", scales[0])[0]
                if not math.isfinite(value) or not 0 < value <= 1000:
                    log.warning(f"ENVSDSCL: {value!r} outside 0 < s <= 1000 - "
                                f"level scale ignored")
                else:
                    scan.environment_scale = value
                    if value != 1.0:
                        log.info(f"ENVSDSCL: level scale {value:g}")

        all_bmp = find_all_chunks(decoded, Chunk.BMPNAMES, max_depth=8,
                                  resync_max=resync_max)
        for bd in all_bmp:
            scan.bmp_names.update(parse_bitmap_list(bd))
        log.info(f"BMPNAMES: {len(scan.bmp_names)} bitmap(s)")

        if self.apply_matchimg and self.import_materials:
            rules = []
            for mi in find_all_chunks(decoded, Chunk.MATCHIMG, max_depth=8,
                                      resync_max=resync_max):
                p = parse_matchimg(mi)
                if p:
                    rules.extend(p.rules)
            scan.matchimg_index = build_matchimg_index(rules)
            log.info(f"MATCHIMG: {len(rules)} rule(s)")

        if self.use_clrlookp and self.import_materials:
            for cl in find_all_chunks(decoded, Chunk.CLRLOOKP, max_depth=8,
                                      resync_max=resync_max):
                p = parse_clrlookp(cl)
                if p and p.table:
                    scan.clrlookp_table = p.table
                    log.info(f"CLRLOOKP: table of {len(p.table)} colors")
                    break

        for sb in find_all_chunks(decoded, Chunk.SHBMPNAM, max_depth=8,
                                  resync_max=resync_max):
            entry = parse_shbmpnam(sb)
            if entry is not None:
                scan.shmpnam_entries.append(entry)
        if scan.shmpnam_entries:
            log.info(f"SHBMPNAM: {len(scan.shmpnam_entries)} entrie(s)")

    def _scan_shapes(self, decoded, scan, resync_max):
        """Read SHAPES and RBOBJECTS; build the id/tag lookup tables."""
        # Every ObjHead that references a shape_id is appended to
        # id_to_objs[shape_id] - never collapsed. obj_by_tag stays
        # one-to-one; tags are unique in practice (each level shows
        # by_tag == total object count), and the tag fallback is only
        # used for orphan-shape inference.
        scan.shapes = collect_rebshape(decoded, resync_max=resync_max)
        scan.objects = collect_rbobject(decoded, resync_max=resync_max)
        log.info(f"SHAPES: {len(scan.shapes)}, RBOBJECTS: {len(scan.objects)}")

        scan.shape_headers = [
            parse_shphead1(g.head) if g.head else None
            for g in scan.shapes
        ]
        scan.shape_centres = [
            parse_shpcentr(g.centr) if g.centr else None
            for g in scan.shapes
        ]
        scan.shape_pcinfo = [
            parse_shppcinf(g.pcinf) if g.pcinf else None
            for g in scan.shapes
        ]
        scan.shape_textanim = [
            parse_textanim(g.textanim) if g.textanim else None
            for g in scan.shapes
        ]
        scan.shape_mrgdt = [
            parse_shpmrgdt(g.mrgdt) if g.mrgdt else None
            for g in scan.shapes
        ]
        scan.shape_vnrm = [
            parse_shpvnorm(g.vnrm) if g.vnrm else None
            for g in scan.shapes
        ]
        scan.shape_pnrm = [
            parse_shppnorm(g.pnrm) if g.pnrm else None
            for g in scan.shapes
        ]

        for og in scan.objects:
            if og.head is None:
                continue
            oh = parse_objhead1(og.head)
            if oh is None:
                continue
            scan.all_obj_headers.append(oh)
            if (og.avpstrat_strategy == STRAT_NEW_SIMPLE_OBJECT
                    and og.avpstrat_type in PICKUP_IOT_TYPES):
                scan.pickup_types[len(scan.all_obj_headers) - 1] = og.avpstrat_type
            if og.avpstrat is not None:
                _pi = len(scan.all_obj_headers) - 1
                if og.avpstrat_strategy is not None:
                    scan.strategy_ids[_pi] = og.avpstrat_strategy
                parsed_switch = parse_strategy_switch(og.avpstrat)
                if parsed_switch is not None:
                    scan.switch_info[_pi] = parsed_switch
                parsed_placed = parse_strategy_placed(og.avpstrat)
                if parsed_placed is not None:
                    scan.strategy_info[_pi] = parsed_placed
            if og.notes:
                scan.notes[len(scan.all_obj_headers) - 1] = og.notes
            if og.modflags is not None:
                scan.modflags[len(scan.all_obj_headers) - 1] = og.modflags
            if og.plobjlit is not None:
                parsed_lit = parse_plobjlit(og.plobjlit)
                if parsed_lit is not None:
                    scan.plobjlit_info[len(scan.all_obj_headers) - 1] = parsed_lit
            _pi = len(scan.all_obj_headers) - 1
            if og.modacous is not None:
                _mac = parse_modacous(og.modacous)
                if _mac is not None:
                    scan.modacous_info[_pi] = _mac
            if og.aimod_master:
                scan.aimod_master.add(_pi)
            if og.aimod_slave is not None:
                scan.aimod_slave[_pi] = og.aimod_slave
            if og.visible_modules is not None:
                _vis = parse_vmdarray(og.visible_modules)
                if _vis is not None:
                    scan.visible_modules[_pi] = _vis
            if og.adjacent_modules is not None:
                _adj = parse_adjmdlep(og.adjacent_modules)
                if _adj is not None:
                    scan.adjacent_modules[_pi] = _adj
            if og.altlocat is not None:
                _alt = parse_altlocat(og.altlocat)
                if _alt is not None:
                    scan.altlocat_info[_pi] = _alt
            if og.trak is not None or og.traksoun:
                _sounds = tuple(
                    s for s in (parse_traksoun(p) for p in og.traksoun)
                    if s is not None)
                scan.track_info[_pi] = (og.trak, _sounds)
            if oh.shape_id >= 0:
                scan.id_to_objs.setdefault(oh.shape_id, []).append(oh)
            if oh.tag:
                scan.obj_by_tag.setdefault(oh.tag.lower(), oh)

    def _scan_markers(self, decoded, scan, resync_max):
        """Read DUMMYOBJ / PLACHIER groups and PLACHIDT position records."""
        scan.dummies = walk_chunks(decoded,
                                   lambda ids: Chunk.DUMOBJDT in ids,
                                   resync_max=resync_max)
        scan.placed = walk_chunks(decoded,
                                  lambda ids: Chunk.PLACHIDT in ids,
                                  resync_max=resync_max)

        for _gi, p in enumerate(scan.placed):
            dt = p.get(Chunk.PLACHIDT, [])
            if not dt:
                continue
            # Non-position children of the PLACHIER group (sequences,
            # sound, strategy) go to hier_extras keyed by group index.
            _seqs = tuple(
                s for s in (parse_plhisequ(x)
                            for x in p.get(Chunk.PLHISEQU) or [])
                if s is not None)
            _snd = next(
                (s for s in (parse_indsound(x)
                             for x in p.get(Chunk.INDSOUND) or [])
                 if s is not None), None)
            _strat = None
            _strat_id = None
            _strat_payloads = p.get(Chunk.AVPSTRAT) or []
            if _strat_payloads:
                _strat_id, _iot = parse_avpstrat(_strat_payloads[0])
                _strat = parse_strategy_placed(_strat_payloads[0])
                if _strat is None:
                    _strat = parse_strategy_switch(_strat_payloads[0])
            if _seqs or _snd is not None or _strat is not None \
                    or _strat_id is not None:
                scan.hier_extras[_gi] = HierarchyExtra(
                    sequences=_seqs, sound=_snd, strategy=_strat,
                    strategy_id=_strat_id)
            pi = parse_plachidt(dt[0])
            if not pi:
                continue
            rec = {"location": pi.location, "orientation": pi.orientation,
                   "name": pi.name, "id": pi.id,
                   "hierarchy_index": pi.hierarchy_index}
            if pi.name:
                scan.placed_positions[("tag", pi.name.lower())] = rec
            scan.placed_positions[("id", pi.id[0])] = rec
            scan.n_plach_hit += 1
        log.info(f"DUMMYOBJ: {len(scan.dummies)}, PLACHIER: {len(scan.placed)}")
        log.info(f"PLACHIDT: {scan.n_plach_hit} record(s)")

    def _scan_specials(self, decoded, scan, resync_max):
        """Collect AVPGENER / SOUNDOB2 / AVPSTART / CAMORIGN / AVPPATH2
        and virtual objects (VIOBJECT with VOBJPROP + AVPSTRAT)."""
        for so in find_all_chunks(decoded, Chunk.SPECLOBJ, max_depth=8,
                                  resync_max=resync_max):
            sub = parse_chunks(so, quiet=True)
            if sub is None:
                continue
            for cid, cdata in sub:
                if cid == Chunk.AVPGENER:
                    scan.avpgener_list.append(cdata)
                elif cid == Chunk.SOUNDOB2:
                    scan.sound_list.append(cdata)
                elif cid == Chunk.AVPSTART:
                    scan.pstart_list.append(cdata)
                elif cid == Chunk.CAMORIGN:
                    scan.camorign_list.append(cdata)
                elif cid == Chunk.AVPPATH2:
                    scan.path_list.append(cdata)
                elif cid == Chunk.VIOBJECT:
                    vo = self._parse_virtual_object(cdata)
                    if vo is not None:
                        scan.virtual_objects.append(vo)
                elif cid == Chunk.PARGENER:
                    pg = self._parse_particle_generator(cdata)
                    if pg is not None:
                        scan.particle_generators.append(pg)
                elif cid == Chunk.AVPDECAL:
                    parsed_decals = parse_avpdecal(cdata)
                    if parsed_decals:
                        scan.decals.extend(parsed_decals)
                elif cid == Chunk.SOUNDEXD:
                    sx_name = None
                    sx_alt = None
                    for scid, scdata in parse_chunks(cdata, quiet=True) or []:
                        if scid == Chunk.SOUNDNAM:
                            sx_name = parse_soundnam(scdata)
                        elif scid == Chunk.ALTLOCAT:
                            sx_alt = parse_altlocat(scdata)
                    if sx_name and sx_name not in scan.sound_extras:
                        scan.sound_extras[sx_name] = sx_alt
                elif cid == Chunk.AVPGENEX:
                    gname, settings = parse_avpgenex(cdata)
                    if gname and settings is not None \
                            and gname not in scan.generator_extras:
                        scan.generator_extras[gname] = settings
                    if gname:
                        galt = parse_avpgenex_altlocat(cdata)
                        if galt is not None \
                                and gname not in scan.generator_altlocs:
                            scan.generator_altlocs[gname] = galt

        log.info(f"AVPGENER: {len(scan.avpgener_list)}, "
                 f"SOUNDOB2: {len(scan.sound_list)}")
        log.info(f"AVPSTART: {len(scan.pstart_list)}, "
                 f"CAMORIGN: {len(scan.camorign_list)}, "
                 f"AVPPATH2: {len(scan.path_list)}, "
                 f"VIOBJECT: {len(scan.virtual_objects)}")
        self._collect_environment_props(decoded, scan, resync_max)

    def _collect_environment_props(self, decoded, scan, resync_max):
        """Flatten the level-environment singletons (first occurrence
        per chunk) into ``scan.environment_props`` with keys
        ``avp_env_<chunk>_<field>`` for the main collection."""
        props = scan.environment_props

        def first(cid):
            found = find_all_chunks(decoded, cid, max_depth=8,
                                    resync_max=resync_max)
            return found[0] if found else None

        payload = first(Chunk.AMBIENCE)
        if payload is not None:
            v = parse_ambience(payload)
            if v is not None:
                props["avp_env_ambience_value"] = v
        payload = first(Chunk.SOUNDDIR)
        if payload is not None:
            props["avp_env_sounddir_directory"] = parse_sounddir(payload)
        payload = first(Chunk.LTSETHDR)
        if payload is not None:
            _ls_name = parse_ltsethdr(payload)
            if _ls_name:
                props["avp_env_lightset_name"] = _ls_name
        payload = first(Chunk.AVPENVIR)
        if payload is not None:
            e = parse_avpenvir(payload)
            if e is not None:
                props["avp_env_avpenvir_data_size"] = e.data_size
                props["avp_env_avpenvir_sky_red"] = e.sky_red
                props["avp_env_avpenvir_sky_green"] = e.sky_green
                props["avp_env_avpenvir_sky_blue"] = e.sky_blue
                props["avp_env_avpenvir_predator_pistol"] = e.predator_pistol
                props["avp_env_avpenvir_predator_plasmacaster"] = e.predator_plasmacaster
                props["avp_env_avpenvir_predator_disc"] = e.predator_disc
                props["avp_env_avpenvir_predator_medicomp"] = e.predator_medicomp
                props["avp_env_avpenvir_predator_grappling_hook"] = e.predator_grappling_hook
                props["avp_env_avpenvir_predator_num_spears"] = e.predator_num_spears
                props["avp_env_avpenvir_marine_jetpack"] = e.marine_jetpack
                props["avp_env_avpenvir_stars_in_sky"] = e.stars_in_sky
                props["avp_env_avpenvir_spare_bits"] = e.spare_bits
        payload = first(Chunk.GLOGENDC)
        if payload is not None:
            g = parse_glogendc(payload)
            if g is not None:
                props["avp_env_glogendc_enemy_generated"] = g.enemy_generated
                props["avp_env_glogendc_max_npcs"] = g.max_npcs
                props["avp_env_glogendc_npcs_per_minute"] = g.npcs_per_minute
                props["avp_env_glogendc_npc_acceleration"] = g.npc_acceleration
                props["avp_env_glogendc_hive_state_change_time"] = g.hive_state_change_time
                props["avp_env_glogendc_spare1"] = g.spare1
                props["avp_env_glogendc_spare2"] = g.spare2
        payload = first(Chunk.ENVACOUS)
        if payload is not None:
            a = parse_envacous(payload)
            if a is not None:
                props["avp_env_envacous_env_index"] = a.env_index
                props["avp_env_envacous_reverb"] = a.reverb
                props["avp_env_envacous_spare"] = a.spare
        payload = first(Chunk.RANTEXID)
        if payload is not None:
            r = parse_rantexid(payload)
            if r is not None:
                props["avp_env_rantexid_name"] = r.name
                props["avp_env_rantexid_types"] = tuple(r.types)
                props["avp_env_rantexid_spare1"] = r.spare1
                props["avp_env_rantexid_spare2"] = r.spare2
        payload = first(Chunk.ENVPALET)
        if payload is not None:
            p = parse_envpalet(payload)
            if p is not None:
                props["avp_env_envpalet_width"] = p.width
                props["avp_env_envpalet_flags"] = p.flags
        payload = first(Chunk.ENVTXLIT)
        if payload is not None:
            t = parse_envtxlit(payload)
            if t is not None:
                props["avp_env_envtxlit_width"] = t.width
                props["avp_env_envtxlit_num_levels"] = t.num_levels
                props["avp_env_envtxlit_flags"] = t.flags
                if t.filename is not None:
                    props["avp_env_envtxlit_filename"] = t.filename
        payload = first(Chunk.TLTCONFG)
        if payload is not None:
            t = parse_tltconfg(payload)
            if t is not None:
                props["avp_env_tltconfg_num_shades_white"] = t.num_shades_white
                props["avp_env_tltconfg_table_size"] = t.table_size
                props["avp_env_tltconfg_flags"] = t.flags
                props["avp_env_tltconfg_palette_size"] = t.palette_size
                props["avp_env_tltconfg_srcrifname"] = t.srcrifname
                props["avp_env_tltconfg_block_count"] = t.block_count
                if t.blocks:
                    _flat: list[float] = []
                    for _b in t.blocks:
                        _flat.extend(_b)
                    props["avp_env_tltconfg_blocks"] = tuple(_flat)
        payload = first(Chunk.GMODHEAD)
        if payload is not None:
            h = parse_gmodhead(payload)
            if h is not None:
                props["avp_env_gmodhead_flags"] = h.flags
                props["avp_env_gmodhead_version"] = h.version_num
                props["avp_env_gmodhead_mode"] = h.mode_identifier
                props["avp_env_gmodhead_rif_files"] = ",".join(h.rif_files)
                props["avp_env_gmodhead_rif_file_count"] = len(h.rif_files)
        payload = first(Chunk.SETPALST)
        if payload is not None:
            s = parse_setpalst(payload)
            if s is not None:
                props["avp_env_setpalst_version"] = s.version_num
                props["avp_env_setpalst_flags"] = s.flags
                props["avp_env_setpalst_rifname"] = s.rifname
                props["avp_env_setpalst_palette_count"] = s.palette_count
                for _i, _e in enumerate(s.entries):
                    props[f"avp_env_setpalst_{_i}_name"] = _e.name
                    props[f"avp_env_setpalst_{_i}_size"] = _e.size
                    props[f"avp_env_setpalst_{_i}_flags"] = _e.flags
                    props[f"avp_env_setpalst_{_i}_startpos"] = _e.startpos
        payload = first(Chunk.RIFVERIN)
        if payload is not None:
            scan.rif_version = parse_rifverin(payload)
            if scan.rif_version is not None:
                props["avp_rif_version"] = scan.rif_version
        for rc_payload in find_all_chunks(decoded, Chunk.RIFCHILD,
                                          max_depth=8,
                                          resync_max=resync_max):
            rc = parse_rifchild(rc_payload)
            if rc is not None:
                scan.rif_children.append(rc)
        if scan.rif_children:
            log.info(f"RIFCHILD: {len(scan.rif_children)} entrie(s)")
        if props:
            log.info(f"Environment props: {len(props)} key(s)")

    @staticmethod
    def _parse_particle_generator(payload: bytes) -> ParticleGenerator | None:
        """One PARGENER payload: PARGENDA (required) + optional
        INDSOUND and ALTLOCAT children."""
        children = parse_chunks(payload, quiet=True)
        if children is None:
            return None
        data = None
        sound = None
        altloc = None
        for cid, cdata in children:
            if cid == Chunk.PARGENDA:
                data = parse_pargendata(cdata)
            elif cid == Chunk.INDSOUND:
                sound = parse_indsound(cdata)
            elif cid == Chunk.ALTLOCAT:
                altloc = parse_altlocat(cdata)
        if data is None:
            return None
        return ParticleGenerator(data=data, sound=sound, altloc=altloc)

    @staticmethod
    def _parse_virtual_object(payload: bytes) -> VirtualObject | None:
        """One VIOBJECT payload: VOBJPROP + optional AVPSTRAT.

        Mirrors DealWithExternalObjectStategies: a virtual object
        without VOBJPROP is skipped; the strategy is parsed when it
        is a switch/death-volume strategy (others keep only the id
        for the future VIOBJECT task).
        """
        children = parse_chunks(payload, quiet=True)
        if children is None:
            return None
        props = None
        strategy_type = None
        strategy = None
        for cid, cdata in children:
            if cid == Chunk.VOBJPROP:
                props = parse_vobjprop(cdata)
            elif cid == Chunk.AVPSTRAT:
                strategy_type, _iot = parse_avpstrat(cdata)
                strategy = parse_strategy_switch(cdata)
        if props is None:
            return None
        return VirtualObject(props=props, strategy_type=strategy_type,
                             strategy=strategy)

    def _scan_waypoints(self, decoded, scan, resync_max):
        """Collect the Alien WAYPOINT chunk of every AI module.

        WAYPOINT sits inside a module's MODULEDT chunk, one level below
        the RBOBJECT that carries the module's OBJHEAD1, so the module
        identity is carried down the recursion: the walk stops at the
        MODULEDT level, where OBJHEAD1 is no longer a sibling.

        Only the volumes the game uses for Alien navigation are kept,
        i.e. everything before WaypointFlag_FirstGroundWaypoint; the
        ground volumes in the same chunk were replaced by AVPPATH2
        patrol paths during development. The payloads are parsed here so
        Stage 3 and the log summary share a single parse.
        """
        n_failed = [0]

        def _payload(chunks: list, cid: str) -> bytes | None:
            """Return the single payload for cid, or None if absent/duplicated."""
            found = [cdata for c, cdata in chunks if c == cid]
            if len(found) != 1:
                return None
            return found[0]

        def _collect(payload: bytes, module_index: int, module_tag: str) -> None:
            """Parse one WAYPOINT payload and keep its Alien volumes."""
            parsed = parse_waypoint(payload)
            if parsed is None:
                n_failed[0] += 1
                return
            alien = split_alien_waypoints(parsed)
            scan.waypoint_groups.append(ModuleWaypointGroup(
                module_index=module_index, module_tag=module_tag,
                alien=alien, n_ground=len(parsed.waypoints) - len(alien),
                n_total=len(parsed.waypoints)))

        def _descend(blob: bytes, cur_idx: int, cur_tag: str, depth: int) -> None:
            if depth > 12:
                return
            chunks = parse_chunks(blob, quiet=True, resync_max=resync_max)
            if chunks is None:
                return
            ids = {c[0] for c in chunks}
            if Chunk.WAYPOINT in ids:
                # Landed on the MODULEDT payload: OBJHEAD1 is not a
                # sibling here, so the module identity collected above
                # is the only way to label these volumes.
                payload = _payload(chunks, Chunk.WAYPOINT)
                if payload:
                    _collect(payload, cur_idx, cur_tag)
                return
            if Chunk.OBJHEAD1 in ids:
                # Landed on the RBOBJECT: read the module identity and
                # descend into its MODULEDT child for the WAYPOINT.
                head = _payload(chunks, Chunk.OBJHEAD1)
                oh = parse_objhead1(head) if head else None
                idx, tag = (oh.index_num, oh.tag) if oh else (-1, "")
                for cid, cdata in chunks:
                    if cid == Chunk.MODULEDT:
                        _descend(cdata, idx, tag, depth + 1)
                return
            for _, cdata in chunks:
                _descend(cdata, cur_idx, cur_tag, depth + 1)

        _descend(decoded, -1, "", 0)

        n_modules = len(scan.waypoint_groups)
        n_alien = sum(len(g.alien) for g in scan.waypoint_groups)
        n_ground = sum(g.n_ground for g in scan.waypoint_groups)
        log.info(f"WAYPOINT: {n_modules} module(s) with AI navigation data, "
                 f"{n_alien} Alien volume(s)")
        if n_ground or n_failed[0]:
            log.info(f"  skipped: {n_ground} ground volume(s)"
                     + (f", {n_failed[0]} unparsable chunk(s)"
                        if n_failed[0] else ""))

    def _scan_morph(self, decoded, scan, resync_max):
        """Collect the morph targets (SHPMORPH > SUBSHAPE) of every shape.

        SHPMORPH is a sibling of SHPHEAD1 inside the same REBSHAPE, so
        walk_chunks groups the shape and its morph data together. The
        payloads are parsed here; Stage 1d creates the meshes only when
        the operator asks for them.
        """
        groups = walk_chunks(decoded,
                             lambda ids: Chunk.SHPMORPH in ids,
                             resync_max=resync_max)
        for grp in groups:
            head = (grp.get(Chunk.SHPHEAD1) or [None])[0]
            shp = parse_shphead1(head) if head else None
            tag = shp.tag if shp else ""
            shape_id = shp.file_id_num if shp else -1
            for morph_payload in grp.get(Chunk.SHPMORPH, []):
                subs = parse_shpmorph(morph_payload)
                if subs:
                    frames = None
                    for _cid, _cdata in parse_chunks(
                            morph_payload, quiet=True) or []:
                        if _cid == Chunk.FRMMORPH:
                            frames = parse_frmmorph(_cdata)
                            break
                    scan.morph_groups.append(MorphGroup(
                        parent_tag=tag, parent_shape_id=shape_id,
                        subs=subs, frames=frames))
        if scan.morph_groups:
            n_subs = sum(len(g.subs) for g in scan.morph_groups)
            log.info(f"MORPH: {n_subs} target(s) in "
                     f"{len(scan.morph_groups)} shape(s)")

    def _scan_fragments(self, decoded, scan, resync_max):
        """Collect FRAGTYPE types and per-shape SHPFRAGS; resolve refs.

        The game reads FRAGTYPE chunks from the environment data and
        resolves each FRGTYPSC name against the runtime shape registry
        (Projload.cpp:2770-2774, chnkload.cpp:101-135). Resolution
        happens here so later stages consume plain shape indices.
        """
        for payload in find_all_chunks(decoded, Chunk.FRAGTYPE,
                                       max_depth=8, resync_max=resync_max):
            parsed = parse_fragtype(payload)
            if parsed is not None:
                scan.frag_types.append(parsed)

        for idx, g in enumerate(scan.shapes):
            if g.frags is not None:
                parsed = parse_shpfrags(g.frags)
                if parsed is not None:
                    scan.shape_frags[idx] = parsed

        registry = build_name_registry(scan.shapes, scan.shape_headers,
                                       scan.id_to_objs)
        scan.frag_resolutions = resolve_frag_types(scan.frag_types, registry)
        scan.frag_type_parents = build_frag_type_parents(scan.shape_frags)

        n_refs = sum(len(r.refs) for r in scan.frag_resolutions)
        n_unresolved = sum(len(r.unresolved) for r in scan.frag_resolutions)
        n_typed = sum(1 for sf in scan.shape_frags.values() if sf.frag_type_name)
        n_inline_subs = sum(len(sf.subshapes) for sf in scan.shape_frags.values())
        log.info(f"FRAG: {len(scan.frag_types)} type(s), {n_refs} resolved ref(s), "
                 f"{n_unresolved} unresolved; {len(scan.shape_frags)} shape(s) "
                 f"with SHPFRAGS ({n_typed} typed, {n_inline_subs} inline subshape(s))")

    def _scan_tracks(self, decoded, scan, resync_max):
        """Collect LIGHTSET and OBJTRAK2 chunk payloads."""
        # OBJTRAK2 is the level-track system (doors, rotators, lifts,
        # moving platforms), completely separate from character
        # animation. The payload is parsed later in
        # parsers/level_track.py.
        scan.lightset_list = find_all_chunks(decoded, Chunk.LIGHTSET,
                                             max_depth=8,
                                             resync_max=resync_max)
        scan.lightset_names = []
        for _ls in scan.lightset_list:
            _nm = ""
            for _cid, _cdata in parse_chunks(_ls, quiet=True) or []:
                if _cid == Chunk.LTSETHDR:
                    _nm = parse_ltsethdr(_cdata)
                    break
            scan.lightset_names.append(_nm)
        log.info(f"LIGHTSET: {len(scan.lightset_list)}")
        scan.objtrak_list = find_all_chunks(decoded, Chunk.OBJTRAK2,
                                            max_depth=8,
                                            resync_max=resync_max)
        log.info(f"OBJTRAK2: {len(scan.objtrak_list)}")

    def _scan_char_hierarchy(self, decoded, scan, resync_max):
        """Walk the OBJCHIER tree; collect bones, anims and root name."""
        # The whole skeleton lives inside the REBINFF2 wrapper, so
        # descend one level and hand the payload to the recursive
        # walker. Wrapper OBJCHIER nodes without their own OBJHIERD are
        # transparent - the walker handles that internally. Returns
        # silently on level RIFs, which have no OBJCHIER at all.
        top = parse_chunks(decoded, quiet=True, resync_max=resync_max)
        if top is None:
            return
        tree_payload = None
        for cid, cdata in top:
            if cid in ("REBINFF2", "REBCRIF1"):
                tree_payload = cdata
                break
        if tree_payload is None:
            tree_payload = decoded

        bones, anims = parse_objchier_tree(tree_payload)
        if not bones:
            return

        scan.char_bones = bones
        scan.char_anims = anims
        scan.char_bones_by_name = {b.name.lower(): b for b in bones}

        name_payloads = find_all_chunks(decoded, Chunk.OBHIERNM,
                                        max_depth=12, resync_max=resync_max)
        if name_payloads:
            scan.char_root_name = name_payloads[0].split(b'\x00')[0].decode(
                'ascii', errors='replace')

        log.info(f"CHAR: bones={len(bones)}, anims={len(anims)}, "
                 f"root={scan.char_root_name!r}")

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def _log_scan_summary(self, scan):
        """Emit a short human-readable summary of what was collected."""
        log.info("")
        log.info("--- Scan summary ---")
        log.info(f"  Level:     {scan.level_name}")
        log.info(f"  Shapes:    {len(scan.shapes)}")
        n_unique_ids = len(scan.id_to_objs)
        log.info(f"  Objects:   {len(scan.objects)}  "
                 f"(unique_shape_ids={n_unique_ids}, by_tag={len(scan.obj_by_tag)})")
        log.info(f"  Dummies:   {len(scan.dummies)}")
        log.info(f"  Placed:    {len(scan.placed)}  "
                 f"(records={scan.n_plach_hit})")
        log.info(f"  Bitmaps:   {len(scan.bmp_names)}")
        if scan.objtrak_list:
            log.info(f"  Tracks:    {len(scan.objtrak_list)} OBJTRAK2")
        if scan.waypoint_groups:
            n_vol = sum(len(g.alien) for g in scan.waypoint_groups)
            log.info(f"  Waypoints: {n_vol} Alien volume(s) in "
                     f"{len(scan.waypoint_groups)} module(s)")
        if scan.morph_groups:
            n_sub = sum(len(g.subs) for g in scan.morph_groups)
            log.info(f"  Morph:     {n_sub} target(s) in "
                     f"{len(scan.morph_groups)} shape(s)")
        if scan.frag_types or scan.shape_frags:
            n_refs = sum(len(r.refs) for r in scan.frag_resolutions)
            n_unresolved = sum(len(r.unresolved) for r in scan.frag_resolutions)
            n_typed = sum(1 for sf in scan.shape_frags.values() if sf.frag_type_name)
            n_inline_subs = sum(len(sf.subshapes)
                                for sf in scan.shape_frags.values())
            log.info(f"  Frag:      {len(scan.frag_types)} type(s), "
                     f"{n_refs} resolved / {n_unresolved} unresolved ref(s); "
                     f"{n_typed} typed shape(s), {n_inline_subs} inline subshape(s)")
        if scan.switch_info or scan.virtual_objects:
            n_sw_virtual = sum(1 for v in scan.virtual_objects
                               if v.strategy is not None)
            log.info(f"  Switches:  {len(scan.switch_info)} placed, "
                     f"{len(scan.virtual_objects)} virtual "
                     f"({n_sw_virtual} switch/death)")
        if scan.char_bones:
            log.info(f"  Char:      bones={len(scan.char_bones)}  "
                     f"anim_sets={len(scan.char_anims)}  "
                     f"root={scan.char_root_name!r}")
        log.info("")
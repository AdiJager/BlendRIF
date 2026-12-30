# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Stage 2 (lights) and Stage 3 (marker empties / path curves).

Both stages take frozen dataclass configs rather than an operator
instance, so they are unit-testable without a mock operator and their
dependencies on operator state are visible in the signature.
"""

from __future__ import annotations

from dataclasses import dataclass

from .utils import log
from .empties import (
    create_lights_from_lightset, create_dummy_empties,
    create_placed_hierarchy_empties, create_avpgener_empties,
    create_sound_empties, create_avpstart_empties,
    create_camorign_empties, create_path_curves, create_waypoint_objects,
    create_virtual_switch_objects, create_objective_objects,
    create_altloc_objects, create_particle_generator_empties,
    OBJECTIVE_TYPES,
)
from .decals import create_decal_quads, decal_material
from .parsers.strategies import DeathVolume


@dataclass(frozen=True)
class StageLightsConfig:
    """Operator-derived toggles consumed by Stage 2."""
    import_lights: bool
    scale: float


@dataclass(frozen=True)
class StageVirtualConfig:
    """Operator-derived toggles consumed by Stage 3b (virtual objects)."""
    import_switches: bool
    import_kill_zones: bool
    import_objectives: bool
    import_alt_locations: bool
    import_particle_generators: bool
    import_avpgener: bool
    scale: float


@dataclass(frozen=True)
class StageMarkersConfig:
    """Operator-derived toggles consumed by Stage 3."""
    import_dummy: bool
    import_placed_hier: bool
    import_avpgener: bool
    import_soundob2: bool
    import_avpstart: bool
    import_camorign: bool
    import_paths: bool
    import_waypoints: bool
    scale: float


def run_stage_lights(cfg: StageLightsConfig, scan, counters, base, cols):
    """Create one Blender light per STDLIGHT record."""
    if not (cfg.import_lights and scan.lightset_list):
        return
    log.info("")
    log.info("--- Stage 2: Lights ---")
    n = 0
    for ls in scan.lightset_list:
        n += create_lights_from_lightset(ls, base, cfg.scale,
                                         cols["lights"])
    counters.lights = n
    log.info(f"Created {n} light(s)")


def run_stage_markers(cfg: StageMarkersConfig, scan, counters, base, cols):
    """Create empties / curves for every enabled marker category."""
    log.info("")
    log.info("--- Stage 3: Markers ---")
    if cfg.import_dummy and scan.dummies:
        counters.dum = create_dummy_empties(
            scan.dummies, base, cfg.scale, cols["dummies"])
        log.info(f"  DUMMYOBJ: {counters.dum}")
    if cfg.import_placed_hier and scan.placed:
        counters.ph = create_placed_hierarchy_empties(
            scan.placed, base, cfg.scale, cols["hierarchies"],
            extras=getattr(scan, "hier_extras", None))
        log.info(f"  PLACHIER: {counters.ph}")
    if cfg.import_avpgener and scan.avpgener_list:
        counters.gen = create_avpgener_empties(
            scan.avpgener_list, base, cfg.scale, cols["generators"],
            extras=scan.generator_extras)
        log.info(f"  AVPGENER: {counters.gen}")
    if cfg.import_soundob2 and scan.sound_list:
        counters.snd = create_sound_empties(
            scan.sound_list, base, cfg.scale, cols["sounds"],
            extras=getattr(scan, "sound_extras", None))
        log.info(f"  SOUNDOB2: {counters.snd}")
    if cfg.import_avpstart and scan.pstart_list:
        counters.ps = create_avpstart_empties(
            scan.pstart_list, base, cfg.scale, cols["player_starts"])
        log.info(f"  AVPSTART: {counters.ps}")
    if cfg.import_camorign and scan.camorign_list:
        counters.cam = create_camorign_empties(
            scan.camorign_list, base, cfg.scale, cols["camera_origins"])
        log.info(f"  CAMORIGN: {counters.cam}")
    if cfg.import_paths and scan.path_list:
        # Patrol paths are lists of AI modules: the curve is drawn through
        # each module's OBJHEAD1 position, not through the point records.
        obj_by_index = {oh.index_num: oh for oh in scan.all_obj_headers}
        counters.path = create_path_curves(
            scan.path_list, base, cfg.scale, cols["paths"], obj_by_index)
        log.info(f"  AVPPATH2: {counters.path}")
    if cfg.import_waypoints and scan.waypoint_groups:
        counters.waypoints = create_waypoint_objects(
            scan.waypoint_groups, base, cfg.scale, cols["waypoints"])
        n_mod = sum(1 for g in scan.waypoint_groups if g.alien)
        log.info(f"  WAYPOINT: {counters.waypoints} Alien volume(s) "
                 f"in {n_mod} module(s)")


def run_stage_virtual(cfg: StageVirtualConfig, scan, counters, base, cols):
    """Create switch/kill-zone objects from virtual objects (Stage 3b).

    Parses are toggle-independent (scan already resolved them); the
    toggles only gate object creation. Skipped counts are recorded
    for the summary when an option is off.
    """
    switches = [v for v in scan.virtual_objects
                if v.strategy is not None
                and not isinstance(v.strategy, DeathVolume)
                and not isinstance(v.strategy, OBJECTIVE_TYPES)]
    killzones = [v for v in scan.virtual_objects
                 if isinstance(v.strategy, DeathVolume)]
    objectives = [v for v in scan.virtual_objects
                  if isinstance(v.strategy, OBJECTIVE_TYPES)]
    n_altlocs = (sum(len(a.locations) for a in scan.altlocat_info.values())
                 + sum(len(a.locations)
                       for a in scan.generator_altlocs.values())
                 + sum(len(a.locations) for a in getattr(
                     scan, "sound_extras", {}).values() if a is not None))
    if not switches and not killzones and not objectives and not n_altlocs \
            and not scan.particle_generators:
        return
    log.info("")
    log.info("--- Stage 3b: Virtual Switches / Kill Zones / Objectives ---")
    if not cfg.import_switches:
        counters.sw_skipped += len(switches)
    if not cfg.import_kill_zones:
        counters.kill_skipped += len(killzones)
    if not cfg.import_objectives:
        counters.obj_skipped += len(objectives)
    if not cfg.import_alt_locations:
        counters.altloc_skipped += n_altlocs
    if not cfg.import_particle_generators:
        counters.pargen_skipped += len(scan.particle_generators)
    if (cfg.import_switches and switches) or (cfg.import_kill_zones and killzones):
        n_sw, n_kill = create_virtual_switch_objects(
            scan.virtual_objects, base, cfg.scale,
            cols.get("switches") if cfg.import_switches else None,
            cols.get("kill_zones") if cfg.import_kill_zones else None)
        counters.sw_virtual += n_sw
        counters.kill_virtual += n_kill
        log.info(f"  Virtual switches: {n_sw}, kill zones: {n_kill}")
    if cfg.import_objectives and objectives and cols.get("objectives") is not None:
        counters.obj_virtual += create_objective_objects(
            scan.virtual_objects, base, cfg.scale, cols["objectives"])
        log.info(f"  Virtual objectives: {counters.obj_virtual}")
    if cfg.import_alt_locations and n_altlocs and cols.get("alt_locations") is not None:
        counters.altloc += create_altloc_objects(
            scan, base, cfg.scale, cols["alt_locations"])
        log.info(f"  Alt locations: {counters.altloc}")
    if counters.altloc_skipped:
        log.info(f"  Alt locations skipped (option off): {counters.altloc_skipped}")
    if cfg.import_particle_generators and scan.particle_generators:
        counters.pargen += create_particle_generator_empties(
            scan.particle_generators, base, cfg.scale, cols["generators"])
        log.info(f"  Particle generators: {counters.pargen}")
    if counters.pargen_skipped:
        log.info(f"  Particle generators skipped (option off): "
                 f"{counters.pargen_skipped}")
    if counters.sw_skipped:
        log.info(f"  Switches skipped (option off): {counters.sw_skipped}")
    if counters.kill_skipped:
        log.info(f"  Kill zones skipped (option off): {counters.kill_skipped}")
    if counters.obj_skipped:
        log.info(f"  Objectives skipped (option off): {counters.obj_skipped}")


@dataclass(frozen=True)
class StageDecalsConfig:
    """Operator-derived toggles consumed by Stage 3c (AVPDECAL quads)."""
    import_decals: bool
    import_materials: bool
    scale: float


def run_stage_decals(cfg: StageDecalsConfig, scan, counters, base, cols,
                     tex_idx, mat_cache):
    """Create textured quad meshes from AVPDECAL records (Stage 3c)."""
    if not scan.decals:
        return
    if not cfg.import_decals:
        counters.decals_skipped += len(scan.decals)
        log.info(f"  Decals skipped (option off): {counters.decals_skipped}")
        return
    decals_col = cols.get("decals")
    if decals_col is None:
        return
    log.info("")
    log.info("--- Stage 3c: Decals (AVPDECAL) ---")
    material = decal_material(tex_idx, mat_cache, cfg.import_materials)
    created, skipped = create_decal_quads(
        scan.decals, base, cfg.scale, decals_col, scan.objects, material)
    counters.decals += created
    counters.decals_skipped += skipped
    log.info(f"  Decals: {created} quad(s)"
             + (f"  [{skipped} skipped]" if skipped else ""))
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Final summary log + Blender report() calls for the import.

Reads counters from ImportStats / ImportCounters and warning state from
ImportContext, formats the multi-line SUMMARY block, and forwards up to
5 warnings to Blender's report system. No side effects beyond logging
and op.report().
"""

from __future__ import annotations

import math

from .config import MAT_ROUGHNESS, MAT_SPECULAR
from .textures import TextureStats
from .utils import log


def report_textures(tex_stats, import_materials: bool) -> None:
    """Log how the bitmaps of this import resolved to texture files.

    Prints the counters kept by textures.TextureStats plus a few examples
    of ambiguous and missing lookups, so a wrong or absent texture can be
    traced without re-running the import in diagnostics mode.
    """
    if not import_materials or not isinstance(tex_stats, TextureStats):
        return
    if tex_stats.lookups == 0:
        log.info("  Textures:             (no bitmap references)")
        return
    pct = 100.0 * tex_stats.exact / tex_stats.lookups
    log.info(f"  Textures:             {tex_stats.lookups} reference(s), "
             f"{tex_stats.exact} by path ({pct:.1f}%), "
             f"{tex_stats.by_name_unique} by unique name, "
             f"{tex_stats.ambiguous} ambiguous, "
             f"{tex_stats.missing} missing")
    for ex in tex_stats.ambiguous_examples:
        log.info(f"    ambiguous: {ex}")
    for ex in tex_stats.missing_examples:
        log.info(f"    missing:   {ex}")


def print_summary(op, scan, state, counters, ctx):
    """Log the final multi-line summary and report warnings / info."""
    stats = state["stats"]
    timings = state["timings"]
    smooth_deg = math.degrees(op.auto_smooth_angle)

    n_placements = len(scan.all_obj_headers)

    log.info("")
    log.info("=" * 70)
    log.info("SUMMARY:")
    log.info(f"  Collection:           {state['cols']['__main__'].name}")
    log.info(f"  Preset:               {op.preset}")
    log.info(f"  Shapes in RIF:        {len(scan.shapes)}")
    log.info(f"  Placements in RIF:    {n_placements}")
    log.info(f"  Objects created:      {stats.ok}")
    log.info(f"    from placements:    {stats.placements_ok}")
    if stats.placements_modules or stats.placements_doors \
            or stats.placements_pickups or stats.placements_shapes \
            or stats.placements_switches or stats.placements_killzones:
        log.info(
            f"      modules={stats.placements_modules} "
            f"doors={stats.placements_doors} "
            f"pickups={stats.placements_pickups} "
            f"switches={stats.placements_switches} "
            f"killzones={stats.placements_killzones} "
            f"shapes={stats.placements_shapes}")
    if stats.frag_resource_ok:
        log.info(f"    fragment resources: {stats.frag_resource_ok}")
    if stats.named_resource_ok:
        log.info(f"    named resources:    {stats.named_resource_ok}")
    log.info(f"  Skipped (no shape):   {stats.skipped_no_shape}")
    log.info(f"  Skipped (no geometry): {stats.skipped_nogeom}")
    log.info(f"  Unnamed unplaced:     {stats.unnamed_skipped} skipped")

    log.info(f"  SHPEXTFL (inline):    {ctx.extfl_inline_count}")
    log.info(f"  PLACHIDT:             {scan.n_plach_hit}")
    log.info(f"  Import Materials:     "
             f"{'ON' if op.import_materials else 'OFF'}")
    report_textures(state.get("tex_stats"), op.import_materials)
    log.info(f"  Backface Culling:     "
             f"{'ON' if op.cull_backfaces else 'OFF'}")
    log.info(f"  Materials:            roughness={MAT_ROUGHNESS}, "
             f"specular={MAT_SPECULAR}")
    log.info(f"  Auto Smooth:          {'ON' if op.auto_smooth else 'OFF'}"
             + (f" ({counters.smooth} meshes, {smooth_deg:.1f} deg)"
                if op.auto_smooth else ""))
    log.info(f"  Lights:               {counters.lights}")
    if op.import_morph:
        log.info(f"  Morph targets:        {counters.morph}"
                 + (f"  [{counters.morph_skipped} skipped: parent not placed]"
                    if counters.morph_skipped else ""))
    if counters.morph_baked:
        log.info(f"  Morphs baked:         {counters.morph_baked} parent(s)")
    if scan.frag_types or counters.frag_inline or counters.frag_inline_skipped:
        n_refs = sum(len(r.refs) for r in scan.frag_resolutions)
        n_unresolved = sum(len(r.unresolved) for r in scan.frag_resolutions)
        log.info(f"  Fragments:            {n_refs} resolved / "
                 f"{n_unresolved} unresolved ref(s), "
                 f"{counters.frag_inline} inline imported"
                 + (f"  [{counters.frag_inline_skipped} inline skipped]"
                    if counters.frag_inline_skipped else ""))
    if scan.switch_info or scan.virtual_objects:
        log.info(f"  Switches:             {stats.placements_switches} placed, "
                 f"{counters.sw_virtual} virtual"
                 + (f"  [{counters.sw_skipped} virtual skipped]"
                    if counters.sw_skipped else ""))
    if counters.kill_virtual or counters.kill_skipped or stats.placements_killzones:
        log.info(f"  KillZones:            {stats.placements_killzones} placed, "
                 f"{counters.kill_virtual} virtual"
                 + (f"  [{counters.kill_skipped} virtual skipped]"
                    if counters.kill_skipped else ""))
    if counters.obj_virtual or counters.obj_skipped:
        log.info(f"  Objectives:           {counters.obj_virtual} virtual"
                 + (f"  [{counters.obj_skipped} skipped]"
                    if counters.obj_skipped else ""))
    if counters.altloc or counters.altloc_skipped:
        log.info(f"  Alt.Locations:        {counters.altloc} empties"
                 + (f"  [{counters.altloc_skipped} skipped]"
                    if counters.altloc_skipped else ""))
    if op.import_waypoints:
        n_ground = sum(g.n_ground for g in scan.waypoint_groups)
        log.info(f"  Waypoints (Alien):    {counters.waypoints} "
                 f"in {len(scan.waypoint_groups)} module(s)"
                 + (f"  [{n_ground} ground volume(s) skipped]"
                    if n_ground else ""))
    if counters.pargen or counters.pargen_skipped:
        log.info(f"  Particle generators:  {counters.pargen}"
                 + (f"  [{counters.pargen_skipped} skipped]"
                    if counters.pargen_skipped else ""))
    if counters.decals or counters.decals_skipped:
        log.info(f"  Decals:             {counters.decals} quads"
                 + (f"  [{counters.decals_skipped} skipped]"
                    if counters.decals_skipped else ""))
    log.info(f"  Markers:              dum={counters.dum}, ph={counters.ph}, "
             f"gen={counters.gen}, snd={counters.snd}, "
             f"ps={counters.ps}, cam={counters.cam}, "
             f"path={counters.path}")
    log.info(f"  Animations (level):   {counters.anims}")
    if counters.hier_bones:
        log.info(f"  Char hierarchy:       {counters.hier_parented}/"
                 f"{counters.hier_bones} bones parented")
    if counters.char_anim_strips:
        log.info(f"  Char animations:      {counters.char_anim_bones} "
                 f"bone(s), {counters.char_anim_strips} NLA strip(s)")

    if timings:
        log.info("")
        log.info("  Timings:")
        for label, dt in timings.items():
            log.info(f"    {label:<18} {dt:6.2f}s")
        total = sum(timings.values())
        log.info(f"    {'total':<18} {total:6.2f}s")

    log.info("")
    log.info(f"  Warnings:             {len(ctx.warnings)}")
    for w in ctx.warnings:
        log.warning(f"    [WARN] {w}")
    log.info("=" * 70)

    for w in ctx.warnings[:5]:
        op.report({'WARNING'}, w)
    if len(ctx.warnings) > 5:
        op.report({'WARNING'},
                  f"... and {len(ctx.warnings) - 5} more warnings")

    op.report({'INFO'},
              f"Objects: {stats.ok}, "
              f"Skipped: no_shape={stats.skipped_no_shape}, "
              f"nogeom={stats.skipped_nogeom}, "
              f"unnamed={stats.unnamed_skipped}")
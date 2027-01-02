# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Mutable counters for the import pipeline.

ImportStats covers the geometry stage; ImportCounters covers markers,
lights, animations, and both character stages (hierarchy + NLA bake).
They are plain dataclasses so stages can mutate them by reference
without the operator having to thread dicts around.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ImportStats:
    """Counters for the geometry stage."""
    ok: int = 0
    placements_ok: int = 0      # placements that produced a mesh
    placements_modules: int = 0  # of those: MODULE-flag placements
    placements_doors: int = 0    # of those: morph-parent placements
    placements_pickups: int = 0  # of those: AVPSTRAT pickup placements
    placements_switches: int = 0  # of those: AVPSTRAT switch placements
    placements_killzones: int = 0  # of those: placed death volumes
    placements_shapes: int = 0   # of those: remaining placements
    frag_resource_ok: int = 0   # FRGTYPSC-referenced unplaced shapes imported
    named_resource_ok: int = 0  # other named unplaced shapes imported
    skipped_no_shape: int = 0   # placement references a missing shape_id
    skipped_nogeom: int = 0     # placement's shape has no usable geometry
    unnamed_skipped: int = 0    # unplaced shapes without a runtime name


@dataclass
class ImportCounters:
    """Counters for markers, lights, animations and character stages."""
    dum: int = 0                # DUMMYOBJ markers
    ph: int = 0                 # PLACHIER markers
    gen: int = 0                # AVPGENER generators
    snd: int = 0                # SOUNDOB2 sound emitters
    ps: int = 0                 # AVPSTART player starts
    cam: int = 0                # CAMORIGN camera origins
    path: int = 0               # AVPPATH2 patrol paths
    waypoints: int = 0          # Alien WAYPOINT navigation volumes
    morph: int = 0              # morph-target meshes imported (Stage 1d)
    morph_skipped: int = 0      # morph targets whose parent is not placed
    morph_baked: int = 0        # parents with baked morph animation (Stage 1d)
    frag_inline: int = 0        # inline SHPFRAGS subshape meshes (Stage 1e)
    frag_inline_skipped: int = 0  # inline subs skipped (off/typed/unplaced)
    sw_virtual: int = 0         # virtual switch objects (Stage 3b)
    kill_virtual: int = 0       # virtual death-volume boxes (Stage 3b)
    sw_skipped: int = 0         # virtual switches skipped (option off)
    kill_skipped: int = 0       # virtual death volumes skipped (option off)
    obj_virtual: int = 0        # virtual message/mission/self-destruct (3b)
    obj_skipped: int = 0        # objectives skipped (option off)
    altloc: int = 0             # ALTLOCAT empties created (Stage 3b)
    altloc_skipped: int = 0     # ALTLOCAT locations skipped (option off)
    pargen: int = 0             # particle-generator empties (Stage 3b)
    pargen_skipped: int = 0     # particle generators skipped (avpgener off)
    decals: int = 0             # AVPDECAL quad meshes created (Stage 3c)
    decals_skipped: int = 0     # decals skipped (option off / no module)
    lights: int = 0             # LIGHTSET lights
    anims: int = 0              # OBJTRAK2 level-track animations
    smooth: int = 0             # meshes smoothed by Auto Smooth
    max_frame: int = 1          # highest keyframe produced so far
    # Character hierarchy counters, filled in Stage 1c.
    hier_bones: int = 0
    hier_parented: int = 0
    # Character animation counters, filled in Stage 4b.
    char_anim_bones: int = 0
    char_anim_strips: int = 0
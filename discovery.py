# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Locate fastfile/_ffl_unpacked/ relative to a selected RIF.

This is the only directory the importer needs next to the game files:
textures are extracted from the FFL archives there. Shape geometry
always comes from the RIF being imported (REBSHAPE carries it inline),
so no shape_rifs/ directory is searched any more.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


# Base directory + 4 parents -> 5 candidates.
_LEVELS_UP = 4


@dataclass(frozen=True)
class DiscoveredPaths:
    """Result of discover_paths(): the textures directory, or None if absent."""
    textures: str | None


def _candidates(base: str, subparts: tuple[str, ...]):
    """Yield `base/subparts`, `parent/subparts`, ... up to _LEVELS_UP."""
    cur = base
    for _ in range(_LEVELS_UP + 1):
        yield os.path.join(cur, *subparts)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent


def _first_existing(paths):
    """Return the first path that exists as a directory, or None."""
    for p in paths:
        if os.path.isdir(p):
            return p
    return None


def discover_paths(rif_path: str) -> DiscoveredPaths:
    """Find fastfile/_ffl_unpacked relative to a RIF file."""
    base = os.path.dirname(os.path.abspath(rif_path))
    textures = _first_existing(
        _candidates(base, ("fastfile", "_ffl_unpacked")))
    return DiscoveredPaths(textures=textures)

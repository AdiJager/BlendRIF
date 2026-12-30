# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Constants, enums and lookup tables shared across the add-on.

Contains no bpy imports, so everything here is unit-testable standalone.
Enum classes inherit from str so they compare equal to the raw string
values used by bpy.props.EnumProperty.
"""

from __future__ import annotations

from enum import Enum


# --- RIF format constants ---------------------------------------------
MAX_DEPTH = 11
RIF_IDENTIFIER = b"REBCRIF1"
HUFFMAN_HEADER_SIZE = 8 + 8 + MAX_DEPTH * 4 + 256
POLY_SIZE = 36

# --- Polygon colour (uint32) bit layout --------------------------------
POLY_BITMAP_MASK = 0x00000FFF
POLY_UV_HI_MASK  = 0x0000F000
POLY_COLOR_MASK  = 0x000000FF
CLRLOOKP_MAX     = 31.0

# --- Object flags ------------------------------------------------------
OBJECT_FLAG_BASE_OBJECT   = 0x00000100
OBJECT_FLAG_MODULE_OBJECT = 0x00000200
OBJECT_FLAG_PLACED_OBJECT = 0x00000400

# --- Pickup inanimate-object types (AVPSTRAT SimpleStrategy.Type) -------
# INANIMATEOBJECT_TYPE in PVISIBLE.H:16-33. Only these types are pickups
# routed to the Pickups collection; Static/Furniture are plain props.
STRAT_NEW_SIMPLE_OBJECT = 62
PICKUP_IOT_TYPES = {
    2: "Weapon",
    3: "Ammo",
    4: "Health",
    5: "Armour",
    6: "Key",
    7: "BoxedSentryGun",
    8: "IRGoggles",
    10: "DataTape",
    11: "MTrackerUpgrade",
    12: "PheromonePod",
    13: "SpecialPickupObject",
    15: "FieldCharge",
}

# --- Material defaults applied to every imported Principled BSDF -------
MAGENTA = (1.0, 0.0, 1.0, 1.0)
MAT_ROUGHNESS = 1.0
MAT_SPECULAR  = 0.0

# ---------------------------------------------------------------------------
# Enums (str subclasses so they compare equal to bpy string values)
# ---------------------------------------------------------------------------

class PivotMode(str, Enum):
    """How to handle object pivots on import.

    GAME_PIVOT is the faithful mode: vertices stay in shape-local
    space and the object's location/rotation come from OBJHEAD1,
    exactly like the game places the shape. The other values are
    legacy baked-world modes kept for compatibility/debug.
    """
    GAME_PIVOT     = "GAME_PIVOT"
    ROTATED_ONLY = "ROTATED_ONLY"
    NONE         = "NONE"
    ALL          = "ALL"


# ---------------------------------------------------------------------------
# Enum item lists consumed by bpy.props.EnumProperty
# ---------------------------------------------------------------------------

UV_SCALES = [
    ("0.0078125",  "/128",  ""),
    ("0.00390625", "/256",  ""),
    ("0.015625",   "/64",   ""),
    ("1.0",        "1.0",   ""),
]

UV_DATA_TYPES = [("FLOAT", "Float", ""), ("INT16", "Int16", "")]

PIVOT_MODES = [
    (PivotMode.GAME_PIVOT.value, "Game pivot",
     "Object origin and rotation come from OBJHEAD1.location/orientation and "
     "vertices stay in local space - the same pivot the game renders around. "
     "Imported world geometry is identical to the legacy modes."),
    (PivotMode.ROTATED_ONLY.value, "Rotated only (legacy)",
     "Legacy: the world transform is baked into the vertices and only rotated "
     "objects are recentered to their bounding-box center. The origin is NOT "
     "the game pivot."),
    (PivotMode.NONE.value, "None (legacy)",
     "Legacy: the world transform is baked into the vertices and the object "
     "origin stays at the world origin (0,0,0) - NOT the pivot stored in the "
     "RIF. Useful to reproduce raw coordinates."),
    (PivotMode.ALL.value, "All (legacy/debug)",
     "Legacy/debug: baked vertices with every object centered on its "
     "bounding-box center. Not related to the game pivot."),
]

COLLECTION_GROUPS = {
    "geometry":       "Geometry",
    # Geometry split (nested under Geometry, non-character imports):
    # placed objects by category - see stages_geometry.classify_placement.
    "modules":        "Modules",
    "doors":          "Doors",
    "pickups":        "Pickups",
    "shapes":         "Shapes",
    "switches":       "Switches",
    # Pre-placed decal quads (AVPDECAL), textured from the partclfx atlas.
    "decals":         "Decals",
    "dummies":        "Dummies",
    "hierarchies":    "Hierarchies",
    "generators":     "Generators",
    "sounds":         "Sounds",
    "player_starts":  "PlayerStarts",
    "camera_origins": "CameraOrigins",
    "paths":          "Paths",
    "lights":         "Lights",
    "animations":     "Animations",
    # Alien AI navigation volumes (WAYPOINT chunks inside MODULEDT).
    "waypoints":      "Waypoints",
    # Death-volume boxes (virtual objects), like waypoints a
    # top-level group rather than part of Geometry.
    "kill_zones":     "KillZones",
    # Virtual message/mission/self-destruct objects (SPECLOBJ).
    "objectives":     "Objectives",
    # Alternate-location empties (ALTLOCAT positions).
    "alt_locations":  "AltLocations",
    # Morph-target geometry (SHPMORPH > SUBSHAPE), opt-in.
    "morphs":         "Morphs",
    # Fragment resources: shapes without a placed object that a
    # FRAGTYPE references by name, plus inline SHPFRAGS subshapes.
    "fragments":      "Fragments",
    # Remaining named shapes without a placed object (ammo, pickups,
    # weapons and other runtime resources fetched by name).
    "orphans":        "OrphanResources",
}

# Subcollections that are only created when the corresponding feature is
# enabled (e.g. debug-only groups). Keys match COLLECTION_GROUPS; the
# value here is the set of keys create_import_collections() skips unless
# the caller passes them in enable_optional.
OPTIONAL_COLLECTION_GROUPS = {"waypoints", "morphs", "fragments", "orphans",
                              "modules", "doors", "pickups", "shapes",
                              "switches", "decals", "kill_zones", "objectives",
                              "alt_locations"}

# Geometry subcollections nested under the Geometry collection.
GEOMETRY_SUBCOLLECTIONS = {"modules", "doors", "pickups", "shapes", "switches",
                           "decals"}

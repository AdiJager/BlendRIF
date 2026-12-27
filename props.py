# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Custom property keys and enum values for objects created by the importer.

Centralised so typos become import errors instead of silent property name
drift. Every custom property uses an `avp_` prefix to avoid colliding with
other add-ons that share the same flat ID-property namespace.
"""

from __future__ import annotations

# --- Property keys ----------------------------------------------------
AVP_PROP_TYPE              = "avp_type"
AVP_PROP_TAG               = "avp_tag"
AVP_PROP_INDEX             = "avp_index"
AVP_PROP_SHAPE_ID          = "avp_shape_id"
AVP_PROP_OBJ_FLAGS         = "avp_obj_flags"
AVP_PROP_NAME              = "avp_name"
AVP_PROP_TEXT              = "avp_text"
AVP_PROP_BBOX_MIN          = "avp_bbox_min"
AVP_PROP_BBOX_MAX          = "avp_bbox_max"
AVP_PROP_HIERARCHY_INDEX   = "avp_hierarchy_index"
AVP_PROP_ID                = "avp_id"
AVP_PROP_GENER_TYPE        = "avp_gener_type"
AVP_PROP_GENER_SUBTYPE     = "avp_gener_subtype"
AVP_PROP_TEXID             = "avp_texid"
AVP_PROP_GENEX_RATE        = "avp_genex_rate"
AVP_PROP_GENEX_RATE_INC    = "avp_genex_rate_increase"
AVP_PROP_GENEX_LIMIT       = "avp_genex_limit"
AVP_PROP_GENEX_WEIGHTS     = "avp_genex_weights"
AVP_PROP_NUM_EXTRA         = "avp_num_extra"
AVP_PROP_PATH_ALL_MODULES  = "avp_path_all_modules"
AVP_PROP_LIGHT_NUMBER      = "avp_light_number"
AVP_PROP_ENGINE_FLAGS      = "avp_engine_flags"
AVP_PROP_LOCAL_FLAGS       = "avp_local_flags"
AVP_PROP_TRACK_FLAGS       = "avp_track_flags"
AVP_PROP_TRACK_TIMER       = "avp_track_timer_start"
AVP_PROP_TRACK_SECTIONS    = "avp_track_sections"
AVP_PROP_FLAGS             = "avp_flags"
AVP_PROP_SND_NAME          = "avp_snd_name"
AVP_PROP_WAV_NAME          = "avp_wav_name"
AVP_PROP_INNER_RANGE       = "avp_inner_range"
AVP_PROP_OUTER_RANGE       = "avp_outer_range"
AVP_PROP_MAX_VOLUME        = "avp_max_volume"
AVP_PROP_PITCH             = "avp_pitch"
AVP_PROP_PROBABILITY       = "avp_probability"
AVP_PROP_MODULE_ID         = "avp_module_id"
AVP_PROP_MODULE_INDEX      = "avp_module_index"
AVP_PROP_POINT_FLAGS       = "avp_point_flags"
AVP_PROP_NUM_POINTS        = "avp_num_points"
AVP_PROP_BRIGHTNESS        = "avp_brightness"
AVP_PROP_SPREAD            = "avp_spread"
AVP_PROP_RANGE             = "avp_range"

# --- AI waypoint props (Alien navigation volumes) ----------------------
AVP_PROP_WP_MODULE_INDEX   = "avp_wp_module_index"
AVP_PROP_WP_INDEX          = "avp_wp_index"
AVP_PROP_WP_CENTRE         = "avp_wp_centre"
AVP_PROP_WP_MIN_EXTENTS    = "avp_wp_min_extents"
AVP_PROP_WP_MAX_EXTENTS    = "avp_wp_max_extents"
AVP_PROP_WP_LINK_INDICES   = "avp_wp_link_indices"
AVP_PROP_WP_LINK_FLAGS     = "avp_wp_link_flags"

# --- Fragment props (SHPFRAGS / FRAGTYPE) -------------------------------
AVP_PROP_FRAG_TYPE       = "avp_frag_type"
AVP_PROP_FRAG_COUNT      = "avp_frag_count"
AVP_PROP_FRAG_LOC        = "avp_frag_loc"
AVP_PROP_FRAG_PARENT     = "avp_frag_parent"
AVP_PROP_FRAG_INDEX      = "avp_frag_index"
AVP_PROP_RESOURCE_NAME   = "avp_resource_name"
AVP_PROP_PICKUP_TYPE     = "avp_pickup_type"
AVP_PROP_NOTES           = "avp_notes"
AVP_PROP_MOD_FLAGS       = "avp_mod_flags"

# --- Switch / kill-zone props (AVPSTRAT strategies) -----------------------
AVP_PROP_SWITCH_KIND     = "avp_switch_kind"
AVP_PROP_SWITCH_MODE     = "avp_switch_mode"
AVP_PROP_SWITCH_TIME     = "avp_switch_time"
AVP_PROP_SWITCH_SECURITY = "avp_switch_security"
AVP_PROP_SWITCH_FLAGS    = "avp_switch_flags"
AVP_PROP_SWITCH_REST     = "avp_switch_rest_state"
AVP_PROP_SWITCH_TARGETS  = "avp_switch_targets"
AVP_PROP_SWITCH_LINKS    = "avp_switch_links"
AVP_PROP_SWITCH_TARGET   = "avp_switch_target"
AVP_PROP_SWITCH_ASSOC_DOOR = "avp_switch_assoc_door"
AVP_PROP_TRIGGER_MIN     = "avp_trigger_min"
AVP_PROP_TRIGGER_MAX     = "avp_trigger_max"
AVP_PROP_VOLUME_MIN      = "avp_volume_min"
AVP_PROP_VOLUME_MAX      = "avp_volume_max"
AVP_PROP_DAMAGE          = "avp_damage"

# --- Virtual objective props (Message / MissionObjective / SelfDestruct) --
AVP_PROP_MESSAGE_STRING  = "avp_message_string"
AVP_PROP_MISSION_DESC    = "avp_mission_description"
AVP_PROP_MISSION_COMPLETE = "avp_mission_complete"
AVP_PROP_MISSION_NUMBER  = "avp_mission_number"
AVP_PROP_MISSION_EFFECT  = "avp_mission_effect"
AVP_PROP_MISSION_TARGETS = "avp_mission_targets"
AVP_PROP_MISSION_REQUESTS = "avp_mission_requests"
AVP_PROP_SELFDESTRUCT_TIMER = "avp_selfdestruct_timer"

# --- Morph target props (SHPMORPH > SUBSHAPE geometry) -----------------
AVP_PROP_MORPH_PARENT      = "avp_morph_parent"
AVP_PROP_MORPH_INDEX       = "avp_morph_index"

# --- avp_type values --------------------------------------------------
AVP_TYPE_DUMMY         = "dummy"
AVP_TYPE_HIERARCHY     = "hierarchy"
AVP_TYPE_GENERATOR     = "generator"
AVP_TYPE_SOUND         = "sound"
AVP_TYPE_PLAYER_START  = "player_start"
AVP_TYPE_CAMERA_ORIGIN = "camera_origin"
AVP_TYPE_PATH          = "path"
AVP_TYPE_LIGHT         = "light"
AVP_TYPE_WAYPOINT      = "waypoint"
AVP_TYPE_MORPH         = "morph"
AVP_TYPE_FRAGMENT      = "fragment"
AVP_TYPE_NAMED_RESOURCE = "named_resource"
AVP_TYPE_SWITCH         = "switch"
AVP_TYPE_KILL_ZONE      = "kill_zone"
AVP_TYPE_MESSAGE        = "message"
AVP_TYPE_MISSION        = "mission_objective"
AVP_TYPE_SELFDESTRUCT   = "self_destruct"
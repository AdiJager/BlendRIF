# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Empties, lights, curves and animation keyframes creation.

Each create_*_empties function takes the raw payloads collected by the
scanner, parses them, and creates one Blender object per record with its
relevant fields exposed as custom `avp_*` properties.

Note: OBJTRAK2 level-track baking lives in level_baker.py, not here.
This module only creates static marker objects (dummies, hierarchies,
generators, sounds, player starts, camera origins, paths, lights).
"""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Quaternion

from .chunk_ids import Chunk
from .chunks import parse_chunks
from .utils import _safe_name, apply_axis, world_pos, sanitize
from .props import (
    AVP_PROP_TYPE, AVP_PROP_NAME, AVP_PROP_TEXT,
    AVP_PROP_BBOX_MIN, AVP_PROP_BBOX_MAX,
    AVP_PROP_HIERARCHY_INDEX, AVP_PROP_ID,
    AVP_PROP_GENER_TYPE, AVP_PROP_FLAGS,
    AVP_PROP_SND_NAME, AVP_PROP_WAV_NAME,
    AVP_PROP_SND_EXTRA_PRESENT, AVP_PROP_SND_EXTRA_GROUP,
    AVP_PROP_SND_EXTRA_COUNT,
    AVP_PROP_INNER_RANGE, AVP_PROP_OUTER_RANGE,
    AVP_PROP_MAX_VOLUME, AVP_PROP_PITCH, AVP_PROP_PROBABILITY,
    AVP_PROP_FORWARD_FROM_ROW, AVP_PROP_MODULE_ID, AVP_PROP_NUM_POINTS,
    AVP_PROP_MODULE_INDEX, AVP_PROP_POINT_FLAGS,
    AVP_PROP_GENER_SUBTYPE, AVP_PROP_TEXID, AVP_PROP_NUM_EXTRA,
    AVP_PROP_GENEX_RATE, AVP_PROP_GENEX_RATE_INC, AVP_PROP_GENEX_LIMIT,
    AVP_PROP_GENEX_WEIGHTS,
    AVP_PROP_PATH_ALL_MODULES, AVP_PROP_LIGHT_NUMBER,
    AVP_PROP_ENGINE_FLAGS, AVP_PROP_LOCAL_FLAGS,
    AVP_PROP_BRIGHTNESS, AVP_PROP_SPREAD, AVP_PROP_RANGE,
    AVP_PROP_UP_COLOUR, AVP_PROP_DOWN_COLOUR, AVP_PROP_FADE_UP_TIME,
    AVP_PROP_FADE_DOWN_TIME, AVP_PROP_UP_TIME, AVP_PROP_DOWN_TIME,
    AVP_PROP_START_TIME, AVP_PROP_LIGHT_TYPE, AVP_PROP_ON_OFF_TYPE,
    AVP_PROP_PLOBJLIT_EXTRA,
    AVP_PROP_WP_MODULE_INDEX, AVP_PROP_WP_INDEX, AVP_PROP_WP_CENTRE,
    AVP_PROP_WP_MIN_EXTENTS, AVP_PROP_WP_MAX_EXTENTS,
    AVP_PROP_WP_LINK_INDICES, AVP_PROP_WP_LINK_FLAGS,
    AVP_PROP_SWITCH_KIND, AVP_PROP_SWITCH_MODE, AVP_PROP_SWITCH_TIME,
    AVP_PROP_SWITCH_SECURITY, AVP_PROP_SWITCH_FLAGS, AVP_PROP_SWITCH_REST,
    AVP_PROP_SWITCH_TARGETS, AVP_PROP_SWITCH_LINKS, AVP_PROP_SWITCH_TARGET,
    AVP_PROP_SWITCH_ASSOC_DOOR, AVP_PROP_TRIGGER_MIN, AVP_PROP_TRIGGER_MAX,
    AVP_PROP_VOLUME_MIN, AVP_PROP_VOLUME_MAX, AVP_PROP_DAMAGE,
    AVP_PROP_FRAG_SOUND_WAV, AVP_PROP_FRAG_SOUND_INNER,
    AVP_PROP_FRAG_SOUND_OUTER, AVP_PROP_FRAG_SOUND_VOLUME,
    AVP_PROP_FRAG_SOUND_PITCH,
    AVP_PROP_ALTLOC_GROUP, AVP_PROP_ALTLOC_INDEX, AVP_PROP_INDEX,
    AVP_PROP_STRAT_TYPE, AVP_PROP_STRAT_NAME, AVP_PROP_PICKUP_SUBTYPE,
    AVP_PROP_MASS, AVP_PROP_INTEGRITY, AVP_PROP_STRAT_FLAGS,
    AVP_PROP_STRAT_TARGET_REQ, AVP_PROP_STRAT_TARGET_ID,
    AVP_PROP_LIGHTFX_TYPE, AVP_PROP_LIGHTFX_INIT, AVP_PROP_LIGHTFX_FADE_UP,
    AVP_PROP_LIGHTFX_FADE_DOWN, AVP_PROP_LIGHTFX_POST_UP,
    AVP_PROP_LIGHTFX_POST_DOWN, AVP_PROP_TRACK_POINTS, AVP_PROP_TRACK_TARGETS,
    AVP_PROP_FAN_SPEED_UP, AVP_PROP_FAN_SLOW_DOWN, AVP_PROP_FAN_WIND,
    AVP_PROP_DOOR_FLAGS, AVP_PROP_DOOR_TIME_OPEN, AVP_PROP_DOOR_TIME_CLOSE,
    AVP_PROP_MESSAGE_STRING, AVP_PROP_MISSION_DESC, AVP_PROP_MISSION_COMPLETE,
    AVP_PROP_MISSION_NUMBER, AVP_PROP_MISSION_EFFECT,
    AVP_PROP_MISSION_TARGETS, AVP_PROP_MISSION_REQUESTS,
    AVP_PROP_SELFDESTRUCT_TIMER,
    AVP_TYPE_DUMMY, AVP_TYPE_HIERARCHY, AVP_TYPE_GENERATOR,
    AVP_TYPE_SOUND, AVP_TYPE_PLAYER_START, AVP_TYPE_CAMERA_ORIGIN,
    AVP_TYPE_PATH, AVP_TYPE_LIGHT, AVP_TYPE_WAYPOINT,
    AVP_TYPE_SWITCH, AVP_TYPE_KILL_ZONE,
    AVP_TYPE_MESSAGE, AVP_TYPE_MISSION, AVP_TYPE_SELFDESTRUCT,
    AVP_TYPE_ALT_LOCATION, AVP_TYPE_PARTICLE_GEN,
    AVP_PROP_PARGEN_TYPE, AVP_PROP_PARGEN_TIME, AVP_PROP_PARGEN_PROB,
    AVP_PROP_PARGEN_SPEED, AVP_PROP_PARGEN_QUANTITY, AVP_PROP_PARGEN_ID,
    AVP_PROP_PARGEN_PARENT, AVP_PROP_IND_SOUND_INDEX, AVP_PROP_IND_SOUND_WAV,
    AVP_PROP_IND_SOUND_INNER, AVP_PROP_IND_SOUND_OUTER,
    AVP_PROP_IND_SOUND_VOLUME, AVP_PROP_IND_SOUND_PITCH,
    AVP_PROP_IND_SOUND_EXTRA, AVP_PROP_IND_SOUND_FLAGS,
    AVP_PROP_HIER_SEQ_COUNT, AVP_PROP_HIER_SEQ_PREFIX,
    AVP_PROP_HIER_STRATEGY_ID,
)
from .parsers.strategies import (
    AreaSwitch, BinSwitch, DeathVolume, DoorStrategy, FanStrategy,
    LightingStrategyData,
    LinkSwitch, MissionObjective, MultiSwitch, PlatLiftStrategy,
    SelfDestruct, SimpleObject, SwitchDoor, TextMessage, TrackStrategyData,
)
from .parsers.markers import (
    parse_dumobjdt, parse_dumobjtx, parse_plachidt,
    parse_avpgener, parse_soundob2, parse_avpstart,
    parse_camorign, parse_avppath2,
    PATH_FLAG_LOOP, PATH_FLAG_BACK_AND_FORTH,
)
from .parsers.lights import parse_stdlight


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

# AvP -> Blender axis conversion rotation (same matrix as shape_processor).
_R_AXIS_MAT3 = Matrix.Rotation(-math.pi / 2.0, 3, 'X')


def _matrix_to_quat(mat) -> tuple[float, float, float, float] | None:
    """Convert an AvP fixed-point 3x3 matrix (ONE_FIXED=65536) to a
    Blender quaternion (x, y, z, w); None for a zero matrix."""
    if mat is None or len(mat) < 9 or all(v == 0 for v in mat[:9]):
        return None
    m = Matrix(((mat[0] / 65536.0, mat[1] / 65536.0, mat[2] / 65536.0),
                (mat[3] / 65536.0, mat[4] / 65536.0, mat[5] / 65536.0),
                (mat[6] / 65536.0, mat[7] / 65536.0, mat[8] / 65536.0)))
    q = (_R_AXIS_MAT3 @ m @ _R_AXIS_MAT3.transposed()).to_quaternion()
    return (q.x, q.y, q.z, q.w)


def _apply_props(obj, props) -> None:
    """Assign custom properties, coercing unsupported types to str."""
    if not props:
        return
    for k, v in props.items():
        try:
            obj[k] = v
        except (TypeError, ValueError):
            obj[k] = str(v)


def create_empty(name, location, quat=None, display='PLAIN_AXES',
                 size=0.5, collection=None, props=None):
    """Create and link one empty with optional rotation and custom properties."""
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = display
    e.empty_display_size = size
    e.location = location
    if quat:
        e.rotation_mode = 'QUATERNION'
        e.rotation_quaternion = Quaternion((quat[3], quat[0], quat[1], quat[2]))
    _apply_props(e, props)
    collection.objects.link(e)
    return e


# ---------------------------------------------------------------------------
# Per-marker-type creators
# ---------------------------------------------------------------------------

def create_dummy_empties(dummies, base, scale, collection) -> int:
    """Create one cube empty per DUMOBJ record; returns the count created."""
    n = 0
    for d in dummies:
        dt = d.get(Chunk.DUMOBJDT, [])
        tx = d.get(Chunk.DUMOBJTX, [])
        if not dt:
            continue
        p = parse_dumobjdt(dt[0])
        if not p:
            continue
        text = parse_dumobjtx(tx[0]) if tx else ""
        loc = world_pos(p.location, scale)
        obj_name = _safe_name(base, "dummy", p.name, n)
        bbox_lo, bbox_hi = _volume_corners(p.min_extents, p.max_extents,
                                           scale)
        create_empty(obj_name, loc, p.orientation, display='CUBE',
                     collection=collection,
                     props={
                         AVP_PROP_TYPE:      AVP_TYPE_DUMMY,
                         AVP_PROP_NAME:      p.name,
                         AVP_PROP_TEXT:      text,
                         AVP_PROP_BBOX_MIN:  bbox_lo,
                         AVP_PROP_BBOX_MAX:  bbox_hi,
                     })
        n += 1
    return n


def _hierarchy_extra_props(extra) -> dict:
    """Custom-property dict for one PLACHIER group's extra children."""
    props: dict = {}
    if extra is None:
        return props
    if extra.sequences:
        props[AVP_PROP_HIER_SEQ_COUNT] = len(extra.sequences)
        for si, seq in enumerate(extra.sequences):
            pre = f"{AVP_PROP_HIER_SEQ_PREFIX}_{si}"
            props[f"{pre}_index"] = seq.index
            props[f"{pre}_sequence"] = seq.sequence
            props[f"{pre}_sub_sequence"] = seq.sub_sequence
            props[f"{pre}_time"] = seq.time
            props[f"{pre}_flags"] = seq.flags
            flat: list[int] = []
            for snd in seq.sounds:
                flat.extend((snd.sound_index, snd.start_time, snd.end_time))
            props[f"{pre}_sounds"] = tuple(flat)
            props[f"{pre}_sound_count"] = len(seq.sounds)
            props[f"{pre}_extra"] = tuple(seq.extra_data)
    if extra.sound is not None:
        s = extra.sound
        props[AVP_PROP_IND_SOUND_INDEX] = s.index
        props[AVP_PROP_IND_SOUND_WAV] = s.wav_name
        props[AVP_PROP_IND_SOUND_INNER] = s.inner_range
        props[AVP_PROP_IND_SOUND_OUTER] = s.outer_range
        props[AVP_PROP_IND_SOUND_VOLUME] = s.max_volume
        props[AVP_PROP_IND_SOUND_PITCH] = s.pitch
        props[AVP_PROP_IND_SOUND_FLAGS] = s.flags
        props[AVP_PROP_IND_SOUND_EXTRA] = tuple(s.extra_data)
    if extra.strategy is not None and extra.strategy_id is not None:
        props.update(placed_strategy_props(extra.strategy,
                                           extra.strategy_id))
    elif extra.strategy_id is not None:
        props[AVP_PROP_HIER_STRATEGY_ID] = extra.strategy_id
    return props


def create_placed_hierarchy_empties(placed, base, scale, collection,
                                    extras=None) -> int:
    """Create one cone empty per PLACHIDT record; returns the count created."""
    n = 0
    for gi, p in enumerate(placed):
        dt = p.get(Chunk.PLACHIDT, [])
        if not dt:
            continue
        pi = parse_plachidt(dt[0])
        if not pi:
            continue
        loc = world_pos(pi.location, scale)
        obj_name = _safe_name(base, "hier", pi.name, n)
        props = {
            AVP_PROP_TYPE:            AVP_TYPE_HIERARCHY,
            AVP_PROP_NAME:            pi.name,
            AVP_PROP_HIERARCHY_INDEX: pi.hierarchy_index,
            AVP_PROP_ID:              tuple(pi.id),
            AVP_PROP_NUM_EXTRA:       pi.num_extra,
        }
        if extras:
            props.update(_hierarchy_extra_props(extras.get(gi)))
        create_empty(obj_name, loc, pi.orientation, display='CONE',
                     collection=collection, props=props)
        n += 1
    return n


def create_avpgener_empties(generators, base, scale, collection,
                            extras=None) -> int:
    """Create one sphere empty per AVPGENER record; returns the count created."""
    n = 0
    for g in generators:
        p = parse_avpgener(g)
        if not p:
            continue
        loc = world_pos(p.location, scale)
        # Orientation is stored as 0..65535 mapping to 0..360 degrees.
        angle_rad = (math.radians(p.orientation / 65536.0 * 360)
                     if p.orientation else 0)
        obj_name = _safe_name(base, "gen", p.name, n)
        e = bpy.data.objects.new(obj_name, None)
        e.empty_display_type = 'SPHERE'
        e.empty_display_size = 1.0 * max(scale, 0.1)
        e.location = loc
        e.rotation_euler = (0, angle_rad, 0)
        props = {
            AVP_PROP_TYPE:       AVP_TYPE_GENERATOR,
            AVP_PROP_NAME:       p.name,
            AVP_PROP_GENER_TYPE: p.type,
            AVP_PROP_GENER_SUBTYPE: p.subtype,
            AVP_PROP_TEXID:      p.texid,
            AVP_PROP_FLAGS:      f"0x{p.flags:08x}",
        }
        if extras and p.name in extras:
            ex = extras[p.name]
            props[AVP_PROP_GENEX_RATE] = ex.generation_rate
            props[AVP_PROP_GENEX_RATE_INC] = ex.rate_increase
            props[AVP_PROP_GENEX_LIMIT] = ex.limit
            props[AVP_PROP_GENEX_WEIGHTS] = tuple(ex.weights)
        _apply_props(e, props)
        collection.objects.link(e)
        n += 1
    return n


def create_sound_empties(sounds, base, scale, collection, extras=None) -> int:
    """Create one sphere empty per SOUNDOB2 record; returns the count created.

    `extras` maps sound names to SOUNDEXD ALTLOCAT data (scan.sound_extras);
    matched empties gain avp_soundexd_* props (ALTLOCAT-empties for this
    context are intentionally not created)."""
    n = 0
    for s in sounds:
        p = parse_soundob2(s)
        if not p:
            continue
        loc = world_pos(p.position, scale)
        obj_name = _safe_name(base, "snd", p.snd_name, n)
        props = {
            AVP_PROP_TYPE:        AVP_TYPE_SOUND,
            AVP_PROP_SND_NAME:    p.snd_name,
            AVP_PROP_WAV_NAME:    p.wav_name,
            AVP_PROP_INNER_RANGE: p.inner,
            AVP_PROP_OUTER_RANGE: p.outer,
            AVP_PROP_MAX_VOLUME:  p.max_volume,
            AVP_PROP_PITCH:       p.pitch,
            AVP_PROP_FLAGS:       f"0x{p.flags:08x}",
            AVP_PROP_PROBABILITY: p.probability,
        }
        if extras and p.snd_name in extras:
            props[AVP_PROP_SND_EXTRA_PRESENT] = True
            alt = extras[p.snd_name]
            if alt is not None:
                props[AVP_PROP_SND_EXTRA_GROUP] = alt.group
                props[AVP_PROP_SND_EXTRA_COUNT] = len(alt.locations)
        create_empty(obj_name, loc, None, display='SPHERE',
                     size=0.3 * max(scale, 0.1), collection=collection,
                     props=props)
        n += 1
    return n


def create_avpstart_empties(starts, base, scale, collection) -> int:
    """Create one arrow empty per AVPSTART record; returns the count created.

    The game keeps an object's own axes in the rows of its matrix, the third
    row being the way forward, while _matrix_to_quat reads them from the
    columns. So the matrix is turned over first.
    """
    n = 0
    for s in starts:
        p = parse_avpstart(s)
        if not p:
            continue
        loc = world_pos(p.location, scale)
        m = p.matrix
        by_columns = (m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])
        create_empty(f"{base}_pstart_{n:03d}", loc, _matrix_to_quat(by_columns),
                     display='ARROWS', size=0.5 * max(scale, 0.1),
                     collection=collection,
                     props={
                         AVP_PROP_TYPE:      AVP_TYPE_PLAYER_START,
                         AVP_PROP_MODULE_ID: tuple(p.module_id),
                         AVP_PROP_FORWARD_FROM_ROW: True,
                     })
        n += 1
    return n


def create_camorign_empties(cams, base, scale, collection) -> int:
    """Create one arrow empty per CAMORIGN record; returns the count created."""
    n = 0
    for cm in cams:
        p = parse_camorign(cm)
        if not p:
            continue
        loc = world_pos(p.location, scale)
        obj_name = _safe_name(base, "camorigin", "", n)
        e = bpy.data.objects.new(obj_name, None)
        e.empty_display_type = 'ARROWS'
        e.empty_display_size = 1.0 * max(scale, 0.1)
        e.location = loc
        quat = _matrix_to_quat(p.matrix)
        if quat is not None:
            e.rotation_mode = 'QUATERNION'
            e.rotation_quaternion = Quaternion(quat)
        _apply_props(e, {AVP_PROP_TYPE: AVP_TYPE_CAMERA_ORIGIN})
        collection.objects.link(e)
        n += 1
    return n


def create_path_curves(paths, base, scale, collection, obj_by_index=None) -> int:
    """Create one poly-curve object per AVPPATH2 record; returns the count.

    A patrol path is a list of *modules*, not of coordinates: every
    point carries a `module_index` and the game walks the path by moving
    from one module to the next (`modules_in_path` in Projload.cpp /
    bh_ais.c), using each module's world position. The point's own
    location field is zero in all 1098 retail points, so the curve is
    built from the module origins resolved through OBJHEAD1.

    Objects whose module cannot be resolved are skipped; the object
    properties keep the module index, the point flags and the path
    flags so the original record can still be inspected.
    """
    n = 0
    by_index = obj_by_index or {}
    for p_data in paths:
        p = parse_avppath2(p_data)
        if not p or not p.points:
            continue
        located = []
        for pt in p.points:
            oh = by_index.get(pt.module)
            if oh is not None:
                located.append((pt, oh))
        if not located:
            log.info(f"    [PATH] '{p.name}' skipped: none of its "
                     f"{len(p.points)} module(s) resolved to an OBJHEAD1")
            continue
        obj_name = _safe_name(base, "path", p.name, n)
        curve_data = bpy.data.curves.new(obj_name, 'CURVE')
        curve_data.dimensions = '3D'
        spline = curve_data.splines.new('POLY')
        spline.points.add(len(located) - 1)
        for i, (pt, oh) in enumerate(located):
            vx, vy, vz = world_pos(oh.pos, scale)
            spline.points[i].co = (vx, vy, vz, 1.0)
        # PathFlag_LoopPath: the game loops straight back to module 0.
        # use_cyclic_u lives on the spline, not on the curve datablock.
        if p.flags & PATH_FLAG_LOOP:
            spline.use_cyclic_u = True
        curve_data.bevel_depth = 0.5 * scale if scale > 0 else 0.5
        obj = bpy.data.objects.new(obj_name, curve_data)
        modules = ",".join(str(pt.module) for pt, _ in located)
        flags = ",".join(str(pt.flags) for pt, _ in located)
        all_modules = ",".join(str(pt.module) for pt in p.points)
        _apply_props(obj, {
            AVP_PROP_TYPE:        AVP_TYPE_PATH,
            AVP_PROP_NAME:        p.name,
            AVP_PROP_ID:          p.id,
            AVP_PROP_FLAGS:       p.flags,
            AVP_PROP_NUM_POINTS:  len(located),
            AVP_PROP_MODULE_INDEX: modules,
            AVP_PROP_PATH_ALL_MODULES: all_modules,
            AVP_PROP_POINT_FLAGS: flags,
        })
        collection.objects.link(obj)
        n += 1
    return n


def create_waypoint_objects(groups, base, scale, collection) -> int:
    """Create one cube empty per Alien navigation volume; returns the count.

    A waypoint volume is an axis-aligned box: `min`/`max` are its world
    corners and `centre` their midpoint, so the empty sits at the centre
    and its display size is half of the longest edge. Links to sibling
    volumes are written as `avp_wp_link_*` properties instead of
    geometry - the graph is far easier to read from the object
    properties than from a thicket of connecting curves.
    """
    n = 0
    for grp in groups:
        for wp in grp.alien:
            vx, vy, vz = world_pos(wp.centre, scale)
            longest = max(wp.max_extents[i] - wp.min_extents[i]
                          for i in range(3))
            half = max(longest, 0) / 2.0
            tag = sanitize(grp.module_tag) if grp.module_tag else ""
            name = (f"{base}_wp_{tag}_{wp.index:03d}" if tag
                    else f"{base}_wp_m{grp.module_index}_{wp.index:03d}")
            e = bpy.data.objects.new(name, None)
            e.empty_display_type = 'CUBE'
            # Cube display size is a half-extent, matching min/max.
            e.empty_display_size = half * scale if scale > 0 else half
            e.location = (vx, vy, vz)
            wp_lo, wp_hi = _volume_corners(wp.min_extents, wp.max_extents,
                                           scale)
            props = {
                AVP_PROP_TYPE:            AVP_TYPE_WAYPOINT,
                AVP_PROP_NAME:            grp.module_tag,
                AVP_PROP_FLAGS:           wp.flags,
                AVP_PROP_WP_MODULE_INDEX: grp.module_index,
                AVP_PROP_WP_INDEX:        wp.index,
                AVP_PROP_WP_CENTRE:       world_pos(wp.centre, scale),
                AVP_PROP_WP_MIN_EXTENTS:  wp_lo,
                AVP_PROP_WP_MAX_EXTENTS:  wp_hi,
            }
            if wp.links:
                # Comma-separated indices: readable in the UI and cheap to
                # parse back from a script.
                props[AVP_PROP_WP_LINK_INDICES] = ",".join(
                    str(lk.index) for lk in wp.links)
                props[AVP_PROP_WP_LINK_FLAGS] = ",".join(
                    str(lk.flags) for lk in wp.links)
            _apply_props(e, props)
            collection.objects.link(e)
            n += 1
    return n


def create_lights_from_lightset(lightset_data, base, scale, collection) -> int:
    """Parse one LIGHTSET payload and create one Blender light per STDLIGHT."""
    sub = parse_chunks(lightset_data, quiet=True)
    if sub is None:
        return 0
    n = 0
    for cid, cdata in sub:
        if cid != Chunk.STDLIGHT:
            continue
        p = parse_stdlight(cdata)
        if not p:
            continue
        vx, vy, vz = apply_axis(*p.location)
        spread = p.spread
        # Spot vs omni comes from the engine omni flag (LFlag_Omni
        # 0x004), not from the spread value: spread is stored in
        # 4096 units per full turn as the cone's half-angle, so
        # degrees-range checks misclassify nearly every spot
        # (issue #2; verified on retail: 261 spots by flag vs 2
        # by the old 0..360 spread test).
        is_spot = not (p.engine_flags & 0x004)
        light_data = bpy.data.lights.new(f"{base}_light_{n:03d}",
                                         type='SPOT' if is_spot else 'POINT')
        light_data.energy = max(0.0, p.brightness / 65536.0) * 100.0
        r, g, b = p.colour
        light_data.color = (r / 255.0, g / 255.0, b / 255.0)
        light_data.cutoff_distance = p.range * scale if p.range > 0 else 10.0
        if is_spot:
            # Half-angle in 4096-per-turn units -> whole cone, clamped.
            _size = math.radians(2.0 * spread * 360.0 / 4096.0)
            light_data.spot_size = max(0.01, min(math.pi, _size))
            light_data.spot_blend = 0.5
        lo = bpy.data.objects.new(f"{base}_light_{n:03d}", light_data)
        lo.location = (vx * scale, vy * scale, vz * scale)
        # The file keeps a lamp's own axes in the rows of its matrix, as for
        # the player start, and the lamp shines along the third one. A Blender
        # light shines along its own -Z, so its Z is that row turned round.
        m = p.orientation
        _q = _matrix_to_quat((m[0], m[6], -m[3],
                              m[1], m[7], -m[4],
                              m[2], m[8], -m[5]))
        if _q is not None:
            lo.rotation_mode = 'QUATERNION'
            # _matrix_to_quat returns (x, y, z, w); Blender quaternions
            # are (w, x, y, z).
            lo.rotation_quaternion = Quaternion((_q[3], _q[0], _q[1], _q[2]))
        _apply_props(lo, {
            AVP_PROP_TYPE:       AVP_TYPE_LIGHT,
            AVP_PROP_LIGHT_NUMBER: p.light_number,
            AVP_PROP_ENGINE_FLAGS: p.engine_flags,
            AVP_PROP_LOCAL_FLAGS:  p.local_flags,
            AVP_PROP_BRIGHTNESS: p.brightness,
            AVP_PROP_SPREAD:     spread,
            AVP_PROP_RANGE:      p.range,
        })
        collection.objects.link(lo)
        n += 1
    return n


# ---------------------------------------------------------------------------
# Switches and kill zones (virtual objects + placed strategy props)
# ---------------------------------------------------------------------------

def _volume_corners(vmin, vmax, scale):
    """Two world corners of an AvP volume, sorted per axis after the
    axis conversion (the conversion flips Y/Z signs)."""
    c1 = world_pos(vmin, scale)
    c2 = world_pos(vmax, scale)
    lo = tuple(min(a, b) for a, b in zip(c1, c2))
    hi = tuple(max(a, b) for a, b in zip(c1, c2))
    return lo, hi


def switch_props(parsed, scale) -> dict:
    """Custom-property dict for one parsed switch/death strategy."""
    if isinstance(parsed, DeathVolume):
        lo, hi = _volume_corners(parsed.volume_min, parsed.volume_max, scale)
        return {
            AVP_PROP_TYPE: AVP_TYPE_KILL_ZONE,
            AVP_PROP_FLAGS: parsed.flags,
            AVP_PROP_DAMAGE: parsed.damage,
            AVP_PROP_VOLUME_MIN: lo,
            AVP_PROP_VOLUME_MAX: hi,
        }
    if isinstance(parsed, SwitchDoor):
        return {
            AVP_PROP_TYPE: AVP_TYPE_SWITCH,
            AVP_PROP_SWITCH_KIND: "switch_door",
            AVP_PROP_SWITCH_ASSOC_DOOR: parsed.assoc_door,
        }
    if isinstance(parsed, (BinSwitch, LinkSwitch)):
        kind = "link" if isinstance(parsed, LinkSwitch) else "bin"
        props = {
            AVP_PROP_TYPE: AVP_TYPE_SWITCH,
            AVP_PROP_SWITCH_KIND: kind,
            AVP_PROP_SWITCH_FLAGS: parsed.flags,
            AVP_PROP_SWITCH_MODE: parsed.mode,
            AVP_PROP_SWITCH_TIME: parsed.time,
            AVP_PROP_SWITCH_SECURITY: parsed.security,
            AVP_PROP_SWITCH_TARGET: (parsed.target.id[0], parsed.target.id[1],
                                     parsed.target.request),
        }
        if isinstance(parsed, LinkSwitch):
            flat = []
            for lid in parsed.linked_switches:
                flat.extend(lid)
            props[AVP_PROP_SWITCH_LINKS] = tuple(flat)
        return props
    if isinstance(parsed, (MultiSwitch, AreaSwitch)):
        kind = "area" if isinstance(parsed, AreaSwitch) else "multi"
        tflat = []
        for t in parsed.targets:
            tflat.extend((t.id[0], t.id[1], t.request))
        lflat = []
        for lid in parsed.linked_switches:
            lflat.extend(lid)
        props = {
            AVP_PROP_TYPE: AVP_TYPE_SWITCH,
            AVP_PROP_SWITCH_KIND: kind,
            AVP_PROP_SWITCH_REST: parsed.rest_state,
            AVP_PROP_SWITCH_MODE: parsed.mode,
            AVP_PROP_SWITCH_TIME: parsed.time,
            AVP_PROP_SWITCH_SECURITY: parsed.security,
            AVP_PROP_SWITCH_FLAGS: parsed.flags,
            AVP_PROP_SWITCH_TARGETS: tuple(tflat),
            AVP_PROP_SWITCH_LINKS: tuple(lflat),
        }
        if isinstance(parsed, AreaSwitch):
            lo, hi = _volume_corners(parsed.trigger_min,
                                     parsed.trigger_max, scale)
            props[AVP_PROP_TRIGGER_MIN] = lo
            props[AVP_PROP_TRIGGER_MAX] = hi
        return props
    return {}


def plobjlit_props(parsed) -> dict:
    """Custom-property dict for one parsed PLOBJLIT light (placed mesh)."""
    return {
        AVP_PROP_BRIGHTNESS: parsed.brightness,
        AVP_PROP_SPREAD: parsed.spread,
        AVP_PROP_RANGE: parsed.range,
        AVP_PROP_UP_COLOUR: parsed.up_colour,
        AVP_PROP_DOWN_COLOUR: parsed.down_colour,
        AVP_PROP_ENGINE_FLAGS: parsed.engine_light_flags,
        AVP_PROP_LOCAL_FLAGS: parsed.local_light_flags,
        AVP_PROP_FADE_UP_TIME: parsed.fade_up_time,
        AVP_PROP_FADE_DOWN_TIME: parsed.fade_down_time,
        AVP_PROP_UP_TIME: parsed.up_time,
        AVP_PROP_DOWN_TIME: parsed.down_time,
        AVP_PROP_START_TIME: parsed.start_time,
        AVP_PROP_LIGHT_TYPE: parsed.light_type,
        AVP_PROP_ON_OFF_TYPE: parsed.on_off_type,
        AVP_PROP_FLAGS: parsed.flags,
        AVP_PROP_PLOBJLIT_EXTRA: tuple(parsed.extra_data),
    }


_PLACED_STRAT_NAMES = (
    (SimpleObject, "new_simple_object"),
    (LightingStrategyData, "lighting"),
    (FanStrategy, "fan"),
    (PlatLiftStrategy, "platlift"),
)


def placed_strategy_props(parsed, strategy_id: int) -> dict:
    """Custom-property dict for one parsed placed-object strategy."""
    props = {AVP_PROP_STRAT_TYPE: strategy_id}
    kind = None
    for cls, name in _PLACED_STRAT_NAMES:
        if isinstance(parsed, cls):
            kind = name
            break
    if isinstance(parsed, TrackStrategyData):
        kind = "track_destruct" if parsed.integrity is not None else "track"
        props[AVP_PROP_TRACK_POINTS] = tuple(
            e.point_no for e in parsed.point_effects)
        flat: list[int] = []
        for e in parsed.point_effects:
            for t in e.targets:
                flat.extend((t.target_id[0], t.target_id[1],
                             t.request, t.flags))
        props[AVP_PROP_TRACK_TARGETS] = tuple(flat)
        if parsed.integrity is not None:
            props[AVP_PROP_INTEGRITY] = parsed.integrity
            props[AVP_PROP_STRAT_TARGET_REQ] = parsed.target_request
            props[AVP_PROP_STRAT_TARGET_ID] = parsed.target_id
    elif kind == "new_simple_object":
        props[AVP_PROP_PICKUP_SUBTYPE] = parsed.extra_data
        props[AVP_PROP_MASS] = parsed.mass
        # game masks integrity to a byte when reading SimpleStrategy
        props[AVP_PROP_INTEGRITY] = parsed.integrity & 0xFF
        props[AVP_PROP_STRAT_FLAGS] = parsed.flags
        props[AVP_PROP_STRAT_TARGET_REQ] = parsed.target_request
        props[AVP_PROP_STRAT_TARGET_ID] = parsed.target_id
    elif kind == "lighting":
        props[AVP_PROP_LIGHTFX_TYPE] = parsed.light_type
        props[AVP_PROP_LIGHTFX_INIT] = parsed.init_state
        props[AVP_PROP_LIGHTFX_FADE_UP] = parsed.fade_up_speed
        props[AVP_PROP_LIGHTFX_FADE_DOWN] = parsed.fade_down_speed
        props[AVP_PROP_LIGHTFX_POST_UP] = parsed.post_fade_up_delay
        props[AVP_PROP_LIGHTFX_POST_DOWN] = parsed.post_fade_down_delay
    elif kind == "fan":
        props[AVP_PROP_FAN_SPEED_UP] = parsed.speed_up_time
        props[AVP_PROP_FAN_SLOW_DOWN] = parsed.slow_down_time
        props[AVP_PROP_FAN_WIND] = parsed.wind_strength
    elif kind == "platlift":
        props[AVP_PROP_STRAT_FLAGS] = parsed.flags
    elif isinstance(parsed, DoorStrategy):
        kind = "door"
        props[AVP_PROP_DOOR_FLAGS] = parsed.door_flags
        props[AVP_PROP_DOOR_TIME_OPEN] = parsed.time_to_open
        props[AVP_PROP_DOOR_TIME_CLOSE] = parsed.time_to_close
    if kind:
        props[AVP_PROP_STRAT_NAME] = kind
    return props


def frag_sound_props(sound) -> dict:
    """Custom-property dict for a parsed FragSound (raw source units,
    like the SOUNDOB2 range/volume props)."""
    if sound is None:
        return {}
    return {
        AVP_PROP_FRAG_SOUND_WAV: sound.wav_name,
        AVP_PROP_FRAG_SOUND_INNER: sound.inner_range,
        AVP_PROP_FRAG_SOUND_OUTER: sound.outer_range,
        AVP_PROP_FRAG_SOUND_VOLUME: sound.max_volume,
        AVP_PROP_FRAG_SOUND_PITCH: sound.pitch,
    }


def create_volume_box(name, vmin, vmax, scale, collection, props) -> object:
    """One cube empty spanning an AvP volume (centre + source size)."""
    lo, hi = _volume_corners(vmin, vmax, scale)
    centre = tuple((a + b) / 2.0 for a, b in zip(lo, hi))
    half = tuple(max((b - a) / 2.0, 0.0) for a, b in zip(lo, hi))
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = 'CUBE'
    e.empty_display_size = 1.0
    # Cube display spans 2 units at size 1, so scale = half extents
    # reproduces the source volume size on each axis.
    e.scale = half
    e.location = centre
    _apply_props(e, props)
    collection.objects.link(e)
    return e


def create_virtual_switch_objects(virtual_objects, base, scale,
                                  switches_collection,
                                  killzones_collection) -> tuple[int, int]:
    """Create objects for virtual switches/death volumes.

    AreaSwitch -> trigger-volume box; other switches -> sphere empty
    at the VOBJPROP location; DeathVolume -> volume box in the
    KillZones collection. Returns (switches_created, killzones_created).
    The caller gates on the import toggles; non-switch strategies
    (Message/Mission/...) are ignored here.
    """
    n_sw = n_kill = 0
    for vo in virtual_objects:
        parsed = vo.strategy
        if parsed is None:
            continue
        props = switch_props(parsed, scale)
        props[AVP_PROP_NAME] = vo.props.name
        props[AVP_PROP_ID] = vo.props.id
        obj_name = _safe_name(base, "vswitch", vo.props.name, n_sw + n_kill)
        if isinstance(parsed, DeathVolume):
            if killzones_collection is None:
                continue
            create_volume_box(obj_name, parsed.volume_min, parsed.volume_max,
                              scale, killzones_collection, props)
            n_kill += 1
        elif isinstance(parsed, AreaSwitch):
            if switches_collection is None:
                continue
            create_volume_box(obj_name, parsed.trigger_min,
                              parsed.trigger_max, scale,
                              switches_collection, props)
            n_sw += 1
        else:
            if switches_collection is None:
                continue
            loc = world_pos(vo.props.location, scale)
            create_empty(obj_name, loc, None, display='SPHERE',
                         size=0.5 * max(scale, 0.1),
                         collection=switches_collection, props=props)
            n_sw += 1
    return n_sw, n_kill


def objective_props(parsed) -> dict:
    """Custom-property dict for one parsed objective strategy."""
    if isinstance(parsed, TextMessage):
        return {
            AVP_PROP_TYPE: AVP_TYPE_MESSAGE,
            AVP_PROP_MESSAGE_STRING: parsed.message_string,
            AVP_PROP_FLAGS: parsed.flags,
        }
    if isinstance(parsed, MissionObjective):
        tflat = []
        for t in parsed.mission_targets:
            tflat.extend((t.target_mission[0], t.target_mission[1],
                          t.effect_on_target))
        rflat = []
        for r in parsed.request_targets:
            rflat.extend((r.target[0], r.target[1], r.request))
        return {
            AVP_PROP_TYPE: AVP_TYPE_MISSION,
            AVP_PROP_MISSION_DESC: parsed.description_string,
            AVP_PROP_MISSION_COMPLETE: parsed.complete_string,
            AVP_PROP_MISSION_NUMBER: parsed.mission_number,
            AVP_PROP_FLAGS: parsed.flags,
            AVP_PROP_MISSION_EFFECT: parsed.completion_effect,
            AVP_PROP_MISSION_TARGETS: tuple(tflat),
            AVP_PROP_MISSION_REQUESTS: tuple(rflat),
        }
    if isinstance(parsed, SelfDestruct):
        return {
            AVP_PROP_TYPE: AVP_TYPE_SELFDESTRUCT,
            AVP_PROP_SELFDESTRUCT_TIMER: parsed.timer,
        }
    return {}


OBJECTIVE_TYPES = (TextMessage, MissionObjective, SelfDestruct)


def create_altloc_objects(scan, base, scale, collection) -> int:
    """One empty per ALTLOCAT location (placements, generators,
    particle generators and SOUNDEXD sound extras).

    Positions are absolute AvP world coordinates (the game teleports
    objects to position*local_scale, Objsetup.cpp:567-576), so they
    convert with world_pos only - no parent offset. Orientation uses
    the stored quaternion in the same direct form as other markers.
    """
    n = 0

    def _emit(parent_name, parent_index, alt, tag_prefix):
        nonlocal n
        for j, loc in enumerate(alt.locations):
            obj_name = _safe_name(base, "altloc", f"{parent_name}_{j}", n)
            create_empty(
                obj_name, world_pos(loc.position, scale),
                loc.orientation, display='PLAIN_AXES',
                size=0.5 * max(scale, 0.1), collection=collection,
                props={
                    AVP_PROP_TYPE: AVP_TYPE_ALT_LOCATION,
                    AVP_PROP_NAME: parent_name,
                    AVP_PROP_ALTLOC_GROUP: alt.group,
                    AVP_PROP_ALTLOC_INDEX: j,
                    AVP_PROP_INDEX: parent_index,
                })
            n += 1

    for pi, alt in sorted(scan.altlocat_info.items()):
        oh = scan.all_obj_headers[pi] if pi < len(scan.all_obj_headers) else None
        parent_name = (oh.tag if oh and oh.tag else f"obj{pi}")
        _emit(parent_name, oh.index_num if oh else -1, alt, "placed")
    for gen_name, alt in sorted(scan.generator_altlocs.items()):
        _emit(gen_name, -1, alt, "generator")
    for pg in getattr(scan, "particle_generators", []):
        if pg.altloc is not None:
            _emit(pg.data.name, -1, pg.altloc, "particle")
    for snd_name, alt in sorted(getattr(scan, "sound_extras", {}).items()):
        if alt is not None:
            _emit(snd_name, -1, alt, "sound")
    return n


def create_particle_generator_empties(particle_generators, base, scale,
                                      collection) -> int:
    """One sphere empty per PARGENER emitter, with PARGENDA props and
    INDSOUND props when the emitter carries a sound chunk."""
    n = 0
    for pg in particle_generators:
        d = pg.data
        props = {
            AVP_PROP_TYPE: AVP_TYPE_PARTICLE_GEN,
            AVP_PROP_NAME: d.name,
            AVP_PROP_PARGEN_TYPE: d.type,
            AVP_PROP_FLAGS: d.flags,
            AVP_PROP_PARGEN_TIME: d.time,
            AVP_PROP_PARGEN_PROB: d.probability,
            AVP_PROP_PARGEN_SPEED: d.speed,
            AVP_PROP_PARGEN_QUANTITY: d.quantity,
            AVP_PROP_PARGEN_ID: tuple(d.id),
            AVP_PROP_PARGEN_PARENT: tuple(d.parent_id),
        }
        if pg.sound is not None:
            s = pg.sound
            props[AVP_PROP_IND_SOUND_INDEX] = s.index
            props[AVP_PROP_IND_SOUND_WAV] = s.wav_name
            props[AVP_PROP_IND_SOUND_INNER] = s.inner_range
            props[AVP_PROP_IND_SOUND_OUTER] = s.outer_range
            props[AVP_PROP_IND_SOUND_VOLUME] = s.max_volume
            props[AVP_PROP_IND_SOUND_PITCH] = s.pitch
            props[AVP_PROP_IND_SOUND_EXTRA] = tuple(s.extra_data)
            props[AVP_PROP_IND_SOUND_FLAGS] = s.flags
        obj_name = _safe_name(base, "pargen", d.name, n)
        create_empty(obj_name, world_pos(d.location, scale),
                     d.orientation, display='SPHERE',
                     size=0.5 * max(scale, 0.1),
                     collection=collection, props=props)
        n += 1
    return n


def create_objective_objects(virtual_objects, base, scale, collection) -> int:
    """One sphere empty per virtual Message/Mission/SelfDestruct object."""
    n = 0
    for vo in virtual_objects:
        if not isinstance(vo.strategy, OBJECTIVE_TYPES):
            continue
        props = objective_props(vo.strategy)
        props[AVP_PROP_NAME] = vo.props.name
        props[AVP_PROP_ID] = vo.props.id
        obj_name = _safe_name(base, "objective", vo.props.name, n)
        loc = world_pos(vo.props.location, scale)
        create_empty(obj_name, loc, None, display='SPHERE',
                     size=0.5 * max(scale, 0.1),
                     collection=collection, props=props)
        n += 1
    return n
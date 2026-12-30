# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AdiJager

"""Bake OBJTRAK2 level tracks as NLA strips on dedicated Empty objects.

AvP level animation has two separate systems:

  - OBANALLS: character skeletons (see char_baker.py), bone-local
    frames relative to the parent bone.
  - OBJTRAK2: level tracks (doors, lifts, rotating fans, moving
    platforms). Each track is a list of sections; every section is a
    piecewise-linear (or slerp'd) movement from pivot_start to
    pivot_end with a quaternion rotation from quat_start to quat_end.

This module handles OBJTRAK2. Each track is baked onto its own Empty
object, with one location+quaternion keyframe pair per section
boundary. The Empty is placed at the track's pivot_start position
(AvP -> Blender axis conversion applied).

Each baked Empty records its parent placement (`avp_track_parent`)
and the placement's TRAKSOUN sounds as custom properties. Parenting
the animation onto the driven mesh itself is a future improvement -
for now every track gets a visually distinct Empty so the animation
can be inspected in the viewport.
"""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Quaternion, Vector

from .props import (
    AVP_PROP_TRACK_END_POINTS, AVP_PROP_TRACK_END_QUATS,
    AVP_PROP_TRACK_FLAGS, AVP_PROP_TRACK_OFFSETS, AVP_PROP_TRACK_PARENT,
    AVP_PROP_TRACK_PARENT_INDEX, AVP_PROP_TRACK_SECTIONS,
    AVP_PROP_TRACK_SOUND_COUNT, AVP_PROP_TRACK_SOUND_PREFIX,
    AVP_PROP_TRACK_START_POINTS, AVP_PROP_TRACK_START_QUATS,
    AVP_PROP_TRACK_TIMER, AVP_PROP_TRACK_TIMES,
)
from .utils import apply_axis, log, world_pos
from .parsers.level_track import parse_objtrak2, LevelTrack


_R_AXIS_MAT3 = Matrix.Rotation(-math.pi / 2.0, 3, 'X')
_R_AXIS_QUAT = _R_AXIS_MAT3.to_quaternion()


def _pivot_to_blender(pivot, scale: float) -> Vector:
    """Convert an AvP pivot position to Blender world coordinates."""
    vx, vy, vz = apply_axis(pivot[0], pivot[1], pivot[2])
    return Vector((vx * scale, vy * scale, vz * scale))


def _quat_to_blender(q) -> Quaternion:
    """Convert an AvP quaternion (x, y, z, w) to Blender space."""
    qx, qy, qz, qw = q
    q_avp = Quaternion((qw, qx, qy, qz))
    return _R_AXIS_QUAT @ q_avp


def track_section_props(track: LevelTrack, scale: float) -> dict:
    """Properties with every section of a track, in file order.

    The baked strip gives every section the same length and shares one
    keyframe between the end of a section and the start of the next, so
    the times, the offsets and any jump between sections are kept here.
    """
    sections = track.sections
    return {
        AVP_PROP_TRACK_TIMES: [s.time_for_section for s in sections],
        AVP_PROP_TRACK_START_POINTS: [
            c for s in sections for c in world_pos(s.pivot_start, scale)],
        AVP_PROP_TRACK_END_POINTS: [
            c for s in sections for c in world_pos(s.pivot_end, scale)],
        AVP_PROP_TRACK_START_QUATS: [
            c for s in sections for c in s.quat_start],
        AVP_PROP_TRACK_END_QUATS: [c for s in sections for c in s.quat_end],
        AVP_PROP_TRACK_OFFSETS: [
            c for s in sections for c in world_pos(s.object_offset, scale)],
    }


def bake_level_tracks(scan, base: str, cols, scale: float,
                      fps: int = 60,
                      section_seconds: float = 1.0) -> tuple[int, int, int]:
    """Bake every OBJTRAK2 chunk as an NLA strip on a dedicated Empty.

    Returns (num_tracks_baked, num_strips_created, max_frame).
    section_seconds controls the per-section duration in the baked
    animation: each section becomes round(section_seconds * fps)
    Blender frames.
    """
    if not scan.objtrak_list:
        return 0, 0, 1

    anim_col = cols.get("animations")
    if anim_col is None:
        log.warning("  bake_level_tracks: no animations collection")
        return 0, 0, 1

    section_frames = max(1, int(round(section_seconds * fps)))

    n_tracks = 0
    n_strips = 0
    max_frame = 1
    n_unparsed = 0

    # Late import to avoid a circular dependency at module load time.
    from .char_baker import _iter_action_fcurves

    # Placement bindings keyed by track payload (FIFO per payload, so
    # identical tracks on different objects keep their own parents).
    bindings: dict[bytes, list] = {}
    for _pi, (_tpayload, _sounds) in getattr(scan, "track_info", {}).items():
        if _tpayload is not None:
            bindings.setdefault(_tpayload, []).append((_pi, _sounds))

    for i, payload in enumerate(scan.objtrak_list):
        track = parse_objtrak2(payload)
        if track is None or not track.sections:
            n_unparsed += 1
            continue

        name = f"{base}_track_{i:03d}"
        empty = bpy.data.objects.new(name, None)
        empty.empty_display_type = 'SPHERE'
        empty.empty_display_size = 0.5
        anim_col.objects.link(empty)
        for _k, _v in ((AVP_PROP_TRACK_FLAGS, track.flags),
                       (AVP_PROP_TRACK_TIMER, track.timer_start),
                       (AVP_PROP_TRACK_SECTIONS, len(track.sections)),
                       *track_section_props(track, scale).items()):
            try:
                empty[_k] = _v
            except (TypeError, ValueError):
                pass

        # Placement binding: parent object tag + TRAKSOUN sounds
        # (first chunk per role wins, mirroring setup_track_sound).
        _queue = bindings.get(payload)
        if _queue:
            _pi, _sounds = _queue.pop(0)
            _headers = getattr(scan, "all_obj_headers", [])
            if 0 <= _pi < len(_headers):
                _tag = getattr(_headers[_pi], "tag", "") or ""
                try:
                    empty[AVP_PROP_TRACK_PARENT] = _tag
                    empty[AVP_PROP_TRACK_PARENT_INDEX] = \
                        _headers[_pi].index_num
                except (TypeError, ValueError):
                    pass
            _seen_roles: set[str] = set()
            _stored = 0
            for _snd in _sounds:
                if _snd.role in _seen_roles:
                    continue
                _seen_roles.add(_snd.role)
                _base = f"{AVP_PROP_TRACK_SOUND_PREFIX}_{_snd.role}"
                for _suffix, _val in (
                        ("wav", _snd.wav_name), ("inner", _snd.inner_range),
                        ("outer", _snd.outer_range),
                        ("volume", _snd.max_volume), ("pitch", _snd.pitch),
                        ("flags", _snd.flags), ("index", _snd.index)):
                    try:
                        empty[f"{_base}_{_suffix}"] = _val
                    except (TypeError, ValueError):
                        pass
                _stored += 1
            if _stored:
                try:
                    empty[AVP_PROP_TRACK_SOUND_COUNT] = _stored
                except (TypeError, ValueError):
                    pass

        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        empty.rotation_mode = 'QUATERNION'
        anim = empty.animation_data_create()
        anim.action = action

        current_frame = 1
        prev_rot = None
        for j, section in enumerate(track.sections):
            # Start of section - keyframe at current_frame
            loc_s = _pivot_to_blender(section.pivot_start, scale)
            rot_s = _quat_to_blender(section.quat_start)
            # Same sign as the key before, or Blender turns the long way.
            if prev_rot is not None:
                rot_s.make_compatible(prev_rot)
            empty.location = loc_s
            empty.rotation_quaternion = rot_s
            empty.keyframe_insert("location", frame=current_frame)
            empty.keyframe_insert("rotation_quaternion",
                                  frame=current_frame)

            # End of section - keyframe at current_frame + section_frames
            loc_e = _pivot_to_blender(section.pivot_end, scale)
            rot_e = _quat_to_blender(section.quat_end)
            rot_e.make_compatible(rot_s)
            prev_rot = rot_e
            end_frame = current_frame + section_frames
            empty.location = loc_e
            empty.rotation_quaternion = rot_e
            empty.keyframe_insert("location", frame=end_frame)
            empty.keyframe_insert("rotation_quaternion", frame=end_frame)

            current_frame = end_frame
            if current_frame > max_frame:
                max_frame = current_frame

        # LINEAR interpolation between keyframes - Blender's default
        # quaternion linear interpolation matches the runtime's slerp
        # closely enough for preview purposes.
        for fc in _iter_action_fcurves(action):
            for kp in fc.keyframe_points:
                kp.interpolation = 'LINEAR'

        track_nla = anim.nla_tracks.new()
        track_nla.name = f"track_{i:03d}"
        strip = track_nla.strips.new(f"track_{i:03d}", 1, action)
        strip.name = f"track_{i:03d}"
        # Leave unmuted so the user immediately sees motion.
        track_nla.mute = False

        anim.action = None
        n_tracks += 1
        n_strips += 1

    if n_unparsed:
        log.warning(f"  {n_unparsed} OBJTRAK2 chunk(s) could not be parsed")

    # Sync scene FPS so preview runs at the same speed as the bake grid.
    scene = bpy.context.scene
    prev_fps = scene.render.fps
    scene.render.fps = max(1, int(fps))
    scene.render.fps_base = 1.0
    if prev_fps != scene.render.fps:
        log.info(f"  Scene FPS: {prev_fps} -> {scene.render.fps} "
                 f"(level track timing)")
    if scene.frame_end < max_frame:
        scene.frame_end = max_frame
    scene.frame_start = 1
    scene.frame_set(1)

    return n_tracks, n_strips, max_frame
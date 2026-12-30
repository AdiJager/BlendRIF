"""Tests that baked rotations take the short way round.

q and -q are the same rotation, so two keys next to each other can have
opposite signs, and Blender, which interpolates
the four numbers one by one, would turn the long way between them. The
game's own slerp negates one of the two (track.c, Preprocess_Track_Controller).
"""

from __future__ import annotations

import math
import unittest
from types import SimpleNamespace

import bpy
from mathutils import Quaternion

from avp_rif_importer.char_baker import _iter_action_fcurves, bake_character_nla
from avp_rif_importer.level_baker import bake_level_tracks

from .test_char_baker import _frame, _seq
from .test_parsers_level_track import _payload, _section


def _turn(degrees: float, sign: float = 1.0) -> tuple:
    """Rotation about the file's Y axis as (x, y, z, w)."""
    half = math.radians(degrees) / 2.0
    return (0.0, sign * math.sin(half), 0.0, sign * math.cos(half))


def _rotation_at(action, frame: float) -> Quaternion:
    values = [0.0] * 4
    for fcurve in _iter_action_fcurves(action):
        if fcurve.data_path == "rotation_quaternion":
            values[fcurve.array_index] = fcurve.evaluate(frame)
    return Quaternion(values).normalized()


def _angle(a: Quaternion, b: Quaternion) -> float:
    return math.degrees(2.0 * math.acos(min(1.0, abs(a.dot(b)))))


class TestRotationSigns(unittest.TestCase):
    def setUp(self):
        self.collection = bpy.data.collections.new("RotationSignsTest")

    def tearDown(self):
        for obj in list(self.collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(self.collection)
        for action in list(bpy.data.actions):
            if action.name.startswith("RotationSignsTest"):
                bpy.data.actions.remove(action)

    def _assert_short_way(self, action, first, last):
        start = _rotation_at(action, first)
        self.assertAlmostEqual(_angle(start, _rotation_at(action, last)),
                               20.0, places=2)
        halfway = _rotation_at(action, (first + last) / 2.0)
        self.assertAlmostEqual(_angle(start, halfway), 10.0, places=2)

    def test_character_keys(self):
        """The rotation is read out of a matrix, which gives q for a turn
        below 180 degrees and -q for one above it."""
        bone = bpy.data.objects.new("RotationSignsTest_bone", None)
        bone["avp_tag"] = "bone"
        self.collection.objects.link(bone)
        sequence = _seq([_frame(_turn(170.0)), _frame(_turn(190.0))],
                        sequence_time=1000)
        sequence.label = lambda: "seq0_sub0"
        scan = SimpleNamespace(
            char_bones=[SimpleNamespace(
                name="bone", parent_name=None,
                anim=SimpleNamespace(sequences=[sequence]))],
            all_obj_headers=[])
        bake_character_nla(scan, {"geometry": self.collection}, 1.0, fps=60)
        self._assert_short_way(
            bpy.data.actions["RotationSignsTest_bone.seq0_sub0"], 1, 61)

    def test_level_track_sections(self):
        payload = _payload(2, _section(qs=_turn(-20.0), qe=_turn(0.0))
                           + _section(qs=_turn(0.0), qe=_turn(20.0, -1.0)))
        scan = SimpleNamespace(objtrak_list=[payload], track_info={},
                               all_obj_headers=[])
        bake_level_tracks(scan, "RotationSignsTest",
                          {"animations": self.collection}, 1.0)
        action = bpy.data.actions["RotationSignsTest_track_000"]
        self._assert_short_way(action, 1, 61)
        self._assert_short_way(action, 61, 121)


if __name__ == "__main__":
    unittest.main()

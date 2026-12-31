"""Tests that a baked action tells how long its sequence is in the file, and
whether the game plays it round and round.

A length of 0 leaves it to the game, and 478 of the 1011 shipped sequences
have it. In Blender such a sequence lasts a second like any other.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

import bpy

from avp_rif_importer.char_baker import bake_character_nla
from avp_rif_importer.props import AVP_PROP_SEQUENCE_LOOPS, AVP_PROP_SEQUENCE_TIME

from .test_char_baker import _frame, _seq


class TestSequenceTime(unittest.TestCase):
    def setUp(self):
        self.collection = bpy.data.collections.new("SequenceTimeTest")
        self.bone = bpy.data.objects.new("SequenceTimeTest_bone", None)
        self.bone["avp_tag"] = "bone"
        self.collection.objects.link(self.bone)

    def tearDown(self):
        bpy.data.objects.remove(self.bone, do_unlink=True)
        bpy.data.collections.remove(self.collection)
        for action in list(bpy.data.actions):
            if action.name.startswith("SequenceTimeTest"):
                bpy.data.actions.remove(action)

    def test_length_and_loop_in_the_file(self):
        holds = [_frame(at_frame_no=0), _frame(at_frame_no=65530)]
        loops = [_frame(at_frame_no=0), _frame(at_frame_no=65000)]
        scan = SimpleNamespace(
            char_bones=[SimpleNamespace(
                name="bone", parent_name=None,
                anim=SimpleNamespace(sequences=[
                    _seq(holds, 0, 0, sequence_time=1000),
                    _seq(loops, 1, 0, sequence_time=0),
                    _seq(holds[:1], 2, 0, sequence_time=500),
                    _seq(holds[:1], 3, 0, sequence_time=0)]))],
            all_obj_headers=[])
        bake_character_nla(scan, {"geometry": self.collection}, 1.0, fps=60)
        found = {
            track.name: (action[AVP_PROP_SEQUENCE_TIME],
                         action[AVP_PROP_SEQUENCE_LOOPS],
                         action.frame_range[1])
            for track in self.bone.animation_data.nla_tracks
            for action in [track.strips[0].action]}
        self.assertEqual(found, {"seq0_sub0": (1000, False, 61.0),
                                 "seq1_sub0": (0, True, 61.0),
                                 "seq2_sub0": (500, False, 31.0),
                                 "seq3_sub0": (0, False, 1.0)})
        shown = [track.name for track in self.bone.animation_data.nla_tracks
                 if not track.mute]
        self.assertEqual(shown, ["seq0_sub0"])


if __name__ == "__main__":
    unittest.main()

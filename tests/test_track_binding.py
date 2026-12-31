"""Tests for OBJTRAK2 placement binding and TRAKSOUN sound props.

Synthetic RBOBJECT (OBJHEAD1 + OBJTRAK2 + TRAKSOUN start/mid/duplicate-mid)
flows through collect_rbobject and RifScanner.scan into
``scan.track_info``; the level baker then stamps the parent tag and
first-per-role sound props onto the track Empty.
"""

from __future__ import annotations

import struct
import unittest
from types import SimpleNamespace

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.chunks import collect_rbobject

from ._helpers import cstr, make_chunk
from .test_parsers_level_track import _payload, _section
from .test_parsers_shapes import _make_objhead1


def _traksoun(index, wav, inner=5000, outer=40000, vol=100, pitch=0, flags=1):
    return struct.pack("<IIiiii", inner, outer, vol, pitch, flags, index) \
        + cstr(wav)


def _track_payload() -> bytes:
    return _payload(1, _section(), flags=3, timer_start=7)


def _rbobject() -> bytes:
    payload = make_chunk(Chunk.OBJHEAD1,
                         _make_objhead1(flags=0x200, name="lift01"))
    payload += make_chunk(Chunk.OBJTRAK2, _track_payload())
    payload += make_chunk(Chunk.TRAKSOUN, _traksoun(1, "start.wav"))
    payload += make_chunk(Chunk.TRAKSOUN, _traksoun(0, "mid.wav", flags=0))
    payload += make_chunk(Chunk.TRAKSOUN, _traksoun(0, "mid_dup.wav"))
    return make_chunk("RBOBJECT", payload)


class TestCollectTrackBinding(unittest.TestCase):
    def test_collect_rbobject_fields(self):
        objs = collect_rbobject(_rbobject())
        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0].trak, _track_payload())
        self.assertEqual(len(objs[0].traksoun), 3)

    def test_scan_track_info(self):
        from avp_rif_importer.scan import RifScanner

        scan = RifScanner(fallback_level_name="synthetic").scan(_rbobject())
        self.assertIn(0, scan.track_info)
        payload, sounds = scan.track_info[0]
        self.assertEqual(payload, _track_payload())
        self.assertEqual([s.role for s in sounds], ["start", "mid", "mid"])
        self.assertEqual(sounds[1].wav_name, "mid.wav")


class TestTrackSectionProps(unittest.TestCase):
    def test_every_section_in_file_order(self):
        from avp_rif_importer.level_baker import track_section_props
        from avp_rif_importer.parsers.level_track import parse_objtrak2

        track = parse_objtrak2(_payload(2, _section(tfs=65536) + _section(
            qs=(0.0, 0.0, 1.0, 0.0), qe=(0.0, 0.0, 0.0, -1.0),
            ps=(100, 0, 0), pe=(100, -200, 300), oo=(0, 0, 0), tfs=131072)))
        self.assertEqual(track_section_props(track, 1.0), {
            "avp_track_section_times": [65536, 131072],
            "avp_track_start_points": [0, 0, 0, 100, 0, 0],
            "avp_track_end_points": [100, 0, 0, 100, 300, 200],
            "avp_track_start_quats": [1, 0, 0, 0, 0, 0, 1, 0],
            "avp_track_end_quats": [0, 1, 0, 0, 0, 0, 0, -1],
            "avp_track_offsets": [1, 3, -2, 0, 0, 0],
        })


class TestBakeTrackProps(unittest.TestCase):
    def test_bake_stamps_parent_and_sounds(self):
        import bpy

        from avp_rif_importer.level_baker import bake_level_tracks
        from avp_rif_importer.parsers.level_track import parse_traksoun
        from avp_rif_importer.props import (
            AVP_PROP_TRACK_PARENT, AVP_PROP_TRACK_SOUND_COUNT,
            AVP_PROP_TRACK_SOUND_PREFIX,
        )

        sounds = tuple(parse_traksoun(p) for p in (
            _traksoun(1, "start.wav"), _traksoun(0, "mid.wav", flags=0),
            _traksoun(0, "mid_dup.wav")))
        stub = SimpleNamespace(
            objtrak_list=[_track_payload()],
            track_info={0: (_track_payload(), sounds)},
            all_obj_headers=[SimpleNamespace(tag="lift01", index_num=42)],
        )
        col = bpy.data.collections.new("TrackBindingTest")
        try:
            n_tracks, _n_strips, _mf = bake_level_tracks(
                stub, "TestLvl", {"animations": col}, 1.0)
            self.assertEqual(n_tracks, 1)
            empty = bpy.data.objects.get("TestLvl_track_000")
            self.assertIsNotNone(empty)
            self.assertEqual(empty[AVP_PROP_TRACK_PARENT], "lift01")
            self.assertEqual(empty["avp_track_parent_index"], 42)
            self.assertEqual(list(empty["avp_track_section_times"]), [10])
            self.assertEqual(empty[AVP_PROP_TRACK_SOUND_COUNT], 2)
            p = AVP_PROP_TRACK_SOUND_PREFIX
            self.assertEqual(empty[f"{p}_start_wav"], "start.wav")
            self.assertEqual(empty[f"{p}_start_inner"], 5000)
            # First mid wins (runtime semantics); duplicate dropped.
            self.assertEqual(empty[f"{p}_mid_wav"], "mid.wav")
            self.assertEqual(empty[f"{p}_mid_flags"], 0)
        finally:
            for obj in list(bpy.data.objects):
                if obj.name.startswith("TestLvl_track"):
                    bpy.data.objects.remove(obj, do_unlink=True)
            for act in list(bpy.data.actions):
                if act.name.startswith("TestLvl_track"):
                    bpy.data.actions.remove(act)
            bpy.data.collections.remove(col)


if __name__ == "__main__":
    unittest.main()

"""Tests for PLACHIER extra children: PLHISEQU sequences, INDSOUND
and AVPSTRAT as props on hierarchy empties (layouts hierplace.cpp).
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.parsers.markers import (
    HierarchyExtra, parse_indsound, parse_plhisequ,
)

from ._helpers import cstr, make_chunk, pad4


def _plhisequ(index=0, sequence=2, sub=1, time=1500, flags=3,
              sounds=((4, 100, 900),), extra=(7, 8)):
    out = struct.pack("<iiiiii", index, sequence, sub, time, flags,
                      len(sounds))
    for s in sounds:
        out += struct.pack("<iii", *s)
    out += struct.pack("<i", len(extra))
    for e in extra:
        out += struct.pack("<i", e)
    return out


def _indsound(wav="hier.wav", index=1):
    body = struct.pack("<i", index) + cstr(wav)
    body = pad4(body)
    return body + struct.pack("<iiiii", 100, 2000, 90, 5, 1) \
        + struct.pack("<i", 0)


def _plachidt(name="fan01"):
    return pad4(cstr(name)) + struct.pack("<i", 3) \
        + struct.pack("<iii", 10, 20, 30) \
        + struct.pack("<ffff", 0.0, 0.0, 0.0, 1.0) \
        + struct.pack("<iii", 11, 22, 0)


def _plachier_stream(with_strategy=True):
    inner = make_chunk(Chunk.PLACHIDT, _plachidt())
    if with_strategy:
        strat = b"\x00" * 8 + struct.pack("<i", 999) + b"\x00" * 8 \
            + struct.pack("<i", 0) + b"\x00" * 16
        inner += make_chunk(Chunk.AVPSTRAT, strat)
    inner += make_chunk(Chunk.PLHISEQU, _plhisequ())
    inner += make_chunk(Chunk.INDSOUND, _indsound())
    return make_chunk("PLACHIER", inner)


class TestParsePlhisequ(unittest.TestCase):
    def test_fields(self):
        seq = parse_plhisequ(_plhisequ())
        self.assertIsNotNone(seq)
        self.assertEqual((seq.index, seq.sequence, seq.sub_sequence,
                          seq.time, seq.flags), (0, 2, 1, 1500, 3))
        self.assertEqual(len(seq.sounds), 1)
        self.assertEqual((seq.sounds[0].sound_index,
                          seq.sounds[0].start_time, seq.sounds[0].end_time),
                         (4, 100, 900))
        self.assertEqual(seq.extra_data, (7, 8))

    def test_malformed(self):
        self.assertIsNone(parse_plhisequ(b"\x00" * 10))
        self.assertIsNone(parse_plhisequ(
            struct.pack("<iiiiii", 0, 0, 0, 0, 0, 5000)))
        # truncated timed-sound list
        self.assertIsNone(parse_plhisequ(
            struct.pack("<iiiiii", 0, 0, 0, 0, 0, 2)
            + struct.pack("<iii", 1, 2, 3)))


class TestScanPlachierExtras(unittest.TestCase):
    def test_scan_groups_extras(self):
        from avp_rif_importer.scan import RifScanner

        scan = RifScanner(fallback_level_name="synthetic").scan(
            _plachier_stream())
        self.assertEqual(len(scan.placed), 1)
        self.assertIn(0, scan.hier_extras)
        extra = scan.hier_extras[0]
        self.assertEqual(len(extra.sequences), 1)
        self.assertEqual(extra.sequences[0].time, 1500)
        self.assertIsNotNone(extra.sound)
        self.assertEqual(extra.sound.wav_name, "hier.wav")
        self.assertEqual(extra.strategy_id, 999)


class TestHierarchyEmptyProps(unittest.TestCase):
    def test_bake_props(self):
        import bpy

        from avp_rif_importer.empties import create_placed_hierarchy_empties

        seq = parse_plhisequ(_plhisequ())
        snd = parse_indsound(_indsound())
        extras = {0: HierarchyExtra(sequences=(seq,), sound=snd,
                                    strategy=None, strategy_id=999)}
        placed = [{Chunk.PLACHIDT: [_plachidt()]}]
        col = bpy.data.collections.new("PlachierTest")
        try:
            n = create_placed_hierarchy_empties(
                placed, "TestLvl", 1.0, col, extras=extras)
            self.assertEqual(n, 1)
            obj = next(iter(col.objects))
            self.assertEqual(obj["avp_hier_seq_count"], 1)
            self.assertEqual(obj["avp_hier_seq_0_time"], 1500)
            self.assertEqual(tuple(obj["avp_hier_seq_0_sounds"]), (4, 100, 900))
            self.assertEqual(obj["avp_hier_seq_0_sound_count"], 1)
            self.assertEqual(tuple(obj["avp_hier_seq_0_extra"]), (7, 8))
            self.assertEqual(obj["avp_ind_sound_wav"], "hier.wav")
            self.assertEqual(obj["avp_ind_sound_index"], 1)
            self.assertEqual(obj["avp_hier_strategy_id"], 999)
        finally:
            for obj in list(bpy.data.objects):
                if obj.name.startswith("TestLvl_hier"):
                    bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)


if __name__ == "__main__":
    unittest.main()

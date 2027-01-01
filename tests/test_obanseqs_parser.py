"""Tests for the OBANSEQS hierarchical character-animation format:
container/sequence/frame parsing (frames sorted by frame_ref_no)
and tree-walker priority (OBANALLS wins when both are present).
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.char_anim import (
    parse_obanseqs, parse_objchier_tree,
)

from ._helpers import cstr, make_chunk, pad4


def _frame(ref_no, at_no, quat=(0.0, 0.0, 0.0, 1.0), trans=(1, 2, 3),
           flags=0, extra=()):
    out = struct.pack("<ffff", *quat)
    out += struct.pack("<iii", *trans)
    out += struct.pack("<iiI", at_no, ref_no, flags & 0xFFFFFFFF)
    out += struct.pack("<i", len(extra))
    for e in extra:
        out += struct.pack("<i", e)
    return make_chunk("OBASEQFR", out)


def _sequence(seq_no=4, sub_no=1, time_ms=800, frames=(), name="run",
              extra=(9,)):
    head = struct.pack("<iii", len(frames), seq_no, sub_no) \
        + struct.pack("<i", len(extra)) \
        + b"".join(struct.pack("<i", e) for e in extra) \
        + cstr(name)
    body = make_chunk("OBASEQHD", head)
    if time_ms is not None:
        body += make_chunk("OBASEQTM", struct.pack("<I", time_ms))
    body += b"".join(frames)
    return make_chunk("OBANSEQC", body)


def _container(*seqs):
    return b"".join(seqs)


class TestParseObanseqs(unittest.TestCase):
    def test_sequences_sorted_by_ref(self):
        # File order: ref 2, ref 0 (delta+sound), ref 1.
        frames = (
            _frame(ref_no=2, at_no=300, quat=(0.0, 0.0, 1.0, 0.0)),
            _frame(ref_no=0, at_no=0, flags=0x80000000 | (3 << 24)),
            _frame(ref_no=1, at_no=100, trans=(4, 5, 6)),
        )
        container = _container(
            _sequence(frames=frames),
            _sequence(seq_no=5, sub_no=0, time_ms=None,
                      frames=(_frame(ref_no=0, at_no=0),), name="idle"))
        parsed = parse_obanseqs(container)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.num_sequences, 2)
        s0 = parsed.sequences[0]
        self.assertEqual((s0.sequence_number, s0.sub_sequence_number), (4, 1))
        self.assertEqual(s0.sequence_time, 800)
        self.assertEqual([f.at_frame_no for f in s0.frames], [0, 100, 300])
        self.assertTrue(s0.frames[0].is_delta())
        self.assertEqual(s0.frames[0].sound_index(), 3)
        self.assertEqual(s0.frames[1].transform, (4, 5, 6))
        s1 = parsed.sequences[1]
        self.assertEqual(s1.sequence_time, 0)  # no OBASEQTM chunk

    def test_malformed_sequence_skipped(self):
        bad = make_chunk("OBANSEQC",
                         make_chunk("OBASEQHD", b"\x01\x02"))
        good = _sequence(frames=(_frame(ref_no=0, at_no=0),))
        parsed = parse_obanseqs(_container(bad, good))
        self.assertIsNotNone(parsed)
        self.assertEqual(len(parsed.sequences), 1)

    def test_empty_container(self):
        self.assertIsNone(parse_obanseqs(b""))
        self.assertIsNone(parse_obanseqs(b"\x00" * 32))


def _obanalls_payload():
    frame = struct.pack("<ffff", 0.0, 0.0, 0.0, 1.0) \
        + struct.pack("<iii", 0, 0, 0) + struct.pack("<ii", 0, 0)
    return struct.pack("<i", 1) + struct.pack("<iiii", 1, 9, 0, 100) + frame


class TestTreePriority(unittest.TestCase):
    def _tree(self, *extra_chunks):
        hierd = struct.pack("<i", 0) + cstr("bone01")
        body = make_chunk("OBJHIERD", hierd) + b"".join(extra_chunks)
        return make_chunk("OBJCHIER", body)

    def test_obanseqs_fallback(self):
        seqs = _container(_sequence(frames=(_frame(ref_no=0, at_no=0),)))
        bones, anims = parse_objchier_tree(
            self._tree(make_chunk("OBANSEQS", seqs)))
        self.assertEqual(len(bones), 1)
        self.assertIsNotNone(bones[0].anim)
        self.assertEqual(len(anims), 1)

    def test_obanalls_wins(self):
        seqs = _container(_sequence(frames=(_frame(ref_no=0, at_no=0),)))
        bones, anims = parse_objchier_tree(self._tree(
            make_chunk("OBANSEQS", seqs),
            make_chunk("OBANALLS", _obanalls_payload())))
        self.assertEqual(len(bones), 1)
        self.assertEqual(bones[0].anim.sequences[0].sequence_number, 9)


if __name__ == "__main__":
    unittest.main()

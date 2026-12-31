"""Tests for TEXTANIM control-data props (phase A): parser layout
(ANIMCHUNK.CPP), SHPMRGDT merge data, scan lists and the
avp_textanim_* / avp_mrgdt props stamped on meshes.
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.shapes import parse_shpmrgdt, parse_textanim

from ._helpers import make_chunk


def _textanim_payload():
    out = struct.pack("<i", 1)  # NumPolys
    out += struct.pack("<iiiiii", 3, 7, 2, 2, 1, 9)  # poly id seqs verts flags ident
    # seq 0: speed, flags, frames=2, spares; textures; uvcoords 2*2*2
    out += struct.pack("<iiiii", 100, 2, 2, 0, 0)
    out += struct.pack("<ii", 11, 12)
    out += struct.pack("<8i", 1, 2, 3, 4, 5, 6, 7, 8)
    # seq 1: frames=1
    out += struct.pack("<iiiii", 0, 0, 1, 0, 0)
    out += struct.pack("<i", 13)
    out += struct.pack("<4i", 21, 22, 23, 24)
    return out


class TestParseTextanim(unittest.TestCase):
    def test_entries(self):
        entries = parse_textanim(_textanim_payload())
        self.assertIsNotNone(entries)
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual((e.poly, e.tex_id, e.num_verts, e.anim_flags,
                          e.identifier), (3, 7, 2, 1, 9))
        self.assertEqual(len(e.sequences), 2)
        s0 = e.sequences[0]
        self.assertEqual((s0.speed, s0.flags), (100, 2))
        self.assertEqual(s0.textures, (11, 12))
        self.assertEqual(s0.uvcoords, (1, 2, 3, 4, 5, 6, 7, 8))
        self.assertEqual(e.sequences[1].textures, (13,))

    def test_malformed(self):
        self.assertIsNone(parse_textanim(b"\x01\x02"))
        self.assertIsNone(parse_textanim(_textanim_payload()[:-4]))
        huge = struct.pack("<i", 999999)
        self.assertIsNone(parse_textanim(huge))


class TestParseShpmrgdt(unittest.TestCase):
    def test_values(self):
        data = struct.pack("<iii", -1, 2, -1)
        self.assertEqual(parse_shpmrgdt(data), (-1, 2, -1))

    def test_odd_length_rejected(self):
        self.assertIsNone(parse_shpmrgdt(b"\x01\x02\x03"))
        self.assertIsNone(parse_shpmrgdt(b""))


class TestScanTextanim(unittest.TestCase):
    def test_scan_lists(self):
        from avp_rif_importer.scan import RifScanner

        rebshape = make_chunk("SHPHEAD1", b"\x00" * 64) \
            + make_chunk("TEXTANIM", _textanim_payload()) \
            + make_chunk("SHPMRGDT", struct.pack("<iii", -1, 2, -1))
        stream = make_chunk("REBSHAPE", rebshape)
        scan = RifScanner(fallback_level_name="synthetic").scan(stream)
        self.assertEqual(len(scan.shape_textanim), 1)
        self.assertIsNotNone(scan.shape_textanim[0])
        self.assertEqual(scan.shape_textanim[0][0].poly, 3)
        self.assertEqual(scan.shape_mrgdt[0], (-1, 2, -1))


class TestApplyTextanimProps(unittest.TestCase):
    def test_props_on_object(self):
        import bpy

        from avp_rif_importer.stages_geometry import _apply_textanim_props

        entries = parse_textanim(_textanim_payload())
        obj = bpy.data.objects.new("TextanimTest", None)
        try:
            _apply_textanim_props(obj, entries, (-1, 2, -1))
            self.assertEqual(obj["avp_textanim_count"], 1)
            self.assertEqual(obj["avp_textanim_0_poly"], 3)
            self.assertEqual(obj["avp_textanim_0_seq_count"], 2)
            self.assertEqual(obj["avp_textanim_0_seq0_speed"], 100)
            self.assertEqual(tuple(obj["avp_textanim_0_seq0_textures"]),
                             (11, 12))
            self.assertEqual(tuple(obj["avp_textanim_0_seq0_uvcoords"]),
                             (1, 2, 3, 4, 5, 6, 7, 8))
            self.assertEqual(tuple(obj["avp_mrgdt"]), (-1, 2, -1))
        finally:
            bpy.data.objects.remove(obj, do_unlink=True)


if __name__ == "__main__":
    unittest.main()

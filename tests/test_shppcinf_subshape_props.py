"""Tests for SHPPCINF inside morph SUBSHAPEs: the morph-target
parser collects the payload and Stage 1d stamps the same
avp_poly_* props as top-level shapes.
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.parsers.shapes import parse_shpmorph, parse_shppcinf

from ._helpers import make_chunk
from .test_parsers_morph import _subshphead


def _subshape_with_pcinf():
    pcinf = struct.pack("<ii", 100, 2) \
        + struct.pack("<iii", 1, 10, 20) \
        + struct.pack("<iii", 5, 30, 40)
    return make_chunk(Chunk.SUBSHAPE, (
        make_chunk(Chunk.SUBSHPHD, _subshphead(file_id=7))
        + make_chunk(Chunk.SHPRAWVT, struct.pack("<i", 4) + b"\x01" * 48)
        + make_chunk(Chunk.SHPPCINF, pcinf)
    ))


class TestMorphSubshapePcinf(unittest.TestCase):
    def test_parser_collects_pcinf(self):
        payload = make_chunk(Chunk.FRMMORPH, struct.pack("<4i", 0, 65536, 1, -1)) \
            + _subshape_with_pcinf()
        subs = parse_shpmorph(payload)
        self.assertEqual(len(subs), 1)
        self.assertIsNotNone(subs[0].pcinf)
        pc = parse_shppcinf(subs[0].pcinf)
        self.assertEqual(pc.original_num_verts, 100)
        self.assertEqual(pc.changes, ((1, 10, 20), (5, 30, 40)))


class TestMorphPcinfProps(unittest.TestCase):
    def test_apply_props_on_object(self):
        import bpy

        from avp_rif_importer.stages_geometry import _apply_pcinf_props

        pc = parse_shppcinf(struct.pack("<ii", 100, 1)
                            + struct.pack("<iii", 2, 3, 4))
        obj = bpy.data.objects.new("PcinfTest", None)
        try:
            _apply_pcinf_props(obj, pc)
            self.assertEqual(obj["avp_poly_original_verts"], 100)
            self.assertEqual(tuple(obj["avp_poly_changes"]), (2, 3, 4))
            _apply_pcinf_props(obj, None)  # no-op, must not clear
            self.assertEqual(obj["avp_poly_original_verts"], 100)
        finally:
            bpy.data.objects.remove(obj, do_unlink=True)


if __name__ == "__main__":
    unittest.main()

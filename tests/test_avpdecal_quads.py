"""Tests for AVPDECAL pre-placed decal quads.

Synthetic AVPDECAL payloads (layout AVPCHUNK.CPP:698-732) flow
through the parser and the scan into quad meshes with atlas UVs
(DecalDescription rects, decal.c) and decal props.
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunks import ObjectGroup
from avp_rif_importer.parsers.markers import parse_avpdecal

from ._helpers import make_chunk
from .test_parsers_shapes import _make_objhead1


def _record(decal_id=1, verts=((0, 0, 0), (100, 0, 0), (100, 0, 100),
                                (0, 0, 100)), u_offset=0, object_index=0):
    out = struct.pack("<i", decal_id)
    for v in verts:
        out += struct.pack("<iii", *v)
    out += struct.pack("<ii", u_offset, object_index)
    return out


def _payload(records, decal_size=60):
    return struct.pack("<ii", len(records), decal_size) + b"".join(records)


class TestParseAvpdecal(unittest.TestCase):
    def test_records(self):
        decals = parse_avpdecal(_payload([_record(), _record(decal_id=5,
                                                             object_index=3)]))
        self.assertEqual(len(decals), 2)
        self.assertEqual(decals[0].decal_id, 1)
        self.assertEqual(decals[0].vertices[2], (100, 0, 100))
        self.assertEqual(decals[1].object_index, 3)

    def test_long_stride_skips_padding(self):
        rec = _record(decal_id=2) + b"\xee" * 8
        decals = parse_avpdecal(_payload([rec], decal_size=68))
        self.assertEqual(decals[0].decal_id, 2)

    def test_malformed(self):
        self.assertIsNone(parse_avpdecal(b"\x01\x02"))
        self.assertIsNone(parse_avpdecal(struct.pack("<ii", -1, 60)))
        self.assertIsNone(parse_avpdecal(struct.pack("<ii", 1, 0)))


class TestScanDecals(unittest.TestCase):
    def test_scan_collects_decals(self):
        from avp_rif_importer.scan import RifScanner

        stream = make_chunk("SPECLOBJ",
                            make_chunk("AVPDECAL", _payload([_record()])))
        scan = RifScanner(fallback_level_name="synthetic").scan(stream)
        self.assertEqual(len(scan.decals), 1)
        self.assertEqual(scan.decals[0].decal_id, 1)


class TestDecalQuads(unittest.TestCase):
    def test_create_quads_props_and_uvs(self):
        import bpy

        from avp_rif_importer.decals import create_decal_quads, decal_uv_rect
        from avp_rif_importer.props import (
            AVP_PROP_DECAL_ID, AVP_PROP_DECAL_MODULE,
        )

        records = parse_avpdecal(_payload([
            _record(decal_id=1, object_index=0),
            _record(decal_id=5, object_index=9),   # no such module -> skip
        ]))
        objects = [ObjectGroup(head=_make_objhead1(flags=0x200, name="mod01"))]
        col = bpy.data.collections.new("DecalTest")
        try:
            created, skipped = create_decal_quads(
                records, "TestLvl", 1.0, col, objects, None)
            self.assertEqual((created, skipped), (1, 1))
            obj = bpy.data.objects.get("TestLvl_decal_0000")
            self.assertIsNotNone(obj)
            self.assertEqual(len(obj.data.vertices), 4)
            self.assertEqual(len(obj.data.polygons), 1)
            self.assertEqual(obj[AVP_PROP_DECAL_ID], 1)
            self.assertEqual(obj[AVP_PROP_DECAL_MODULE], "mod01")
            # SCORCHED rect (0,64)-(63,127) in 256-atlas, Blender V flipped.
            uvs = [tuple(obj.data.uv_layers.active.data[i].uv) for i in range(4)]
            self.assertAlmostEqual(uvs[0][0], 0.0)
            self.assertAlmostEqual(uvs[0][1], 1.0 - 64 / 256)
            self.assertAlmostEqual(uvs[2][0], 63 / 256)
            self.assertAlmostEqual(uvs[2][1], 1.0 - 127 / 256)
            # Unknown decal id falls back to the full atlas.
            self.assertEqual(decal_uv_rect(records[0])[0][0], 0.0)
        finally:
            for obj in list(bpy.data.objects):
                if obj.name.startswith("TestLvl_decal"):
                    bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)

    def test_import_decals_preset_on(self):
        from types import SimpleNamespace

        from avp_rif_importer.presets import apply_preset

        for preset in ("DEFAULT", "FAST", "DEBUG"):
            ns = SimpleNamespace(preset=preset)
            apply_preset(ns, None)
            self.assertTrue(ns.import_decals, preset)


if __name__ == "__main__":
    unittest.main()

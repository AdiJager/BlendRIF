"""Tests for the small metadata parsers (SHPCENTR/MODACOUS/AIMOD/ALTLOCAT)."""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.chunks import collect_rbobject
from avp_rif_importer.parsers.markers import (
    parse_aimodsla, parse_altlocat, parse_modacous,
)
from avp_rif_importer.parsers.shapes import parse_shpcentr

from ._helpers import cstr, make_chunk
from .test_parsers_shapes import _make_objhead1


class TestParseShpCentr(unittest.TestCase):
    def test_fields(self):
        payload = struct.pack("<iiif", 10, -20, 30, 123.5)
        c = parse_shpcentr(payload)
        self.assertIsNotNone(c)
        self.assertEqual(c.centre, (10, -20, 30))
        self.assertAlmostEqual(c.radius, 123.5)

    def test_short_none(self):
        self.assertIsNone(parse_shpcentr(b"\x00" * 8))


class TestParseModacousAimod(unittest.TestCase):
    def test_modacous(self):
        payload = struct.pack("<ifi", 3, 0.75, 0)
        mac = parse_modacous(payload)
        self.assertIsNotNone(mac)
        self.assertEqual(mac.env_index, 3)
        self.assertAlmostEqual(mac.reverb, 0.75)
        self.assertIsNone(parse_modacous(b"\x00" * 4))

    def test_aimodsla(self):
        self.assertEqual(parse_aimodsla(struct.pack("<i", 77)), 77)
        self.assertIsNone(parse_aimodsla(b"\x00\x00"))


class TestParseAltlocat(unittest.TestCase):
    def test_locations(self):
        payload = struct.pack("<iii", 5, 0, 2)
        payload += struct.pack("<iii", 1, 2, 3) \
            + struct.pack("<ffff", 0.0, 0.0, 0.0, 1.0) \
            + struct.pack("<ii", 0, 0)
        payload += struct.pack("<iii", 4000, 5000, 6000) \
            + struct.pack("<ffff", 0.5, 0.5, 0.5, 0.5) \
            + struct.pack("<ii", 9, 9)
        alt = parse_altlocat(payload)
        self.assertIsNotNone(alt)
        self.assertEqual(alt.group, 5)
        self.assertEqual(len(alt.locations), 2)
        self.assertEqual(alt.locations[1].position, (4000, 5000, 6000))
        self.assertEqual(alt.locations[0].orientation, (0.0, 0.0, 0.0, 1.0))

    def test_implausible_count_none(self):
        payload = struct.pack("<iii", 0, 0, 99999)
        self.assertIsNone(parse_altlocat(payload))


class TestCollectModuleData(unittest.TestCase):
    def test_rbobject_module_fields(self):
        payload = make_chunk(Chunk.OBJHEAD1,
                             _make_objhead1(flags=0x200, name="mod1"))
        moddt = make_chunk(Chunk.MODACOUS, struct.pack("<ifi", 2, 0.5, 0)) \
            + make_chunk(Chunk.AIMODMAS, b"") \
            + make_chunk(Chunk.AIMODSLA, struct.pack("<i", 99))
        payload += make_chunk(Chunk.MODULEDT, moddt)
        payload += make_chunk(Chunk.ALTLOCAT,
                              struct.pack("<iii", 7, 0, 1)
                              + struct.pack("<iii", 1, 1, 1)
                              + struct.pack("<ffff", 0.0, 0.0, 0.0, 1.0)
                              + struct.pack("<ii", 0, 0))
        objs = collect_rbobject(make_chunk("RBOBJECT", payload))
        self.assertEqual(len(objs), 1)
        self.assertIsNotNone(objs[0].modacous)
        self.assertTrue(objs[0].aimod_master)
        self.assertEqual(objs[0].aimod_slave, 99)
        self.assertIsNotNone(objs[0].altlocat)


if __name__ == "__main__":
    unittest.main()

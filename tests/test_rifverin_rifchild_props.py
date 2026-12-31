"""Tests for RIFVERIN (file version) and RIFCHILD (game-mode external
graphics references) as main-collection properties.

Layouts: RIFVERIN = single int32 (MISHCHNK.HPP:162); RIFCHILD =
reserved[2], flags, rifname, version_num, filename, bitmap count,
then {flags, packed version/enum, filename} entries
(CHUNKPAL.CPP:774-817).
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.bitmaps import parse_rifchild
from avp_rif_importer.parsers.markers import parse_rifverin

from ._helpers import cstr, make_chunk, pad4


def _rifchild(flags=3, rifname="Weapons.rif", version=7,
              filename="weapons.bmp", bitmaps=(("a.bmp", 1, 2),
                                               ("b.bmp", 0, 0))):
    out = struct.pack("<iii", 0, 0, flags)
    out += pad4(cstr(rifname))
    out += struct.pack("<i", version)
    out += pad4(cstr(filename))
    out += struct.pack("<i", len(bitmaps))
    for name, bflags, packed in bitmaps:
        out += struct.pack("<ii", bflags, packed)
        out += pad4(cstr(name))
    return out


class TestParseRifverin(unittest.TestCase):
    def test_value(self):
        self.assertEqual(parse_rifverin(struct.pack("<i", 5)), 5)
        self.assertIsNone(parse_rifverin(b"\x01\x02"))


class TestParseRifchild(unittest.TestCase):
    def test_fields(self):
        rc = parse_rifchild(_rifchild())
        self.assertIsNotNone(rc)
        self.assertEqual(rc.flags, 3)
        self.assertEqual(rc.rifname, "Weapons.rif")
        self.assertEqual(rc.version_num, 7)
        self.assertEqual(rc.filename, "weapons.bmp")
        self.assertEqual(rc.bitmaps, ("a.bmp", "b.bmp"))

    def test_malformed(self):
        self.assertIsNone(parse_rifchild(b"\x00" * 8))
        self.assertIsNone(parse_rifchild(_rifchild()[:20]))
        huge = struct.pack("<iii", 0, 0, 0) + pad4(cstr("x.rif")) \
            + struct.pack("<i", 0) + pad4(cstr("x.bmp")) \
            + struct.pack("<i", 99999)
        self.assertIsNone(parse_rifchild(huge))


class TestScanRifVerChild(unittest.TestCase):
    def test_scan_fields_and_env_prop(self):
        from avp_rif_importer.scan import RifScanner

        stream = make_chunk("RIFVERIN", struct.pack("<i", 2)) \
            + make_chunk("GAMEMODE", make_chunk("RIFCHILD", _rifchild()))
        scan = RifScanner(fallback_level_name="synthetic").scan(stream)
        self.assertEqual(scan.rif_version, 2)
        self.assertEqual(scan.environment_props["avp_rif_version"], 2)
        self.assertEqual(len(scan.rif_children), 1)
        self.assertEqual(scan.rif_children[0].rifname, "Weapons.rif")


if __name__ == "__main__":
    unittest.main()

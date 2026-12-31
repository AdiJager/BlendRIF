"""Tests for SETPALST preset-palette entries and TLTCONFG blocks as
environment meta-props (pixels intentionally not copied)."""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.markers import parse_setpalst, parse_tltconfg

from ._helpers import cstr, make_chunk, pad4


def _entry(name, size, flags, startpos):
    head = struct.pack("<iiiii", size, flags, 0, 0, startpos)
    tail_len = (size * 3 + len(name) + 1 + 3) & ~3
    body = head + b"\xaa" * (size * 3) + cstr(name)
    return body + b"\x00" * (20 + tail_len - len(body))


def _setpalst_payload():
    return struct.pack("<iiiii", 1, 2, 0, 0, 0) \
        + pad4(cstr("pal.rif")) + struct.pack("<i", 2) \
        + _entry("scorch", 4, 1, 16) + _entry("blood", 0, 0, 32)


def _tltconfg_payload():
    out = struct.pack("<IIII", 16, 256, 2, 512) + struct.pack("<iii", 0, 0, 0) \
        + pad4(cstr("src.rif")) + struct.pack("<i", 2)
    for vals in ((0.0, 0.5, 1.0, 0.75), (0.25, 0.25, 0.5, 0.5)):
        out += struct.pack("<dddd", *vals) + struct.pack("<iiii", 1, 2, 3, 4)
    return out


class TestSetpalstEntries(unittest.TestCase):
    def test_entries_parsed_pixels_skipped(self):
        s = parse_setpalst(_setpalst_payload())
        self.assertIsNotNone(s)
        self.assertEqual(s.palette_count, 2)
        self.assertEqual(len(s.entries), 2)
        self.assertEqual((s.entries[0].name, s.entries[0].size,
                          s.entries[0].flags, s.entries[0].startpos),
                         ("scorch", 4, 1, 16))
        self.assertEqual((s.entries[1].name, s.entries[1].size),
                         ("blood", 0))


class TestTltconfgBlocks(unittest.TestCase):
    def test_blocks_parsed(self):
        t = parse_tltconfg(_tltconfg_payload())
        self.assertIsNotNone(t)
        self.assertEqual(t.block_count, 2)
        self.assertEqual(t.blocks[0], (0.0, 0.5, 1.0, 0.75))
        self.assertEqual(t.blocks[1], (0.25, 0.25, 0.5, 0.5))


class TestScanPaletteMetaProps(unittest.TestCase):
    def test_env_props(self):
        from avp_rif_importer.scan import RifScanner

        stream = make_chunk("SETPALST", _setpalst_payload()) \
            + make_chunk("TLTCONFG", _tltconfg_payload())
        scan = RifScanner(fallback_level_name="synthetic").scan(stream)
        props = scan.environment_props
        self.assertEqual(props["avp_env_setpalst_0_name"], "scorch")
        self.assertEqual(props["avp_env_setpalst_0_startpos"], 16)
        self.assertEqual(props["avp_env_setpalst_1_name"], "blood")
        self.assertEqual(tuple(props["avp_env_tltconfg_blocks"])[:4],
                         (0.0, 0.5, 1.0, 0.75))


if __name__ == "__main__":
    unittest.main()

"""Tests for the module lists (VMDARRAY / ADJMDLEP) and their properties."""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.parsers.markers import parse_adjmdlep, parse_vmdarray
from avp_rif_importer.scan import RifScanner
from avp_rif_importer.stages_geometry import module_list_props

from ._helpers import make_chunk
from .test_parsers_shapes import _make_objhead1


def _visible(*records) -> bytes:
    return struct.pack("<i", len(records)) + b"".join(
        struct.pack("<iiii", *r, 0) for r in records)


def _adjacent(*records) -> bytes:
    return struct.pack("<i", len(records)) + b"".join(
        struct.pack("<iiiii", *r) for r in records)


def _object(name: str, *lists: bytes) -> bytes:
    payload = make_chunk(Chunk.OBJHEAD1,
                         _make_objhead1(flags=0x200, name=name))
    if lists:
        payload += make_chunk(Chunk.MODULEDT, b"".join(lists))
    return make_chunk("RBOBJECT", payload)


class TestParseModuleLists(unittest.TestCase):
    def test_visible(self):
        mods = parse_vmdarray(_visible((7, 0, 1), (3, 2, 0)))
        self.assertEqual([(m.object_index, m.branch, m.flags) for m in mods],
                         [(7, 0, 1), (3, 2, 0)])

    def test_adjacent(self):
        mods = parse_adjmdlep(_adjacent((7, 8, 100, -200, 300)))
        self.assertEqual(mods[0].object_index, 7)
        self.assertEqual(mods[0].flags, 8)
        self.assertEqual(mods[0].entry_point, (100, -200, 300))

    def test_empty_is_a_list(self):
        self.assertEqual(parse_vmdarray(_visible()), [])
        self.assertEqual(parse_adjmdlep(_adjacent()), [])

    def test_count_larger_than_data_none(self):
        for count in (2, 0x7FFFFFFF, -1):
            head = struct.pack("<i", count)
            self.assertIsNone(parse_vmdarray(head + b"\x00" * 16))
            self.assertIsNone(parse_adjmdlep(head + b"\x00" * 20))
        self.assertIsNone(parse_vmdarray(b""))
        self.assertIsNone(parse_adjmdlep(b"\x00"))


class TestModuleListProps(unittest.TestCase):
    def _scan(self):
        decoded = (
            _object("both",
                    make_chunk(Chunk.VMDARRAY, _visible((2, 0, 0), (0, 1, 4))),
                    make_chunk(Chunk.ADJMDLEP, _adjacent((2, 1, 1000, 2000,
                                                          3000))))
            + _object("empty", make_chunk(Chunk.VMDARRAY, _visible()))
            + _object("none"))
        return RifScanner().scan(decoded)

    def test_lists_reach_the_scan_and_the_properties(self):
        scan = self._scan()
        props = module_list_props(scan.visible_modules.get(0),
                                  scan.adjacent_modules.get(0), 0.001)
        self.assertEqual(props["avp_visible_modules"], [2, 0])
        self.assertEqual(props["avp_visible_branches"], [0, 1])
        self.assertEqual(props["avp_visible_flags"], [0, 4])
        self.assertEqual(props["avp_adjacent_modules"], [2])
        self.assertEqual(props["avp_adjacent_flags"], [1])
        for got, want in zip(props["avp_adjacent_entry_points"],
                             (1.0, 3.0, -2.0), strict=True):
            self.assertAlmostEqual(got, want)

    def test_empty_list_differs_from_no_list(self):
        scan = self._scan()
        self.assertEqual(
            module_list_props(scan.visible_modules.get(1),
                              scan.adjacent_modules.get(1), 0.001),
            {"avp_visible_modules": [], "avp_visible_branches": [],
             "avp_visible_flags": []})
        self.assertEqual(
            module_list_props(scan.visible_modules.get(2),
                              scan.adjacent_modules.get(2), 0.001), {})


if __name__ == "__main__":
    unittest.main()

"""Tests for OBJNOTES designer notes and MODFLAGS module flags.

Synthetic RBOBJECT chunks are fed through collect_rbobject and the
full RifScanner, matching the paths the importer uses on retail data
(OBINTDT > OBJNOTES text, MODULEDT > MODFLAGS int32 flags).
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.chunks import collect_rbobject, parse_modflags

from ._helpers import cstr, make_chunk
from .test_parsers_shapes import _make_objhead1


def _rbobject() -> bytes:
    payload = make_chunk(Chunk.OBJHEAD1,
                         _make_objhead1(flags=0x200, name="door01"))
    payload += make_chunk(
        Chunk.OBINTDT,
        make_chunk(Chunk.OBJNOTES, cstr("opens from both sides")))
    payload += make_chunk(
        Chunk.MODULEDT,
        make_chunk(Chunk.MODFLAGS, struct.pack("<ii", 42, 0)))
    return make_chunk("RBOBJECT", payload)


class TestCollectNotesModflags(unittest.TestCase):
    def test_collect_rbobject_fields(self):
        objs = collect_rbobject(_rbobject())
        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0].notes, "opens from both sides")
        self.assertEqual(objs[0].modflags, 42)

    def test_parse_modflags_short(self):
        self.assertIsNone(parse_modflags(b"\x01\x02"))

    def test_scan_populates_dicts(self):
        from avp_rif_importer.scan import RifScanner

        scan = RifScanner(fallback_level_name="synthetic").scan(_rbobject())
        self.assertEqual(len(scan.all_obj_headers), 1)
        self.assertEqual(scan.notes.get(0), "opens from both sides")
        self.assertEqual(scan.modflags.get(0), 42)


if __name__ == "__main__":
    unittest.main()

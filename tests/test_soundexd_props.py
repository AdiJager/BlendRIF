"""Tests for SOUNDEXD minimal props: SOUNDNAM parsing, scan.sound_extras
collection (SPECLOBJ > SOUNDEXD), and avp_soundexd_* props matched by
sound name on SOUNDOB2 empties. ALTLOCAT-empties for this context are
intentionally not created (deferred).
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.markers import (
    AltLocat, AltLocation, parse_soundnam,
)

from ._helpers import cstr, make_chunk
from .test_parsers_markers import _make_soundob2


def _altlocat(group=7, n=2):
    out = struct.pack("<iii", group, 0, n)
    for i in range(n):
        out += struct.pack("<iii", i, i + 1, i + 2) \
            + struct.pack("<ffff", 0.0, 0.0, 0.0, 1.0) \
            + struct.pack("<ii", 0, 0)
    return out


def _soundexd_stream(name="hive_sound"):
    inner = make_chunk("SOUNDNAM", cstr(name)) \
        + make_chunk("ALTLOCAT", _altlocat())
    return make_chunk("SPECLOBJ", make_chunk("SOUNDEXD", inner))


class TestParseSoundnam(unittest.TestCase):
    def test_name(self):
        self.assertEqual(parse_soundnam(cstr("SHIVE preatorians")),
                         "SHIVE preatorians")
        self.assertEqual(parse_soundnam(b""), "")


class TestScanSoundExtras(unittest.TestCase):
    def test_scan_collects_by_name(self):
        from avp_rif_importer.scan import RifScanner

        scan = RifScanner(fallback_level_name="synthetic").scan(
            _soundexd_stream())
        self.assertIn("hive_sound", scan.sound_extras)
        alt = scan.sound_extras["hive_sound"]
        self.assertIsNotNone(alt)
        self.assertEqual(alt.group, 7)
        self.assertEqual(len(alt.locations), 2)


class TestSoundEmptyExtraProps(unittest.TestCase):
    def test_props_matched_by_name(self):
        import bpy

        from avp_rif_importer.empties import create_sound_empties

        extras = {"hive_sound": AltLocat(
            group=7,
            locations=[AltLocation(position=(1, 2, 3),
                                   orientation=(0.0, 0.0, 0.0, 1.0))])}
        sounds = [_make_soundob2(snd="hive_sound", wav="hive.wav"),
                  _make_soundob2(snd="other", wav="other.wav")]
        col = bpy.data.collections.new("SoundexdTest")
        try:
            n = create_sound_empties(sounds, "TestLvl", 1.0, col,
                                     extras=extras)
            self.assertEqual(n, 2)
            by_name = {o["avp_snd_name"]: o for o in col.objects}
            hit = by_name["hive_sound"]
            self.assertTrue(hit["avp_soundexd_present"])
            self.assertEqual(hit["avp_soundexd_altloc_group"], 7)
            self.assertEqual(hit["avp_soundexd_altloc_count"], 1)
            self.assertNotIn("avp_soundexd_present", by_name["other"])
        finally:
            for obj in list(bpy.data.objects):
                if obj.name.startswith("TestLvl_snd"):
                    bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)


class TestSoundExtraAltlocEmpties(unittest.TestCase):
    def test_create_altloc_objects_from_sound_extras(self):
        import bpy
        from types import SimpleNamespace

        from avp_rif_importer.empties import create_altloc_objects

        alt = AltLocat(group=7, locations=[
            AltLocation(position=(1, 2, 3),
                        orientation=(0.0, 0.0, 0.0, 1.0)),
            AltLocation(position=(4, 5, 6),
                        orientation=(0.0, 0.0, 0.0, 1.0)),
        ])
        fake_scan = SimpleNamespace(
            altlocat_info={}, generator_altlocs={}, particle_generators=[],
            sound_extras={"hive_sound": alt, "no_alt": None},
            all_obj_headers=[])
        col = bpy.data.collections.new("SoundexdAltlocTest")
        try:
            n = create_altloc_objects(fake_scan, "TestLvl", 1.0, col)
            self.assertEqual(n, 2)
            objs = list(col.objects)
            self.assertEqual(len(objs), 2)
            for o in objs:
                self.assertEqual(o["avp_type"], "alt_location")
                self.assertEqual(o["avp_name"], "hive_sound")
                self.assertEqual(o["avp_altloc_group"], 7)
            self.assertEqual({o["avp_altloc_index"] for o in objs}, {0, 1})
        finally:
            for obj in list(bpy.data.objects):
                if obj.name.startswith("TestLvl_altloc"):
                    bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)


if __name__ == "__main__":
    unittest.main()

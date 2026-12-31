"""Tests for level-environment parsers and scan.environment_props.

Synthetic payloads follow the game layouts (AVPCHUNK.CPP AVPENVIR/
GLOGENDC, ENVCHUNK.CPP ENVACOUS/RANTEXID/SOUNDDIR, LTCHUNK AMBIENCE,
CHUNKPAL ENVPALET/ENVTXLIT/TLTCONFG/GMODHEAD/SETPALST). The scan test
feeds one chunk of each kind through RifScanner and checks the
flattened avp_env_* props destined for the main collection.
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.markers import (
    parse_ambience, parse_avpenvir, parse_envacous, parse_envpalet,
    parse_envtxlit, parse_glogendc, parse_gmodhead, parse_rantexid,
    parse_setpalst, parse_sounddir, parse_tltconfg,
)

from ._helpers import cstr, make_chunk, pad4


def _avpenvir_full() -> bytes:
    bits = 0b1000101  # pistol + disc + stars
    return struct.pack("<iiii", 24, 10, 20, 30) \
        + struct.pack("<Ii", bits, 33)


def _gmodhead() -> bytes:
    return struct.pack("<i", 5) + struct.pack("<iii", 0, 0, 0) \
        + struct.pack("<i", 2) + cstr("DM") + cstr("a.rif") \
        + cstr("b.rif") + b"\x00"


def _env_stream() -> bytes:
    parts = [
        make_chunk("AMBIENCE", struct.pack("<i", 7)),
        make_chunk("SOUNDDIR", cstr("sound\\stuff")),
        make_chunk("AVPENVIR", _avpenvir_full()),
        make_chunk("GLOGENDC", struct.pack("<iiiiiii", 1, 25, 4, 2, 60, 0, 0)),
        make_chunk("ENVACOUS", struct.pack("<ifi", 3, 0.5, 9)),
        make_chunk("RANTEXID",
                   pad4(cstr("randtex")) + struct.pack("<iii", 2, 5, 9)
                   + struct.pack("<ii", 1, 2)),
        make_chunk("ENVPALET", struct.pack("<ii", 256, 4) + b"\x00" * 768),
        make_chunk("ENVTXLIT",
                   struct.pack("<ii", 256, 4) + struct.pack("<iiiii", 0, 0, 0, 0, 0)
                   + struct.pack("<i", 1) + cstr("tlt.tbl")),
        make_chunk("TLTCONFG",
                   struct.pack("<IIII", 16, 256, 2, 0)
                   + struct.pack("<iii", 0, 0, 0) + pad4(cstr("src.rif"))
                   + struct.pack("<i", 3)),
        make_chunk("GMODHEAD", _gmodhead()),
        make_chunk("SETPALST",
                   struct.pack("<iiiii", 1, 2, 0, 0, 0) + pad4(cstr("pal.rif"))
                   + struct.pack("<i", 4)),
    ]
    return b"".join(parts)


class TestEnvironmentParsers(unittest.TestCase):
    def test_ambience_and_sounddir(self):
        self.assertEqual(parse_ambience(struct.pack("<i", -3)), -3)
        self.assertIsNone(parse_ambience(b"\x01\x02"))
        self.assertEqual(parse_sounddir(cstr("sfx\\env")), "sfx\\env")

    def test_avpenvir_full_and_short_defaults(self):
        e = parse_avpenvir(_avpenvir_full())
        self.assertEqual((e.sky_red, e.sky_green, e.sky_blue), (10, 20, 30))
        self.assertEqual((e.predator_pistol, e.predator_disc,
                          e.predator_plasmacaster, e.stars_in_sky),
                         (1, 1, 0, 1))
        self.assertEqual(e.predator_num_spears, 33)
        short = parse_avpenvir(struct.pack("<ii", 8, 0))
        self.assertEqual((short.sky_red, short.sky_blue), (200, 200))
        self.assertEqual(short.predator_num_spears, 30)

    def test_glogendc_envacous(self):
        g = parse_glogendc(struct.pack("<iiiiiii", 1, 25, 4, 2, 60, 7, 8))
        self.assertEqual((g.max_npcs, g.hive_state_change_time, g.spare2),
                         (25, 60, 8))
        a = parse_envacous(struct.pack("<ifi", 3, 0.5, 9))
        self.assertEqual((a.env_index, a.reverb, a.spare), (3, 0.5, 9))

    def test_rantexid(self):
        payload = pad4(cstr("randtex")) + struct.pack("<iii", 2, 5, 9) \
            + struct.pack("<ii", 1, 2)
        r = parse_rantexid(payload)
        self.assertEqual(r.name, "randtex")
        self.assertEqual(r.types, (5, 9))
        self.assertEqual((r.spare1, r.spare2), (1, 2))

    def test_palettes(self):
        p = parse_envpalet(struct.pack("<ii", 256, 4) + b"\x00" * 8)
        self.assertEqual((p.width, p.flags), (256, 4))
        t = parse_envtxlit(struct.pack("<ii", 256, 4)
                           + struct.pack("<iiiii", 0, 0, 0, 0, 0)
                           + struct.pack("<i", 1) + cstr("tlt.tbl"))
        self.assertEqual((t.width, t.num_levels, t.filename),
                         (256, 4, "tlt.tbl"))
        c = parse_tltconfg(struct.pack("<IIII", 16, 256, 2, 0)
                           + struct.pack("<iii", 0, 0, 0)
                           + pad4(cstr("src.rif")) + struct.pack("<i", 3))
        self.assertEqual((c.num_shades_white, c.srcrifname, c.block_count),
                         (16, "src.rif", 3))

    def test_gmodhead_and_setpalst(self):
        h = parse_gmodhead(_gmodhead())
        self.assertEqual((h.flags, h.version_num, h.mode_identifier),
                         (5, 2, "DM"))
        self.assertEqual(h.rif_files, ("a.rif", "b.rif"))
        s = parse_setpalst(struct.pack("<iiiii", 1, 2, 0, 0, 0)
                           + pad4(cstr("pal.rif")) + struct.pack("<i", 4))
        self.assertEqual((s.version_num, s.rifname, s.palette_count),
                         (1, "pal.rif", 4))


class TestScanEnvironmentProps(unittest.TestCase):
    def test_level_name_only_when_the_file_has_one(self):
        from avp_rif_importer.scan import RifScanner

        scan = RifScanner(fallback_level_name="synthetic").scan(
            make_chunk("REBENVDT", make_chunk("RIFFNAME", pad4(cstr("lab")))))
        self.assertEqual(scan.environment_props["avp_env_level_name"], "lab")
        unnamed = RifScanner(fallback_level_name="synthetic").scan(
            _env_stream())
        self.assertEqual(unnamed.level_name, "synthetic")
        self.assertNotIn("avp_env_level_name", unnamed.environment_props)

    def test_scan_flattens_props(self):
        from avp_rif_importer.scan import RifScanner

        scan = RifScanner(fallback_level_name="synthetic").scan(_env_stream())
        props = scan.environment_props
        self.assertEqual(props["avp_env_ambience_value"], 7)
        self.assertEqual(props["avp_env_sounddir_directory"], "sound\\stuff")
        self.assertEqual(props["avp_env_avpenvir_sky_red"], 10)
        self.assertEqual(props["avp_env_avpenvir_predator_num_spears"], 33)
        self.assertEqual(props["avp_env_glogendc_max_npcs"], 25)
        self.assertEqual(props["avp_env_envacous_reverb"], 0.5)
        self.assertEqual(props["avp_env_rantexid_types"], (5, 9))
        self.assertEqual(props["avp_env_envtxlit_filename"], "tlt.tbl")
        self.assertEqual(props["avp_env_tltconfg_block_count"], 3)
        self.assertEqual(props["avp_env_gmodhead_mode"], "DM")
        self.assertEqual(props["avp_env_gmodhead_rif_file_count"], 2)
        self.assertEqual(props["avp_env_setpalst_palette_count"], 4)

    def test_props_are_collection_writable(self):
        import bpy

        from avp_rif_importer.scan import RifScanner

        scan = RifScanner(fallback_level_name="synthetic").scan(_env_stream())
        col = bpy.data.collections.new("EnvPropsTest")
        try:
            for k, v in scan.environment_props.items():
                col[k] = v
            self.assertEqual(col["avp_env_ambience_value"], 7)
            self.assertEqual(col["avp_env_gmodhead_rif_files"], "a.rif,b.rif")
            self.assertEqual(tuple(col["avp_env_rantexid_types"]), (5, 9))
        finally:
            bpy.data.collections.remove(col)


if __name__ == "__main__":
    unittest.main()

"""Tests for LTSETHDR light-set names: parser (fixed 8-byte name),
scan.lightset_names parallel to lightset_list, and the
avp_env_lightset_name environment prop.
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.markers import parse_ltsethdr

from ._helpers import make_chunk


class TestParseLtsethdr(unittest.TestCase):
    def test_full_eight_chars_no_nul(self):
        self.assertEqual(
            parse_ltsethdr(b"NORMALLT" + struct.pack("<i", 0)), "NORMALLT")

    def test_short_name_nul_padded(self):
        self.assertEqual(
            parse_ltsethdr(b"ABC\x00\x00\x00\x00\x00" + struct.pack("<i", 0)),
            "ABC")

    def test_short_payload(self):
        self.assertEqual(parse_ltsethdr(b"AB"), "")


class TestScanLightsetNames(unittest.TestCase):
    def test_scan_names_and_env_prop(self):
        from avp_rif_importer.scan import RifScanner

        stream = make_chunk(
            "LIGHTSET",
            make_chunk("LTSETHDR", b"NORMALLT" + struct.pack("<i", 0))
            + make_chunk("AMBIENCE", struct.pack("<i", 5)))
        scan = RifScanner(fallback_level_name="synthetic").scan(stream)
        self.assertEqual(scan.lightset_names, ["NORMALLT"])
        self.assertEqual(scan.environment_props["avp_env_lightset_name"],
                         "NORMALLT")


if __name__ == "__main__":
    unittest.main()

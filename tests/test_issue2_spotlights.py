"""Tests for issue #2 spotlight classification: omni comes from the
engine flag LFlag_Omni (0x004), and spot_size converts the stored
half-angle (4096 units per turn) to a whole cone clamped to pi.
"""

from __future__ import annotations

import math
import struct
import unittest

from avp_rif_importer.parsers.lights import parse_stdlight

from ._helpers import make_chunk

IDENTITY = (65536, 0, 0, 0, 65536, 0, 0, 0, 65536)


def _stdlight(spread=1000, eng_flags=0, orient=IDENTITY):
    vals = (3, 100, 200, 300) + orient \
        + (50000, spread, 4000, 0x00FF8040, eng_flags, 0, 0, 0)
    return struct.pack(f"<{len(vals)}i", *vals)


class TestOmniFlagClassification(unittest.TestCase):
    def _create(self, payloads):
        import bpy

        from avp_rif_importer.empties import create_lights_from_lightset

        col = bpy.data.collections.new("Issue2Test")
        objs = []
        try:
            stream = b"".join(make_chunk("STDLIGHT", p) for p in payloads)
            create_lights_from_lightset(stream, "TestLvl", 1.0, col)
            objs = list(col.objects)
            return objs, col
        except Exception:
            bpy.data.collections.remove(col)
            raise

    def _cleanup(self, col):
        import bpy

        for obj in list(bpy.data.objects):
            if obj.name.startswith("TestLvl_light"):
                bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(col)

    def test_omni_flag_means_point_despite_small_spread(self):
        objs, col = self._create([_stdlight(spread=1000, eng_flags=0x004)])
        try:
            self.assertEqual(objs[0].data.type, 'POINT')
        finally:
            self._cleanup(col)

    def test_no_omni_flag_means_spot_with_converted_size(self):
        objs, col = self._create([_stdlight(spread=1000, eng_flags=0)])
        try:
            self.assertEqual(objs[0].data.type, 'SPOT')
            # Half-angle 1000/4096*360 = 87.9 deg -> whole cone 175.8 deg.
            self.assertAlmostEqual(
                objs[0].data.spot_size,
                math.radians(2.0 * 1000 * 360.0 / 4096.0), places=3)
        finally:
            self._cleanup(col)

    def test_wide_cone_clamped_to_pi(self):
        objs, col = self._create([_stdlight(spread=3000, eng_flags=0)])
        try:
            self.assertEqual(objs[0].data.type, 'SPOT')
            self.assertAlmostEqual(objs[0].data.spot_size, math.pi, places=5)
        finally:
            self._cleanup(col)

    def test_parser_keeps_engine_flags(self):
        p = parse_stdlight(_stdlight(eng_flags=0x004))
        self.assertEqual(p.engine_flags, 4)
        self.assertEqual(tuple(p.orientation), IDENTITY)


if __name__ == "__main__":
    unittest.main()

"""Tests for STDLIGHT orientation parsing and light rotation:
the orientation matrix (offset 16, 9x int32 fixed-point) is carried
on StdLight and applied as the light object's rotation.
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.parsers.lights import parse_stdlight

from ._helpers import make_chunk

# Rotation about AvP Y by +90 degrees (row-major, ONE_FIXED=65536):
# rows (0,0,1), (0,1,0), (-1,0,0).
ROT_Y_90 = (0, 0, 65536,
            0, 65536, 0,
            -65536, 0, 0)


def _stdlight_payload(spread=90, orient=ROT_Y_90, loc=(100, 200, 300)):
    vals = (3,) + loc + orient + (50000, spread, 4000, 0x00FF8040, 1, 2, 0, 0)
    return struct.pack(f"<{len(vals)}i", *vals)


class TestParseStdlightOrientation(unittest.TestCase):
    def test_orientation_field(self):
        p = parse_stdlight(_stdlight_payload())
        self.assertIsNotNone(p)
        self.assertEqual(tuple(p.orientation), ROT_Y_90)
        self.assertEqual(p.spread, 90)
        self.assertEqual(p.location, (100, 200, 300))


class TestLightObjectRotation(unittest.TestCase):
    def test_spot_rotation_applied(self):
        import bpy

        from avp_rif_importer.empties import (
            _matrix_to_quat, create_lights_from_lightset,
        )
        from avp_rif_importer.utils import apply_axis

        # Creator takes the LIGHTSET payload (its STDLIGHT children).
        lightset = make_chunk("STDLIGHT", _stdlight_payload())
        col = bpy.data.collections.new("SpotTest")
        try:
            n = create_lights_from_lightset(lightset, "TestLvl", 0.5, col)
            self.assertEqual(n, 1)
            obj = next(iter(col.objects))
            self.assertEqual(obj.data.type, 'SPOT')
            self.assertEqual(obj.rotation_mode, 'QUATERNION')
            # Direction check (component-order independent):
            # object -Z must equal the correctly ordered quaternion
            # applied to (0,0,-1).
            from mathutils import Quaternion, Vector

            _q = _matrix_to_quat(ROT_Y_90)
            exp_q = Quaternion((_q[3], _q[0], _q[1], _q[2]))
            exp_dir = exp_q @ Vector((0.0, 0.0, -1.0))
            got_dir = obj.rotation_quaternion @ Vector((0.0, 0.0, -1.0))
            for a, b in zip(got_dir, exp_dir):
                self.assertAlmostEqual(a, b, places=5)
            ax, ay, az = apply_axis(100, 200, 300)
            self.assertEqual(tuple(obj.location), (ax * 0.5, ay * 0.5, az * 0.5))
        finally:
            for obj in list(bpy.data.objects):
                if obj.name.startswith("TestLvl_light"):
                    bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)


if __name__ == "__main__":
    unittest.main()

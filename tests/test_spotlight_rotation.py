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


# A turn that is another one when its rows are read as columns.
ROT_MIXED = tuple(round(v * 65536) for v in (0.8, 0.6, 0.0,
                                             -0.48, 0.64, 0.6,
                                             0.36, -0.48, 0.8))


class TestLightObjectRotation(unittest.TestCase):
    def test_spot_points_along_the_third_row(self):
        """The third row of the file's matrix is the way the lamp shines.

        The directions are written out here. Blender's Y is the file's Z, and
        its Z is the file's -Y.
        """
        from mathutils import Vector

        for orient, expected in ((ROT_Y_90, (-1.0, 0.0, 0.0)),
                                 (ROT_MIXED, (0.36, 0.8, 0.48))):
            with self.subTest(expected=expected):
                obj = self._spot(orient)
                self.assertEqual(obj.data.type, 'SPOT')
                self.assertEqual(obj.rotation_mode, 'QUATERNION')
                got = obj.rotation_quaternion @ Vector((0.0, 0.0, -1.0))
                for a, b in zip(got, expected):
                    self.assertAlmostEqual(a, b, places=4)

    def test_spot_location(self):
        from avp_rif_importer.utils import apply_axis

        ax, ay, az = apply_axis(100, 200, 300)
        self.assertEqual(tuple(self._spot(ROT_Y_90).location),
                         (ax * 0.5, ay * 0.5, az * 0.5))

    def _spot(self, orient):
        """Return the light object made from one spot lamp of a level."""
        import bpy

        from avp_rif_importer.empties import create_lights_from_lightset

        # Creator takes the LIGHTSET payload (its STDLIGHT children).
        lightset = make_chunk("STDLIGHT", _stdlight_payload(orient=orient))
        col = bpy.data.collections.new("SpotTest")
        self.addCleanup(bpy.data.collections.remove, col)
        self.assertEqual(
            create_lights_from_lightset(lightset, "TestLvl", 0.5, col), 1)
        obj = next(iter(col.objects))
        self.addCleanup(bpy.data.objects.remove, obj, do_unlink=True)
        return obj


if __name__ == "__main__":
    unittest.main()

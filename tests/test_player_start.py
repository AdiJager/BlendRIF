"""Tests for the direction of the player start arrow."""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.empties import create_avpstart_empties

ONE = 65536


class TestPlayerStartDirection(unittest.TestCase):
    def test_the_arrow_faces_the_way_the_file_says(self):
        import bpy
        from mathutils import Vector

        # The third row is the way forward: +X in the file, +X in Blender. Read
        # from the third column it would be -X.
        right, down, forward = (0, 0, -ONE), (0, ONE, 0), (ONE, 0, 0)
        payload = struct.pack("<3i9i2i", 0, 0, 0, *right, *down, *forward, 0, 0)
        collection = bpy.data.collections.new("PlayerStartTest")
        try:
            self.assertEqual(
                create_avpstart_empties([payload], "Lvl", 0.001, collection), 1)
            arrow = collection.objects[0]
            # An arrow that is not turned looks along +Y.
            faces = arrow.rotation_quaternion @ Vector((0.0, 1.0, 0.0))
            self.assertLess((faces - Vector((1.0, 0.0, 0.0))).length, 1e-5)
            self.assertTrue(arrow["avp_forward_from_row"])
        finally:
            for obj in list(collection.objects):
                bpy.data.objects.remove(obj)
            bpy.data.collections.remove(collection)


if __name__ == "__main__":
    unittest.main()

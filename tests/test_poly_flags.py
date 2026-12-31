"""Tests for the avp_poly_flags face attribute built from SHPPOLYS."""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.geometry import build_mesh

FLAG_CORONA_HIDDEN = 0x20000001
FLAG_TOP_BIT = 0x80000010


def _polygon(flags: int, *corners: int) -> bytes:
    slots = (*corners, *([-1] * (5 - len(corners))))
    return struct.pack("<iiIIiiiii", 5, 0, flags, 0, *slots)


class TestPolyFlagsAttribute(unittest.TestCase):
    def test_every_face_has_the_flags_of_its_polygon(self):
        import bpy

        corners = [(0, 0, 0), (1000, 0, 0), (1000, 0, 1000), (0, 0, 1000)]
        shape = ShapeGroup(
            raw_verts=b"".join(struct.pack("<iii", *c) for c in corners),
            polys=_polygon(FLAG_CORONA_HIDDEN, 0, 1, 2, 3)
            + _polygon(0, 0, 1, 2)
            + _polygon(FLAG_TOP_BIT, 0, 2, 3))
        mesh, _mats, _loc = build_mesh(shape, "Lvl", "PolyFlagsTest", 0.001,
                                       {}, None, {}, import_materials=False)
        try:
            attribute = mesh.attributes["avp_poly_flags"]
            self.assertEqual(attribute.domain, 'FACE')
            # A 4-corner polygon is two triangles, both with its flags.
            self.assertEqual(
                [item.value & 0xFFFFFFFF for item in attribute.data],
                [FLAG_CORONA_HIDDEN, FLAG_CORONA_HIDDEN, 0, FLAG_TOP_BIT])
        finally:
            bpy.data.meshes.remove(mesh)


if __name__ == "__main__":
    unittest.main()

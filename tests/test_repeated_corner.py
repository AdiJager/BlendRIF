"""Tests for polygons that name one corner twice.

Their empty triangles must not become faces: Blender crashes when it is
given normals for them. What is kept per face must still line up.
"""

from __future__ import annotations

import struct
import unittest
from types import SimpleNamespace

from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.geometry import build_mesh
from avp_rif_importer.parsers.shapes import (
    TexAnimSequence, TextureAnimationEntry,
)
from avp_rif_importer.stages_geometry import _apply_textanim_uv_layers

CORNERS = ((0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0))

# Four corners with the last one the first again, a triangle squeezed to a
# line, a four-corner polygon whose first half is empty, a plain triangle.
POLYGONS = ((0, 1, 2, 0), (1, 1, 3), (1, 1, 2, 3), (0, 2, 3))
FACES = [(0, 1, 2), (1, 2, 3), (0, 2, 3)]
POLYGON_OF_FACE = (0, 2, 3)


def _shape(polygons) -> ShapeGroup:
    polys, uvs = b"", struct.pack("<i", len(polygons))
    for number, corners in enumerate(polygons):
        slots = (*corners, *([-1] * (5 - len(corners))))
        # The polygon's number is its flag word and its entry in the UV list.
        polys += struct.pack("<iiIIiiiii", 0, number, 16 + number,
                             number << 16, *slots)
        uvs += struct.pack("<i", len(corners))
        for place in range(len(corners)):
            uvs += struct.pack("<ff", 10 * number, place)
    return ShapeGroup(raw_verts=b"".join(struct.pack("<iii", *c)
                                         for c in CORNERS),
                      polys=polys, uvcrds=uvs)


class TestRepeatedCorner(unittest.TestCase):
    def _build(self, polygons, **normals):
        import bpy
        from mathutils import Matrix

        mesh = build_mesh(_shape(polygons), "T", "RepeatedCornerTest", 1.0,
                          {}, None, {}, import_materials=False,
                          normal_matrix=Matrix.Identity(3), **normals)[0]
        self.addCleanup(bpy.data.meshes.remove, mesh)
        return mesh

    def test_only_triangles_with_three_corners_become_faces(self):
        mesh = self._build(POLYGONS)
        self.assertEqual([tuple(p.vertices) for p in mesh.polygons], FACES)
        flags = [d.value for d in mesh.attributes["avp_poly_flags"].data]
        self.assertEqual(flags, [16 + n for n in POLYGON_OF_FACE])

    def test_every_corner_keeps_its_uv(self):
        mesh = self._build(POLYGONS)
        # (10 * polygon, place in the polygon) in texels of a 128 picture.
        places = ((0, 1, 2), (0, 2, 3), (0, 1, 2))
        want = [((10 * n + 0.5) / 128, 1.0 - (k + 0.5) / 128)
                for n, face in zip(POLYGON_OF_FACE, places) for k in face]
        got = [tuple(d.uv) for d in mesh.uv_layers["UVMap"].data]
        self.assertEqual(len(got), len(want))
        for a, b in zip(got, want):
            self.assertAlmostEqual(a[0], b[0], places=6)
            self.assertAlmostEqual(a[1], b[1], places=6)

    def test_every_face_keeps_the_normal_of_its_polygon(self):
        # Looked at without normals first: with an empty triangle among the
        # faces the second build would close Blender, not fail the test.
        self.assertEqual(len(self._build(POLYGONS).polygons), len(FACES))
        normals = ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0),
                   (0.0, 0.6, 0.8), (0.6, 0.0, 0.8))
        mesh = self._build(POLYGONS, pnrm=normals)
        for face in mesh.polygons:
            for loop in face.loop_indices:
                got = mesh.corner_normals[loop].vector
                want = normals[POLYGON_OF_FACE[face.index]]
                for a, b in zip(got, want):
                    self.assertAlmostEqual(a, b, places=3)

    def test_animated_uvs_reach_the_polygon_after_it(self):
        import bpy

        polygons = ((0, 1, 2, 0), (0, 2, 3))
        mesh = self._build(polygons)
        obj = bpy.data.objects.new("RepeatedCornerObj", mesh)
        self.addCleanup(bpy.data.objects.remove, obj)
        # Triangles 0 and 1 of the file are the two halves of the first
        # polygon, triangle 2 is the second polygon.
        entries = tuple(TextureAnimationEntry(
            poly=n, tex_id=1, num_verts=3, anim_flags=0, identifier=0,
            sequences=(TexAnimSequence(
                speed=n, flags=0, textures=(5,),
                uvcoords=(64, 0, 64, 0, 64, 0)),)) for n in (0, 1, 2))
        ctx = SimpleNamespace(import_materials=False, bmp_names={},
                              tex_idx=None, level_hint="")
        _apply_textanim_uv_layers(obj, entries, (1, 0, -1),
                                  _shape(polygons), ctx)
        moved = {}
        for layer in mesh.uv_layers:
            if layer.name != "UVMap":
                moved[layer.name] = [
                    f.index for f in mesh.polygons
                    if all(abs(layer.data[i].uv[0] - 64.5 / 128) < 1e-6
                           for i in f.loop_indices)]
        # The empty half has no face, so its entry moves nothing.
        self.assertEqual(moved, {"texanim_g0_0": [0], "texanim_g1_0": [],
                                 "texanim_g2_0": [1]})


if __name__ == "__main__":
    unittest.main()

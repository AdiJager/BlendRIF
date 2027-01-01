"""Tests for TEXTANIM UV layers (phase B): PolyConv replication of the
game mapping (chnkload.cpp:1990-2064) and per-frame UV layers built
from TEXTANIM UVCoords on a synthetic merged quad.
"""

from __future__ import annotations

import struct
import unittest
from types import SimpleNamespace

from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.parsers.shapes import (
    TexAnimSequence, TextureAnimationEntry,
)
from avp_rif_importer.stages_geometry import (
    _apply_textanim_uv_layers, _poly_conv,
)


def _shape_payloads():
    verts = b"".join(struct.pack("<iii", *v) for v in
                     ((0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0)))
    # One merged quad record: header 4 words + corners 0,1,2,3,-1.
    poly = struct.pack("<iiIIiiiii", 0, 0, 0, 0, 0, 1, 2, 3, -1)
    return ShapeGroup(raw_verts=verts, polys=poly)


class TestPolyConv(unittest.TestCase):
    def test_merged_quad_pair(self):
        self.assertEqual(_poly_conv((2, -1, 1), [True, False]),
                         {0: 0, 1: 1, 2: 0})

    def test_unmerged_pair(self):
        self.assertEqual(_poly_conv((1, 0, -1), [False, False, False]),
                         {0: 0, 1: 1, 2: 2})

    def test_inconsistent_returns_none(self):
        self.assertIsNone(_poly_conv((-1, -1), [False]))


class TestUvLayers(unittest.TestCase):
    def test_layers_on_quad(self):
        import bpy

        mesh = bpy.data.meshes.new("QuadTest")
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
                         [], [(0, 1, 2), (0, 2, 3)])
        mesh.update()
        base = mesh.uv_layers.new(name="UVMap")
        for d in base.data:
            d.uv = (0.25, 0.25)
        obj = bpy.data.objects.new("QuadTestObj", mesh)
        entries = (
            TextureAnimationEntry(
                poly=0, tex_id=1, num_verts=3, anim_flags=0, identifier=0,
                sequences=(TexAnimSequence(
                    speed=100, flags=0, textures=(5, 6),
                    uvcoords=(0, 0, 128, 0, 128, 128,
                              10, 10, 20, 10, 20, 20)),)),
            TextureAnimationEntry(
                poly=1, tex_id=1, num_verts=3, anim_flags=0, identifier=0,
                sequences=(TexAnimSequence(
                    speed=0, flags=0, textures=(7,),
                    uvcoords=(0, 0, 128, 128, 0, 128)),)),
        )
        ctx = SimpleNamespace(import_materials=False, bmp_names={},
                              tex_idx=None, level_hint="")
        try:
            created = _apply_textanim_uv_layers(
                obj, entries, (1, 0), _shape_payloads(), ctx)
            self.assertEqual(created, 3)
            names = [l.name for l in mesh.uv_layers]
            self.assertIn("texanim_g0_0", names)
            self.assertIn("texanim_g0_1", names)
            self.assertIn("texanim_g1_0", names)
            layer = mesh.uv_layers["texanim_g0_0"]
            # Face 0 loops got frame-0 UVs (texel coords / 128, v flipped).
            uvs = [tuple(layer.data[i].uv)
                   for i in mesh.polygons[0].loop_indices]
            self.assertAlmostEqual(uvs[0][0], 0.5 / 128)
            self.assertAlmostEqual(uvs[0][1], 1.0 - 0.5 / 128)
            self.assertAlmostEqual(uvs[1][0], 128.5 / 128)
            # Second tri keeps base UVs in entry 0's layer...
            uvs2 = [tuple(layer.data[i].uv)
                    for i in mesh.polygons[1].loop_indices]
            self.assertEqual(uvs2[0], (0.25, 0.25))
            # ...and entry 1's layer writes the second tri.
            layer1 = mesh.uv_layers["texanim_g1_0"]
            uvs3 = [tuple(layer1.data[i].uv)
                    for i in mesh.polygons[1].loop_indices]
            self.assertAlmostEqual(uvs3[1][0], 128.5 / 128)
        finally:
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)


class TestGroupedLayers(unittest.TestCase):
    def test_same_signature_shares_layers(self):
        import bpy

        mesh = bpy.data.meshes.new("QuadGroupTest")
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
                         [], [(0, 1, 2), (0, 2, 3)])
        mesh.update()
        base = mesh.uv_layers.new(name="UVMap")
        for d in base.data:
            d.uv = (0.25, 0.25)
        obj = bpy.data.objects.new("QuadGroupObj", mesh)
        # Both entries share (textures, speed, flags) but carry
        # different per-polygon UVCoords.
        entries = (
            TextureAnimationEntry(
                poly=0, tex_id=1, num_verts=3, anim_flags=0, identifier=0,
                sequences=(TexAnimSequence(
                    speed=100, flags=0, textures=(5, 6),
                    uvcoords=(0, 0, 128, 0, 128, 128,
                              10, 10, 20, 10, 20, 20)),)),
            TextureAnimationEntry(
                poly=1, tex_id=1, num_verts=3, anim_flags=0, identifier=0,
                sequences=(TexAnimSequence(
                    speed=100, flags=0, textures=(5, 6),
                    uvcoords=(0, 0, 64, 128, 64, 64,
                              1, 1, 2, 1, 2, 2)),)),
        )
        ctx = SimpleNamespace(import_materials=False, bmp_names={},
                              tex_idx=None, level_hint="")
        try:
            created = _apply_textanim_uv_layers(
                obj, entries, (1, 0), _shape_payloads(), ctx)
            # One group, two frames -> two shared layers total.
            self.assertEqual(created, 2)
            layer = mesh.uv_layers["texanim_g0_0"]
            uv_first = [tuple(layer.data[i].uv)
                        for i in mesh.polygons[0].loop_indices]
            uv_second = [tuple(layer.data[i].uv)
                         for i in mesh.polygons[1].loop_indices]
            self.assertAlmostEqual(uv_first[1][0], 128.5 / 128)
            self.assertAlmostEqual(uv_second[1][0], 64.5 / 128)
        finally:
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)


if __name__ == "__main__":
    unittest.main()

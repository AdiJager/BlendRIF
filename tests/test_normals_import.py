"""Tests for SHPVNORM/SHPPNORM source normals: parsers, build_mesh
custom split normals (vertex normals win over polygon normals),
and the Import Normals option (default on, all presets).
"""

from __future__ import annotations

import struct
import unittest
from types import SimpleNamespace

from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.parsers.shapes import parse_shppnorm, parse_shpvnorm

from ._helpers import make_chunk


def _vec3f_payload(vecs):
    return b"".join(struct.pack("<fff", *v) for v in vecs)


def _quad_shape():
    verts = b"".join(struct.pack("<iii", *v) for v in
                     ((0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0)))
    poly = struct.pack("<iiIIiiiii", 0, 0, 0, 0, 0, 1, 2, 3, -1)
    return ShapeGroup(raw_verts=verts, polys=poly)


def _loop_normals(mesh):
    corner = getattr(mesh, "corner_normals", None)
    if corner is not None:
        return [tuple(c.vector) for c in corner]
    return [tuple(l.normal) for l in mesh.loops]


class TestParseNormals(unittest.TestCase):
    def test_vec3f_arrays(self):
        data = _vec3f_payload(((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
        self.assertEqual(parse_shpvnorm(data),
                         ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
        self.assertEqual(parse_shppnorm(data),
                         ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))

    def test_short_payload(self):
        self.assertIsNone(parse_shpvnorm(b"\x00" * 8))
        self.assertIsNone(parse_shppnorm(b""))


class TestBuildMeshNormals(unittest.TestCase):
    def _build(self, vnrm=None, pnrm=None):
        import bpy
        from mathutils import Matrix

        from avp_rif_importer.geometry import build_mesh

        result = build_mesh(
            _quad_shape(), "T", "NormalsTest", 1.0, {}, None, {},
            import_materials=False, vnrm=vnrm, pnrm=pnrm,
            normal_matrix=Matrix.Identity(3))
        self.assertIsNotNone(result)
        mesh = result[0]
        self.addCleanup(bpy.data.meshes.remove, mesh)
        return mesh

    def test_vertex_normals_beat_polygon(self):
        mesh = self._build(
            vnrm=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
                  (1.0, 0.0, 0.0)),
            pnrm=((0.0, 0.0, -1.0),))
        normals = _loop_normals(mesh)
        # Face 0 loops are verts 0,1,2; face 1 loops are verts 0,2,3.
        self.assertEqual(normals[0][:2], (1.0, 0.0))
        self.assertEqual(normals[1][:2], (0.0, 1.0))
        self.assertEqual(normals[3][:2], (1.0, 0.0))

    def test_polygon_normals_flat(self):
        mesh = self._build(pnrm=((0.0, 0.0, -2.0),))
        normals = _loop_normals(mesh)
        for n in normals:
            self.assertAlmostEqual(n[2], -1.0)

    def test_no_source_normals(self):
        mesh = self._build()
        normals = _loop_normals(mesh)
        # Geometric flat normal of the XY quad.
        self.assertAlmostEqual(normals[0][2], 1.0)


class TestScanNormals(unittest.TestCase):
    def test_scan_lists(self):
        from avp_rif_importer.scan import RifScanner

        rebshape = make_chunk("SHPHEAD1", b"\x00" * 64) \
            + make_chunk("SHPVNORM", _vec3f_payload(((1.0, 0.0, 0.0),))) \
            + make_chunk("SHPPNORM", _vec3f_payload(((0.0, 0.0, 1.0),)))
        stream = make_chunk("REBSHAPE", rebshape)
        scan = RifScanner(fallback_level_name="synthetic").scan(stream)
        self.assertEqual(scan.shape_vnrm[0], ((1.0, 0.0, 0.0),))
        self.assertEqual(scan.shape_pnrm[0], ((0.0, 0.0, 1.0),))


class TestImportNormalsOption(unittest.TestCase):
    def test_presets_on(self):
        from avp_rif_importer.presets import apply_preset

        for preset in ("DEFAULT", "FAST", "DEBUG"):
            ns = SimpleNamespace(preset=preset)
            apply_preset(ns, None)
            self.assertTrue(ns.import_normals, preset)


if __name__ == "__main__":
    unittest.main()

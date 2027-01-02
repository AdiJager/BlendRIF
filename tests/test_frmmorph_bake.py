"""Tests for FRMMORPH parsing and the parent morph bake: segment
resolution to target indices and shape-key animation values along
the segment timeline.
"""

from __future__ import annotations

import struct
import unittest
from types import SimpleNamespace

from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.parsers.shapes import parse_frmmorph

from .test_parsers_morph import _subshphead


def _frm_payload(flags=3, speed=65536, segments=((-1, 10, 0), (10, 20, 7))):
    out = struct.pack("<iii", flags, speed, len(segments))
    for seg in segments:
        out += struct.pack("<iii", *seg)
    return out


def _sub(file_id, verts):
    raw = b"".join(struct.pack("<iii", *v) for v in verts)
    return ShapeGroup(head=_subshphead(file_id=file_id), raw_verts=raw)


class TestParseFrmmorph(unittest.TestCase):
    def test_fields(self):
        data = parse_frmmorph(_frm_payload())
        self.assertIsNotNone(data)
        self.assertEqual((data.a_flags, data.a_speed), (3, 65536))
        self.assertEqual(data.segments, ((-1, 10, 0), (10, 20, 7)))

    def test_malformed(self):
        self.assertIsNone(parse_frmmorph(b"\x01\x02"))
        self.assertIsNone(parse_frmmorph(
            struct.pack("<iii", 0, 0, 5) + b"\x00" * 12))


class TestResolveSegments(unittest.TestCase):
    def test_resolution(self):
        from avp_rif_importer.stages_geometry import _resolve_morph_segments

        subs = [_sub(10, [(0, 0, 0)]), _sub(20, [(0, 0, 0)])]
        data = parse_frmmorph(_frm_payload())
        self.assertEqual(_resolve_morph_segments(data, subs),
                         [(-1, 0, 0), (0, 1, 7)])

    def test_unresolvable_dropped(self):
        from avp_rif_importer.stages_geometry import _resolve_morph_segments

        subs = [_sub(10, [(0, 0, 0)])]
        data = parse_frmmorph(_frm_payload(segments=((99, 10, 0),)))
        self.assertEqual(_resolve_morph_segments(data, subs), [])


class TestBakeParentMorph(unittest.TestCase):
    def test_shape_keys_and_timeline(self):
        import bpy

        from avp_rif_importer.char_baker import _iter_action_fcurves
        from avp_rif_importer.stages_geometry import _bake_parent_morph

        mesh = bpy.data.meshes.new("MorphBakeTest")
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        mesh.update()
        obj = bpy.data.objects.new("MorphBakeObj", mesh)
        try:
            subs = [
                _sub(10, [(0, 0, 0), (2, 0, 0), (0, 2, 0)]),
                _sub(20, [(0, 0, 0), (3, 0, 0), (0, 3, 0)]),
            ]
            grp = SimpleNamespace(subs=subs)
            frames = parse_frmmorph(_frm_payload())
            ok = _bake_parent_morph(
                obj, grp, frames, [(-1, 0, 0), (0, 1, 7)],
                lambda v: (float(v[0]), float(v[1]), float(v[2])), 60)
            self.assertTrue(ok)
            names = [kb.name for kb in mesh.shape_keys.key_blocks]
            self.assertEqual(names, ["Basis", "morph0", "morph1"])
            # morph1 key holds target 1's positions.
            k1 = mesh.shape_keys.key_blocks["morph1"]
            self.assertEqual(tuple(k1.data[1].co), (3.0, 0.0, 0.0))
            # Timeline: segment = 60 frames (speed 1.0 at 60 fps).
            curves = {}
            _act = obj.data.shape_keys.animation_data.action
            for fc in _iter_action_fcurves(_act):
                curves[fc.data_path] = [
                    (kp.co.x, kp.co.y) for kp in fc.keyframe_points]
            m0 = next(v for k, v in curves.items() if "morph0" in k)
            m1 = next(v for k, v in curves.items() if "morph1" in k)
            self.assertEqual(m0, [(1.0, 0.0), (61.0, 1.0), (121.0, 0.0)])
            self.assertEqual(m1, [(1.0, 0.0), (61.0, 0.0), (121.0, 1.0)])
        finally:
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)


if __name__ == "__main__":
    unittest.main()

"""Tests for stages_geometry.classify_unplaced_shapes.

Shapes without a placed object are partitioned deterministically:
frag-referenced -> fragment resources, other named -> named
resources, unnamed -> skipped. No user setting is involved.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.parsers.fragments import (
    FragRefResolution, FragTypeResolution,
)
from avp_rif_importer.parsers.shapes import ObjHead, ShpHead
from avp_rif_importer.chunks import parse_avpstrat
from avp_rif_importer.collections_util import create_import_collections
from avp_rif_importer.stages_geometry import (
    classify_placement, classify_unplaced_shapes,
)

from ._helpers import cstr, make_chunk


def _ext_fl(riff: str) -> bytes:
    return make_chunk(Chunk.RIFFNAME, cstr(riff))


def _header(file_id: int) -> ShpHead:
    return ShpHead(flags=0, lock_user="", file_id_num=file_id,
                   num_verts=0, num_polys=0, radius=0.0, version_no=0,
                   num_as_obj=0, obj_names=[], tag="")


def _obj(shape_id: int) -> ObjHead:
    return ObjHead(flags=0x400, pos=(0, 0, 0), quat=(0.0, 0.0, 0.0, 1.0),
                   index_num=0, shape_id=shape_id, tag="placed")


class TestClassifyUnplaced(unittest.TestCase):
    def _scan(self):
        shapes = [
            ShapeGroup(ext_fl=_ext_fl("PlacedExt")),   # 0 placed
            ShapeGroup(ext_fl=_ext_fl("Glass")),       # 1 frag-referenced
            ShapeGroup(ext_fl=_ext_fl("Pulrak")),      # 2 named resource
            ShapeGroup(),                              # 3 unnamed
            ShapeGroup(ext_fl=_ext_fl("AlsoFrag")),    # 4 frag-referenced
            ShapeGroup(),                              # 5 placed, no ext
        ]
        headers = [_header(100), _header(101), _header(102),
                   _header(103), _header(104), _header(105)]
        id_to_objs = {100: [_obj(100)], 105: [_obj(105)]}
        resolutions = [FragTypeResolution(
            frag_type_name="GlassFrag",
            refs=[FragRefResolution(name="Glass", num_fragments=2,
                                    location=(0, 0, 0), shape_indices=[1]),
                  FragRefResolution(name="AlsoFrag", num_fragments=1,
                                    location=(0, 0, 0), shape_indices=[4])],
            unresolved=[])]
        return SimpleNamespace(shapes=shapes, shape_headers=headers,
                               id_to_objs=id_to_objs,
                               frag_resolutions=resolutions)

    def test_partition(self):
        cls = classify_unplaced_shapes(self._scan())
        self.assertEqual(cls.frag_indices, {1, 4})
        self.assertEqual(cls.named_indices, {2})
        self.assertEqual(cls.unnamed_indices, {3})
        self.assertEqual(set(cls.frag_info), {1, 4})

    def test_frag_info_carries_type_and_ref(self):
        cls = classify_unplaced_shapes(self._scan())
        type_name, ref = cls.frag_info[1]
        self.assertEqual(type_name, "GlassFrag")
        self.assertEqual(ref.num_fragments, 2)

    def test_placed_referenced_shape_not_classified(self):
        scan = self._scan()
        scan.frag_resolutions[0].refs.append(FragRefResolution(
            name="PlacedExt", num_fragments=1, location=(0, 0, 0),
            shape_indices=[0]))
        cls = classify_unplaced_shapes(scan)
        self.assertNotIn(0, cls.frag_indices)
        self.assertNotIn(0, cls.named_indices)
        self.assertNotIn(0, cls.unnamed_indices)


class TestClassifyPlacement(unittest.TestCase):
    """Priority: Doors (morph parent) > Pickups > Modules > Shapes."""

    def test_priorities(self):
        self.assertEqual(classify_placement(0x200, True, True), "doors")
        self.assertEqual(classify_placement(0x200, False, True), "pickups")
        self.assertEqual(classify_placement(0x200, False, False), "modules")
        self.assertEqual(classify_placement(0x400, False, False), "shapes")
        self.assertEqual(classify_placement(0, False, False), "shapes")

    def test_switch_and_killzone_priorities(self):
        # Doors beat switches; killzones beat switches; switches beat pickups.
        self.assertEqual(
            classify_placement(0x400, True, True, True, True), "doors")
        self.assertEqual(
            classify_placement(0x400, False, True, True, True), "killzones")
        self.assertEqual(
            classify_placement(0x400, False, True, True), "switches")
        self.assertEqual(
            classify_placement(0x200, False, False, True), "switches")

    def test_parse_avpstrat_retail_layout(self):
        # ints: [0,0,62,0,0,2(Weapon),3,...] -> strategy@8=62, type@20=2
        payload = b"".join(
            (x).to_bytes(4, "little", signed=True)
            for x in (0, 0, 62, 0, 0, 2, 3, 50, 0, 0, 0, 0))
        self.assertEqual(parse_avpstrat(payload), (62, 2))
        self.assertEqual(parse_avpstrat(b"\x00" * 10), (None, None))

    def test_geometry_subcollections_nest_under_geometry(self):
        import bpy

        cols = create_import_collections(
            "zztestsplit",
            enable_optional={"modules", "doors", "pickups", "shapes"})
        try:
            geo_children = {c.name for c in cols["geometry"].children}
            for key in ("modules", "doors", "pickups", "shapes"):
                self.assertIn(cols[key].name, geo_children)
        finally:
            for col in list(cols.values()):
                bpy.data.collections.remove(col)


if __name__ == "__main__":
    unittest.main()

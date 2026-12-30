"""Two objects of one name keep their own properties."""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.parsers.shapes import ObjHead
from avp_rif_importer.shape_processor import ImportContext, process_shape


class TestSameNameObjects(unittest.TestCase):
    def test_each_object_is_found_by_the_name_it_got(self):
        import bpy

        corners = [(0, 0, 0), (1000, 0, 0), (1000, 0, 1000)]
        shape = ShapeGroup(
            raw_verts=b"".join(struct.pack("<iii", *c) for c in corners),
            polys=struct.pack("<iiIIiiiii", 5, 0, 0, 0, 0, 1, 2, -1, -1))
        context = ImportContext(base="SameName", scale=0.001, bmp_names={},
                                tex_idx=({}, {}), uv_int16_mode=False,
                                mat_cache={}, matchimg_index={},
                                import_materials=False)
        collection = bpy.data.collections.new("SameNameTest")
        try:
            found = []
            for x in (1000, 2000):
                head = ObjHead(tag="grill", pos=(x, 0, 0),
                               quat=(0.0, 0.0, 0.0, 1.0), shape_id=1,
                               index_num=x, flags=0)
                name = process_shape(shape, head, 0, context, collection)
                found.append(collection.objects.get(name))
            self.assertEqual([round(obj.location.x) for obj in found], [1, 2])
        finally:
            for obj in list(collection.objects):
                mesh = obj.data
                bpy.data.objects.remove(obj)
                bpy.data.meshes.remove(mesh)
            bpy.data.collections.remove(collection)


if __name__ == "__main__":
    unittest.main()

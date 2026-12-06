"""Material identity: one material per game texture, shared with BlendAvP.

The material is found by the texture's game-side RIM path, not by its Blender
name, so importing a level next to materials made by another add-on (or by an
older BlendRIF) adds no duplicate.
"""

from __future__ import annotations

import unittest

import bpy

from avp_rif_importer.materials import (
    RIM_PATH_PROP, TEX_PATH_PROP, get_material,
)


class TestMaterialIdentity(unittest.TestCase):
    def tearDown(self):
        for material in list(bpy.data.materials):
            bpy.data.materials.remove(material)

    def test_repeated_import_reuses_the_material(self):
        first = get_material("Common\\Lights.RIM", None, {},
                             tex_path="Common\\Lights.RIM")
        count = len(bpy.data.materials)
        second = get_material("Common\\Lights.RIM", None, {},
                              tex_path="Common\\Lights.RIM")
        self.assertIs(first, second)
        self.assertEqual(len(bpy.data.materials), count)

    def test_blendavp_material_is_reused_by_rim_path(self):
        avp = bpy.data.materials.new("Envrnmts\\Battle\\Cliff04.RIM")
        avp[RIM_PATH_PROP] = "Envrnmts\\Battle\\Cliff04.RIM"
        before = len(bpy.data.materials)
        material = get_material("Envrnmts\\Battle\\Cliff04.RIM", None, {},
                                tex_path="Envrnmts\\Battle\\Cliff04.RIM")
        self.assertIs(material, avp)
        self.assertEqual(len(bpy.data.materials), before)

    def test_legacy_material_path_is_recognised(self):
        old = bpy.data.materials.new("Stat101_common_lights")
        old[TEX_PATH_PROP] = "graphics/common/lights.rim.png"
        material = get_material("Common\\Lights.RIM", None, {},
                                tex_path="Common\\Lights.RIM")
        self.assertIs(material, old)

    def test_name_taken_by_another_texture_is_not_rebound(self):
        first = get_material("Common\\Lights.RIM", None, {},
                             tex_path="Common\\Lights.RIM")
        second = get_material("Common\\Lights.RIM", None, {},
                              tex_path="Other\\Lights.RIM")
        self.assertIsNot(first, second)
        self.assertEqual(first.get(RIM_PATH_PROP), "Common\\Lights.RIM")
        self.assertEqual(second.get(RIM_PATH_PROP), "Other\\Lights.RIM")

    def test_both_identity_properties_are_set(self):
        material = get_material("Common\\Lights.RIM", None, {},
                                tex_path="Common\\Lights.RIM")
        self.assertEqual(material.get(RIM_PATH_PROP), "Common\\Lights.RIM")
        self.assertEqual(material.get(TEX_PATH_PROP), "Common\\Lights.RIM")

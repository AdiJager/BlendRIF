"""Regression tests for the import operator's material options.

Bitmap Mode was removed because texture lookup already used the polygon's
12-bit texture index and the option never affected imported materials.

External RIF selection was removed later: the game renders the geometry
stored inline in the level RIF, so the importer always imports inline
and never opens an external shape file.
"""

from __future__ import annotations

from dataclasses import fields
import inspect
from pathlib import Path
import unittest

from .. import config, discovery, operator, operator_ui, rif_loader
from ..discovery import DiscoveredPaths
from ..geometry import build_mesh
from ..operator import IMPORT_OT_avp_rif
from ..shape_processor import ImportContext


class TestBitmapModeRemoved(unittest.TestCase):
    """The dead Bitmap Mode option must not survive in the operator API."""

    def test_operator_has_no_bitmap_mode_property(self):
        annotations = IMPORT_OT_avp_rif.__annotations__
        self.assertNotIn("bitmap_mode", annotations)

    def test_other_material_options_remain(self):
        annotations = IMPORT_OT_avp_rif.__annotations__
        for name in (
            "import_materials",
            "apply_matchimg",
            "use_clrlookp",
            "cull_backfaces",
            "extract_ffl",
        ):
            with self.subTest(name=name):
                self.assertIn(name, annotations)

    def test_config_has_no_bitmap_modes(self):
        self.assertFalse(hasattr(config, "BITMAP_MODES"))

    def test_operator_module_does_not_import_bitmap_modes(self):
        self.assertFalse(hasattr(operator, "BITMAP_MODES"))

    def test_import_context_has_no_bitmap_mode_field(self):
        names = {field.name for field in fields(ImportContext)}
        self.assertNotIn("bm_mode", names)

    def test_operator_panel_does_not_mention_bitmap_mode(self):
        self.assertNotIn("bitmap_mode", operator_ui.draw_operator_panels.__code__.co_names)
        self.assertNotIn("bitmap_mode", operator_ui.draw_operator_panels.__code__.co_consts)

    def test_build_mesh_has_no_bitmap_mode_parameter(self):
        parameters = inspect.signature(build_mesh).parameters
        self.assertNotIn("bm_mode", parameters)

    def test_importer_sources_have_no_bitmap_mode_references(self):
        source_root = Path(__file__).resolve().parent.parent
        names = (
            "config.py",
            "operator.py",
            "operator_ui.py",
            "shape_processor.py",
            "geometry.py",
        )
        tokens = ("bitmap_mode", "bitmap mode", "bitmap_modes", "bm_mode", "lo12", "hi12")
        for name in names:
            text = (source_root / name).read_text(encoding="utf-8-sig").lower()
            for token in tokens:
                with self.subTest(file=name, token=token):
                    self.assertNotIn(token, text)


class TestExternalRifRemoved(unittest.TestCase):
    """Inline-only geometry: no strategy, no external loader, no markers."""

    def test_operator_has_no_external_rif_properties(self):
        annotations = IMPORT_OT_avp_rif.__annotations__
        self.assertNotIn("ext_rif_strategy", annotations)
        self.assertNotIn("mark_missing_ext", annotations)
        self.assertNotIn("orphan_mode", annotations)
        self.assertIn("import_fragments", annotations)
        self.assertIn("import_switches", annotations)
        self.assertIn("import_kill_zones", annotations)
        self.assertIn("import_objectives", annotations)
        self.assertIn("import_alt_locations", annotations)
        self.assertIn("import_particle_generators", annotations)
        self.assertIn("import_decals", annotations)

    def test_config_has_no_ext_strategy(self):
        self.assertFalse(hasattr(config, "ExtRifStrategy"))
        self.assertFalse(hasattr(config, "EXT_RIF_STRATEGIES"))
        self.assertFalse(hasattr(config, "RIF_ALIASES"))
        self.assertFalse(hasattr(config, "OrphanMode"))
        self.assertFalse(hasattr(config, "ORPHAN_MODES"))
        self.assertIn("fragments", config.COLLECTION_GROUPS)
        self.assertIn("orphans", config.COLLECTION_GROUPS)

    def test_rif_loader_has_no_external_resolution(self):
        self.assertFalse(hasattr(rif_loader, "load_ext_rif"))
        self.assertFalse(hasattr(rif_loader, "pick_ext_shape"))
        self.assertFalse(hasattr(rif_loader, "build_rif_index"))

    def test_discovery_has_no_shape_rifs(self):
        names = {f.name for f in fields(DiscoveredPaths)}
        self.assertNotIn("shape_rifs", names)
        self.assertIn("textures", names)

    def test_import_context_fields(self):
        names = {f.name for f in fields(ImportContext)}
        for gone in ("ext_strategy", "rif_index", "ext_cache", "ext_stats",
                     "mark_missing_ext", "missing_ext_collection",
                     "missing_ext_count", "placeholder_fallback_count",
                     "empty_missing_count", "placeholder_preferred_count",
                     "ext_miss_logged", "orphan_mode"):
            self.assertNotIn(gone, names)
        self.assertIn("extfl_inline_count", names)
        self.assertIn("resource_scale", names)
        self.assertIn("import_fragments", names)
        self.assertIn("import_switches", names)
        self.assertIn("import_kill_zones", names)
        self.assertIn("import_objectives", names)
        self.assertIn("import_alt_locations", names)
        self.assertIn("import_particle_generators", names)
        self.assertIn("import_decals", names)

    def test_operator_panel_does_not_mention_removed_options(self):
        self.assertNotIn("ext_rif_strategy",
                         operator_ui.draw_operator_panels.__code__.co_names)
        self.assertNotIn("ext_rif_strategy",
                         operator_ui.draw_operator_panels.__code__.co_consts)
        self.assertNotIn("mark_missing_ext",
                         operator_ui.draw_operator_panels.__code__.co_names)
        self.assertNotIn("mark_missing_ext",
                         operator_ui.draw_operator_panels.__code__.co_consts)

    def test_importer_sources_have_no_external_rif_references(self):
        source_root = Path(__file__).resolve().parent.parent
        names = (
            "config.py",
            "operator.py",
            "operator_ui.py",
            "shape_processor.py",
            "rif_loader.py",
            "discovery.py",
            "presets.py",
            "summary.py",
        )
        tokens = ("ext_rif_strategy", "ExtRifStrategy", "load_ext_rif",
                  "pick_ext_shape", "build_rif_index", "mark_missing_ext",
                  "RIF_ALIASES", "missing_ext")
        for name in names:
            text = (source_root / name).read_text(encoding="utf-8-sig")
            for token in tokens:
                with self.subTest(file=name, token=token):
                    self.assertNotIn(token, text)


class TestGamePivotDefault(unittest.TestCase):
    """GAME_PIVOT (object transform from OBJHEAD1) is the default."""

    def test_game_pivot_is_first_mode_and_context_default(self):
        self.assertEqual(config.PIVOT_MODES[0][0], config.PivotMode.GAME_PIVOT.value)
        ctx_fields = {f.name: f for f in fields(ImportContext)}
        self.assertEqual(ctx_fields["pivot_mode"].default,
                         config.PivotMode.GAME_PIVOT)

    def test_legacy_modes_still_exist(self):
        values = [m.value for m in config.PivotMode]
        self.assertEqual(values, ["GAME_PIVOT", "ROTATED_ONLY", "NONE", "ALL"])


if __name__ == "__main__":
    unittest.main()

"""Tests for Custom Properties coverage (phase T4).

Creators are exercised with synthetic payloads; assertions check the
props actually landing on Blender objects (including rotations from
AVPSTART/CAMORIGN matrices and numeric-tuple bbox/extent formats).
"""

from __future__ import annotations

import struct
import unittest
from types import SimpleNamespace

import bpy

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.empties import (
    create_avpgener_empties, create_avpstart_empties, create_camorign_empties,
    create_dummy_empties, create_lights_from_lightset, create_path_curves,
)

from ._helpers import make_chunk
from .test_parsers_markers import (
    _make_avpgener, _make_avpstart, _make_camorign, _make_dumobjdt,
    _make_path_point, _make_avppath2,
)


class _ColCase(unittest.TestCase):
    def setUp(self):
        self.col = bpy.data.collections.new("zztestprops")
        bpy.context.scene.collection.children.link(self.col)

    def tearDown(self):
        for obj in list(self.col.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(self.col)

    def only(self):
        objs = list(self.col.objects)
        self.assertEqual(len(objs), 1)
        return objs[0]


# Yaw +90 degrees in AvP fixed point (row-major): x -> -z, z -> x (sign
# conventions aside, it is a non-identity rotation about the up axis).
YAW90 = (0, 0, 65536, 0, 65536, 0, -65536, 0, 0)


class TestMatrixRotations(_ColCase):
    def test_avpstart_rotation_applied(self):
        n = create_avpstart_empties(
            [_make_avpstart(loc=(0, 0, 0), mat=YAW90, module_id=(3, 4))],
            "t", 0.001, self.col)
        self.assertEqual(n, 1)
        obj = self.only()
        self.assertLess(abs(obj.rotation_quaternion.w), 0.999)
        self.assertEqual(tuple(obj["avp_module_id"]), (3, 4))

    def test_camorign_rotation_applied(self):
        n = create_camorign_empties(
            [_make_camorign(loc=(0.0, 0.0, 0.0), mat=YAW90)],
            "t", 0.001, self.col)
        self.assertEqual(n, 1)
        obj = self.only()
        self.assertLess(abs(obj.rotation_quaternion.w), 0.999)


class TestGeneratorAndLightsProps(_ColCase):
    def test_generator_subtype_texid(self):
        create_avpgener_empties(
            [_make_avpgener(name="gen1", gtype=2, texid=7, subtype=9)],
            "t", 0.001, self.col)
        obj = self.only()
        self.assertEqual(obj["avp_gener_subtype"], 9)
        self.assertEqual(obj["avp_texid"], 7)

    def test_generator_extras_props(self):
        from avp_rif_importer.parsers.markers import parse_genexset, parse_avpgenex

        weights = list(range(15))
        ex_payload = struct.pack("<ii", 100, 5) + bytes([9, 0, 0, 0]) \
            + struct.pack("<ii", 0, 0) + struct.pack("<i", 64) \
            + struct.pack("<15i", *weights)
        ex = parse_genexset(ex_payload)
        self.assertIsNotNone(ex)
        self.assertEqual((ex.generation_rate, ex.rate_increase, ex.limit),
                         (100, 5, 9))
        self.assertEqual(ex.weights, tuple(weights))

        name, parsed = parse_avpgenex(
            make_chunk(Chunk.AVPGENNM, b"gen1\x00")
            + make_chunk(Chunk.GENEXSET, ex_payload))
        self.assertEqual(name, "gen1")
        self.assertIsNotNone(parsed)

        create_avpgener_empties(
            [_make_avpgener(name="gen1")],
            "t", 0.001, self.col, extras={"gen1": parsed})
        obj = self.only()
        self.assertEqual(obj["avp_genex_rate"], 100)
        self.assertEqual(obj["avp_genex_limit"], 9)
        self.assertEqual(tuple(obj["avp_genex_weights"]), tuple(weights))

    def test_light_identity_props(self):
        data = bytearray(76)
        struct.pack_into("<i", data, 0, 42)          # light_number
        struct.pack_into("<iii", data, 4, 0, 0, 0)   # location
        struct.pack_into("<i", data, 52, 30000)      # brightness
        struct.pack_into("<i", data, 56, 0)          # spread
        struct.pack_into("<i", data, 60, 500)        # range
        struct.pack_into("<I", data, 64, 0x00FF8040)
        struct.pack_into("<i", data, 68, 17)         # engine flags
        struct.pack_into("<i", data, 72, 5)          # local flags
        payload = make_chunk(Chunk.STDLIGHT, bytes(data))
        n = create_lights_from_lightset(payload, "t", 0.001, self.col)
        self.assertEqual(n, 1)
        obj = self.only()
        self.assertEqual(obj["avp_light_number"], 42)
        self.assertEqual(obj["avp_engine_flags"], 17)
        self.assertEqual(obj["avp_local_flags"], 5)


class TestNumericFormats(_ColCase):
    def test_dummy_bbox_numeric(self):
        group = {Chunk.DUMOBJDT: [_make_dumobjdt(
            name="d1", min_ext=(-1000, -2000, -3000),
            max_ext=(1000, 2000, 3000))]}
        create_dummy_empties([group], "t", 0.001, self.col)
        obj = self.only()
        lo = tuple(obj["avp_bbox_min"])
        hi = tuple(obj["avp_bbox_max"])
        # axis conversion (x,z,-y)*scale, corners sorted per axis
        self.assertEqual(lo, (-1.0, -3.0, -2.0))
        self.assertEqual(hi, (1.0, 3.0, 2.0))

    def test_path_all_modules_prop(self):
        payload = _make_avppath2(
            name="p1", path_id=3, flags=1,
            points=[_make_path_point(module=1), _make_path_point(module=99),
                    _make_path_point(module=2)])
        by_index = {1: SimpleNamespace(pos=(0, 0, 0)),
                    2: SimpleNamespace(pos=(1000, 0, 0))}
        n = create_path_curves([payload], "t", 0.001, self.col, by_index)
        self.assertEqual(n, 1)
        obj = self.only()
        self.assertEqual(obj["avp_path_all_modules"], "1,99,2")
        self.assertEqual(obj["avp_module_index"], "1,2")


class TestPlobjlit(unittest.TestCase):
    def test_parse_and_props(self):
        from avp_rif_importer.empties import plobjlit_props
        from avp_rif_importer.parsers.lights import parse_plobjlit

        vals = [30000, 180, 500, 0x00FF8040, 0x00102030, 17, 5,
                100, 200, 3000, 4000, 50, 2, 1, 3]
        payload = struct.pack("<15i", *vals) + struct.pack("<i", 2) \
            + struct.pack("<ii", 111, 222)
        lit = parse_plobjlit(payload)
        self.assertIsNotNone(lit)
        self.assertEqual(lit.brightness, 30000)
        self.assertEqual(lit.up_colour, 0x00FF8040)
        self.assertEqual(lit.range, 500)
        self.assertEqual(lit.extra_data, (111, 222))
        props = plobjlit_props(lit)
        self.assertEqual(props["avp_up_colour"], 0x00FF8040)
        self.assertEqual(props["avp_light_type"], 2)
        self.assertEqual(props["avp_plobjlit_extra"], (111, 222))
        self.assertIsNone(parse_plobjlit(b"\x00" * 20))


class TestAltlocObjects(_ColCase):
    def test_create_altloc_objects(self):
        from types import SimpleNamespace

        from avp_rif_importer.empties import create_altloc_objects
        from avp_rif_importer.parsers.markers import AltLocat, AltLocation

        alt = AltLocat(group=3, locations=[
            AltLocation(position=(1000, 2000, 3000),
                        orientation=(0.0, 0.0, 0.0, 1.0)),
            AltLocation(position=(0, 0, 0),
                        orientation=(0.0, 0.0, 0.0, 1.0)),
        ])
        scan = SimpleNamespace(
            altlocat_info={0: alt},
            generator_altlocs={"gen9": alt},
            all_obj_headers=[SimpleNamespace(tag="door01", index_num=7)],
        )
        n = create_altloc_objects(scan, "t", 0.001, self.col)
        self.assertEqual(n, 4)
        objs = sorted(self.col.objects, key=lambda o: o.name)
        first = objs[0]
        self.assertEqual(first["avp_type"], "alt_location")
        self.assertEqual(first["avp_altloc_group"], 3)
        self.assertIn("avp_altloc_index", first)
        # world transform: apply_axis (x,z,-y) * scale
        self.assertAlmostEqual(first.location.x, 1.0)
        self.assertAlmostEqual(first.location.y, 3.0)
        self.assertAlmostEqual(first.location.z, -2.0)


class TestShapeHeaderAndFragSound(_ColCase):
    def test_shape_header_props(self):
        from avp_rif_importer.parsers.shapes import ShpHead
        from avp_rif_importer.stages_geometry import _apply_shape_header_props

        mesh = bpy.data.meshes.new("t")
        obj = bpy.data.objects.new("t", mesh)
        try:
            header = ShpHead(flags=0x1000, lock_user="designer",
                             file_id_num=5, num_verts=0, num_polys=0,
                             radius=1.0, version_no=7, num_as_obj=0,
                             obj_names=[], tag="")
            _apply_shape_header_props(obj, header)
            self.assertEqual(obj["avp_shape_version"], 7)
            self.assertEqual(obj["avp_shape_flags"], 0x1000)
            self.assertEqual(obj["avp_shape_lock_user"], "designer")
        finally:
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)

    def test_frag_sound_props(self):
        from avp_rif_importer.empties import frag_sound_props
        from avp_rif_importer.parsers.fragments import FragSound

        props = frag_sound_props(FragSound(
            inner_range=5000, outer_range=40000, max_volume=127,
            pitch=3, wav_name="break.wav"))
        self.assertEqual(props["avp_frag_sound_wav"], "break.wav")
        self.assertEqual(props["avp_frag_sound_inner"], 5000)
        self.assertEqual(props["avp_frag_sound_volume"], 127)
        self.assertEqual(frag_sound_props(None), {})


class TestParticleGenerators(_ColCase):
    def test_parse_pargendata_and_indsound(self):
        from avp_rif_importer.parsers.markers import (
            parse_indsound, parse_pargendata,
        )

        payload = struct.pack("<iiHHHH", 2, 1, 100, 50, 7, 3) \
            + struct.pack("<ii", 0, 0) \
            + struct.pack("<ii", 11, 22) + struct.pack("<ii", 0, 0) \
            + struct.pack("<iii", 1000, 0, 2000) \
            + struct.pack("<ffff", 0.0, 0.0, 0.0, 1.0) \
            + b"sparks\x00\x00"
        d = parse_pargendata(payload)
        self.assertIsNotNone(d)
        self.assertEqual((d.type, d.flags, d.time, d.probability,
                          d.speed, d.quantity), (2, 1, 100, 50, 7, 3))
        self.assertEqual(d.id, (11, 22))
        self.assertEqual(d.location, (1000, 0, 2000))
        self.assertEqual(d.name, "sparks")
        self.assertIsNone(parse_pargendata(b"\x00" * 20))

        snd_payload = struct.pack("<i", 4) + b"boom.wav\x00\x00\x00\x00" \
            + struct.pack("<iiiii", 100, 2000, 127, 3, 1) \
            + struct.pack("<i", 2) + struct.pack("<ii", 8, 9)
        s = parse_indsound(snd_payload)
        self.assertIsNotNone(s)
        self.assertEqual((s.index, s.wav_name, s.inner_range, s.pitch),
                         (4, "boom.wav", 100, 3))
        self.assertEqual(s.extra_data, (8, 9))

    def test_create_particle_generator_empties(self):
        from types import SimpleNamespace

        from avp_rif_importer.empties import create_particle_generator_empties
        from avp_rif_importer.parsers.markers import (
            IndexedSound, ParticleGeneratorData,
        )

        data = ParticleGeneratorData(
            type=1, flags=2, time=10, probability=20, speed=30,
            quantity=4, id=(5, 6), parent_id=(0, 0),
            location=(1000, 0, 0), orientation=(0.0, 0.0, 0.0, 1.0),
            name="sparks")
        sound = IndexedSound(index=2, wav_name="boom.wav", inner_range=100,
                             outer_range=2000, max_volume=127, pitch=3,
                             flags=1, extra_data=(8,))
        pg = SimpleNamespace(data=data, sound=sound, altloc=None)
        n = create_particle_generator_empties([pg], "t", 0.001, self.col)
        self.assertEqual(n, 1)
        obj = self.only()
        self.assertEqual(obj["avp_type"], "particle_generator")
        self.assertEqual(obj["avp_pargen_quantity"], 4)
        self.assertEqual(obj["avp_ind_sound_wav"], "boom.wav")
        self.assertEqual(obj["avp_ind_sound_flags"], 1)
        self.assertAlmostEqual(obj.location.x, 1.0)


class TestShbmpnamShppcinf(unittest.TestCase):
    def test_parse_shmpnam(self):
        from avp_rif_importer.parsers.bitmaps import parse_shbmpnam

        entry = struct.pack("<I", 1) \
            + struct.pack("<iiiii", 0, 5, 0, 0, 0) + b"tex.bmp\x00" \
            + struct.pack("<ii", 0, 0)[:0]  # (name already padded to 4)
        # entry block so far: 4 + 20 + 8 = 32 bytes, aligned.
        payload = entry + b"Weapons.rif\x00" + b"Chair1\x00\x00" \
            + struct.pack("<ii", 3, 7) + b"\x00" * 48
        parsed = parse_shbmpnam(payload)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.rifname, "Weapons.rif")
        self.assertEqual(parsed.shapename, "Chair1")
        self.assertEqual((parsed.flags, parsed.version_num), (3, 7))
        self.assertEqual(parsed.bitmaps, ("tex.bmp",))

    def test_parse_shppcinf(self):
        from avp_rif_importer.parsers.shapes import parse_shppcinf

        payload = struct.pack("<ii", 100, 2) \
            + struct.pack("<iii", 1, 10, 20) \
            + struct.pack("<iii", 5, 30, 40)
        pc = parse_shppcinf(payload)
        self.assertIsNotNone(pc)
        self.assertEqual(pc.original_num_verts, 100)
        self.assertEqual(pc.changes, ((1, 10, 20), (5, 30, 40)))
        self.assertIsNone(parse_shppcinf(b"\x00" * 4))
        self.assertIsNone(parse_shppcinf(struct.pack("<ii", 1, 9999)))


if __name__ == "__main__":
    unittest.main()

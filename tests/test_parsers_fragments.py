"""Tests for parsers.fragments: FRAGTYPE/FRGTYPSC and SHPFRAGS.

Payloads are built byte-for-byte per the game layouts:
  FRGTYPDC  fragchnk.cpp:41-55   (name, padded to 4, 3 pad ints)
  FRGTYPSC  fragchnk.cpp:126-148 (name, num_fragments, location, pads)
  FRGSOUND  fragchnk.cpp:201-219 (5 ints, then WAV name)
  FRAGDATA  SHPCHUNK.CPP:2984-3003 (num_fragments first)
  FRAGLOCN  SHPCHUNK.CPP:3042-3064 (location first)
  SHPFRGTP  SHPCHUNK.CPP:3077-3089 (name, padded, 2 pad ints)
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.chunks import ShapeGroup
from avp_rif_importer.parsers.fragments import (
    FragType, ShpFrags,
    build_frag_type_parents, build_name_registry,
    parse_fragtype, parse_shpfrags, registered_shape_name,
    resolve_frag_types,
)
from avp_rif_importer.parsers.shapes import ObjHead, ShpHead

from ._helpers import cstr, make_chunk, pad4


def _frgtypdc(name: str) -> bytes:
    return make_chunk(Chunk.FRGTYPDC,
                      pad4(cstr(name)) + struct.pack("<iii", 0, 0, 0))


def _frgtypsc(name: str, num: int = 1, loc=(0, 0, 0)) -> bytes:
    payload = pad4(cstr(name)) + struct.pack("<i", num) \
        + struct.pack("<iii", *loc) + struct.pack("<iii", 0, 0, 0)
    return make_chunk(Chunk.FRGTYPSC, payload)


def _frgsound(wav: str = "break.wav", inner: int = 5000, outer: int = 40000,
              volume: int = 127, pitch: int = 0) -> bytes:
    payload = struct.pack("<iiiii", inner, outer, volume, pitch, 0) + cstr(wav)
    return make_chunk(Chunk.FRGSOUND, payload)


def _shpfrgtp(name: str) -> bytes:
    return make_chunk(Chunk.SHPFRGTP, pad4(cstr(name)) + struct.pack("<ii", 0, 0))


def _fragdata(num: int) -> bytes:
    return make_chunk(Chunk.FRAGDATA, struct.pack("<iiii", num, 0, 0, 0))


def _fraglocn(loc) -> bytes:
    return make_chunk(Chunk.FRAGLOCN,
                      struct.pack("<iii", *loc) + struct.pack("<iiii", 0, 0, 0, 0))


def _subshape(num=None, loc=None, fname=None) -> bytes:
    payload = make_chunk(Chunk.SUBSHPHD, b"\x00" * 44)
    payload += make_chunk(Chunk.SHPRAWVT, b"\x00" * 12)
    if fname is not None:
        payload += make_chunk(Chunk.SHPFNAME, cstr(fname))
    if num is not None:
        payload += _fragdata(num)
    if loc is not None:
        payload += _fraglocn(loc)
    return make_chunk(Chunk.SUBSHAPE, payload)


def _ext_fl(riff: str | None = None, extobj: str | None = None) -> bytes:
    payload = b""
    if riff is not None:
        payload += make_chunk(Chunk.RIFFNAME, cstr(riff))
    if extobj is not None:
        # EXTOBJNM: 4 unknown bytes, then the NUL-terminated name.
        payload += make_chunk(Chunk.EXTOBJNM, b"\x01\x02\x03\x04" + cstr(extobj))
    return payload


class TestParseFragType(unittest.TestCase):
    def test_full_type(self):
        payload = _frgtypdc("GlassFrag") \
            + _frgtypsc("glass1@Glass", num=3, loc=(1, 2, 3)) \
            + _frgtypsc("glass2@Glass") \
            + _frgsound()
        ft = parse_fragtype(payload)
        self.assertIsNotNone(ft)
        self.assertEqual(ft.name, "GlassFrag")
        self.assertEqual(len(ft.shape_refs), 2)
        self.assertEqual(ft.shape_refs[0].name, "glass1@Glass")
        self.assertEqual(ft.shape_refs[0].num_fragments, 3)
        self.assertEqual(ft.shape_refs[0].location, (1, 2, 3))
        self.assertEqual(ft.shape_refs[1].num_fragments, 1)
        self.assertIsNotNone(ft.sound)
        self.assertEqual(ft.sound.wav_name, "break.wav")
        self.assertEqual(ft.sound.inner_range, 5000)

    def test_no_name_returns_none(self):
        payload = _frgtypsc("glass1@Glass")
        self.assertIsNone(parse_fragtype(payload))

    def test_garbage_returns_none(self):
        self.assertIsNone(parse_fragtype(b"\xff" * 40))
        self.assertIsNone(parse_fragtype(b""))

    def test_malformed_ref_skipped(self):
        payload = _frgtypdc("GlassFrag") + make_chunk(Chunk.FRGTYPSC, b"ab")
        ft = parse_fragtype(payload)
        self.assertIsNotNone(ft)
        self.assertEqual(ft.shape_refs, [])


class TestParseShpFrags(unittest.TestCase):
    def test_typed(self):
        payload = _shpfrgtp("GlassFrag")
        sf = parse_shpfrags(payload)
        self.assertIsNotNone(sf)
        self.assertEqual(sf.frag_type_name, "GlassFrag")
        self.assertEqual(sf.subshapes, [])
        self.assertIsNone(sf.sound)

    def test_inline_subshapes(self):
        payload = _subshape(num=2, loc=(10, -20, 30)) + _subshape()
        sf = parse_shpfrags(payload)
        self.assertIsNotNone(sf)
        self.assertIsNone(sf.frag_type_name)
        self.assertEqual(len(sf.subshapes), 2)
        self.assertEqual(sf.subshapes[0].num_fragments, 2)
        self.assertEqual(sf.subshapes[0].frag_loc, (10, -20, 30))
        # defaults when FRAGDATA/FRAGLOCN absent (chnkload.cpp:900-932)
        self.assertEqual(sf.subshapes[1].num_fragments, 1)
        self.assertEqual(sf.subshapes[1].frag_loc, (0, 0, 0))

    def test_subshape_name_from_shpfname(self):
        payload = _subshape(num=1, fname="flamer@Flamefrg")
        sf = parse_shpfrags(payload)
        self.assertIsNotNone(sf)
        self.assertEqual(len(sf.subshapes), 1)
        self.assertEqual(sf.subshapes[0].shape.shape_name, "flamer@Flamefrg")

    def test_sound_child(self):
        payload = _shpfrgtp("X") + _frgsound("hit.wav", inner=100)
        sf = parse_shpfrags(payload)
        self.assertIsNotNone(sf)
        self.assertIsNotNone(sf.sound)
        self.assertEqual(sf.sound.wav_name, "hit.wav")
        self.assertEqual(sf.sound.inner_range, 100)

    def test_garbage_returns_none(self):
        self.assertIsNone(parse_shpfrags(b"\xff" * 40))


class TestNameRegistry(unittest.TestCase):
    def test_registered_name_extobj_at_riff(self):
        shape = ShapeGroup(ext_fl=_ext_fl(riff="Buttfrg", extobj="buttfrg07"))
        self.assertEqual(registered_shape_name(shape), "buttfrg07@Buttfrg")

    def test_registered_name_riff_only(self):
        shape = ShapeGroup(ext_fl=_ext_fl(riff="Pulrak"))
        self.assertEqual(registered_shape_name(shape), "Pulrak")

    def test_registered_name_none_without_extfl(self):
        self.assertIsNone(registered_shape_name(ShapeGroup()))

    def _header(self, file_id: int) -> ShpHead:
        return ShpHead(flags=0, lock_user="", file_id_num=file_id,
                       num_verts=0, num_polys=0, radius=0.0, version_no=0,
                       num_as_obj=0, obj_names=[], tag="")

    def _obj(self, shape_id: int, tag: str, flags: int) -> ObjHead:
        return ObjHead(flags=flags, pos=(0, 0, 0), quat=(0.0, 0.0, 0.0, 1.0),
                       index_num=0, shape_id=shape_id, tag=tag)

    def test_registry_sources(self):
        shapes = [
            ShapeGroup(ext_fl=_ext_fl(riff="Buttfrg", extobj="buttfrg07")),
            ShapeGroup(),  # placed-object registration
            ShapeGroup(),  # module object: not registered
        ]
        headers = [self._header(10), self._header(11), self._header(12)]
        id_to_objs = {
            10: [self._obj(10, "butt01", 0x400)],
            11: [self._obj(11, "DeskPlaced", 0x400)],
            12: [self._obj(12, "ModuleThing", 0x200)],
        }
        reg = build_name_registry(shapes, headers, id_to_objs)
        self.assertEqual(reg["buttfrg07@buttfrg"], [0])
        self.assertEqual(reg["deskplaced"], [1])
        self.assertNotIn("modulething", reg)

    def test_resolve_case_insensitive_and_unresolved(self):
        ft = FragType(name="GlassFrag", shape_refs=[
            _ref("GLASS1@Glass", 2), _ref("missing@Glass", 1)])
        reg = {"glass1@glass": [3, 4]}
        (res,) = resolve_frag_types([ft], reg)
        self.assertEqual(res.frag_type_name, "GlassFrag")
        self.assertEqual(len(res.refs), 1)
        self.assertEqual(res.refs[0].shape_indices, [3, 4])
        self.assertEqual(res.refs[0].num_fragments, 2)
        self.assertEqual(res.unresolved, ["missing@Glass"])

    def test_frag_type_parents(self):
        sf = {0: ShpFrags(frag_type_name="GlassFrag"), 1: ShpFrags(),
              2: ShpFrags(frag_type_name="glassfrag")}
        parents = build_frag_type_parents(sf)
        self.assertEqual(parents, {"glassfrag": [0, 2]})


def _ref(name: str, num: int):
    from avp_rif_importer.parsers.fragments import FragShapeRef
    return FragShapeRef(name=name, num_fragments=num, location=(0, 0, 0))


if __name__ == "__main__":
    unittest.main()

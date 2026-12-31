"""Tests for the pictures unpacked from the game's archives.

A picture has its top row first. Blender's image buffer starts with the
bottom row, so the writer hands the rows over in reverse. Older versions
did not, and wrote every picture upside down into
`fastfile/_ffl_unpacked`. In such a folder the upside-down pictures are
written again and nothing else is touched, while a folder unpacked the
right way up, by this add-on or by BlendAvP, is used as it is.
"""

from __future__ import annotations

import os
import struct
import tempfile
import unittest

import bpy

from avp_rif_importer.ffl_bridge import ensure_textures
from avp_rif_importer.ffl_extractor import (
    png_way_up, save_png, unpacked_way_up,
)

RED = (255, 0, 0, 255)
BLUE = (0, 0, 255, 255)
GREEN = (0, 255, 0, 255)
WHITE = (255, 255, 255, 255)
WIDTH, HEIGHT = 8, 2


def _rows(top: tuple, bottom: tuple) -> bytes:
    """A picture of two rows, each of one colour."""
    return bytes(top * WIDTH + bottom * WIDTH)


# The test picture: a red row above a blue one.
PICTURE = _rows(RED, BLUE)
UPSIDE_DOWN = _rows(BLUE, RED)


def _iff(tag: bytes, payload: bytes) -> bytes:
    return tag + struct.pack(">I", len(payload)) + payload + b"\x00" * (
        len(payload) & 1)


def _ilbm(top: tuple = RED, bottom: tuple = BLUE) -> bytes:
    """A two-row picture as the game stores it: one bit plane, two colours."""
    header = struct.pack(">HHhhBBBBHBBhh", WIDTH, HEIGHT, 0, 0, 1, 0, 0, 0,
                         0, 1, 1, WIDTH, HEIGHT)
    palette = bytes(bottom[:3] + top[:3])
    body = b"\xff\x00"          # row 0: colour 1; row 1: colour 0
    form = b"ILBM" + _iff(b"BMHD", header) + _iff(b"CMAP", palette) + _iff(
        b"BODY", body)
    return b"FORM" + struct.pack(">I", len(form)) + form


def _archive(files: dict) -> bytes:
    """An RFFL archive that holds `{name: payload}`."""
    entries = payloads = b""
    for name, payload in files.items():
        entry = struct.pack("<II", len(payloads), len(payload))
        entry += name.encode("ascii") + b"\0"
        entries += entry + b"\0" * (-len(entry) % 4)
        payloads += payload
    return (b"RFFL" + struct.pack("<IIII", 0, len(files), len(entries),
                                  len(payloads)) + entries + payloads)


def _bottom_left(path: str) -> tuple:
    """Return the colour Blender holds first for a file: its bottom row."""
    img = bpy.data.images.load(path, check_existing=False)
    try:
        return tuple(round(v * 255) for v in img.pixels[:4])
    finally:
        bpy.data.images.remove(img)


def _bytes(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


class TestUnpackedPictures(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.game = self._tmp.name
        self.fastfile = os.path.join(self.game, "fastfile")
        self.unpacked = os.path.join(self.fastfile, "_ffl_unpacked")
        os.makedirs(os.path.join(self.game, "avp_rifs"))
        os.makedirs(self.fastfile)
        with open(os.path.join(self.fastfile, "Tex1.FFL"), "wb") as f:
            f.write(_archive({
                "graphics\\Test\\stripes.RIM": _ilbm(RED, BLUE),
                "graphics\\Test\\painted.RIM": _ilbm(GREEN, WHITE),
                "graphics\\Test\\right.RIM": _ilbm(WHITE, RED)}))
        self.rif = os.path.join(self.game, "avp_rifs", "level.rif")
        self.png = self._png("stripes")

    def tearDown(self):
        self._tmp.cleanup()

    def _png(self, name: str) -> str:
        return os.path.join(self.unpacked, "graphics", "Test", name + ".png")

    def _ensure(self):
        return ensure_textures(self.rif, enabled=True, materials=True)

    def test_the_top_row_is_saved_at_the_top(self):
        """Blender holds the bottom row first: that is the blue one."""
        path = os.path.join(self.game, "one.png")
        self.assertTrue(save_png(path, PICTURE, WIDTH, HEIGHT))
        self.assertEqual(_bottom_left(path), BLUE)

    def test_a_file_tells_which_way_up_it_is(self):
        path = os.path.join(self.game, "one.png")
        save_png(path, PICTURE, WIDTH, HEIGHT)
        self.assertEqual(png_way_up(path, PICTURE, WIDTH, HEIGHT), "upright")
        self.assertEqual(png_way_up(path, UPSIDE_DOWN, WIDTH, HEIGHT),
                         "upside down")
        # Another picture, another size and no file at all: none of them
        # is this picture either way up.
        self.assertEqual(
            png_way_up(path, _rows(GREEN, WHITE), WIDTH, HEIGHT), "")
        self.assertEqual(png_way_up(path, PICTURE, WIDTH // 2, HEIGHT * 2),
                         "")
        self.assertEqual(png_way_up(path + ".none", PICTURE, WIDTH, HEIGHT),
                         "")
        save_png(path, _rows(RED, RED), WIDTH, HEIGHT)
        self.assertEqual(png_way_up(path, _rows(RED, RED), WIDTH, HEIGHT),
                         "same both ways")

    def test_a_fresh_unpack_is_upright(self):
        result = self._ensure()
        self.assertEqual((result.status, result.png_count), ("extracted", 3))
        self.assertEqual(_bottom_left(self.png), BLUE)
        self.assertEqual(unpacked_way_up(self.fastfile, self.unpacked),
                         "upright")

    def test_an_upright_folder_is_used_as_it_is(self):
        """Such as one BlendAvP unpacked: nothing is written, nothing added."""
        save_png(self.png, PICTURE, WIDTH, HEIGHT)
        before = _bytes(self.png)
        result = self._ensure()
        self.assertEqual((result.status, result.png_count), ("cached", 1))
        self.assertEqual(_bytes(self.png), before)
        self.assertFalse(os.path.exists(self._png("right")))

    def test_only_the_upside_down_pictures_are_written_again(self):
        """A folder as an older version left it, with one picture that
        somebody has painted over and one that is right already."""
        save_png(self.png, UPSIDE_DOWN, WIDTH, HEIGHT)
        save_png(self._png("painted"), _rows(BLUE, GREEN), WIDTH, HEIGHT)
        save_png(self._png("right"), _rows(WHITE, RED), WIDTH, HEIGHT)
        kept = {name: _bytes(self._png(name)) for name in ("painted", "right")}
        self.assertEqual(unpacked_way_up(self.fastfile, self.unpacked),
                         "upside down")
        with self.assertLogs("avp_rif", "WARNING") as said:
            result = self._ensure()
        self.assertEqual(_bottom_left(self.png), BLUE)
        for name, before in kept.items():
            self.assertEqual(_bytes(self._png(name)), before, name)
        self.assertEqual(result.status, "extracted")
        self.assertIn("upside down", said.output[0])
        self.assertIn("1 picture(s)", said.output[1])

    def test_a_missing_picture_is_written_with_them(self):
        save_png(self.png, UPSIDE_DOWN, WIDTH, HEIGHT)
        with self.assertLogs("avp_rif", "WARNING"):
            result = self._ensure()
        self.assertEqual(result.png_count, 3)
        self.assertEqual(_bottom_left(self._png("right")), RED)

    def test_a_name_in_two_archives_is_judged_by_the_last_one(self):
        """A fresh unpack leaves the last picture of a name. A file that
        holds it upside down is written, and is not taken for a painted
        one because an earlier archive holds another picture of that name."""
        with open(os.path.join(self.fastfile, "Tex2.FFL"), "wb") as f:
            f.write(_archive({
                "graphics\\Test\\stripes.RIM": _ilbm(GREEN, WHITE)}))
        save_png(self.png, _rows(WHITE, GREEN), WIDTH, HEIGHT)
        with self.assertLogs("avp_rif", "WARNING") as said:
            result = self._ensure()
        self.assertEqual(len(said.output), 1, said.output)
        self.assertEqual(result.png_count, 3)
        self.assertEqual(_bottom_left(self.png), WHITE)

    def test_a_folder_half_put_right_is_found(self):
        """The work stopped inside the last archive: all but its last
        picture are upright already."""
        with open(os.path.join(self.fastfile, "Tex1.FFL"), "wb") as f:
            f.write(_archive({
                f"graphics\\Test\\p{at}.RIM": _ilbm(RED, BLUE)
                for at in range(5)}))
        for at in range(5):
            save_png(self._png(f"p{at}"), PICTURE if at < 4 else UPSIDE_DOWN,
                     WIDTH, HEIGHT)
        self.assertEqual(unpacked_way_up(self.fastfile, self.unpacked),
                         "upside down")

    def test_a_folder_without_archives_is_used_as_it_is(self):
        """There is nothing to compare with, or to write again from."""
        save_png(self.png, UPSIDE_DOWN, WIDTH, HEIGHT)
        os.remove(os.path.join(self.fastfile, "Tex1.FFL"))
        self.assertEqual(self._ensure().status, "cached")


if __name__ == "__main__":
    unittest.main()

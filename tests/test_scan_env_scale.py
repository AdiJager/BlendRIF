"""ENVSDSCL: the level's own scale (Projload.cpp, set_local_scale).

The scanner publishes the value stored in the file and falls back to 1.0 -
without failing the import - for every malformed variant, so a broken chunk
never blocks a level that would otherwise load.
"""

from __future__ import annotations

import struct
import unittest

from ..scan import RifScanner
from ._helpers import make_chunk


def level_with(*payloads: bytes) -> bytes:
    """Build a minimal REBINFF2 stream holding the given ENVSDSCL payloads."""
    inner = b"".join(make_chunk("ENVSDSCL", p) for p in payloads)
    return make_chunk("REBINFF2", inner)


def scale_payload(value: float) -> bytes:
    """One ENVSDSCL payload: a little-endian double."""
    return struct.pack("<d", value)


class TestLevelScale(unittest.TestCase):
    """Reading the level scale out of a decoded RIF stream."""

    def scan(self, *payloads: bytes):
        scanner = RifScanner(fallback_level_name="probe")
        return scanner.scan(level_with(*payloads))

    def test_reads_the_level_scale(self):
        self.assertEqual(self.scan(scale_payload(0.8)).environment_scale, 0.8)

    def test_reads_a_scale_above_one(self):
        self.assertEqual(self.scan(scale_payload(2.5)).environment_scale, 2.5)

    def test_missing_chunk_is_one(self):
        decoded = make_chunk("REBINFF2", b"")
        self.assertEqual(RifScanner().scan(decoded).environment_scale, 1.0)

    def test_short_payload_is_ignored(self):
        self.assertEqual(self.scan(b"\x00" * 7).environment_scale, 1.0)

    def test_invalid_values_are_ignored(self):
        for value in (0.0, -1.0, float("nan"), float("inf"), 5000.0):
            with self.subTest(value=value):
                self.assertEqual(
                    self.scan(scale_payload(value)).environment_scale, 1.0)

    def test_duplicate_chunks_use_the_first(self):
        self.assertEqual(
            self.scan(scale_payload(0.8), scale_payload(0.9)).environment_scale,
            0.8)

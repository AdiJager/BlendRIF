"""Tests for parsers.strategies: AVPSTRAT switch/death-volume payloads.

Payloads are synthetic int lists in the retail layout: strategy id at
offset 8 (index 2), strategy fields from offset 20 (index 5).
"""

from __future__ import annotations

import struct
import unittest

from avp_rif_importer.chunk_ids import Chunk
from avp_rif_importer.parsers.strategies import (
    AreaSwitch, BinSwitch, DeathVolume, LinkSwitch, MultiSwitch, SwitchDoor,
    parse_areaswitch, parse_binswitch, parse_deathvolume, parse_linkswitch,
    parse_multiswitch, parse_strategy_switch, parse_switchdoor,
    parse_vobjprop,
)

from ._helpers import cstr, make_chunk, pad4

UPDATED = -2147483648  # 0x80000000 as signed int32


def _payload(strategy: int, ints) -> bytes:
    head = [0, 0, strategy, 0, 0]
    return struct.pack(f"<{len(head) + len(ints)}i", *(head + list(ints)))


def _target(id1, id2, req):
    return [id1, id2, req]


class TestBinSwitch(unittest.TestCase):
    def test_fields(self):
        payload = _payload(52, [1, 2, 30, 5] + _target(111, 222, 1))
        sw = parse_binswitch(payload)
        self.assertIsInstance(sw, BinSwitch)
        self.assertEqual((sw.flags, sw.mode, sw.time, sw.security),
                         (1, 2, 30, 5))
        self.assertEqual(sw.target.id, (111, 222))
        self.assertEqual(sw.target.request, 1)

    def test_dispatch(self):
        payload = _payload(52, [0, 0, 0, 0] + _target(1, 2, 0))
        self.assertIsInstance(parse_strategy_switch(payload), BinSwitch)

    def test_short_returns_none(self):
        self.assertIsNone(parse_binswitch(b"\x00" * 20))


class TestLinkSwitch(unittest.TestCase):
    def test_links(self):
        payload = _payload(61, [0, 1, 0, 0] + _target(9, 8, 1)
                           + [2, 101, 202, 303, 404])
        sw = parse_linkswitch(payload)
        self.assertIsInstance(sw, LinkSwitch)
        self.assertEqual(sw.linked_switches, [(101, 202), (303, 404)])
        self.assertEqual(sw.target.id, (9, 8))

    def test_implausible_link_count(self):
        payload = _payload(61, [0, 1, 0, 0] + _target(9, 8, 1) + [999999])
        self.assertIsNone(parse_linkswitch(payload))


class TestMultiSwitch(unittest.TestCase):
    def _multi(self, pad1=0, flags=UPDATED, requests=(1, 0)):
        ints = [1, 2, 15, 3, len(requests)]
        for i, req in enumerate(requests):
            ints += _target(100 + i, 200 + i, req)
        ints += [1, 555, 666, pad1, flags]
        return _payload(66, ints)

    def test_fields(self):
        sw = parse_multiswitch(self._multi())
        self.assertIsInstance(sw, MultiSwitch)
        self.assertEqual((sw.rest_state, sw.mode, sw.time, sw.security),
                         (1, 2, 15, 3))
        self.assertEqual([t.request for t in sw.targets], [1, 0])
        self.assertEqual(sw.targets[0].id, (100, 200))
        self.assertEqual(sw.linked_switches, [(555, 666)])
        self.assertEqual(sw.flags, UPDATED)

    def test_legacy_request_conversion(self):
        # Without the Updated flag, pad1 was UseRestStateAfter: targets
        # from index pad1 on get request=1, earlier ones 0 (game logic).
        sw = parse_multiswitch(self._multi(pad1=1, flags=0,
                                           requests=(9, 9, 9)))
        self.assertIsNotNone(sw)
        self.assertEqual([t.request for t in sw.targets], [0, 1, 1])
        self.assertTrue(sw.flags & 0x80000000)

    def test_implausible_target_count(self):
        payload = _payload(66, [0, 0, 0, 0, 999999])
        self.assertIsNone(parse_multiswitch(payload))

    def test_truncated_targets(self):
        payload = self._multi()[:44]  # cuts inside the targets block
        self.assertIsNone(parse_multiswitch(payload))


class TestAreaSwitch(unittest.TestCase):
    def test_trigger_volume(self):
        ints = [0, 1, 0, 0, 1] + _target(7, 8, 1) + [0, 0, UPDATED]
        ints += [-10, 0, -20, 30, 100, 40, 0, 0]
        sw = parse_areaswitch(_payload(68, ints))
        self.assertIsInstance(sw, AreaSwitch)
        self.assertEqual(sw.trigger_min, (-10, 0, -20))
        self.assertEqual(sw.trigger_max, (30, 100, 40))
        self.assertEqual(sw.targets[0].id, (7, 8))


class TestSwitchDoor(unittest.TestCase):
    def test_assoc_door(self):
        payload = _payload(59, [4242, 777, 0, 0])
        sw = parse_switchdoor(payload)
        self.assertIsInstance(sw, SwitchDoor)
        self.assertEqual(sw.assoc_door, (4242, 777))
        self.assertIsInstance(parse_strategy_switch(payload), SwitchDoor)


class TestDeathVolume(unittest.TestCase):
    def test_fields(self):
        payload = _payload(77, [-5, 0, -6, 50, 200, 60, 3, 25, 0])
        dv = parse_deathvolume(payload)
        self.assertIsInstance(dv, DeathVolume)
        self.assertEqual(dv.volume_min, (-5, 0, -6))
        self.assertEqual(dv.volume_max, (50, 200, 60))
        self.assertEqual((dv.flags, dv.damage), (3, 25))
        self.assertIsInstance(parse_strategy_switch(payload), DeathVolume)

    def test_short_returns_none(self):
        self.assertIsNone(parse_deathvolume(b"\x00" * 30))


class TestDispatch(unittest.TestCase):
    def test_unknown_strategy_none(self):
        payload = _payload(62, [0] * 10)
        self.assertIsNone(parse_strategy_switch(payload))

    def test_garbage_none(self):
        self.assertIsNone(parse_strategy_switch(b"\xff" * 64))


def _vobjprop(name="KillZone1", loc=(1, 2, 3), size=1000, oid=(11, 22)):
    payload = struct.pack("<iiii", *loc, size) + pad4(cstr(name)) \
        + struct.pack("<iiii", oid[0], oid[1], 0, 0)
    return payload


class TestParseVobjProp(unittest.TestCase):
    def test_fields(self):
        p = parse_vobjprop(_vobjprop())
        self.assertIsNotNone(p)
        self.assertEqual(p.location, (1, 2, 3))
        self.assertEqual(p.size, 1000)
        self.assertEqual(p.name, "KillZone1")
        self.assertEqual(p.id, (11, 22))

    def test_short_returns_none(self):
        self.assertIsNone(parse_vobjprop(b"\x00" * 8))


class TestScanVirtualObjects(unittest.TestCase):
    def test_viobject_in_scan(self):
        from avp_rif_importer.scan import RifScanner

        strat = _payload(77, [-5, 0, -6, 50, 200, 60, 3, 25, 0])
        viobject = make_chunk(Chunk.VIOBJECT,
                              make_chunk(Chunk.VOBJPROP, _vobjprop())
                              + make_chunk(Chunk.AVPSTRAT, strat))
        decoded = make_chunk(Chunk.SPECLOBJ, viobject)
        scan = RifScanner(fallback_level_name="synthetic").scan(decoded)
        self.assertEqual(len(scan.virtual_objects), 1)
        vo = scan.virtual_objects[0]
        self.assertEqual(vo.props.name, "KillZone1")
        self.assertEqual(vo.strategy_type, 77)
        self.assertIsInstance(vo.strategy, DeathVolume)
        self.assertEqual(vo.strategy.damage, 25)


if __name__ == "__main__":
    unittest.main()

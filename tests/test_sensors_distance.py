"""Tests for the distance sensors and radars that wait, answer or measure by themselves. Numbers marked (doc) stand in the documents of the makers or in the tests of other drivers.
Two lists have to agree with the runtime, too: the catalogue of the app (static/sensors.js) and blocks_api.py.
"""
import functools
import json
import os
import shutil
import struct
import subprocess
import threading
import time
import unittest
from unittest import mock

from tests.test_sensors import CHIPS, ROOT, Base, Bus, Chip, rt

NODE = shutil.which("node")
hx = lambda s: bytes.fromhex(s.replace(" ", ""))  # noqa: E731


class Busy(Chip):
    """SRF02: it does not listen while it measures."""
    cm, since, dead = 0, 0, False

    def xfer(self, write, read):
        if self.dead or time.monotonic() - self.since < 0.065:
            raise OSError(6, "busy")
        if write == b"\0\x51":
            self.since = time.monotonic()
            self.regs.update({2: self.cm >> 8, 3: self.cm & 255})
            return b""
        return super().xfer(write, read)


class Sonar:
    """MaxBotix: no registers, it only repeats its last distance."""
    cm, heard = 100, b""

    def xfer(self, write, read):
        self.heard += write
        return (self.cm.to_bytes(2, "big") + b"\xFF" * read)[:read]


class Switch:
    """TCA9548: every byte written is its new setting, and it repeats it."""
    now = 0

    def xfer(self, write, read):
        for b in write:
            self.now = b
        return bytes([self.now]) * read


class Matrix:
    """SEN0628: packets, FF when it has nothing to say"""
    dead = False

    def __init__(self, n=128):
        self.out, self.n, self.log, self.px = b"", n, [], [4000] * 64

    def xfer(self, write, read):
        if self.dead:
            raise OSError(6, "gone")
        if write:
            self.log.append(write)
            if write[0] != 0x55:                                     # a question for another chip
                return b"\xFF" * read
            assert int.from_bytes(write[1:3], "big") == len(write) - 3
            if write[3] == 1:
                self.n, self.out = 128 if write[7] == 8 else 32, hx("53010000")
            if write[3] == 2:
                self.out = b"\x53\x02" + self.n.to_bytes(2, "little") + struct.pack("<64H", *self.px)[:self.n]
        r, self.out = (self.out[:read] + b"\xFF" * read)[:read], self.out[read:]
        return r


class Wires(Base):
    def setUp(self):
        super().setUp()
        for name, value in (("_devices", {}), ("_cache", {}), ("_named", {}), ("_people_seen", {}), ("_buses", lambda: [1])):
            p = mock.patch.object(rt, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.quiet)

    def quiet(self):
        """The sensors with a thread of their own end."""
        for d in rt._devices.values():
            d.PAUSE = 60

    def fails(self, fn):
        with self.assertRaises(OSError):
            fn()

    def look(self, source, seconds=0.25, q="distance"):
        time.sleep(seconds)
        return rt._read_source(q, source)


class Who(Wires):
    def test_a_bus_switch_is_no_sensor(self):
        for now in (0, 4, 0x51):
            chip = Switch()
            chip.now = now
            self.assertIsNone(self.found(0x70, chip))
            self.assertEqual(chip.now, 0, "all sockets off: what is behind it is asked through its own socket")

    def test_what_has_no_name_is_not_guessed(self):
        for cm in (0, 128, 384, 640):                                # two of these look like the name of an SRF02
            chip = Sonar()
            chip.cm = cm
            self.assertIsNone(self.found(0x70, chip), cm)
            self.assertNotIn(b"\x51", chip.heard, "never asked to measure")
        self.assertIsNone(self.found(0x74, Chip({0: hx("0102 04D2")})), "maybe a SEN0590, maybe not")
        self.assertIsNone(self.found(0x70, Chip({0: hx("0640")})), "an SRF08, or something else")

    def test_matrix(self):
        for n in (128, 32):
            self.assertEqual(self.found(0x33, Matrix(n)), "matrix")
        self.assertEqual(self.found(0x30, Matrix()), "matrix")
        self.assertEqual(self.found(0x30, Chip({0x39: b"\x10"})), "mmc5603")

    def test_the_orders_of_a_memory_chip(self):
        """What answers at 0x33 can belong to the memory chip at 0x53, and would take the question for an order."""
        CHIPS.clear()
        CHIPS.update({0x33: Matrix(), 0x53: Chip()})
        self.assertEqual(rt.scan_bus(1), [])
        self.assertEqual((CHIPS[0x33].log, [x for x in CHIPS[0x53].log if x[1]]), ([], []))

    def test_c4001_only_when_it_makes_sense(self):
        for regs in ({}, {0: b"\xFF" * 64}, {0: b"\x80"}, {0: b"\x87", 0x22: hx("1E005802")}, {0: b"\x83", 0x22: hx("1E00FF0F")}):
            self.assertIsNone(self.found(0x2A, Chip(regs)), regs)
        self.assertEqual(self.found(0x2A, Chip({0: b"\x83", 0x22: hx("1E00280A")})), "c4001i2c", "26 m")


class Measure(Wires):
    def test_vl53l4cd(self):
        regs = {0xE5: b"\3", 0x31: b"\1", 0x06: hx("BCCC"), 0x89: hx("09000020"), 0x96: hx("01F4")}
        chip = CHIPS[0x29] = Chip(regs, wide=True, fixed=(0x31,))
        d = rt.Vl53l4cd(Bus(1, 0x29))
        self.assertEqual((d.read(), chip.regs[0x87]), ({"distance": 50}, 0x21))
        self.assertEqual([chip.regs[r] for r in (0x5E, 0x5F, 0x61, 0x62)], [2, 0xF3, 3, 0xA2], "(doc)")
        for state, want in ((4, None), (5, None), (7, None), (23, None), (8, 0), (19, 50)):
            chip.regs[0x89] = state
            self.assertEqual(d.read()["distance"], want)
        for state in (6, 3, 18, 0, 22):                              # dazzled is not a free way
            chip.regs[0x89] = state
            self.fails(d.read)

    def test_a_power_dip_and_a_loose_wire(self):
        """The settings were written, but not the order to measure: it has to begin again."""
        for cls, go in ((rt.Vl53l1x, 0x40), (rt.Vl53l4cd, 0x21)):
            chip = CHIPS[0x29] = Chip({0xE5: b"\3", 0x31: b"\1", 0x06: hx("BCCC"), 0x89: hx("09000020"), 0x96: hx("01F4")}, wide=True, fixed=(0x31,))
            d = cls(Bus(1, 0x29))
            chip.regs[0x30], real = 0x11, d.w
            with mock.patch.object(d, "w", lambda reg, *v: real(reg, *v) if reg != 0x6C else self.gone()):
                self.fails(d.read)
            self.assertFalse(d.awake, "_read_source() wakes it")
            d.wake()
            self.assertEqual((d.read()["distance"], chip.regs[0x87]), (50, go))

    def gone(self):
        raise OSError(6, "gone")

    def test_urm09(self):
        chip = CHIPS[0x11] = Chip({0: hx("110110"), 3: hx("006400FE")})                    # (doc)
        d = rt.Urm09(Bus(1, 0x11))
        self.assertEqual((chip.log[-1], d.read()), ((7, b"\xA0"), {"distance": 100, "temperature": 25.4}))
        chip.regs.update({3: 255, 4: 255})
        self.assertIsNone(d.read()["distance"])
        chip.regs.update({5: 255, 6: 255})
        self.fails(d.read)                                           # nobody drives the wires
        chip.regs.update({5: 0xFF, 6: 0xCE})
        self.assertEqual(d.read()["temperature"], -5)
        for cm in (0, 501, 0x1234):
            chip.regs.update({3: cm >> 8, 4: cm & 255})
            self.fails(d.read)
        chip.regs.update({3: 1, 4: 0xF4, 7: 0})                      # the power dipped
        self.assertEqual((d.read()["distance"], chip.regs[7]), (500, 0xA0))

    def test_urm13(self):
        chip = CHIPS[0x12] = Chip({0: hx("120210"), 3: hx("038400FA"), 9: b"\4"})
        d = rt.Urm13(Bus(1, 0x12))
        self.assertEqual((chip.log[-1], d.read()), ((9, b"\0"), {"distance": 900, "temperature": 25}))
        for cm in (0, 901, 65535):                                   # 0: too far or too near, nobody knows
            chip.regs.update({3: cm >> 8, 4: cm & 255})
            self.fails(d.read)

    def test_srf(self):
        src, chip = "i2c:1:0x70:srf", Busy({0: b"\x06\x80"})
        CHIPS[0x70], chip.cm = chip, 123
        self.assertEqual(self.look(src, 0), 123)
        t = time.monotonic()
        rt.device("srf", 1, 0x70).read()
        self.assertLess(time.monotonic() - t, .03, "it does not hold the others up")
        for cm, want in ((0, None), (20, 20), (0, 20), (300, 300), (0, None)):      # right after something near, "nothing" means too near
            chip.cm = cm
            self.assertEqual(self.look(src), want)
        self.assertFalse(rt._blind(src), "open space is an answer")
        chip.dead = True
        with mock.patch.object(rt.robot, "stop"):
            time.sleep(.7)
            self.assertIsNone(rt._read_source("distance", src))
            self.assertTrue(rt._blind(src))
            chip.dead, chip.cm = False, 77
            self.assertEqual(self.look(src), 77)
            self.assertFalse(rt._blind(src))

    def test_an_absent_sensor_says_so(self):
        for kind, addr in (("srf", 0x70), ("matrix", 0x33), ("sen0590", 0x74)):
            with self.assertRaises(rt.BlockError):
                rt.device(kind, 1, addr)
        self.assertEqual(rt._devices, {})

    def test_the_brake_knows_how_old_it_is(self):
        """A sensor that measures by itself keeps its last number: that must not count as a fresh look."""
        src = "i2c:1:0x70:srf"
        CHIPS[0x70] = Busy({0: b"\x06\x80"})
        CHIPS[0x70].cm = 200
        self.look(src, 0)
        CHIPS[0x70].dead = True
        time.sleep(.3)
        self.assertEqual(rt._read_source("distance", src), 200)
        self.assertGreater(time.monotonic() - rt._answered(src), .15)

    def test_maxbotix(self):
        chip = CHIPS[0x70] = Sonar()
        chip.cm = 765
        src = "i2c:1:0x70:maxsonar"
        self.assertEqual((self.look(src), chip.heard[:1]), (765, b"\x51"))
        chip.cm = 0x8001                                             # (doc) a negative number is an error
        self.assertIsNone(self.look(src, .8))
        self.assertEqual(rt._answered(src), -1e9)

    def test_sen0590(self):
        chip = CHIPS[0x74] = Chip({2: hx("04D2")})
        src = "i2c:1:0x74:sen0590"
        self.assertEqual((self.look(src, 0), chip.log[0]), (124.4, (0x10, b"\xB0")))
        chip.regs.update({2: 255, 3: 255})
        self.assertIsNone(self.look(src, .8))
        self.assertEqual(rt._answered(src), -1e9, "it does not say why, so it is no free way")

    def test_matrix(self):
        chip = CHIPS[0x33] = Matrix()
        src = "i2c:1:0x33:matrix"
        chip.px[0] = 100                                             # a corner
        self.assertIsNone(self.look(src, 0))
        self.assertNotEqual(rt._answered(src), -1e9)
        self.assertEqual(chip.log[0], hx("55000102"))
        chip.px[2 * 8 + 5], chip.px[3 * 8 + 3] = 555, 1200
        self.assertEqual(self.look(src), 55.5)
        chip.px = [0] * 64
        self.assertIsNone(self.look(src, 1.3))
        self.assertEqual(rt._answered(src), -1e9)
        chip.px = [4000] * 64
        chip.px[36] = 800
        self.assertEqual(self.look(src), 80)

    def test_matrix_in_its_other_mode(self):
        chip = CHIPS[0x33] = Matrix(32)
        d = rt.MatrixLidar.__new__(rt.MatrixLidar)
        d.d = Bus(1, 0x33)
        self.fails(d.measure)
        with mock.patch.object(rt.stopping, "wait", lambda _s: False):
            self.assertEqual(d.measure(), {"distance": None})
        self.assertIn(hx("5500050100000008"), chip.log)


class C4001(Wires):
    class Radar(Chip):
        def xfer(self, write, read):
            if write == b"\x02\x3B":
                self.regs[0] ^= 2
                self.regs[0x26] = 0
            if write == b"\x01\x55":
                self.regs[0] |= 1
            return super().xfer(write, read)

    def test_people(self):
        chip = CHIPS[0x2A] = self.Radar({0: b"\x81"})
        src = "i2c:1:0x2a:c4001i2c"
        d = rt.device("c4001i2c", 1, 0x2A)
        for _ in range(2):
            self.fails(d.read)                                       # "nobody" is only an answer once it measures
            d.busy = 0
        chip.regs.update(dict(zip(range(0x10, 0x17), hx("012C01CEFF6400"))))
        self.assertEqual(d.read(), {"people": 1, "person_dist": 300, "person_speed": 50})
        self.assertEqual([x for x in chip.log if x[1]], [(2, b"\x3B"), (0x26, b"\1"), (2, b"\x5C")])
        two = {"people": [{"id": "radar:x"}, {"id": src}], "person_speed": [{"id": src}], "person_dist": [{"id": "radar:x"}, {"id": src}]}
        other, real = type("R", (), {"people": lambda s: [(80, None, None)]})(), rt._radar_of
        with mock.patch.object(rt, "inventory", lambda: {"sources": two}), mock.patch.object(rt, "_radar_of", lambda s: other if s == "radar:x" else real(s)):
            self.assertEqual([rt.sense("person_dist"), rt.sense("person_dist", src), rt.sense("person_speed"), rt.sense("people", src), rt.person_here(), rt.person("speed", 1)], [80, 300, 50, 1, True, 50])
        chip.regs[0x10] = 0
        self.assertEqual(d.read()["people"], 1, "it loses people for a moment")
        d.seen -= 2
        self.assertEqual((d.read(), d.people()), ({"people": 0, "person_dist": None, "person_speed": None}, []))
        chip.regs[0] = 0x82                                          # it was stopped
        self.fails(d.read)
        self.assertEqual(chip.regs[0], 0x83)
        for st in (1, 0xFF):
            d.busy, chip.regs[0] = 0, st
            self.fails(d.read)

    def test_a_loose_wire_at_the_start(self):
        chip = CHIPS[0x2A] = Chip({0: b"\x83", 0x10: hx("012C0100006400")})
        d = rt.device("c4001i2c", 1, 0x2A)
        with mock.patch.object(d.d, "put", side_effect=OSError(6, "gone")):
            self.fails(d.read)
        self.fails(d.read)
        self.assertEqual(chip.regs[0x26], 1)


class ByName(Wires):
    """Sensors that can't say who they are."""
    ROBOT = {"drive": {"kind": "none"}, "sensors": [{"id": "s1", "kind": "sen0590", "name": "Eye"}, {"id": "s2", "kind": "srf08", "name": "Ear"}]}

    def setUp(self):
        super().setUp()
        self.robot = rt.check_profile(self.ROBOT)
        p = mock.patch.object(rt, "profile", lambda: self.robot)
        p.start()
        self.addCleanup(p.stop)

    def test_the_robot_has_them(self):
        inv = rt.merge_profile({"sources": {"distance": [{"id": "i2c:1:0x29:vl53l0x"}]}})
        self.assertEqual([x["id"] for x in inv["sources"]["distance"]], ["own:s2", "own:s1", "i2c:1:0x29:vl53l0x"])
        CHIPS[0x74] = Chip({2: hx("04D2")}, fixed=range(16))         # it measures again and again: the question for the gas boards changes nothing
        CHIPS[0x70] = Switch()
        CHIPS[0x76] = Chip({0xD0: b"\x58"})
        CHIPS[0x71] = Busy({0: b"\x0A\x40"})
        CHIPS[0x71].cm = 50
        self.assertEqual((rt._read_source("distance", "own:s1"), rt._read_source("distance", "own:s2")), (124.4, 50))
        self.assertEqual((rt._named, CHIPS[0x70].now), ({"own:s1": "i2c:1:0x74:sen0590", "own:s2": "i2c:1:0x71:srf08"}, 0))
        self.assertFalse(rt._blind("own:s2"))
        CHIPS[0x71].dead = True
        with mock.patch.object(rt.robot, "stop"):
            time.sleep(.7)
            rt._read_source("distance", "own:s2")
            self.assertTrue(rt._blind("own:s2"))

    def test_not_there(self):
        CHIPS[0x70] = Switch()
        for own in ("own:s1", "own:s2"):
            with self.assertRaisesRegex(rt.BlockError, "doesn't answer"):
                rt._read_source("distance", own)

    def test_the_app_keeps_them(self):
        import blocks_api
        self.assertEqual((blocks_api.NAMED, blocks_api.PICKED, blocks_api.SWITCHES), (set(rt.NAMED), set(rt.PICKED), set(rt.SWITCHES)))
        self.assertEqual(blocks_api.clean_robot(self.ROBOT)["sensors"], self.ROBOT["sensors"])
        with self.assertRaises(blocks_api.Refused):
            blocks_api.clean_robot({**self.ROBOT, "sensors": [self.ROBOT["sensors"][0], {"id": "s3", "kind": "sen0590", "name": "Two"}]})


def mr60(typ, data):
    x = lambda b: 255 ^ functools.reduce(lambda a, c: a ^ c, b, 0)  # noqa: E731
    head = b"\1\0\5" + len(data).to_bytes(2, "big") + typ.to_bytes(2, "big")
    return head + bytes([x(head)]) + data + bytes([x(data)])


def word(n):
    r = hx("500302") + n.to_bytes(2, "big")
    return r + rt._crc16(r)


class Words(unittest.TestCase):
    """What comes over a serial port."""
    LD2410 = hx("F4F3F2F10D0002AA024E00334E003336005500F8F7F6F5")
    LD2451 = hx("F4F3F2F1110003018A28003C158A1E013C0F765F003C0FF8F7F6F5")                            # (doc)
    LD2460 = hx("F4F3F2F1040F000F001700F8F7F6F5")                                                    # (doc)

    def test_waterproof_ultrasonic(self):
        self.assertEqual(rt.ff_frames(hx("FF07A1A7")), ([195.3], b""))                               # (doc)
        self.assertEqual([rt.ff_frames(hx(x))[0] for x in ("FF07A1A6", "FFFFFDFB", "FF0000FF")], [[], [False], [False]])
        frame = lambda mm: bytes([255, mm >> 8, mm & 255, 255 + (mm >> 8) + (mm & 255) & 255])  # noqa: E731
        for mm in range(30, 7601, 7):                                # from every byte on
            for k in range(4):
                self.assertEqual(set(rt.ff_frames((frame(mm) * 4)[k:])[0]), {mm / 10})
        s = rt.FfSerial.__new__(rt.FfSerial)
        s.buf, s.values = b"", {}
        s.feed(hx("FF07")), s.feed(hx("A1A7FF000A09FFFFFDFB"))
        self.assertEqual(s.values["distance"][0], 195.3)

    def test_breathing_radars(self):
        self.assertEqual((rt.r60(5, 0x87), rt.r60(8, 0, b"\1")), (hx("5359058700010F485443"), hx("53590800000101B65443")))      # (doc)
        got, rest = rt.parse_r60(b"\x11S" + hx("53598001000101 2F5443 53598084000200964 85443 5359818200 0110C05443 53598582000148FC5443 5359800300"))
        self.assertEqual((got, rest), ({"kind": "r60", "here": True, "distance": 150, "breath": 16, "heart": 72}, hx("5359800300")))
        self.assertEqual(rt.parse_r60(hx("535980010001012F5444"))[0], {}, "a wrong end")
        self.assertEqual(rt.parse_r60(rt.r60(0x80, 1, b"\0"))[0]["heart"], None, "nobody has no heart rate")
        frames = hx("010005000 40A14E100007041CE 010005000 80A16EF010000000000A7421B 010005000 20F09FF0100FE") + mr60(0x0A04, b"\0" * 4) + mr60(0x0A15, struct.pack("<f", 71))
        for cut in range(len(frames)):
            a, rest = rt.parse_mr60(frames[:cut])
            self.assertEqual({**a, **rt.parse_mr60(rest + frames[cut:])[0]}, {"kind": "mr60", "breath": 15, "distance": 83.5, "here": True, "moving": False, "heart": 71})

    def test_places(self):
        got = rt.parse_ld2451(self.LD2451)[0]["people"]
        self.assertEqual(got, [(4000, -10, -1666.7), (3000, -10, 1666.7), (9500, 10, -1666.7)])
        self.assertEqual(rt.parse_ld2451(hx("F4F3F2F1070001017F1C011EFFF8F7F6F5"))[0]["people"], [(2800, 1, 833.3)])                # (doc)
        self.assertEqual(rt.parse_ld2451(hx("F4F3F2F10000F8F7F6F5"))[0], {"kind": "ld2451", "here": False, "people": []})
        two = rt.parse_ld2460(self.LD2460)[0]["people"] + rt.parse_ld2460(hx("F4F3F2F1041300ECFF1E0005000A00F8F7F6F5"))[0]["people"]
        self.assertEqual([(round(d, 1), round(a, 1)) for d, a, _v in two], [(274.6, -33.1), (360.6, 33.7), (111.8, -26.6)])
        self.assertEqual(rt.parse_radar_text(b"$DFDMD,1,1,2.50,-0.40,1200, , *\r\n")[0], {"kind": "c4001", "here": True, "distance": 250, "speed": 40})
        self.assertEqual(rt.parse_radar_text(b"$DFDMD,0, , , , , , *\r\n")[0], {"kind": "c4001", "here": False, "distance": None, "speed": None})

    def test_none_is_taken_for_another(self):
        for buf, baud, kind, model in ((hx("A1A7") + hx("FF07A1A7") * 4 + b"\xFF", 9600, "tof", "a02"), (rt.r60(0x80, 1, b"\1"), 115200, "radar", "r60"), (self.LD2410, 115200, "radar", "ld2410"),
                                       (self.LD2451, 115200, "radar", "ld2451"), (hx("F4F3F2F10000F8F7F6F5"), 115200, "radar", "ld2451"), (self.LD2460, 115200, "radar", "ld2460"),
                                       (mr60(0x0A14, struct.pack("<f", 15)) + mr60(0x0F09, b"\1\0"), 115200, "radar", "mr60")):
            self.assertEqual(rt._known_by_its_words(buf, baud), {"kind": kind, "model": model, "baud": baud})
        for buf in (hx("FF07A1A7"), b"distance: 12\r\n" * 20, b"\xFF" * 400, b"\0" * 400, hx("FF0000FF") * 9):
            self.assertIsNone(rt._known_by_its_words(buf, 9600), buf)

    def test_answers(self):
        self.assertEqual([rt._urm37([hx(x)]) for x in ("22006486", "22FFFF20", "22006487")], [100, False, False])          # (doc)
        self.assertEqual([rt._urm07([hx(x)]) for x in ("55AA110202012C41", "55AA110202FFFF12")], [300, False])
        self.assertEqual([rt._us100([hx(x)]) for x in ("04D2", "0000", "FFFF", "04")], [123.4, False, False, False])
        self.assertEqual(rt._modbus(0x50, 0x34), hx("500300340001C845"))
        self.assertEqual([rt._sen0492([word(s), word(987), word(s)]) for s in (0, 1, 2, 3, 4)], [98.7, False, None, 0, None])
        self.assertFalse(rt._sen0492([word(2), word(987), word(0)]), "it changed meanwhile")


@unittest.skipIf(os.name == "nt", "the robot's side")
class Ports(unittest.TestCase):
    """Pretend devices on a serial port: they answer when they are asked."""

    def port(self, answers=(), echo=False):
        import pty
        import select
        import tty
        m, s = pty.openpty()
        tty.setraw(m), tty.setraw(s)
        done, heard = threading.Event(), []

        def device():
            got = b""
            while not done.is_set():
                if select.select([m], [], [], .02)[0]:
                    data = os.read(m, 100)
                    heard.append(data)
                    got += data
                    if echo:
                        os.write(m, data)
                    for ask, reply in answers:
                        if got.endswith(ask):
                            r = reply() if callable(reply) else reply
                            got = os.write(m, r) and b""
        t = threading.Thread(target=device, daemon=True)
        t.start()

        def close():
            done.set()
            t.join(2)
            os.close(m), os.close(s)
        self.addCleanup(close)
        return os.ttyname(s), heard

    def who(self, path):
        fd = rt.open_serial(path, 9600)
        try:
            return rt.who_waits(fd)
        finally:
            os.close(fd)

    def test_those_that_wait_for_a_question(self):
        state = [0]
        for model, baud, cm, answers in (("us100", 9600, 123.4, [(b"\x55", hx("04D2"))]), ("urm37", 9600, 100, [(hx("22000022"), hx("22006486"))]),
                                         ("urm07", 19200, 300, [(hx("55AA11000212"), hx("55AA110202012C41"))]),
                                         ("sen0492", 115200, 98.7, [(rt._modbus(0x50, 0x35), lambda: word(state[0])), (rt._modbus(0x50, 0x34), word(987))])):
            path, _heard = self.port(answers)
            self.assertEqual(self.who(path), {"kind": "tof", "model": model, "baud": baud})
            src = f"serial:{path}#distance"
            with mock.patch.object(rt, "_serial", {}), mock.patch.object(rt, "inventory", lambda: {"serial": [{"path": path, "kind": "tof", "model": model, "baud": baud}]}):  # noqa: B023
                self.assertEqual(rt._read_source("distance", src), cm)
                self.assertEqual((rt._patience(src), rt._blind(src)), (.8, False))
                if model == "sen0492":
                    for state[0], want in ((2, None), (3, 0)):
                        time.sleep(.3)
                        self.assertEqual((rt._read_source("distance", src), rt._blind(src)), (want, False))
                    state[0] = 1                                     # it failed
                    time.sleep(1)
                    with mock.patch.object(rt.robot, "stop"):
                        self.assertEqual((rt._read_source("distance", src), rt._blind(src)), (None, True))

    def test_c1001(self):
        path, heard = self.port([(rt.r60(0x80, 0x81), rt.r60(0x80, 0x81, b"\1")), (rt.r60(0x80, 0x84), rt.r60(0x80, 0x84, b"\0\x96")), (rt.r60(0x81, 0x82), rt.r60(0x81, 0x82, b"\x10")),
                                 (rt.r60(0x85, 0x82), rt.r60(0x85, 0x82, b"\x48"))])
        self.assertEqual(self.who(path), {"kind": "radar", "model": "r60", "baud": 115200})
        src = f"radar:r60:115200:{path}"
        inv = {"sources": {q: [{"id": src}] for q in ("people", *rt.RADARS["r60"][2])}}
        with mock.patch.object(rt, "_radars", {}), mock.patch.object(rt, "_people_seen", {}), mock.patch.object(rt, "inventory", lambda: inv):
            self.assertTrue(rt.person_here())
            time.sleep(1)                                            # one question after the other
            self.assertEqual([rt.sense(q) for q in ("people", "person_dist", "breath", "heart")], [1, 150, 16, 72])
            r = rt._radars[src]
            with mock.patch.object(r, "feed", lambda _d: None):      # it says nothing more
                r.times["heart"] -= 11
                self.assertEqual([rt.sense("heart"), rt.sense("breath")], [None, 16], "an old number is none")
                r.values["here"] = False
                self.assertIsNone(rt.sense("breath"))
                r.stamp -= 60
                with self.assertRaises(rt.BlockError):
                    rt.sense("heart")
        self.assertTrue(all(f in rt.R60_ASK for f in [b"SY" + x for x in b"".join(heard).split(b"SY")[1:]]), "it only asks")

    def test_no_answer_and_an_echo(self):
        path, heard = self.port()
        t = time.monotonic()
        self.assertIsNone(self.who(path))
        self.assertLess(time.monotonic() - t, 1.9, "a scan may not take much longer")
        self.assertIsNone(self.who(self.port(echo=True)[0]), "our own question is no radar")

    def test_a_whole_scan(self):
        path, _heard = self.port([(hx("22000022"), hx("22006486"))])
        self.assertEqual(rt.sniff_serial(path, .3), {"kind": "tof", "model": "urm37", "baud": 9600})
        with mock.patch.object(rt, "who_waits", side_effect=AssertionError("never ask what talks")), mock.patch.object(rt, "_listen", lambda *_a: b"\x81"):
            self.assertEqual(rt.sniff_serial(self.port()[0], .3)["kind"], "serial")


class Lists(unittest.TestCase):
    def test_what_is_found_is_offered(self):
        i2c = [{"bus": 1, "addr": a, "kind": k, "label": rt.DRIVERS[k].label} for a, k in ((0x11, "urm09"), (0x12, "urm13"), (0x29, "vl6180x"), (0x2A, "c4001i2c"), (0x33, "matrix"), (0x70, "srf"), (0x76, "bmx280"))]
        kinds = {"/a": {"kind": "tof", "model": "a02", "baud": 9600}, "/b": {"kind": "tof", "model": "urm37", "baud": 9600}, "/c": {"kind": "tof", "baud": 115200},
                 "/d": {"kind": "radar", "model": "r60", "baud": 115200}, "/e": {"kind": "radar", "model": "ld2460", "baud": 115200}, "/f": {"kind": "radar", "model": "sen0395", "baud": 115200}}
        with mock.patch.object(rt, "scan_i2c", lambda: i2c), mock.patch.object(rt, "sniff_serial", lambda p: dict(kinds[p])), mock.patch.object(rt, "_inventory", None), \
                mock.patch.object(rt, "profile", lambda: None), mock.patch.object(rt.ros, "topics", lambda: {}):
            got = rt.inventory({"serial": [{"path": p} for p in kinds]})["sources"]
        ids = lambda q: [x["id"].split(":")[-1] for x in got[q]]  # noqa: E731
        self.assertEqual(ids("distance"), ["urm09", "matrix", "/a#distance", "/b#distance", "/c#distance", "urm13", "vl6180x", "srf"], "what sees badly comes last")
        self.assertEqual(ids("temperature"), ["bmx280", "urm09", "urm13"])
        self.assertEqual([ids(q) for q in ("people", "person_dist", "person_dir", "person_speed", "heart", "breath")], [["c4001i2c", "/d", "/e", "/f"], ["c4001i2c", "/d", "/e"], ["/e"], ["c4001i2c"], ["/d"], ["/d"]])
        self.assertEqual([x["label"] for x in got["distance"]][2:5], ["A02YYUW/A01NYUB ultrasonic sensor", "URM37 ultrasonic sensor", "TF-Luna/TFmini distance sensor"])

    def test_practice(self):
        with mock.patch.object(rt, "SIM", True), mock.patch.object(rt, "_fake", {}):
            self.assertEqual([rt.sense("heart"), rt.sense("heart"), rt.sense("breath")], [70, 70, 15])
            rt._fake["heart"] = 120
            self.assertEqual(rt.sense("heart"), 120)

    @unittest.skipUnless(NODE, "needs Node")
    def test_the_app_knows_them(self):
        code = """const S = require("./static/sensors.js"), D = require("./static/blocks_defs.js"), L = require("./static/blocks_lang.js"), R = require("./static/robot.js");
        const say = (t) => { const r = L.program(t, {}); return [r.errors.length, JSON.stringify(r.program).match(/"Q":"(\\w+)"/)?.[1]]; };
        console.log(JSON.stringify({ keys: S.SENSORS.map((s) => [s.how, s.kind, s.pick || 0]), q: D.DEF.sense.args.Q.opts, say: ["when heart rate is above 100 say \\"x\\"", "show breathing rate", "show pulse rate", "show heartbeat"].map(say),
          find: ["SEN0610", "sen0628", "SEN0001", "heart rate", "A02YYUW", "SEN0590"].map((t) => S.findSensors(t).map(S.sensorKey)), wires: [S.wiresOf(S.SENSOR["usb:a02"]), S.wiresOf(S.SENSOR["usb:sen0492"])].map((l) => l.map((x) => x[0])),
          own: R.withRobot({ sources: {} }, { sensors: [S.newSensor(S.SENSOR["i2c:sen0590"])] }).sources }));"""
        got = json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=20, check=True, cwd=ROOT).stdout)
        keys = {(how, kind): pick for how, kind, pick in got["keys"]}
        shown = {"ds3231", "pca9685", "ssd1306"}                     # clocks, servos and displays are no sensors
        self.assertEqual({k for k in rt.DRIVERS if ("i2c", k) not in keys and not (k in rt.PLUGS and ("usb", k) in keys)} - shown, set())
        self.assertEqual({k for k in (*rt.RADARS, *rt.ASKED, "a02") if ("usb", k) not in keys} - {"ld2420text"}, set())
        self.assertEqual({k for (how, k), pick in keys.items() if pick and how == "i2c"}, set(rt.NAMED))
        self.assertEqual({q: (label, unit) for label, q, *unit in got["q"] for unit in [rt.QUANTITIES[q][1]]}, {q: x for q, x in rt.QUANTITIES.items() if q != "color"})
        self.assertEqual(got["say"], [[0, "heart"], [0, "breath"], [0, "heart"], [0, "heart"]])
        for l, want in zip(got["find"], ("i2c:c4001i2c", "i2c:matrix", "usb:urm37", "usb:r60", "usb:a02", "i2c:sen0590")):
            self.assertIn(want, l)
        self.assertEqual(got["wires"], [["USB adapter", "+ or VCC", "− or GND", "TX (or T, D)"], ["USB adapter", "+ or VCC", "− or GND", "A", "B"]])
        self.assertEqual(got["own"]["distance"], [{"id": "own:s1", "label": "Mini laser distance se"}])
        with open(os.path.join(ROOT, "static", "blocks.js"), encoding="utf-8") as f:
            blocks = f.read()
        for table in ("LIMITS", "FAKE_RANGE"):
            text = blocks.split(f"const {table} = ")[1].split("};")[0]
            self.assertTrue("breath: [" in text and "heart: [" in text, table)


if __name__ == "__main__":
    unittest.main()

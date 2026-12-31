"""Tests for the sensors for gases, dust and climate: chips and serial devices from recorded or calculated bytes.

Numbers marked (doc) stand in the documents of the makers or in the tests of other drivers; the others are calculated by hand.
"""
import json
import math
import os
import re
import struct
import threading
import time
import unittest
from unittest import mock

from tests import test_sensors                                       # as a module: its own tests are not repeated here
from tests.test_sensors import CHIPS, ROOT, Base, Bus, Chip, hx, rt

be = lambda x, n=2: x.to_bytes(n, "big")  # noqa: E731
word = lambda x: be(x) + bytes([rt.crc8(be(x))])  # noqa: E731  what Sensirion chips say: two bytes and a check byte


class Picky(Chip):
    """A chip without registers: it says no to a command it does not know, and to a reading nobody asked for."""

    def xfer(self, write, read):
        if write:
            self.log.append((write[0], write[1:]))
            if write not in self.answers and write not in (b"\xFE", b"\xE7"):
                raise OSError(6, "says no")
            self.last = write
        elif self.last not in self.answers:
            raise OSError(6, "says no")
        return (self.answers.get(self.last, b"") + b"\0" * read)[:read]


class Words(Chip):
    """Registers of two bytes each."""

    def xfer(self, write, read):
        if write:
            self.at = write[0]
        return (self.regs2.get(self.at, b"\0\0") + b"\0" * read)[:read]

    def __init__(self, regs):
        super().__init__()
        self.regs2 = regs


class Mux(Chip):
    """A multiplexer: one register, and every byte that is written goes into it. mask: the bits that a kind with fewer channels keeps, more: what the others show."""

    def __init__(self, now, mask=0xFF, more=0):
        super().__init__()
        self.now, self.mask, self.more = now & mask, mask, more

    def xfer(self, write, read):
        for b in write:
            self.now = b & self.mask
        return bytes([self.now | self.more]) * read


class Expander(Chip):
    """PCF8574: every byte that is written switches its outputs. button: an input that changes while we look."""

    def __init__(self, button=False):
        super().__init__()
        self.button, self.n = button, 0

    def xfer(self, write, read):
        if write:
            self.log.append((write[0], write))
        self.n += 1
        return bytes(0xFF ^ (self.button and self.n % 2 and i > 2) for i in range(read))


class Few(Chip):
    """A port expander with only 8 registers: the numbers above begin again (PCA9538, PCA9539)."""

    def xfer(self, write, read):
        return super().xfer(bytes([write[0] & 7]) + write[1:] if write else write, read)


class GasBoard(Chip):
    """SEN0465 to SEN0476."""

    def __init__(self, n, code, digits=0, t=512, polite=True):
        super().__init__({i: b"\xFF" for i in range(256)})
        self.n, self.code, self.digits, self.t, self.polite, self.out = n, code, digits, t, polite, bytes(9)

    def xfer(self, write, read):
        if len(write) == 10 and write[0] == 0:
            self.log.append((write[3], write))
            if write[9] == -sum(write[2:9]) & 255:
                f = bytes([0xFF, write[3], *be(self.n), self.code, self.digits, *be(self.t)])
                self.out = f + bytes([-sum(f[1:7]) & 255]) if write[3] != 0x78 or self.polite else b"\0" * 9
            return b""
        if write:
            self.last = write
        return self.out[:read] if self.last == b"\0" and not write else b"\xFF" * read


def grains(*w):
    return struct.pack(">12H", *w)


DUST = grains(8, 13, 14, 8, 13, 14, 1530, 432, 80, 6, 2, 0)
OXYGEN = {0x0A: hx("AE00"), 0x03: hx("780000"), 0x0F: b"\x01"}
WEATHER = {0: hx("01F533430022"), 0x12: struct.pack(">4H", 300, 0x6666, 0x8000, 1013)}
SHT4 = {b"\x89": word(0x0FBA) + word(0x7C6C), b"\xFD": hx("666693 8000A2")}
SHT2 = {b"\xF3": hx("683A7C"), b"\xF5": hx("4E856B")}


def frame(*b, short=True):
    """A gas board leaves the last byte out of its sum, an MH-Z19 does not."""
    return bytes(b) + bytes([-sum(b[1:7 if short else 8]) & 255])


def plantower(*w, size=28):
    f = b"BM" + be(size) + struct.pack(f">{len(w)}H", *w)
    return f + be(sum(f))


class Air(Base):
    """The threads of the slow sensors end with each test."""

    def setUp(self):
        super().setUp()
        for obj, name, value in ((rt.Slow, "pace", .05), (rt, "stopping", threading.Event())):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.quiet)

    def quiet(self):
        rt.stopping.set()
        for t in threading.enumerate():
            if isinstance(getattr(getattr(t, "_target", None), "__self__", None), rt.Slow):
                t.join(2)

    def found(self, addr, chip):
        self.assertIn(addr, rt.I2C_ADDRS)
        with mock.patch.object(rt, "I2C_ADDRS", [addr]):             # the empty addresses only take time
            return super().found(addr, chip)

    def once(self, cls, addr):
        """One question, without a thread. {}: it gave no number."""
        with mock.patch.object(cls, "start", cls.begin):
            d = cls(Bus(1, addr))
            try:
                return d.ask()
            except OSError:
                return {}


class Gases(Air):

    def test_which_chip(self):
        lps = lambda who: Chip({0x0F: who})  # noqa: E731
        for addr, chip, kind in (
                *((0x74 + i % 4, GasBoard(20, code, 0), "gas_" + q) for i, (code, (q, _name)) in enumerate(rt.GASES.items())),
                (0x74, GasBoard(20, 0x99), None), (0x70, GasBoard(20, 4), None), (0x70, Chip(OXYGEN), "sen0322"), (0x73, Chip({**OXYGEN, 0x0A: b"\0\0", 0x0F: b"\xFF"}), "sen0322"),
                (0x71, Chip({**OXYGEN, 0x0A: hx("AEFF"), 0x0F: b"\xFF"}), "sen0322"), (0x73, Chip({0x09: hx("002D")}), "sen0321"), (0x72, Chip({0x09: hx("002D")}), None), (0x70, Chip({0x09: hx("002D")}), None),
                (0x73, Chip({0: hx("2076"), 9: hx("002D")}), "paj7620"), (0x19, Chip({5: DUST}), "sen0460"), (0x18, Chip({5: DUST}), None), (0x19, Chip({0x0F: b"\x33"}), "lis3dh"), (0x19, Chip({0: b"\x01" * 64}), None),
                (0x19, Chip({0x11: b"\x01"}), None), (0x22, Chip(WEATHER), "sen0501"), (0x22, Chip({**WEATHER, 1: b"\xF4"}), "sen0501"), (0x59, Picky(answers={b"\x20\x2F": word(0x3220)}), "sgp40"),
                (0x59, Picky(answers={b"\x20\x2F": word(0x0040)}), "sgp40"), (0x59, Picky(answers={b"\x20\x2F": word(0x0022)}), None), (0x44, Picky(answers=SHT4), "sht4x"), (0x45, Picky(answers=SHT4), "sht4x"),
                (0x44, Picky(answers={b"\xF3\x2D": word(0x8010)}), "sht3x"), (0x40, Picky(answers=SHT2), "sht2x"), (0x41, Picky(answers=SHT2), None), (0x40, Words({0xFF: hx("1050"), 0xFE: hx("5449")}), "hdc1080"),
                (0x43, Words({0xFF: hx("8305"), 0xFE: hx("5959")}), "hdc1080"), (0x41, Words({0xFF: hx("1000"), 0xFE: hx("5449")}), "hdc1080"), (0x40, Words({0xFF: hx("2260"), 0xFE: hx("5449")}), "ina226"),
                (0x40, Chip({5: b"\xE0", 0xFE: b"\x1E"}), "pca9685"), (0x40, Chip({0: hx("399F")}), "ina219"), (0x5C, lps(b"\xB1"), "lps22"), (0x5D, lps(b"\xB3"), "lps22"), (0x5D, Chip(), None),
                (0x5C, Chip(answers={b"\x0F": hx("B120"), b"\x12": hx("B120")}), "bh1750"), (0x76, Chip({0xD0: b"\x61"}), "bme680"), (0x77, Chip({0xD0: b"\x60"}), "bmx280"), (0x76, Chip({0xD0: b"\x58"}), "bmx280"),
                (0x77, Chip({0xD0: b"\x55"}), None), (0x76, Chip({0: b"\x50"}), "bmp388"), (0x77, Chip({0: b"\x60"}), "bmp388")):
            self.assertEqual(self.found(addr, chip), kind, (hex(addr), kind))

    def test_looking_changes_nothing(self):
        for addr, chip in ((0x70, Chip({5: b"\xE0", 0xFE: b"\x1E"})), (0x74, Chip({5: b"\xE0", 0xFE: b"\x1E"})), (0x59, Chip({0x10: b"\x23"})), (0x76, Chip({0xD0: b"\x60"})), (0x77, Chip({0xD0: b"\x55"})), (0x76, Chip({0: b"\x50"})),
                           (0x77, Chip({0x0D: b"\x10"})), (0x70, Chip(OXYGEN)), (0x73, Chip({9: hx("002D")})), (0x73, Chip({0: hx("2076")})), (0x19, Chip({5: DUST})), (0x22, Chip(WEATHER)), (0x40, Chip({0: hx("399F")})),
                           (0x44, Chip({0: hx("399F")})), (0x5C, Chip()), (0x5D, Chip({0x0F: b"\xB1"})), (0x22, Expander()), (0x22, Expander(button=True)), *((a, Few({1: b"\0", 3: b"\xFF"})) for a in range(0x70, 0x78))):
            self.found(addr, chip)
            self.assertEqual([x for x in chip.log if x[1]], [], hex(addr))

    def test_a_multiplexer_ends_closed_or_as_it_was(self):
        for addr in range(0x70, 0x78):
            for now in (0, 5, 0x0F, 0xFF):
                for kind in ((0xFF, 0), (0x07, 0), (0x0F, 0), (0x07, 0x30)):          # 8 channels, fewer, and with bits that show an alarm
                    m = Mux(now, *kind)
                    before = m.now
                    self.assertIsNone(self.found(addr, m), (hex(addr), now, kind))
                    self.assertEqual(m.now, 0 if kind in ((0xFF, 0), (0x0F, 0)) else before, (hex(addr), now, kind))        # those with free sockets are looked at one by one, and end closed

    def test_gas_boards(self):
        self.assertEqual(rt._gas_sum(hx("FF01860000000000")), 0x79)                    # (doc) the question
        for n, code, digits, q, want in ((209, 0x05, 1, "o2", 20.9), (12, 0x04, 0, "co", 12), (3, 0x2A, 2, "o3", 30), (15, 0x31, 1, "cl2", 1.5)):
            CHIPS[0x74] = GasBoard(n, code, digits)
            cls = rt.DRIVERS["gas_" + q]
            self.near(self.once(cls, 0x74), {q: want, "temperature": 25})
            self.assertEqual(cls.quantities, (q, "temperature"))
        CHIPS[0x74] = GasBoard(0, 0x04, t=600, polite=False)
        self.near(self.once(rt.DRIVERS["gas_co"], 0x74), {"co": 0, "temperature": 16.14})
        CHIPS[0x74] = GasBoard(209, 0x05, 1)
        self.assertEqual(self.once(rt.DRIVERS["gas_co"], 0x74), {}, "somebody put another probe on it")

    def test_the_kind_tells_the_gas(self):
        """What the robot has: the right quantity, and the rough thermometer of a gas board never first."""
        CHIPS[0x74], CHIPS[0x5D] = GasBoard(12, 0x04), Chip({0x0F: b"\xB1"})
        rough, good = "i2c:1:0x74:gas_co", "i2c:1:0x5d:lps22"
        with mock.patch.object(rt, "scan_i2c", lambda: sorted(rt.scan_bus(1), key=lambda d: -d["addr"])), mock.patch.object(rt, "_inventory", None), mock.patch.object(rt.glob, "glob", lambda _p: []), \
                mock.patch.object(rt, "find_pins", lambda: {}), mock.patch.object(rt, "profile", lambda: None), mock.patch.object(rt, "_devices", {}), mock.patch.object(rt, "_cache", {}):
            s = rt.inventory({"serial": []})["sources"]
            self.assertEqual({q: [x["id"] for x in l] for q, l in s.items()}, {"co": [rough], "temperature": [good, rough], "pressure": [good]})
            self.assertEqual(s["co"][0]["label"], "DFRobot carbon monoxide sensor")
            with mock.patch.object(rt, "show_live") as show:
                self.assertEqual(rt.sense("co"), 12)
            show.assert_called_with("carbon monoxide", 12.0, "ppm")

    def test_oxygen_and_ozone(self):
        for key, data, want in (("AE00", "780000", 20.88), ("0000", "780000", 20.9), ("AE00", "770503", 20.798), ("AEFF", "780000", 20.88), ("AA00", "780000", 20.4)):
            CHIPS[0x73] = Chip({0x0A: hx(key), 0x03: hx(data)})
            self.near(self.once(rt.Sen0322, 0x73), {"o2": want}, .001)
        for data in ("000000", "780A00", "FFFFFF"):
            CHIPS[0x73] = Chip({0x0A: hx("AE00"), 0x03: hx(data)})
            self.assertEqual(self.once(rt.Sen0322, 0x73), {}, "no number instead of a frightening one")
        chip = CHIPS[0x73] = Chip({0x03: b"\x01", 0x09: hx("002D")})
        d = rt.Sen0321(Bus(1, 0x73))
        self.assertEqual((d.read(), chip.regs[0x03]), ({"o3": 45}, 0))
        chip.regs[0x03] = 1                                          # its power dipped: it waits to be asked
        time.sleep(.6)
        self.assertEqual((d.read(), chip.regs[0x03]), ({"o3": 45}, 0))
        chip.regs[0x09] = 0xFF
        time.sleep(1.2)
        self.assertEqual(d.read(), {}, "nonsense")

    def test_gone_and_back(self):
        chip = CHIPS[0x73] = Chip(OXYGEN)
        d = rt.Sen0322(Bus(1, 0x73))
        self.near(d.read(), {"o2": 20.88})
        del CHIPS[0x73]
        time.sleep(.45)
        self.assertEqual(d.read(), {})
        CHIPS[0x73] = chip
        time.sleep(.5)
        self.near(d.read(), {"o2": 20.88})
        with self.assertRaises(rt.BlockError):
            rt.device("gas_co", 1, 0x74)                             # nobody there

    def test_dust(self):
        chip = CHIPS[0x19] = Chip({5: DUST, 1: b"\x01"})
        d = rt.Sen0460(Bus(1, 0x19))
        self.assertEqual((d.read(), chip.regs[1]), ({"dust": 13}, 2))
        CHIPS[0x19] = Chip()
        self.assertEqual(rt.Sen0460(Bus(1, 0x19)).read(), {}, "it only starts")

    def test_bad_air_index(self):
        self.assertEqual([rt.crc8(hx(x)) for x in ("8000", "6666", "BEEF")], [0xA2, 0x93, 0x92])                 # (doc)
        v = rt.VocIndex()
        out = [v.add(30000) for _ in range(3 * 3600)]
        self.assertEqual([out[i] for i in (45, 46, 60, 100, 200, 10799)], [None, 1, 40, 92, 100, 100])
        self.assertGreater([v.add(28500) for _ in range(120)][-1], 200, "less resistance: worse air")
        self.assertLess([v.add(30500) for _ in range(300)][-1], 60)
        for name, answers, two in ((0x3220, {b"\x26\x0F": word(30000)}, False), (0x0040, {b"\x26\x12": word(30000), b"\x26\x19": word(30000) + word(15000)}, True)):
            CHIPS[0x59] = Picky(answers={b"\x20\x2F": word(name), **{k + rt.Sgp40.AIR: x for k, x in answers.items()}})
            with mock.patch.object(rt.Sgp40, "start", rt.Sgp40.begin):           # no thread: we ask
                d = rt.Sgp40(Bus(1, 0x59))
                self.assertEqual((d.two, d.ask(), d.read()), (two, None, {}), "it still learns")
                d.warm = 0
                for _ in range(400):
                    d.voc.add(30000)
                self.assertAlmostEqual(d.ask()["voc_index"], 100, delta=1)
                CHIPS[0x59].answers = {b"\x20\x2F": word(name), (b"\x26\x19" if two else b"\x26\x0F") + d.AIR: b"\x75\x30\x00" * 2}
                self.assertRaises(OSError, d.ask)


class Weather(Air):
    def test_sen0501(self):
        CHIPS[0x22] = Chip(WEATHER)
        self.near(rt.Sen0501(Bus(1, 0x22)).read(), {"temperature": 25, "humidity": 50, "pressure": 1013, "light": 307.78}, .05)
        CHIPS[0x22] = Chip()
        self.assertRaises(OSError, rt.Sen0501(Bus(1, 0x22)).read)

    def test_bme680(self):
        """(doc) calibration and results from Pimoroni's tests: 26.69 degrees, 42.40 %, 987.12 hPa in whole numbers"""
        first = struct.pack("<hbxHhbxhhbbxxhhB", 26469, 3, 36673, -10515, 88, 7310, -129, 46, 30, -3177, -2379, 30)
        second = bytes([1029 >> 4, (1029 & 15) << 4 | 676 & 15, 676 >> 4]) + struct.pack("<bbbBb", 0, 45, 20, 120, -100) + (26041).to_bytes(2, "little") + bytes(4)
        raw = lambda x: bytes([x >> 12, x >> 4 & 255, (x & 15) << 4])  # noqa: E731
        chip = CHIPS[0x76] = Chip({0xD0: b"\x61", 0x8A: first, 0xE1: second, 0x1D: b"\x80\0" + raw(353485) + raw(501240) + be(19019)})
        d = rt.Bme680(Bus(1, 0x76))
        self.near(d.read(), {"temperature": 26.693, "humidity": 42.41, "pressure": 987.169}, .005)
        self.assertEqual(chip.regs[0x71], 0, "the gas heater stays off")
        chip.regs[0x1D] = 0                                          # it never says that it is ready
        self.assertEqual(self.once(rt.Bme680, 0x76), {})
        CHIPS[0x76] = Chip({0xD0: b"\x61"})
        self.assertRaises(OSError, rt.Bme680, Bus(1, 0x76))          # no calibration yet

    def test_bmp388(self):
        cal = struct.pack("<HHbhhbbHHbbhbb", 27772, 19211, -7, 1100, -400, 35, 0, 24600, 30500, -13, -10, 16600, 30, -60)
        data = lambda p, t: p.to_bytes(3, "little") + t.to_bytes(3, "little")  # noqa: E731
        for p, t, want in ((7300000, 8100000, (17.69, 974.016)), (6500000, 8400000, (23.04, 1105.021)), (5500000, 9000000, (33.73, 1285.116))):       # the same as with the maker's whole-number formula
            chip = CHIPS[0x76] = Chip({0: b"\x50", 0x31: cal, 4: data(p, t)})
            d = rt.Bmp388(Bus(1, 0x76))
            self.near(d.read(), dict(zip(("temperature", "pressure"), want)), .012)
        chip.regs[0x1B] = 0                                          # it lost power
        d.read()
        self.assertEqual(chip.regs[0x1B], 0x33)
        for i, b in enumerate(data(0x800000, 0x800000)):
            chip.regs[4 + i] = b
        self.assertRaises(OSError, d.read)

    def test_lps22(self):
        chip = CHIPS[0x5D] = Chip({0x27: b"\x03", 0x28: int(1013.25 * 4096).to_bytes(3, "little") + struct.pack("<h", -512)})
        d = rt.Lps22(Bus(1, 0x5D))
        self.assertEqual(d.read(), {"pressure": 1013.25, "temperature": -5.12})
        chip.regs[0x27] = 0
        self.assertRaises(OSError, d.read)

    def test_warm_and_damp(self):
        self.assertEqual([rt.crc8(hx(x), 0) for x in ("DC", "683A", "4E85")], [0x79, 0x7C, 0x6B])                # (doc)
        CHIPS[0x44], CHIPS[0x40] = Picky(answers=SHT4), Picky(answers=SHT2)
        self.near(rt.Sht4x(Bus(1, 0x44)).read(), {"temperature": 25, "humidity": 56.5})
        self.near(rt.Sht2x(Bus(1, 0x40)).read(), {"temperature": 24.69, "humidity": 32.34})
        CHIPS[0x41] = Words({0: hx("66668000")})
        self.near(rt.Hdc1080(Bus(1, 0x41)).read(), {"temperature": 26, "humidity": 50})
        CHIPS[0x44] = Picky(answers={b"\xFD": hx("666694 8000A2")})
        self.assertRaises(OSError, rt.Sht4x(Bus(1, 0x44)).read)


class OnACable(unittest.TestCase):
    plug_in = test_sensors.Serial.plug_in
    PMS = plantower(8, 13, 14, 8, 13, 14, 1530, 432, 80, 6, 2, 0, 0x9700)
    OLD = plantower(5, 9, 11, 5, 8, 11, 0, 0, 0, size=20)
    DFR = plantower(5, 9, 11, 700, 701, 702, 900, 300, 50, 5, 1, 0, 0, size=20)
    CO2 = hx("FF8602200000000058")                                    # (doc) 544 ppm

    def test_dust(self):
        self.assertEqual(rt.pms_frames(b"\x01B" + self.PMS + self.PMS[:9]), ([13], self.PMS[:9]))
        self.assertEqual((len(self.DFR), rt.pms_frames(self.DFR)[0], rt.pms_frames(self.OLD * 2)[0]), (32, [9], [8, 8]))
        self.assertEqual(rt.pms_frames(self.PMS[:7] + b"\x0C" + self.PMS[8:])[0], [], "a wrong sum")

    def test_co2_or_gas(self):
        self.assertEqual([rt.air_answer(x) for x in (self.CO2, hx("FF86026047000000D1"), hx("FF86026047000000D2"), rt.CO2_ASK)], [{"co2": 544}, {"co2": 608}, None, None])
        oxygen, leak, cold = frame(0xFF, 0x86, 0, 0xD1, 5, 1, 0, 0), frame(0xFF, 0x86, 2, 0x58, 4, 0, 0, 0), frame(0xFF, 0x86, 1, 0x68, 0x45, 0, 0, 0)
        self.assertEqual(rt.air_answer(oxygen), {"o2": 20.9})
        self.assertEqual([rt.air_answer(leak, k) for k in (None, "co", "co2")], [{"co2": 600}, {"co": 600}, {"co2": 600}])
        self.assertEqual(rt.air_answer(cold, "co2"), {"co2": 360}, "not 360 ppm of phosphine")
        self.assertEqual(rt.air_frames(b"\xFF\xFF" + oxygen + oxygen[:4]), ([{"o2": 20.9}], oxygen[:4]))

    def test_never_a_dangerous_question(self):
        """0x78, 0x87 and 0x88 reset an MH-Z19 or spoil its calibration."""
        self.assertEqual(rt.CO2_ASK, hx("FF0186000000000079"))

    @unittest.skipIf(os.name == "nt", "the robot's side")
    def test_found_on_a_port(self):
        for talk, answers, want in ((self.PMS, (), "dust"), (b"", [(rt.CO2_ASK, self.CO2)], "co2"), (b"", [(rt.CO2_ASK, frame(0xFF, 0x86, 0, 0xD1, 5, 1, 2, 9))], "o2")):
            got, heard = self.plug_in(9600, talk, answers)
            self.assertEqual(got, {"kind": "air", "baud": 9600, "measures": want})
            self.assertEqual(rt.CO2_ASK in heard, not talk, "a port that talks is never asked")
        t = time.monotonic()
        got, heard = self.plug_in(9600)
        self.assertEqual(got["kind"], "serial")
        self.assertLess(time.monotonic() - t, 10, "with one second of listening instead of 4.5")
        self.assertTrue(heard.endswith(b"\n\n"), "the line of an Arduino is ended after the question")

    @unittest.skipIf(os.name == "nt", "the robot's side")
    def test_reading(self):
        import pty
        import tty
        for known, reply, want in (("co2", self.CO2, 544), ("co", frame(0xFF, 0x86, 2, 0x58, 4, 0, 0, 0), 600), ("dust", self.PMS, 13)):
            m, port = pty.openpty()
            tty.setraw(port)
            asked, path = [], os.ttyname(port)

            def device():
                time.sleep(.1)
                try:
                    if known == "dust":  # noqa: B023
                        for part in (reply[:11], reply[11:]):  # noqa: B023
                            os.write(m, part)  # noqa: B023
                            time.sleep(.05)
                    while True:
                        asked.append(os.read(m, 100))  # noqa: B023
                        os.write(m, reply)  # noqa: B023
                except OSError:
                    pass
            threading.Thread(target=device, daemon=True).start()
            inv = {"serial": [{"path": path, "kind": "air", "baud": 9600, "measures": known}], "sources": {}}
            with mock.patch.object(rt, "inventory", lambda: inv), mock.patch.object(rt, "_serial", {}):  # noqa: B023
                self.assertEqual(rt._read_source(known, f"serial:{path}#{known}"), want)
                rt._serial[path].values[known] = want, time.monotonic() - 6
                if known == "dust":
                    self.assertIsNone(rt._read_source(known, f"serial:{path}#{known}"), "old news is no reading")
            self.assertEqual(bool(asked), known != "dust")
            os.close(m), os.close(port)

    def test_noise(self):
        import random
        rnd = random.Random(2)
        noise = bytes(rnd.randrange(256) for _ in range(60000))
        self.assertIsNone(rt._air_by_its_words(noise, 9600))
        self.assertIsNone(rt._air_by_its_words(b"temp: 21.5\r\nBMP: 1013\r\n" * 400, 9600))
        self.assertIsNone(rt._air_by_its_words(self.PMS, 115200))


class TheApp(unittest.TestCase):
    """The tables of the page fit those of the robot."""
    NEW = ("voc_index", *(q for q, _name in rt.GASES.values()))

    def text(self, name):
        with open(os.path.join(ROOT, "static", name), encoding="utf-8") as f:
            return f.read()

    def test_quantities(self):
        defs, blocks = self.text("blocks_defs.js"), self.text("blocks.js")
        limits, ranges = (re.search(rf"const {n} = {{(.*?)}};", blocks, re.S)[1] for n in ("LIMITS", "FAKE_RANGE"))
        for q in self.NEW:
            name, unit = rt.QUANTITIES[q]
            self.assertIn(json.dumps([name, q, unit], ensure_ascii=False), defs)
            self.assertRegex(limits, rf'\b{q}: \["[<>]", [\d.]+\]')
            low, high, usual = map(float, re.search(rf"\b{q}: \[([\d.]+), ([\d.]+), ([\d.]+)\]", ranges).groups())
            self.assertEqual(usual, rt.SIM_USUAL[q])
            self.assertTrue(low <= usual < high, q)

    def test_practice(self):
        with mock.patch.object(rt, "SIM", True), mock.patch.object(rt, "show_live"), mock.patch.dict(rt._fake, {"co": 80}):
            self.assertEqual([rt.sense(q) for q in ("o2", "co", "voc_index", "o3")], [20.9, 80, 100, 20])

    def test_catalogue(self):
        text = self.text("sensors.js")
        for kind, cls in rt.DRIVERS.items():
            if cls.quantities:
                self.assertTrue(kind == "ds3231" or re.search(rf'kind: "{kind}",[^}}]*how: "{"usb" if kind in rt.PLUGS else "i2c"}"', text) or re.search(rf'kind: "{kind}",[^}}]*how: "i2c"', text), kind)
        for kind in ("pms", "mhz19", "gas_usb"):
            self.assertRegex(text, rf'kind: "{kind}",[^}}]*how: "usb"')


if __name__ == "__main__":
    unittest.main()

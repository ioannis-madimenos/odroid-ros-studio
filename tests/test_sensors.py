"""Tests for the sensors of blocks_runtime.py: chips, laser scanners and radars from recorded or calculated bytes, and what is made of them.

Numbers marked (doc) stand in the documents of the makers or in the tests of other drivers; the others are calculated by hand.
"""
import json
import math
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import blocks_runtime as rt  # noqa: E402

hx = bytes.fromhex


class Chip:
    """Registers {number: bytes}. answers: {bytes written: bytes read after it}. raw: what a bare read gives. log: what was written. fixed: registers that can't be written."""

    def __init__(self, regs=None, raw=None, answers=None, wide=False, fixed=()):
        self.regs, self.raw, self.answers, self.wide, self.log, self.last, self.at, self.fixed = {}, raw, answers or {}, wide, [], b"", 0, fixed
        for reg, data in (regs or {}).items():
            for i, b in enumerate(data):
                self.regs[reg + i] = b

    def xfer(self, write, read):
        if write:
            self.last = write
            n = 2 if self.wide else 1
            if len(write) >= n:
                self.at = int.from_bytes(write[:n], "big")
                if len(write) > n:
                    self.log.append((self.at, write[n:]))
                    for i, b in enumerate(write[n:]):
                        if self.at + i not in self.fixed:
                            self.regs[self.at + i] = b
        if not read:
            return b""
        if self.last in self.answers:
            return (self.answers[self.last] + b"\0" * read)[:read]
        if not write and self.raw is not None:
            return (self.raw + b"\0" * read)[:read]
        return bytes(self.regs.get(self.at + i, 0) for i in range(read))


CHIPS = {}


class Bus(rt.I2c):
    def __init__(self, _bus, addr):
        self.addr = addr

    def xfer(self, write=b"", read=0):
        if self.addr not in CHIPS:
            raise OSError(6, "No such device or address")
        return CHIPS[self.addr].xfer(bytes(write), read)

    def close(self):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        CHIPS.clear()
        p = mock.patch.object(rt, "I2cOpen", Bus)
        p.start()
        self.addCleanup(p.stop)

    def found(self, addr, chip):
        CHIPS.clear()
        CHIPS[addr] = chip
        got = rt.scan_bus(1)
        return got[0]["kind"] if got else None

    def near(self, got, want, delta=0.02):
        for k, x in want.items():
            self.assertAlmostEqual(got[k], x, delta=delta, msg=f"{k}: {got}")


class WhichChip(Base):
    """Many chips share an address: each is found, and none is taken for another."""
    CLOCK = hx("45592307311226")

    def test_every_chip(self):
        w = lambda **k: Chip(wide=True, **k)  # noqa: E731
        for addr, chip, kind in (
                (0x68, Chip({0x75: b"\x68"}), "mpu"), (0x69, Chip({0x75: b"\x19"}), "mpu"), (0x68, Chip({0x75: b"\x71"}), "mpu9250"), (0x68, Chip({0x75: b"\x70"}), "mpu"),
                (0x68, Chip({0: b"\xEA"}), "icm20948"), (0x69, Chip({0: b"\xD1"}), "bmi160"), (0x68, Chip({0: self.CLOCK}), "ds3231"),
                (0x1E, Chip({0x0A: b"H43"}), "hmc5883"), (0x1E, Chip({0x0F: b"\x3D"}), "lis3mdl"), (0x1C, Chip({0x0F: b"\x3D"}), "lis3mdl"), (0x1C, Chip({0x0D: b"\x1A"}), "mma845x"),
                (0x1D, Chip({0x0D: b"\x2A"}), "mma845x"), (0x1D, Chip({0: b"\xE5"}), "adxl345"), (0x53, Chip({0: b"\xE5"}), "adxl345"), (0x53, Chip({0: b"\x60\x01"}), "ens160"),
                (0x52, Chip({0: b"\x60\x01"}), "ens160"), (0x18, Chip({0x0F: b"\x33"}), "lis3dh"), (0x6A, Chip({0x0F: b"\x6C"}), "lsm6ds"), (0x6B, Chip({0x0F: b"\x69"}), "lsm6ds"),
                (0x2C, Chip({0: b"\x80"}), "qmc5883p"), (0x30, Chip({0x39: b"\x10"}), "mmc5603"), (0x13, Chip({0x40: b"\x32"}), "bmm150"), (0x5A, Chip({0x20: b"\x81\x12"}), "ccs811"),
                (0x5B, Chip({0x20: b"\x81\x12"}), "ccs811"), (0x5A, Chip(), "mlx90614"), (0x5B, Chip(), None), (0x58, Chip(answers={b"\x20\x2F": hx("0042DE")}), "sgp30"),
                (0x62, Chip(answers={b"\xE4\xB8": hx("8000A2")}), "scd4x"), (0x12, Chip(raw=Air.DUST), "pmsa003i"), (0x10, Chip({0x3C: b"LUNA"}), "tfluna"),
                (0x10, Chip(answers={hx("5A04015F"): hx("5A070103000267")}), "tfmini"), (0x29, Chip({0xC0: b"\xEE\xAA\x10"}), "vl53l0x"), (0x29, Chip({0: b"\xA0"}), "bno055"),
                (0x29, Chip({0x92: b"\x44"}), "tcs34725"), (0x29, w(regs={0x10F: b"\xEA\xCC"}), "vl53l1x"), (0x29, w(regs={0: b"\xB4"}), "vl6180x"), (0x29, w(regs={0x10F: b"\xEB\xAA"}), "vl53l4cd"),
                (0x11, Chip({0: hx("110110")}), "urm09"), (0x12, Chip({0: hx("120210")}), "urm13"), (0x11, Chip({0x40: b"\x32"}), "bmm150"), (0x2A, Chip({0: b"\x83", 0x22: hx("1E005802"), 0x26: b"\1"}), "c4001i2c"),
                (0x2B, Chip({0: b"\x81", 0x20: hx("0705640400 1E0058025802")}), "c4001i2c"), (0x70, Chip({0: hx("06800064")}), "srf"), (0x77, Chip({0: hx("06800064")}), "srf"), (0x77, Chip({0xD0: b"\x58"}), "bmx280"),
                (0x69, Heat.chip(), "amg8833"), (0x68, Heat.chip(), "amg8833"),
                (0x1D, Chip({0: hx("C0004373")}), "raingauge"), (0x54, Chip({0: hx("01F63343")}), "rotary"), (0x57, Chip({4: hx("0020000300000100")}), "heart"), (0x39, Chip({0x92: b"\xAB"}), "apds9960"),
                (0x5B, Chip({0x5C: hx("1024")}), "mpr121"), (0x03, Chip({0: hx("2422C2000000003F00")}), "storm")):      # the others are in test_sensors_clever.py
            self.assertEqual(self.found(addr, chip), kind, (hex(addr), kind))

    @staticmethod
    def newer():
        """Chips with a name of their own, on addresses that others use, too."""
        a = lambda **k: Chip(answers={hx(q[1:]): hx(v) for q, v in k.items()})  # noqa: E731
        ti = lambda who: a(_FE="5449", _FF=who)  # noqa: E731
        return ((0x0A, Chip({0: b"\xDD"}), "bma220"), (0x0E, Chip({0: b"\x10"}), "ist8310"), (0x0D, Chip({0: b"\x10", 0x0D: b"\xFF"}), "qmc5883"), (0x0C, Chip({0: b"\x48"}), None), (0x0F, a(_3E="22", _4E="02", _80="03"), "mlx90393"),
                (0x10, Chip({1: b"\xDF\x10"}), "dfr0566"), (0x10, Chip({0x0C: b"\x26"}), "veml6075"), (0x10, Chip({7: b"\x81\xC4"}), "veml7700"), (0x14, Chip({0: b"\x90"}), "bma400"), (0x15, Chip({2: b"\x33"}), "bmm350"),
                (0x19, Chip({0x0F: b"\x44"}), "lis2dw12"), (0x18, Chip({0x0F: b"\x32"}), "lis331"), (0x18, Chip({0: b"\x1E"}), "bmi088"), (0x1C, a(_01="4333", _02="1C00", _06="B200"), "sen0540"),
                (0x29, Chip({0xB2: b"\x50"}), "tsl2591"), (0x29, Chip({0x86: b"\xA0\x05"}), "ltr329"), (0x29, Chip({0x8A: b"\x50"}), "tsl2561"), (0x49, Chip({0x8A: b"\x10"}), "tsl2561"),
                (0x36, Chip({8: b"\0\x03", 0x0C: b"\x97\x1C"}), "max1704x"), (0x36, Chip({0x0B: b"\x27", 0x0C: b"\x04\0\x04"}), "as5600"), (0x36, Chip({0x0B: b"\x07"}), None),
                (0x38, Chip({0x40: b"\x0B", 0x92: b"\xE0"}), "bh1745"), (0x39, Chip({0x40: b"\x8B", 0x92: b"\xE0"}), "bh1745"), (0x39, Chip({0x92: b"\x24"}), "as7341"), (0x39, Chip({0x80: b"\0\xFF", 0x92: b"\xAB"}), "apds9960"),
                (0x53, Chip({6: b"\xB2"}), "ltr390"), (0x53, Chip({6: b"\xB1"}), "ltr308"), (0x53, Chip({6: b"\xB2\xFF"}), None), (0x40, ti("2260"), "ina226"), (0x4F, ti("2270"), "ina260"), (0x41, ti("3220"), "ina3221"),
                (0x44, a(_3E="5449", _3F="2281"), "ina228"), (0x40, ti("1050"), "hdc1080"), (0x4A, Chip({7: b"\xFF"}), "max44009"), (0x4B, a(_00="0100", _02="8000", _03="7FFF"), "ads1115"), (0x48, a(_00="0100", _02="0000", _03="8000"), "ads1115"),
                (0x68, Chip({0x75: b"\x47"}), "icm42688"), (0x69, Chip({0x75: b"\x42"}), "icm42688"), (0x68, Chip({0x75: b"\x67"}), "icm42670"), (0x68, Chip({0: b"\xD8"}), "bmx160"), (0x69, Chip({2: b"\x43"}), "bmi323"),
                (0x68, Chip({0: b"\xD8", 0x75: b"\x70"}), "mpu"), (0x69, Chip({2: b"\x43", 0x75: b"\x71"}), "mpu9250"), (0x68, Chip({0: WhichChip.CLOCK, 0x75: b"\x47"}), "ds3231"),
                (0x6B, Chip({0x0F: b"\x68"}), "lsm9ds1"), (0x6A, Chip({0: b"\x05\x7C"}), "qmi8658"))

    def test_the_newer_chips(self):
        for addr, chip, kind in self.newer():
            self.assertEqual(self.found(addr, chip), kind, (hex(addr), kind))
            if kind:
                self.assertEqual([x for x in chip.log if x[1]], [], ("looking wrote into it", kind))

    def test_unknown_chips_stay_unknown(self):
        for addr in rt.I2C_ADDRS:
            for fill in (b"\0", b"\xFF"):
                got = self.found(addr, Chip({0: fill * 256}, raw=fill * 32))
                self.assertIn(got, {None, {0x0D: "qmc5883", 0x23: "bh1750", 0x5C: "bh1750", 0x38: "aht20", 0x3C: "ssd1306", 0x3D: "ssd1306", 0x5A: "mlx90614", 0x64: "voice"}.get(addr),      # it has no name inside and says 0 when it hears nothing
                                    "lm75" if 0x48 <= addr <= 0x4B else None}, hex(addr))

    def test_looking_changes_nothing(self):
        """A question must never write into another chip on the same address."""
        for addr, chip in ((0x29, Chip({0xC0: b"\xEE\xAA"})), (0x29, Chip({0: b"\xA0"})), (0x29, Chip({0x92: b"\x44"})), (0x5A, Chip()), (0x68, Chip({0: self.CLOCK})), (0x53, Chip({0: b"\xE5"})),
                           (0x58, Chip({0x10: b"\x23"})), (0x1E, Chip({0x0A: b"H43"})), (0x30, Chip()), (0x12, Chip(raw=Air.DUST)),
                           (0x11, Chip({0: hx("110110")})), (0x12, Chip({0: hx("120210")})), (0x2A, Chip({0: b"\x83", 0x22: hx("1E005802")})), (0x32, Chip({0: hx("45592304311226")})), (0x33, Chip()),
                           (0x70, Chip({0: hx("06800064")})), (0x77, Chip({0xD0: b"\x58"})),
                           (0x5A, Chip({0x20: b"\x81\x12"})), (0x57, Chip({4: hx("0020000300000100")})), (0x65, Chip()), (0x76, Chip({0xD0: b"\x60"}))):
            self.found(addr, chip)
            self.assertEqual([x for x in chip.log if x[1]], [], hex(addr))


class Motion(Base):
    def read(self, cls, addr=0x68, **k):
        CHIPS[addr] = Chip(**k)
        return cls(Bus(1, addr)).read()

    def test_scales(self):
        self.near(self.read(rt.Mpu, regs={0x3B: hx("2000E0004000 0000 0083FF7D051E")}), {"grav_x": .5, "grav_y": -.5, "grav_z": 1, "turn_rate": 10})
        self.near(self.read(rt.Lis3dh, regs={0xA8: hx("00E8A00F401F")}), {"grav_x": -.768, "grav_y": .5, "grav_z": 1, "tilt_fb": 34.486, "tilt_lr": 26.565})
        self.near(self.read(rt.Mma845x, regs={0x01: hx("F00010002000")}), {"grav_x": -.5, "grav_y": .5, "grav_z": 1, "tilt_fb": 24.095})
        self.near(self.read(rt.Lsm6ds, regs={0x0F: b"\x69", 0x22: hx("7C0184FE1405000800F80620")}), {"grav_x": .2499, "grav_y": -.2499, "grav_z": 1.0002, "turn_rate": 22.75})
        self.near(self.read(rt.Lsm6ds, regs={0x0F: b"\x6C", 0x22: hx("000000000000000000000310")}), {"grav_z": 1.0002})      # the DSO32 has the same name and twice the range
        self.near(self.read(rt.Bmi160, regs={0x0C: hx("4200BEFF6606001000F00020")}), {"grav_x": .5, "grav_y": -.5, "grav_z": 1, "turn_rate": 24.994})

    def test_motion_sensors_with_a_compass(self):
        CHIPS[0x0C] = Chip({0: b"\x48", 0x10: hx("B08080"), 0x02: hx("01C8006400F5FE10")})
        CHIPS[0x68] = Chip({0x3B: hx("000000004000000000000000051E")})
        d = rt.Mpu9250(Bus(1, 0x68))
        self.near(rt._magnetic(d.read(), "t"), {"mag_x": 15, "mag_y": 35.625, "mag_z": 40.05, "heading": 67.2, "grav_z": 1, "turn_rate": 10}, .1)
        CHIPS[0x0C].regs[0x09] = 0x18                                # a magnet too strong to measure
        self.assertNotIn("mag_x", d.read())
        del CHIPS[0x0C]                                              # sold as MPU9250, but without a compass
        d = rt.Mpu9250(Bus(1, 0x68))
        self.assertEqual((d.quantities, d.read()["grav_z"]), (rt.IMU, 1))
        CHIPS[0x0C] = Chip({0: b"\x48\x09", 0x10: hx("01640038FF0B010000")})
        CHIPS[0x69] = Chip({0x2D: hx("00000000200000000000FF7D")})
        self.near(rt._magnetic(rt.Icm20948(Bus(1, 0x69)).read(), "t"), {"mag_x": 15, "mag_y": 30, "mag_z": -40.05, "heading": 63.4, "magnet": 52.2, "turn_rate": -1}, .1)

    def feed(self, seconds, a, t=0.0, m=None):
        m = m or rt.Motion()
        for i in range(int(seconds * 200)):
            t += 0.005
            m.feed(t, tuple(a(i / 200) if callable(a) else a))
        return m, t

    def test_what_happens_to_it(self):
        flat = (0.0, 0.0, 1.0)
        m, t = self.feed(1, flat)
        self.assertEqual((m.events, m.side, m.calm(.5)), ({}, "top", 0))
        knock = lambda s: (0, 0, 1 + 3 * math.exp(-s / .006) * math.cos(2 * math.pi * 60 * s))  # noqa: E731
        m, t = self.feed(.6, knock, *self.feed(1, flat)[::-1])
        self.assertEqual(list(m.events), ["tapped"])
        m, t = self.feed(1, lambda s: (1.6 * math.sin(2 * math.pi * 4 * s), 0, 1), *self.feed(1, flat)[::-1])
        self.assertEqual(list(m.events), ["shaken"])
        m, t = self.feed(.25, (0, 0, .02), *self.feed(1, flat)[::-1])
        self.assertEqual(list(m.events), ["dropped"])
        self.assertAlmostEqual(m.events["dropped"], t, delta=.01)
        self.assertEqual(self.feed(.06, (0, 0, .02), *self.feed(1, flat)[::-1])[0].events, {}, "a hop is not a fall")
        turn = lambda s: (0, math.sin(min(s, .8) / .8 * math.pi), math.cos(min(s, .8) / .8 * math.pi))  # noqa: E731
        slow = lambda s: turn(s * .8 / 2)  # noqa: E731
        self.assertEqual(list(self.feed(2.5, slow, *self.feed(1, flat)[::-1])[0].events), ["turned over"], "slowly, over its side")
        m, t = self.feed(1.5, turn, *self.feed(1, flat)[::-1])
        self.assertEqual((list(m.events), m.side), (["turned over"], "bottom"))
        hum = lambda s: (.28 * math.sin(520 * s), .3 * math.sin(9 * s), 1 + .4 * math.sin(503 * s))  # noqa: E731
        self.assertEqual(self.feed(5, hum, *self.feed(1, flat)[::-1])[0].events, {}, "running motors are no taps")
        lean = lambda s: (0, math.sin(min(s, 1) * 1.5), math.cos(min(s, 1) * 1.5))  # noqa: E731
        m, t = self.feed(1.5, lean, *self.feed(1, flat)[::-1])
        self.assertEqual((m.events, m.side), ({}, "left"), "on its side is not turned over")

    def test_sides(self):
        for v, side in (((0, 0, 1), "top"), ((0, 0, -1), "bottom"), ((1, 0, .1), "front"), ((-1, 0, 0), "back"), ((0, .95, 0), "left"), ((0, -1, 0), "right"), ((.7, 0, .7), None)):
            self.assertEqual(rt._side(v), side)


class LooseWires(Base):
    """A sensor that lost its power for a moment, or stopped answering, must not look like news."""
    ID = "i2c:1:0x68:mpu"

    def setUp(self):
        super().setUp()
        for name, value in (("_devices", {}), ("_cache", {}), ("_motion_now", []), ("inventory", lambda: {"sources": {"gforce": [{"id": self.ID}], "grav_x": [{"id": self.ID}]}, "lidars": []})):
            p = mock.patch.object(rt, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_asleep_is_not_falling(self):
        chip = CHIPS[0x68] = Chip({0x3B: b"\0" * 14, 0x6B: b"\x40"})
        self.assertIsNone(rt._gravity())
        self.assertEqual(chip.regs[0x6B], 0, "it was woken")
        chip.regs[0x6B] = 0x40
        self.assertIsNone(rt._read_source("gforce", self.ID))
        self.assertEqual(chip.regs[0x6B], 0)

    def test_a_wire_that_bounces(self):
        """It is tried again until all of the settings are written."""
        chip = CHIPS[0x68] = Chip({0x3B: hx("0000000040000000000000000000")})
        d = rt.device("mpu", 1, 0x68)
        chip.regs[0x3F] = 0                                          # all zero: the power dipped
        with mock.patch.object(d.d, "xfer", side_effect=OSError(6, "gone")):
            self.assertIsNone(rt._gravity())
        self.assertTrue(d.awake)
        with mock.patch.object(d, "start", side_effect=OSError(6, "gone")):
            self.assertIsNone(rt._gravity())
        self.assertFalse(d.awake)
        chip.regs[0x3F] = 0x40
        self.assertIsNone(rt._gravity(), "measures again, but its settings are not complete")
        self.assertEqual((d.awake, rt._gravity()), (True, (0, 0, 1)))

    def test_the_range_stays_as_it_was(self):
        """The ROS node that the app makes for this chip counts on ±2 g."""
        chip = CHIPS[0x68] = Chip({0x1C: b"\x18"})
        rt.Mpu(Bus(1, 0x68)), rt.Mpu9250(Bus(1, 0x68))
        self.assertEqual(chip.regs[0x1C], 0)

    def test_no_old_news(self):
        m = rt.Motion()
        rt._motion_now.append(m)
        t = time.monotonic() - 3
        for i in range(400):
            m.feed(t + i * .005, (0, math.sin(i), -1))
        self.assertFalse(rt.motion("moved"))
        self.assertFalse(any(rt.motion_state(s) for s in ("upside down", "still", "falling")))
        m.feed(time.monotonic(), (0, 0, 1))
        self.assertFalse(rt.motion_state("still"), "one reading alone is not standing still")
        time.sleep(.6)
        m.feed(time.monotonic(), (0, 0, 1))
        self.assertEqual((len(m.past), m.lives()), (1, True), "it begins afresh")

    def test_a_silent_sensor_closes_its_bus(self):
        closed = []
        with mock.patch.object(Bus, "close", lambda s: closed.append(1)), self.assertRaises(rt.BlockError):
            rt.device("tfluna", 1, 0x10)
        self.assertEqual(closed, [1])

    def test_level_upside_down(self):
        jitter = iter([0, 0, 0, 0, 0, 179, -179, 179, -179, 180])
        with mock.patch.object(rt, "sense", lambda q: next(jitter)), mock.patch.object(rt, "_level", [0, 0]):
            rt.set_level()
            self.assertLess(abs(abs(rt._level[1]) - 180), 1.1)

    def test_left_on_another_page(self):
        class Paged(Chip):
            def xfer(self, write, read):
                if len(write) == 1 and write[0] == 0 and self.regs.get(0x7F, 0):
                    return b"\x01" * read
                return super().xfer(write, read)
        self.assertEqual(self.found(0x69, Paged({0: b"\xEA", 0x7F: b"\x20"})), "icm20948")
        self.assertEqual(self.found(0x68, Chip({0: hx("45592300311226")})), "ds3231", "a clock that counts its days from 0")


class Compasses(Base):
    def test_scales_and_axes(self):
        for cls, regs, want in ((rt.Hmc5883, {3: "0111FE4C006D"}, (25.05, 10, -40, 21.8, 48.2)), (rt.Qmc5883, {0: "EE02D4FE50FB01"}, (25, -10, -40, 338.2, 48.2)),
                                (rt.Qmc5883p, {1: "EE02770124FA", 9: "01"}, (20, 10, -40, 26.6, 45.8)), (rt.Lis3mdl, {0xA8: "AF0654FD4FF5"}, (25.01, -10, -40, 338.2, 48.2)),
                                (rt.Mmc5603, {0x18: "40", 0: "80FA7F9B7E7000F000"}, (24.41, -9.77, -39.06, 338.2, 47.1))):
            CHIPS[0x1E] = Chip({k: hx(v) for k, v in regs.items()})
            self.near(rt._magnetic(cls(Bus(1, 0x1E)).read(), "t"), dict(zip(("mag_x", "mag_y", "mag_z", "heading", "magnet"), want)), .06)
        CHIPS[0x13] = Chip({0x5D: hx("000000000000001A1A0000FB02AB60611A6900FD1D"), 0x42: hx("800200FF80FD416A")})
        self.near(rt.Bmm150(Bus(1, 0x13)).read(), {"mag_x": 29.04, "mag_y": 11.62, "mag_z": 111.12}, .1)          # its own z points down
        CHIPS[0x1E] = Chip({3: hx("0111F000006D")})
        self.assertEqual(rt.Hmc5883(Bus(1, 0x1E)).read(), {"too_strong": True})

    def test_direction_in_every_position(self):
        """Clockwise from north, also when the sensor is tilted and knows it."""
        field = (25.0, 0.0, -40.0)                                   # north, west, up
        for deg in range(0, 360, 45):
            for pitch, roll in ((0, 0), (30, 0), (0, -40), (25, 50)):
                y, p, r = (math.radians(x) for x in (deg, pitch, roll))

                def body(v):
                    a = v[0] * math.cos(y) - v[1] * math.sin(y), v[0] * math.sin(y) + v[1] * math.cos(y), v[2]
                    b = a[0] * math.cos(p) + a[2] * math.sin(p), a[1], -a[0] * math.sin(p) + a[2] * math.cos(p)
                    return b[0], b[1] * math.cos(r) + b[2] * math.sin(r), -b[1] * math.sin(r) + b[2] * math.cos(r)
                got = rt._magnetic({**dict(zip(("mag_x", "mag_y", "mag_z"), body(field))), **dict(zip(("grav_x", "grav_y", "grav_z"), body((0, 0, 1))))}, "t")["heading"]
                self.assertAlmostEqual((got - deg + 180) % 360, 180, delta=1e-6)

    def test_calibrating(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rt, "_iron_file", lambda: os.path.join(d, "compass.json")), mock.patch.object(rt, "_iron", {}), \
                mock.patch.object(rt, "inventory", lambda: {"sources": {"magnet": [{"id": "i2c:1:0x1e:hmc5883"}]}}), mock.patch.object(rt, "note") as note:
            at = [0]

            def read(q, _source):
                a = at[0] / 3 * .12
                at[0] += 1
                v = {"mag_x": 60 + 25 * math.cos(a), "mag_y": -35 + 25 * math.sin(a), "mag_z": 20.0}[q]
                return 500.0 if at[0] == 100 else v                  # one wild reading
            with mock.patch.object(rt, "_read_source", read), mock.patch.object(rt, "wait", lambda s: time.sleep(.004)):
                self.quick(rt.calibrate_compass)
            x, y, z = rt._iron["i2c:1:0x1e:hmc5883"]
            self.assertAlmostEqual(x, 60, delta=1.5)
            self.assertAlmostEqual(y, -35, delta=1.5)
            self.assertEqual(z, 0, "nothing is known about an axis that was not turned")
            self.assertIn("calibrated", note.call_args[0][0])
            with open(rt._iron_file()) as f:
                self.assertEqual(json.load(f), {"i2c:1:0x1e:hmc5883": [x, y, z]})
            with mock.patch.object(rt, "_read_source", lambda q, s: 5.0), mock.patch.object(rt, "wait", lambda s: time.sleep(.004)):
                self.quick(rt.calibrate_compass)
            self.assertIn("not turned enough", note.call_args[0][0])
            self.assertEqual(rt._iron["i2c:1:0x1e:hmc5883"], (x, y, z), "the old one stays")

    def quick(self, fn):
        with mock.patch.object(rt, "limit", lambda *_a: 1.0):
            fn(5)

    def test_magnet(self):
        now = [48.0]
        with mock.patch.object(rt, "sense", lambda q: now[0]), mock.patch.dict(rt._magnet, {"calm": None, "near": False}):
            with mock.patch.object(rt, "_source", lambda q: "topic:/mag"):
                for x, want in ((48, False), (70, False), (30, False), (120, True), (95, True), (60, False), (None, False)):
                    now[0] = x
                    self.assertEqual(rt.magnet_near(), want, x)

    def test_a_magnet_that_is_too_strong_is_near(self):
        src, calm, strong = "i2c:1:0x1e:hmc5883", hx("0111FE4C006D"), hx("0111F000006D")
        CHIPS[0x1E] = Chip({3: calm})
        with mock.patch.object(rt, "inventory", lambda: {"sources": {"magnet": [{"id": src}]}}), mock.patch.dict(rt._magnet, {"calm": None, "near": False}), \
                mock.patch.object(rt, "_devices", {}), mock.patch.object(rt, "_cache", {}), mock.patch.object(rt, "_iron", {"": (0, 0, 0)}):
            out = []
            for data in (calm, strong, calm):
                CHIPS[0x1E].regs.update({3 + i: b for i, b in enumerate(data)})
                time.sleep(.05)
                out.append(rt.magnet_near())
            self.assertEqual(out, [False, True, False])
            del CHIPS[0x1E]
            time.sleep(.05)
            self.assertFalse(rt.magnet_near(), "a loose wire is no magnet")


class Distance(Base):
    def test_time_of_flight(self):
        def wide(cls, regs):
            CHIPS[0x29] = Chip({k: hx(v) for k, v in regs.items()}, wide=True, fixed=(0x31, 0x4D, 0x4F))
            return cls(Bus(1, 0x29)).read()["distance"]
        ready = {0xE5: "01", 0x30: "01", 0x31: "03"}
        self.assertEqual([wide(rt.Vl53l1x, {**ready, 0x89: a, 0x96: b}) for a, b in (("E9", "04D2"), ("08", "001E"), ("04", "04D2"))], [123.4, 3.0, None])
        self.assertEqual([wide(rt.Vl6180x, {0x4D: a, 0x4F: "04", 0x62: b}) for a, b in (("01", "57"), ("B1", "FF"), ("C1", "00"))], [8.7, None, 0.0])
        chip = CHIPS[0x29] = Chip({0xE5: b"\x01", 0x31: b"\x03", 0x89: b"\x09", 0x96: b"\x01\xF4"}, wide=True, fixed=(0x31,))
        d = rt.Vl53l1x(Bus(1, 0x29))
        chip.regs[0x30] = 0x11                                       # the power dipped: it waits for its settings, and looks ready
        self.assertEqual(d.read()["distance"], 50)
        self.assertEqual(chip.regs[0x30], 1)
        CHIPS[0x29] = Chip(wide=True)
        with self.assertRaises(OSError):                             # a silent chip is not "nothing there"
            rt.Vl53l1x(Bus(1, 0x29))

    def test_something_very_close_is_not_nothing(self):
        for state, mm, want in ((0x59, 15, 1.5), (0x59, 500, 50), (0x01, 500, 50), (0x21, 8190, None), (0x01, 20, None), (0x41, 20, 0)):
            CHIPS[0x29] = Chip({0x14: bytes([state]), 0x1E: struct.pack(">H", mm)})
            self.assertEqual(rt.Vl53l0x(Bus(1, 0x29)).read()["distance"], want)
        CHIPS[0x29] = Chip()
        with self.assertRaises(OSError):
            rt.Vl53l0x(Bus(1, 0x29)).read()

    def test_benewake(self):
        self.assertEqual([rt.tf_frames(hx(x))[0] for x in ("59597900E803D008EE", "595900003200D008BC", "5959FFFF3200D008BA", "59597900E803D008EF")], [[121], [None], [None], []])
        self.assertEqual([rt._tf_cm(*x) for x in ((8, 65535), (0, 5000), (65532, 3000), (300, 60))], [False, False, False, None], "dazzled is not a free way")
        self.assertEqual(rt.tf_frames(b"Y" + hx("59597900E803D008EE5959")), ([121], b"YY"))
        CHIPS[0x10] = Chip({0: hx("5901D007F6090700")})
        self.assertEqual(rt.TfLuna(Bus(1, 0x10)).read()["distance"], 345)
        CHIPS[0x10] = Chip(answers={hx("5A05000160"): hx("59597900E803D008EE")})
        self.assertEqual(rt.TfMini(Bus(1, 0x10)).read()["distance"], 121)


class Heat(Base):
    @staticmethod
    def chip(hot=32.0):
        p = [21.0] * 64
        p[20], p[63] = hot, -1.0
        return Chip({0x0E: hx("9001"), 0x80: struct.pack("<64H", *(int(x * 4) & 0xFFF for x in p))})

    def test_the_hottest_spot(self):
        CHIPS[0x69] = self.chip()
        self.assertEqual(rt.Amg8833(Bus(1, 0x69)).read(), {"temperature": 25.0, "hottest": 32.0})


class Air(Base):
    DUST = hx("424d001c0005000d00160005000d001602fd00fc001d000f00060006970003c5")

    def test_values(self):
        CHIPS[0x62] = Chip(answers={b"\xE4\xB8": hx("800604"), b"\xEC\x05": hx("01F4336667A25EB93C")})          # (doc)
        self.near(rt.Scd4x(Bus(1, 0x62)).read(), {"co2": 500, "temperature": 25, "humidity": 37})
        CHIPS[0x5A] = Chip({0: b"\x98", 1: b"\x10", 2: hx("0258001D")})
        self.assertEqual(rt.Ccs811(Bus(1, 0x5A)).read(), {"co2": 600, "tvoc": 29})
        CHIPS[0x53] = Chip({0x10: b"\x02", 0x20: hx("820278002003")})
        d = rt.Ens160(Bus(1, 0x53))
        self.assertEqual(d.read(), {"co2": 800, "tvoc": 120})
        CHIPS[0x53].regs[0x20] = 0x86                                # warming up: the last reading stays for a while
        self.assertEqual(d.read(), {"co2": 800, "tvoc": 120})
        d.seen -= 31
        self.assertEqual(d.read(), {})
        CHIPS[0x12] = Chip(raw=self.DUST)
        self.assertEqual(rt.Pmsa003i(Bus(1, 0x12)).read(), {"dust": 13})
        CHIPS[0x12] = Chip(raw=self.DUST[:7] + b"\x0E" + self.DUST[8:])
        self.assertEqual(rt.Pmsa003i(Bus(1, 0x12)).read(), {}, "a wrong sum")

    def test_a_broken_answer_is_no_reading(self):
        CHIPS[0x62] = Chip(answers={b"\xE4\xB8": hx("800605")})
        with self.assertRaises(OSError):
            rt.Scd4x(Bus(1, 0x62)).read()


class Serial(unittest.TestCase):
    LD19 = hx("542C6808AB7EE000E4DC00E2D900E5D500E3D300E4D000E9CD00E4CA00E2C700E9C500E5C200E5C000E5BE823A1A50")         # (doc)
    LDS01 = hx("FAA1C30BB0228B0000002C3089000000 42278A0000003C218C000000C60E980000003F16A40000001313")                 # (doc)
    YD = ("AA55000301AF01050A8EA00F007D0000", "AA55000301AF0105028E00A10F07017D0E0100", "AA55000301AF0105258F2C01A00F2D01007D2E010000")
    LD19B = LD19[:2] + struct.pack("<H", 4300) + LD19[4:-1]           # the same, as fast as an LD19 measures
    LD19B += bytes([rt._crc8_4d(LD19B)])
    PEOPLE = hx("AAFF0300 0E03B186100040010000000000000000000000000000000055CC")                                       # (doc)

    def points(self, got, want):
        self.assertEqual(len(got), len(want), got)
        for (a, d), (wa, wd) in zip(got, want):
            self.assertAlmostEqual(a, wa, delta=.02)
            self.assertAlmostEqual(d, wd, delta=.05)

    def test_laser_scanners(self):
        got, rest = rt.parse_ld(b"\x54junk" + self.LD19 + self.LD19[:20])
        self.points(got[:3], [(35.73, 22.4), (34.78, 22.0), (33.83, 21.7)])
        self.assertEqual((len(got), rest), (12, self.LD19[:20]))
        self.points(rt.parse_ld(self.LD19, True)[0][:1], [(37.37, 23.0)])
        self.assertEqual(rt.parse_ld(self.LD19[:-1] + b"\x51")[0], [], "a wrong checksum")
        self.points(rt.parse_lds01(self.LDS01)[0], [(353, 13.9), (352, 13.7), (351, 13.8), (350, 14.0), (349, 15.2), (348, 16.4)])
        for x in self.YD:                                            # the same three points in the three sizes of a sample
            self.points(rt.parse_ydlidar(hx(x))[0], [(16.76, 100), (7.84, 800), (350, 0)])

    def test_radars(self):
        r = lambda x: rt.parse_ld24xx(hx(x))[0]  # noqa: E731
        self.assertEqual(r("F4F3F2F10D0002AA02510000 00003B00005500F8F7F6F5"), {"kind": "ld2410", "here": True, "distance": None})                 # (doc)
        self.assertEqual(r("F4F3F2F1230001AA031E003C000039000008083C22050303040306050000391013060608 0403055500F8F7F6F5"), {"kind": "ld2410", "here": True, "distance": 30})      # (doc)
        self.assertEqual(r("F4F3F2F10D0002AA00000000000000 00005500F8F7F6F5"), {"kind": "ld2410", "here": False, "distance": None})
        self.assertEqual(r("F4F3F2F10B0002AA03960032C8003C5500F8F7F6F5"), {"kind": "ld2412", "here": True, "distance": 150})
        self.assertEqual(r("F4F3F2F1230001AA" + "00" * 33 + "F8F7F6F5"), {"kind": "ld2420", "here": True, "distance": 170})
        [(d, a, v)] = rt.parse_ld2450(self.PEOPLE)[0]["people"]
        self.assertAlmostEqual(d, 188.31, delta=.01)
        self.assertAlmostEqual(a, 24.54, delta=.01)
        self.assertEqual(v, 16, "positive comes closer")
        two = rt.parse_ld2450(hx("AAFF0300E883D0871E804001F4012C8100000100000000000000000055CC"))[0]["people"]
        self.assertEqual([(round(d), round(a), v) for d, a, v in two], [(224, -27, -30), (58, 59, 0)])
        self.assertEqual(rt.parse_ld2450(hx("AAFF0300" + "00" * 24 + "55CC"))[0], {"kind": "ld2450", "here": False, "people": []})
        t = lambda x: rt.parse_radar_text(x)[0]  # noqa: E731
        self.assertEqual([t(b"$JYBSS,1, , , *\r\n")["here"], t(b"$JYBSS,0, , , *\r\n")["here"], t(b"DFRobot:/>$DFHPD,1, , , *\r\n")["kind"]], [True, False, "c4001"])
        self.assertEqual([t(b"ON\r\nRange 123\r\n"), t(b"OFF\r\n")["here"]], [{"kind": "ld2420text", "here": True, "distance": 123.0}, False])

    def test_pieces_and_noise(self):
        import random
        rnd = random.Random(1)
        for frame, parse, n in ((self.LD19, rt.parse_ld, 12), (self.LDS01, rt.parse_lds01, 6), (hx(self.YD[0]), rt.parse_ydlidar, 2), (hx(self.YD[2]), rt.parse_ydlidar, 2)):
            stream = b"".join(frame + bytes(rnd.randrange(256) for _ in range(rnd.randrange(4))) for _ in range(60)) + frame
            buf, got = b"", 0
            while stream:
                k = rnd.randrange(1, 60)
                pts, buf = parse(buf + stream[:k])
                got, stream = got + len(pts), stream[k:]
            self.assertGreaterEqual(got, 58 * n)
        noise = bytes(rnd.randrange(256) for _ in range(40000))
        text = b"temp: 21.5\r\nlight: 300\r\nON\r\n" * 400
        for baud in (230400, 256000, 128000, 115200, 9600):
            for x in (noise, text, b"ON\r\nOFF\r\n" * 40):
                self.assertIsNone(rt._known_by_its_words(x, baud), baud)

    def plug_in(self, speed, talk=b"", answers=()):
        """(what sniff_serial() says, what was written to the device). At another speed only gibberish arrives; without talk it is silent."""
        import pty
        import tty
        m, port = pty.openpty()
        tty.setraw(port)
        os.set_blocking(m, False)
        now, done, heard, real = [0], threading.Event(), [], rt.set_baud

        def device():
            while not done.wait(0.02):
                try:
                    if talk:
                        os.write(m, talk * 3 if now[0] == speed else b"\x81\x9c")
                except OSError:
                    pass
                try:
                    heard.append(os.read(m, 100))
                except OSError:
                    continue
                for ask, reply in answers:
                    if now[0] == speed and heard[-1].endswith(ask):
                        os.write(m, reply)

        def set_baud(fd, baud):
            now[0] = baud
            real(fd, baud)
        t = threading.Thread(target=device, daemon=True)
        t.start()
        try:
            with mock.patch.object(rt, "set_baud", set_baud):
                return rt.sniff_serial(os.ttyname(port), 1.0), b"".join(heard)
        finally:
            done.set()
            t.join(2)
            os.close(m), os.close(port)

    @unittest.skipIf(os.name == "nt", "the robot's side")
    def test_devices_on_a_port(self):
        for speed, talk, want in ((230400, self.LD19B, {"kind": "lidar", "model": "ld"}), (230400, self.LDS01, {"kind": "lidar", "model": "lds01"}), (256000, self.PEOPLE, {"kind": "radar", "model": "ld2450"}),
                                  (128000, hx(self.YD[0]) * 3, {"kind": "lidar", "model": "ydlidar"})):
            got, heard = self.plug_in(speed, talk)
            self.assertEqual(got, {**want, "baud": speed})
            self.assertNotIn(b"\xA5\x90", heard, "known by listening alone")
        for talk, want in ((hx("59597900E803D008EE"), {"kind": "tof"}), (b"$JYBSS,1, , , *\r\n", {"kind": "radar", "model": "sen0395"}), (self.LD19, {"kind": "lidar", "model": "ld08"})):
            self.assertEqual(self.plug_in(115200, talk)[0], {**want, "baud": 115200})
        self.assertEqual(self.plug_in(9600, b"$DFHPD,1, , , *\r\n")[0], {"kind": "radar", "model": "c4001", "baud": 9600})
        got, heard = self.plug_in(115200, b"light: 5\r\nON\r\n")
        self.assertEqual((got["kind"], got["names"]), ("values", ["light"]))
        self.assertNotIn(b"\xA5\x90", heard, "only a silent device is asked whether it is a YDLIDAR")
        info = hx("A55A1400000004") + b"\x06" + b"\0" * 19
        self.assertEqual(self.plug_in(128000, answers=[(b"\xA5\x90", info)])[0], {"kind": "lidar", "model": "ydlidar", "baud": 128000})
        info = info.replace(b"\x06", b"\x96", 1)
        three = hx(self.YD[1]) * 3
        self.assertEqual(self.plug_in(230400, three, [(b"\xA5\x90", info)])[0], {"kind": "lidar", "model": "tmini", "baud": 230400})
        self.assertEqual(self.plug_in(230400, three)[0], {"kind": "lidar", "model": "coin", "baud": 230400})
        self.assertEqual(self.plug_in(460800, b"", [(b"\xA5\x50", hx("A55A1400000004") + b"\0" * 20)])[0], {"kind": "lidar", "model": "rplidar", "baud": 460800})
        self.assertEqual(self.plug_in(115200)[0]["kind"], "serial")

    @unittest.skipIf(os.name == "nt", "the robot's side")
    def test_nothing_in_reach_is_an_answer(self):
        import pty
        import tty
        m, port = pty.openpty()
        tty.setraw(port)
        empty = self.LD19[:6] + b"\0\0\x20" * 12 + self.LD19[42:-1]
        threading.Timer(.1, os.write, (m, (empty + bytes([rt._crc8_4d(empty)])) * 3)).start()        # opening a port throws away what waited there
        src = f"ld:230400:{os.ttyname(port)}"
        t = time.monotonic()
        with mock.patch.object(rt, "_lidar", {}):
            self.assertEqual(rt._read_lidar(src), {})
            self.assertLess(time.monotonic() - t, 1)
            self.assertLess(time.monotonic() - rt._lidar[src].stamp, 1)
            with mock.patch.object(rt, "inventory", lambda: {"lidars": [{"id": src}]}), mock.patch.object(rt, "_laser_asked", [0]):
                self.assertFalse(rt.lidar_zone(-40, 40, 80))
                rt._lidar[src].stamp -= 60
                with self.assertRaises(rt.BlockError):               # a dead scanner is not an empty room
                    rt.lidar_zone(-40, 40, 80)

    @unittest.skipIf(os.name == "nt", "the robot's side")
    def test_pulled_out_while_listening(self):
        import pty
        import tty
        m, port = pty.openpty()
        tty.setraw(port)
        name = os.ttyname(port)
        os.close(port)
        threading.Timer(.7, os.close, (m,)).start()
        self.assertEqual(rt.sniff_serial(name)["kind"], "busy")

    def test_two_radars(self):
        inv = {"sources": {"people": [{"id": "radar:a"}, {"id": "radar:b"}], "person_dist": [{"id": "radar:b"}]}}
        who = {"radar:a": [(None, None, None)], "radar:b": [(120, 5, 0), (300, 0, 0)]}
        radar = lambda s: type("R", (), {"people": lambda _s: who[s]})()  # noqa: E731
        with mock.patch.object(rt, "inventory", lambda: inv), mock.patch.object(rt, "_radar_of", radar), mock.patch.object(rt, "_people_seen", {}):
            self.assertEqual([rt.sense("person_dist"), rt.sense("people"), rt.sense("people", "radar:b"), rt.person("distance", 2), rt.person("direction", 1)], [120, 1, 2, 300, None])

    @unittest.skipIf(os.name == "nt", "the robot's side")
    def test_unplugged(self):
        """A port without a device is "ready" for ever and has nothing to say: that must end, and not use the whole processor."""
        import pty
        import tty
        m, port = pty.openpty()
        tty.setraw(port)
        r = rt.Radar(os.ttyname(port), "ld2450", 256000)
        threading.Timer(.3, os.write, (m, self.PEOPLE)).start()        # it waits for the first word: silence is not "nobody"
        self.assertEqual(round(r.people()[0][0]), 188)
        with mock.patch.object(rt, "_radar_side", [True]):
            self.assertEqual(round(r.people()[0][1]), -25, "mounted upside down")
        os.close(port), os.close(m)
        time.sleep(.6)
        self.assertFalse([t for t in threading.enumerate() if getattr(t, "_target", None) == r.loop])
        r.stamp = r.began = time.monotonic() - 6
        with self.assertRaises(rt.BlockError):                       # a silent radar is not "nobody"
            r.people()


class LaserSilence(unittest.TestCase):
    def test_silence_is_never_a_free_way(self):
        laser, t = rt.Scanner(), [100.0]
        with mock.patch.object(rt.time, "monotonic", lambda: t[0]), mock.patch.object(rt, "_lidar", {"ld:1:x": laser}):
            blind = lambda: t[0] - rt._answered("lidar:ld:1:x") > rt._patience("lidar:ld:1:x")  # noqa: E731

            def turn(seconds):
                for _ in range(int(seconds / .05)):
                    t[0] += .05
                    laser.points[int(t[0] * 1800) % 360] = laser.points[0] = (25, t[0]) if t[0] - laser.since > .15 else (300, t[0])
                    laser.spoke()
            turn(1)
            for _ in range(40):                                      # it says nothing more
                t[0] += .05
                self.assertTrue(blind() or laser.scan().get(0) == (25))
            self.assertTrue(blind())
            t[0] += .05
            laser.spoke()
            self.assertTrue(blind(), "the first part of a turn is not the whole picture")
            turn(.5)
            self.assertFalse(blind())


class Laser(unittest.TestCase):
    """What the blocks make of a scan."""

    def scan(self, **things):
        """An empty round room of 3 m. things: name=(from degrees, to degrees, cm)"""
        s = {a: 300 for a in range(360)}
        for a, b, d in things.values():
            s.update({x % 360: d for x in range(a, b + 1)})
        return s

    def look(self, scan):
        return mock.patch.object(rt, "_read_lidar", lambda _s: scan)

    def test_places(self):
        with self.look(self.scan(box=(80, 100, 60), chair=(-20, -10, 120))):
            self.assertEqual([rt.lidar_at(a) for a in (90, -15, 345, 180, -90)], [60, 120, 120, 300, 300])
            self.assertEqual((rt.lidar_nearest("distance"), 80 <= rt.lidar_nearest("direction") <= 100), (60, True))
            self.assertEqual([rt.lidar_things(cm) for cm in (50, 100, 200, 400)], [0, 1, 2, 4], "the box and the chair part the wall")
            self.assertEqual([rt.lidar_zone(*z) for z in ((-30, 30, 130), (30, -30, 130), (-30, 30, 100), (70, 110, 80), (0, 359, 61), (-110, -70, 200))], [True, True, False, True, True, False])
        with self.look({}):
            self.assertEqual((rt.lidar_at(0), rt.lidar_nearest("distance"), rt.lidar_things(100), rt.lidar_zone(-30, 30, 100)), (None, None, 0, False))

    def test_a_thing_across_the_zero_line_is_one(self):
        with self.look(self.scan(box=(-12, 12, 80))):
            self.assertEqual(rt.lidar_things(100), 1)

    def test_turned(self):
        with self.look(self.scan(box=(170, 190, 50))), mock.patch.object(rt, "_lidar_turned", [180]):
            self.assertEqual(rt.lidar("front"), 50)

    def test_something_new(self):
        room = {"known": None, "last": None, "at": 0.0, "hits": 0}
        with mock.patch.object(rt, "SIM", False), mock.patch.object(rt, "_room", dict(room)), mock.patch.object(rt, "wait", lambda _s: time.sleep(.002)), mock.patch.object(rt.time, "monotonic", Clock()):
            jitter = [0]

            def look(scan):
                def read(_s):
                    jitter[0] += 1
                    return {a: d + (jitter[0] * 7 + a) % 5 - 2 for a, d in scan.items()}
                return mock.patch.object(rt, "_read_lidar", read)
            with look(self.scan(box=(80, 100, 60))):
                rt.learn_room()
                self.assertFalse(any(rt.room_changed() for _ in range(30)), "jitter is nothing new")
            with look(self.scan(box=(82, 102, 60))):
                self.assertFalse(any(rt.room_changed() for _ in range(10)), "nor an edge that moves by a step")
            with look(self.scan(box=(80, 100, 60), cat=(-40, -30, 150))):
                self.assertFalse(rt.room_changed(), "one look is not enough")
                self.assertTrue(rt.room_changed())
                self.assertAlmostEqual(rt.new_thing("distance"), 150, delta=3)
                self.assertAlmostEqual(rt.new_thing("direction"), -35, delta=4)
            with look(self.scan()):
                self.assertFalse(any(rt.room_changed() for _ in range(5)), "something that is gone is nothing new")


class Clock:
    """Every look at it is 0.11 s later."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        self.t += 0.11
        return self.t


class Numbers(unittest.TestCase):
    def series(self, fn, values, step=.1):
        t, out = [100.0], []
        with mock.patch.object(rt.time, "monotonic", lambda: t[0]), mock.patch.object(rt, "_memory", {}):
            for x in values:
                t[0] += step
                out.append(fn(x))
        return out

    def test_trend_and_rate(self):
        jitter = [(i * 7 % 5 - 2) * .02 for i in range(60)]
        for slope, want in ((.05, "rising"), (-.05, "falling"), (0, "steady")):
            for w in ("rising", "falling", "steady"):
                last = self.series(lambda x: rt.trend("k", x, w), [20 + slope * i + j for i, j in enumerate(jitter)])[-1]  # noqa: B023
                self.assertEqual(last, w == want, (slope, w))
        self.assertAlmostEqual(self.series(lambda x: rt.rate("k", x), [3 * i * .1 for i in range(40)])[-1], 3, delta=.01)
        self.assertEqual(self.series(lambda x: rt.rate("k", x), [1, None, 2]), [None] * 3, "too few")
        self.assertAlmostEqual(self.series(lambda x: rt.rate("k", x), range(10), 1.0)[-1], 1, delta=.01)
        self.assertTrue(self.series(lambda x: rt.trend("k", x, "rising"), range(10), 1.0)[-1], "in a slow loop, too")
        self.assertIsNone(self.series(lambda x: rt.rate("k", x), [0, 1, 2, 3, 4, *[None] * 9], 1.0)[-1], "an old answer is none")

    def test_extremes(self):
        self.assertEqual(self.series(lambda x: rt.extreme("k", "highest", x), [None, 3, 1, None, 7, 2]), [None, 3, 3, 3, 7, 7])
        self.assertEqual(self.series(lambda x: rt.extreme("k", "lowest", x), [3, 1, 7]), [3, 1, 1])

    def test_height(self):
        with mock.patch.object(rt, "_memory", {}), mock.patch.object(rt, "sense", side_effect=[1013.25, 1012.05, None]):
            self.assertEqual([rt.height_since_start() for _ in range(3)], [0, 10, None])

    def test_passing_by(self):
        seen = iter([200, 200, 50, 55, 65, 50, 200, None, 40, 200, 30])
        c = {"n": 0, "cm": 60}

        def distance():
            try:
                return next(seen)
            except StopIteration:
                raise rt.StopProgram from None
        with mock.patch.object(rt, "front_distance", distance):
            rt._count_passes(c)
        self.assertEqual(c["n"], 3, "a wobble at the limit does not count twice")

    def test_only_real_changes_are_news(self):
        """"When somebody leaves" is no news at the start, when nobody was there."""
        for start, want in ((False, 2), (True, 1)):
            fired, looks = [], iter([True, True, False, True])

            def look():
                try:
                    return next(looks)
                except StopIteration:
                    raise rt.StopProgram from None
            stack = type("S", (), {"fire": lambda s: fired.append(1)})
            with mock.patch.object(rt, "_Stack", lambda fn: stack()), mock.patch.object(rt, "_watchers", []):
                rt.when_true(look, start)(lambda: None)
                rt._watchers[0]()
            self.assertEqual(len(fired), want)

    def test_a_lost_echo_is_nobody_leaving(self):
        seen, c = iter([200, 40, None, 40, 40, None, None, 40, 200, 40]), {"n": 0, "cm": 60}

        def distance():
            try:
                return next(seen)
            except StopIteration:
                raise rt.StopProgram from None
        with mock.patch.object(rt, "front_distance", distance), mock.patch.object(rt, "_front_silent", lambda: False):
            rt._count_passes(c)
        self.assertEqual(c["n"], 2)

    def test_failed_reads_hide_nobody(self):
        t, c, lost = [100.0], {"n": 0, "cm": 60}, []

        def distance():
            t[0] += .02
            if t[0] > 107.2:
                raise rt.StopProgram
            lost[:] = [1] if round(t[0] * 50) % 3 == 0 else []       # a third of them
            return None if lost else 40 if (t[0] - 100) % .9 > .6 else None
        with mock.patch.object(rt, "front_distance", distance), mock.patch.object(rt, "_front_silent", lambda: bool(lost)), mock.patch.object(rt.time, "monotonic", lambda: t[0]), \
                mock.patch.object(rt.stopping, "wait", lambda _s: False):
            rt._count_passes(c)
        self.assertEqual(c["n"], 8)

    def test_level(self):
        with mock.patch.object(rt, "sense", side_effect=[5.0] * 5 + [-3.0] * 5), mock.patch.object(rt, "_level", [0, 0]):
            rt.set_level()
            self.assertEqual(rt._level, [5.0, -3.0])

if __name__ == "__main__":
    unittest.main()

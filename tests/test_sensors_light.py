"""Tests for the light, motion, angle and power sensors of blocks_runtime.py, and for the chips that give analog inputs.

The numbers come from the documents of the makers and from other drivers for the same chips. No real chip was used: a pretend one shows that the arithmetic is right.
"""
import json
import re
import struct
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.test_sensors import CHIPS, Base, Bus, Chip, hx, rt

ROOT = Path(__file__).resolve().parent.parent


def le(*v):
    return struct.pack(f"<{len(v)}h", *v)


def be(*v):
    return struct.pack(f">{len(v)}h", *v)


class Words(Chip):
    """Registers that each hold a number of 16 bits (or the bytes that are given). dummy: how many empty bytes come before an answer."""

    def __init__(self, words, order="big", dummy=0, on=None):
        super().__init__()
        self.words, self.order, self.dummy, self.on = dict(words), order, dummy, on

    def xfer(self, write, read):
        if write:
            self.at = write[0]
            if len(write) > 1:
                self.log.append((self.at, write[1:]))
                self.words[self.at] = int.from_bytes(write[1:3], self.order)
                if self.on:
                    self.on(self, self.at, write[1:])
        out = b"\0" * self.dummy
        for i in range((read + 1) // 2):
            v = self.words.get(self.at + i, 0)
            out += v if isinstance(v, bytes) else v.to_bytes(2, self.order)
        return out[:read]


class Acts(Chip):
    """on(chip, register, bytes): what it does when something is written. mask: the bits of a register number that count. dummy: empty bytes before an answer."""

    def __init__(self, regs, on=None, mask=0xFF, dummy=0):
        super().__init__(regs)
        self.on, self.mask, self.dummy = on, mask, dummy

    def xfer(self, write, read):
        if write:
            write = bytes([write[0] & self.mask]) + write[1:]
        if len(write) > 1 and self.on and self.on(self, write[0], write[1:]):
            self.log.append((write[0], write[1:]))
            return b""
        got = super().xfer(write, max(0, read - self.dummy))
        return (b"\0" * self.dummy + got)[:read]

    def set(self, reg, data):
        self.regs.update({reg + i: b for i, b in enumerate(data)})


class Magnet(Chip):
    """An MLX90393: commands instead of registers."""

    def __init__(self):
        super().__init__()
        self.memory, self.reply = {0: 0x7C, 2: 0}, b"\x03"

    def xfer(self, write, read):
        if write:
            c = write[0]
            if c == 0x60:
                self.memory[write[3] >> 2] = write[1] << 8 | write[2]
            if c == 0xF0:
                self.memory = {0: 0x7C, 2: 0}
            self.reply = {0x3E: b"\x22", 0x4E: b"\x02" + be(200, -100, -165), 0x50: b"\x03" + self.memory.get(write[1] >> 2, 0).to_bytes(2, "big") if len(write) > 1 else b"\x11",
                          0x60: b"\x03", 0x80: b"\x03", 0xF0: b"\x03", 0x00: b"\x03"}.get(c, b"\x11")
        return (self.reply + b"\xFF" * read)[:read]


class Talker(Chip):
    """A BNO08x: no registers, every reading begins with the packet that waits. shy: it refuses to answer when it has nothing to say."""
    VALUES = {1: le(0, 0, 2511), 2: le(0, 0, 804), 3: le(320, 0, -640)}

    def __init__(self, waiting=(), shy=False):
        super().__init__()
        self.queue, self.reports, self.shy, self.last_sent = [(0, bytes(272)), *waiting], set(), shy, 0

    def xfer(self, write, read):
        if len(write) > 1:
            assert int.from_bytes(write[:2], "little") == len(write), write
            self.log.append((write[0], write[1:]))
            if write[4] == 0xF9:
                self.queue.append((2, b"\xF8" + bytes(15)))
            if write[4] == 0xFD:
                self.reports.add(write[5])
        if not self.queue and self.reports and time.monotonic() - self.last_sent > .01:
            self.last_sent = time.monotonic()
            self.queue.append((3, b"\xFB\1\0\0\0" + b"".join(bytes([r, 0, 3, 0]) + self.VALUES[r] for r in sorted(self.reports))))
        if not read:
            return b""
        if not self.queue:
            if self.shy:
                raise OSError(6, "No such device or address")
            return bytes(read)
        channel, body = self.queue[0]
        if read > 4:
            self.queue.pop(0)
        return (struct.pack("<HBB", len(body) + 4, channel, 0) + body + bytes(read))[:read]


class Chips(Base):
    def on(self, cls, chip, addr=0x68, **more):
        """The driver of this chip, and the chip."""
        CHIPS.clear()
        CHIPS.update({addr: chip, **{int(k[1:], 16): c for k, c in more.items()}})
        return cls(Bus(1, addr))


class Light(Chips):
    def test_lux(self):
        bend = lambda x: x * (1.0023 + x * (8.1488e-5 + x * (-9.3924e-9 + x * 6.0135e-13)))  # noqa: E731
        d = self.on(rt.Veml7700, Words({0: 1, 4: 20000, 7: 0xC481}, "little"))
        self.near(d.read(), {"light": bend(10752)}, .5)
        self.near(self.on(rt.Tsl2591, Chip({0xB4: struct.pack("<2H", 5000, 1000)})).read(), {"light": 13056})
        self.near(self.on(rt.Tsl2561, Chip({0xAC: b"\xE8\x03", 0xAE: b"\xC8\0"})).read(), {"light": 11240.57}, .1)
        self.near(self.on(rt.Ltr329, Chip({0x88: struct.pack("<2H", 400, 2000)})).read(), {"light": 7981.92})
        self.near(self.on(rt.Max44009, Chip({3: b"\x58\x0A"})).read(), {"light": 198.72})
        self.near(self.on(rt.Max44009, Chip({3: b"\xF8\x0A"})).read(), {"light": 188006})
        got = self.on(rt.Bh1745, Chip({0x50: struct.pack("<4H", 3000, 2000, 500, 900)})).read()
        self.assertEqual((got["color"], round(got["light"])), ("red", 1769))

    def test_the_range_follows_the_light(self):
        chip = Words({4: 100}, "little")
        with mock.patch.object(rt.Lux, "WAIT", .01):
            d = self.on(rt.Veml7700, chip)
            self.assertGreater(d.read()["light"], 50)
            self.assertEqual(chip.words[0], 0x0800, "dim: the fine range from now on")
            time.sleep(.02)
            self.near(d.read(), {"light": 3.3686}, .001)
            chip.words[4] = 65535                                    # full: the old value stays while the other range settles
            self.near(d.read(), {"light": 3.3686}, .001)
            time.sleep(.02)
            self.assertEqual((d.read()["light"], chip.words[0]), (100000, 0x1000), "brighter than it can measure is bright, not dark")
            chip.words.update({0: 1, 4: 20000})                      # its power dipped
            d.read()
            self.assertEqual(chip.words[0], 0x1000)

    def test_ultraviolet(self):
        regs = {0: b"\0", 6: b"\xB2", 0x0D: (10000).to_bytes(3, "little"), 0x10: (2300).to_bytes(3, "little")}
        chip = Chip(regs)
        d = self.on(rt.Ltr390, chip, 0x53)
        self.near(d.read(), {"light": 6000, "uv": 4})
        chip.regs[0] = 0
        self.near(d.read(), {"light": 6000, "uv": 4})
        self.assertEqual(chip.regs[0] & 2, 2, "switched on again after a power dip")
        d = self.on(rt.Ltr308, Chip({0x0D: (500).to_bytes(3, "little")}), 0x53)
        self.assertEqual((d.read(), d.quantities), ({"light": 300}, ("light",)))
        chip = Words({1: 0x3343, 2: 0x1C, 6: 0xB2, 7: 0x86A0, 8: 1, 9: 1150}, "little")
        d = self.on(rt.Sen0540, chip, 0x1C)
        self.near(d.read(), {"light": 60000, "uv": 2})
        chip.words.update({8: 0xFFFF, 10: 0xFFFF})
        d.ready = 0
        with self.assertRaises(OSError):                             # nonsense is not bright light
            d.read()
        self.near(self.on(rt.Veml6075, Words({7: 1000, 9: 1200, 10: 100, 11: 80}, "little")).read(), {"uv": .8517}, .0001)

    def test_eleven_colours(self):
        now = {}

        def on(c, reg, v):
            if reg == 0:
                now["half"] = rt.As7341.HALVES.index(v)
            if reg == 0x80:
                c.regs[0x80] = v[0] & ~0x10
                if v[0] & 2:
                    c.regs[0xA3] = 0x40
                    c.set(0x95, struct.pack("<6H", *now["light"][now["half"]]))
                return True
        now["light"] = (100, 200, 300, 400, 3000, 50), (500, 600, 700, 800, 3000, 60)
        d = self.on(rt.As7341, Acts({}, on))
        self.near(d.read(), {"light": 4384.44})
        for name, *light in (("red", (5, 5, 5, 10, 300, 5), (20, 200, 1500, 800, 400, 5)), ("blue", (100, 900, 700, 100, 300, 5), (20, 10, 10, 10, 400, 5)),
                             ("green", (5, 20, 100, 900, 300, 5), (500, 30, 10, 10, 400, 5)), ("black", (0,) * 6, (0,) * 6)):
            now["light"], d.gain = light, 5
            self.assertEqual(d.read()["color"], name)
        now["light"] = [(9000,) * 6] * 2
        self.assertEqual((d.read(), d.gain), ({"light": 100000}, 1))


class Moves(Chips):
    def test_scales(self):
        for cls, regs, want in ((rt.Lis2dw12, {0x28: le(4096, 0, 7094)}, {"grav_x": .5, "gforce": 1, "tilt_fb": -30}), (rt.Bma400, {4: struct.pack("<3H", 0, 0xF00, 0x200)}, {"grav_y": -.5, "grav_z": 1}),
                                (rt.Icm426xx, {0x1F: be(0, 0, 8192, 0, 0, -6554)}, {"grav_z": 1, "turn_rate": -100}), (rt.Icm42670, {0x0B: be(0, 0, 8192, 0, 0, -6554)}, {"grav_z": 1, "turn_rate": -100}),
                                (rt.Qmi8658, {0x35: le(0, 0, 8192, 0, 0, 640)}, {"grav_z": 1, "turn_rate": 10})):
            self.near(self.on(cls, Chip(regs)).read(), want)
        self.near(self.on(rt.Bmi323, Words({3: 0, 4: 57344, 5: 0, 8: 6554}, "little", 2)).read(), {"grav_y": -1, "turn_rate": 100})

    def test_a_switch_that_is_read(self):
        """Reading two registers of the BMA220 switches it off and on again."""
        class Toggles(Chip):
            def xfer(self, write, read):
                if read and write and write[0] in (0x30, 0x32):
                    self.regs[write[0]] = 0xFF - self.regs.get(write[0], 0)
                return super().xfer(write, read)
        for before in (0, 0xFF):
            chip = Toggles({0x30: bytes([before]), 0x32: bytes([before]), 4: b"\xF3", 6: b"\0", 8: b"\x40"})
            self.near(self.on(rt.Bma220, chip, 0x0A).read(), {"grav_x": -.25, "grav_y": 0, "grav_z": 1})
            self.assertEqual((chip.regs[0x30], chip.regs[0x32]), (0xFF, 0xFF))

    def test_four_chips_with_one_name(self):
        for g, label, n in ((16000, "LIS331 ", 7), (5461, "LIS331 ", 7), (328, "H3LIS20", 1)):
            d = self.on(rt.Lis331, Acts({0x28: le(0, 0, g)}, mask=0x7F), 0x18)
            self.near(d.read(), {"gforce": 1}, .01)
            self.assertEqual((d.label[:7], len(d.quantities)), (label, n))
        chip = Acts({0x28: le(0, 0, 5461)}, mask=0x7F)
        d = self.on(rt.Lis331, chip, 0x18)
        chip.regs[0x20] = 7
        chip.set(0x28, le(0, 0, 16384))
        self.assertEqual(d.read(), {"gforce": 0})
        d.wake()
        self.near(d.read(), {"gforce": 3}, .01)                      # woken in the middle of a knock, it is still the same chip

    def test_two_chips_in_one(self):
        chip, turn = Chip({0: b"\x1E", 0x12: le(0, 0, 5461)}), Chip({0: b"\x0F", 2: le(0, 0, 5898)})
        d = self.on(rt.Bmi088, chip, 0x18, _69=turn)
        self.near(d.read(), {"grav_z": 1, "turn_rate": 90})
        turn.regs[0x0F] = 0
        self.assertEqual(d.read(), {"gforce": 0})
        del CHIPS[0x69]
        with self.assertRaises(OSError):                             # a loose wire does not make it a sensor without a turning part
            d.wake()
        d = self.on(rt.Bmi088, chip, 0x18, _68=Chip({0: b"\x0F", 0x75: b"\x70"}))
        self.assertEqual((d.quantities, d.read()["turn_rate"]), (rt.ACC, None), "an MPU6500 is not its other half, and nothing known is not standing still")

    def test_with_a_compass(self):
        chip, mag = Acts({0x18: le(0, 0, 1000), 0x28: le(0, 4096, 7094)}, mask=0x7F), Acts({0x0F: b"\x3D", 0x22: b"\x03", 0x28: le(-1429, -714, -2857)}, mask=0x7F)
        d = self.on(rt.Lsm9ds1, chip, 0x6B, _1E=mag)
        self.near(d.read(), {"grav_y": -.4997, "turn_rate": 17.5, "mag_x": 20, "mag_y": 10, "mag_z": -40})
        mag.regs[0x22] = 3
        self.assertEqual(d.read(), {"gforce": 0})
        chip.regs[0x0F], mag.regs[0x0F] = 0x68, 0x3D
        self.assertEqual([x["kind"] for x in rt.scan_bus(1)], ["lsm9ds1"], "its compass is not a second sensor")
        self.assertEqual(self.on(rt.Lsm9ds1, chip, 0x6B).quantities, rt.IMU)
        t, raw = struct.pack("<2b3xh2b2xhHHhbB", 0, 0, 0, 26, 26, 24747, 763, 6746, 0, -3, 29), struct.pack("<3hH", 800 << 3, -400 << 3, -3000 << 1, 6700 << 2)
        memory = {**{0x5D + i: b for i, b in enumerate(t)}, **{0x42 + i: b for i, b in enumerate(raw)}}

        def on(c, reg, v):
            if reg == 0x4E:
                memory[v[0]] = c.regs[0x4F]
            if reg == 0x4D:
                c.set(4, bytes(memory.get(v[0] + i, 0) for i in range(8)))
        d = self.on(rt.Bmx160, Acts({0x0C: le(0, 0, 65), 0x12: le(0, 0, 8192)}, on))
        self.near(d.read(), {"grav_z": 1, "turn_rate": .9918, "mag_x": 290.85, "mag_y": -145.43, "mag_z": -246.72})

    def test_the_one_that_talks(self):
        for shy in (False, True):
            chip = Talker([(1, b"\1")], shy)
            CHIPS.clear()
            CHIPS[0x4B] = chip
            self.assertEqual([x["kind"] for x in rt.scan_bus(1)], ["bno08x"], shy)
            self.assertEqual([x["kind"] for x in rt.scan_bus(1)], ["bno08x"], "also when it has said everything")
            d = rt.Bno08x(Bus(1, 0x4B))
            self.near(d.read(), {"grav_z": 1.0002, "turn_rate": 89.973, "mag_x": 20, "mag_y": 0, "mag_z": -40})
        chip.reports.clear(), chip.queue.clear()                     # its power dipped: it has forgotten what it should tell
        d.seen = {k: t - 1 for k, t in d.seen.items()}
        self.near(d.read(), {"mag_x": 20})
        self.assertEqual(chip.reports, {1, 2, 3})
        chip.VALUES, chip.xfer = {}, mock.Mock(side_effect=OSError(6, "gone"))
        d.seen = {}
        with self.assertRaises(OSError):
            d.read()

    def test_not_taken_for_the_one_that_talks(self):
        """Nothing is written into the others at its address."""
        for answers, kind in (({0: "1700", 2: "1E00", 3: "2800"}, "lm75"), ({0: "0500", 2: "0200", 3: "0900"}, "lm75"), ({0: "0100", 1: "8583", 2: "8000", 3: "7FFF"}, "ads1115")):
            chip = Chip(answers={bytes([r]): hx(v) for r, v in answers.items()})
            self.assertEqual((self.found(0x4A, chip), [x for x in chip.log if x[1]]), (kind, []))

    def test_every_power_dip_is_noticed(self):
        for cls, addr, more in ((rt.Lis2dw12, 0x19, {}), (rt.Bma400, 0x14, {}), (rt.Icm426xx, 0x69, {}), (rt.Icm42670, 0x68, {}), (rt.Qmi8658, 0x6B, {})):
            chip = Chip({0x28: le(0, 0, 8192)})
            d = self.on(cls, chip, addr, **more)
            chip.regs = {0x0B: 0x80, 0x1F: 0x80, 0x35: 0x80}         # what it would show asleep is no gravity
            self.assertEqual(d.read(), {"gforce": 0}, cls)
        d = self.on(rt.Bmi323, chip := Words({5: 8192}, "little", 2))
        chip.words.update({3: 0x8000, 4: 0x8000, 5: 0x8000})
        self.assertEqual(d.read(), {"gforce": 0})

    def test_it_wakes_by_itself(self):
        chip = CHIPS[0x69] = Chip({0x75: b"\x47", 0x1F: be(0, 0, 8192, 0, 0, 0)})
        src = "i2c:1:0x69:icm42688"
        with mock.patch.object(rt, "_devices", {}), mock.patch.object(rt, "_cache", {}), mock.patch.object(rt, "inventory", lambda: {"sources": {"gforce": [{"id": src}], "grav_x": [{"id": src}]}}):
            self.assertEqual(rt._read_source("gforce", src), 1)
            for look in (lambda: rt._read_source("gforce", src), rt._gravity):
                chip.regs[0x4E] = 0
                time.sleep(.05)
                self.assertIsNone(look())
                self.assertEqual(chip.regs[0x4E], 0x0F)
            self.assertEqual(rt._gravity(), (0, 0, 1))


class Compasses(Chips):
    def test_bmm350(self):
        import random
        rnd = random.Random(4)
        o = [rnd.randrange(65536) for _ in range(32)]                # what the factory measured
        o[0x0E:0x11], o[0x12:0x15], o[0x18] = [0xF010, 0x05E0, 0x03F0], [0x0502, 0xFB03, 0x02FE], 300
        raw = (4000, -2500, 6000, 50000)

        def on(c, reg, v):
            if reg == 0x50 and v[0] & 0x20:
                c.set(0x52, o[v[0] & 31].to_bytes(2, "big") + b"\0\x01")
            if reg == 6:
                c.regs[7] = 8
            if reg == 0x7E:
                c.regs[7] = 0

        def s(v, bits):
            return v - (1 << bits) if v >= 1 << bits - 1 else v
        # the maker's own program, line by line
        off = s(o[14] & 0xFFF, 12), s(((o[14] & 0xF000) >> 4) + (o[15] & 0xFF), 12), s((o[15] & 0xF00) + (o[16] & 0xFF), 12)
        sens = s(o[16] >> 8, 8) / 256, s(o[17] & 0xFF, 8) / 256, s(o[17] >> 8, 8) / 256
        t = (raw[3] * 0.000981282 - 25.49) * (1 + s(o[13] >> 8, 8) / 512) + s(o[13] & 0xFF, 8) / 5
        v = [raw[i] * (0.007069979, 0.007069979, 0.007174964)[i] for i in range(3)]
        for i in range(3):
            v[i] = (v[i] * (1 + sens[i]) + off[i] + s(o[18 + i] & 0xFF, 8) / 32 * (t - s(o[24], 16) / 512 - 23)) / (1 + s(o[18 + i] >> 8, 8) / 16384 * (t - s(o[24], 16) / 512 - 23))
        xy, yx, zx, zy = s(o[21] & 0xFF, 8) / 800, s(o[21] >> 8, 8) / 800, s(o[22] & 0xFF, 8) / 800, s(o[22] >> 8, 8) / 800
        n = 1 - yx * xy
        want = (v[0] - xy * v[1]) / n, (v[1] - yx * v[0]) / n, v[2] + (v[0] * (yx * zy - zx) - v[1] * (zy - xy * zx)) / n
        chip = Acts({0x31: b"".join(x.to_bytes(3, "little", signed=True) for x in raw)}, on, dummy=2)
        d = self.on(rt.Bmm350, chip, 0x14)
        self.near(d.read(), {"mag_x": want[0], "mag_y": -want[1], "mag_z": -want[2]}, .001)
        chip.regs[7] = 0
        d.read()
        self.assertEqual(chip.regs[7], 8, "started again after a power dip")

    def test_ist8310(self):
        def on(c, reg, _v):
            if reg == 0x0A:
                c.regs[2] = 1
                return True
        chip = Acts({3: le(330, -132, -528)}, on)
        d = self.on(rt.Ist8310, chip, 0x0E)
        self.near(d.read(), {"mag_x": 25, "mag_y": 10, "mag_z": -40})
        chip.set(3, le(0, 0, 32767))
        self.assertEqual(d.read(), {"too_strong": True})

    def test_mlx90393(self):
        chip = Magnet()
        self.assertEqual(self.found(0x0D, chip), "mlx90393")
        d = rt.Mlx90393(Bus(1, 0x0D))
        self.near(d.read(), {"mag_x": 30, "mag_y": -15, "mag_z": -39.93})
        chip.memory[2] = 0
        d.read()
        self.assertEqual(chip.memory[2], 0x0C, "its settings are written again")


class Power(Chips):
    def test_values(self):
        for cls, words, want in ((rt.Ina226, {1: 4000, 2: 9600}, {"voltage": 12, "current": 100}), (rt.Ina260, {1: 65536 - 800, 2: 4000}, {"voltage": 5, "current": -1000}),
                                 (rt.Ina3221, {1: 8000, 2: 12000, 3: 65536 - 2000, 4: 5000}, {"voltage": 12, "current": 400, "voltage2": 5, "current2": -100, "voltage3": 0, "current3": 0}),
                                 (rt.Ina228, {4: (4800 << 4).to_bytes(3, "big"), 5: (61440 << 4).to_bytes(3, "big"), 0x3F: 0x2281}, {"voltage": 12, "current": 100}),
                                 (rt.Ina228, {4: 300, 5: 3840, 0x3F: 0x2381}, {"voltage": 12, "current": 100}), (rt.Max1704x, {2: 0xBB80, 4: 0x5080, 0x0C: 0x971C}, {"voltage": 3.75, "battery": 80.5})):
            self.near(self.on(cls, Words(words), 0x40).read(), want, .001)
        with self.assertRaises(OSError):                             # no battery is not an empty battery
            self.on(rt.Max1704x, Words({0x0C: 0x971C})).read()

    def test_angle(self):
        self.assertEqual(self.on(rt.As5600, Chip({0x0B: b"\x20\x04\0"}), 0x36).read(), {"angle": 90})
        self.assertEqual(self.on(rt.As5600, Chip({0x0B: b"\x10\x04\0"}), 0x36).read(), {}, "no magnet above it")
        for status in (0x27, 0x17, 0x37, 0x20, 0x10):
            self.assertEqual(self.found(0x36, Chip({0x0B: bytes([status, 4, 0, 4, 0]), 0x1B: b"\x06"})), "as5600")

    def test_an_old_veml7700(self):
        chip = Words({0: 1, 4: 5}, "little")
        self.assertEqual((self.found(0x10, chip), chip.words[1]), ("veml7700", 0), "known by a number that it keeps, which is taken away again")
        for fixed in ((), (1, 2)):
            self.assertIsNone(self.found(0x10, Chip(fixed=fixed)))


class Inputs(Chips):
    """The analog inputs of DFRobot's hat."""
    HAT = {1: b"\xDF\x10", 0x0F: b"\x08\0\x0F\xFF"}

    def setUp(self):
        super().setUp()
        for name, value in (("_devices", {}), ("_cache", {}), ("_inventory", None), ("scan_i2c", lambda: rt.scan_bus(1)), ("_profile", {"robot": None, "problem": ""})):
            p = mock.patch.object(rt, name, value)
            p.start()
            self.addCleanup(p.stop)

    def look(self, **chips):
        CHIPS.clear()
        CHIPS.update({int(k[1:], 16): c for k, c in chips.items()})
        return rt.inventory(hint={"serial": []})

    def test_the_hat(self):
        hat = Chip(self.HAT)
        l = [a for a in self.look(_10=hat, _48=Chip(answers={b"\2": b"\x80\0", b"\3": b"\x7F\xFF", b"\0": hx("3390")}))["analog"] if a["id"].startswith("i2c:")]
        self.assertEqual([l[0], l[3]["id"], l[4]], [{"id": "i2c:1:0x10:0:dfr0566", "label": "expansion hat input A0"}, "i2c:1:0x10:3:dfr0566", {"id": "i2c:1:0x48:0", "label": "ADS1115 input A0"}])
        self.assertEqual([rt.analog(l[0]["id"]), rt.analog(l[1]["id"]), rt.analog(l[4]["id"])], [50.0, 100.0, 50.0])
        self.assertEqual([round(rt._volts(l[i]["id"]), 3) for i in (0, 1, 4)], [1.65, 3.3, 1.65])
        rt._profile["robot"] = {"sensors": [{"id": "s1", "kind": "slider", "name": "S", "at": l[0]["id"], "supply": 3.3}]}
        self.assertAlmostEqual(rt._read_own("own:s1"), 50, delta=.1)
        hat.regs[1] = 0
        self.assertIsNone(rt._read_own("own:s1"), "another answer is not zero volts")

    def test_the_profile_takes_it(self):
        sys.path.insert(0, str(ROOT))
        try:
            import blocks_api as api
        except ImportError:
            self.skipTest("aiohttp is missing")
        for at, ok in (("i2c:1:0x10:0:dfr0566", True), ("i2c:1:0x48:3", True), ("iio:0:2", True), ("i2c:1:0x10:4:dfr0566", False), ("i2c:1:0x10:0:mpu", False), ("i2c:1:0x10:0:dfr0566:x", False)):
            d = {"drive": {"kind": "none"}, "sensors": [{"id": "s1", "kind": "slider", "name": "Knob", "at": at}]}
            if ok:
                self.assertEqual(rt.check_profile(api.clean_robot(d))["sensors"][0]["at"], at)
            else:
                with self.assertRaises(api.Refused):
                    api.clean_robot(d)

    def test_one_for_hard_knocks_is_not_the_first_choice(self):
        inv = self.look(_18=Acts({0x0F: b"\x32", 0x28: le(0, 0, 328)}, mask=0x7F), _68=Chip({0x75: b"\x68"}))["sources"]
        self.assertEqual([s["id"] for s in inv["gforce"]], ["i2c:1:0x68:mpu", "i2c:1:0x18:lis331"])
        self.assertEqual([s["id"] for s in inv["tilt_fb"]], ["i2c:1:0x68:mpu"], "and it is not offered for tilt")
        self.assertIn("H3LIS", inv["gforce"][1]["label"])


class Everywhere(unittest.TestCase):
    def test_the_catalogue_knows_every_chip(self):
        names = {k for k in re.findall(r'\{ kind: "(\w+)", name: "[^"]+", no: "[^"]*", how: "(?:i2c|usb)"', (ROOT / "static/sensors.js").read_text(encoding="utf-8"))}
        self.assertEqual(set(rt.DRIVERS) - {"ds3231", "pca9685", "ssd1306"} - names, set())
        only_cable = {k for k in re.findall(r'\{ kind: "(\w+)", name: "[^"]+", no: "[^"]*", how: "usb"', (ROOT / "static/sensors.js").read_text(encoding="utf-8"))}
        self.assertEqual(names - set(rt.DRIVERS) - only_cable, set())

    def test_every_quantity_is_known_everywhere(self):
        for q in {q for d in rt.DRIVERS.values() for q in d.quantities} - {"color", "distance", "heading", "turn_rate", "latitude", "longitude", "satellites", "altitude", "gps_speed", *rt.GRAVITY, *rt.MAGNETIC}:
            self.assertIn(q, rt.QUANTITIES)
            for file, name in (("static/blocks.js", "LIMITS"), ("static/blocks.js", "FAKE_RANGE")):
                text = re.search(rf"^const {name} = \{{.*?\}};$", (ROOT / file).read_text(encoding="utf-8"), re.S | re.M)[0]
                self.assertRegex(text, rf"\b{q}: \[", (name, q))
        defs = (ROOT / "static/blocks_defs.js").read_text(encoding="utf-8")
        for q, (label, unit) in rt.QUANTITIES.items():
            if q != "color":
                self.assertIn(json.dumps([label, q, unit], ensure_ascii=False), defs)

    def test_practice(self):
        """Steady values, and what the user pretends."""
        code = "import blocks_runtime as rt, json; qs = ('voltage2', 'current2', 'voltage3', 'current3', 'uv', 'angle', 'light', 'battery'); a = [rt.sense(q) for q in qs]; rt._fake.update({q: 7 for q in qs}); print(json.dumps([a, [rt.sense(q) for q in qs]]))"
        out = subprocess.run([sys.executable, "-c", code, "--sim"], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[-1]
        usual, mine = json.loads(out)
        self.assertEqual((usual[:6], mine), ([5, 200, 3.3, 100, 3, 90], [7] * 8))


if __name__ == "__main__":
    unittest.main()

"""Tests for the sensors that think (HUSKYLENS, voice, gestures, cards ...), the scale, rain, GPS and the multiplexer: pretend chips and pretend serial ports.

Numbers marked (doc) stand in the documents or programs of the makers or in the tests of other drivers; the others are calculated by hand.
"""
import json
import os
import re
import struct
import tempfile
import threading
import time
import unittest
from unittest import mock

from tests.test_sensors import CHIPS, ROOT, Base, Bus, Chip, hx, rt


def until(what, seconds=3):
    """Waits for something the thread of a sensor will notice."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if what():
                return True
        except OSError:
            pass
        time.sleep(.005)
    return False


class Own(Chip):
    """A chip with a will of its own: take() gets what is written, give() answers. dead: nobody is there."""
    dead = False

    def __init__(self, regs=None):
        super().__init__(regs)
        self.took = []

    def xfer(self, write, read):
        if self.dead:
            raise OSError(121, "nobody")
        if write:
            self.took.append(write)
            self.take(write)
        return self.give(read)[:read] if read else b""

    def take(self, w):
        super().xfer(w, 0)

    def give(self, n):
        return bytes(self.regs.get(self.at + i, 0) for i in range(n))

    def set(self, reg, data):
        self.regs.update({reg + i: b for i, b in enumerate(data)})


class HuskyChip(Own):
    two, things = False, ((0x2A, (300, 200, 10, 20, 1)), (0x2A, (160, 120, 100, 100, 0)))

    def __init__(self):
        super().__init__()
        self.out, self.buf, self.got = b"", b"", []

    def say(self, cmd, data):
        b = b"\x55\xAA" + (bytes([cmd, 0, len(data)]) if self.two else bytes([0x11, len(data), cmd])) + data
        self.out += b + bytes([sum(b) & 255])

    def take(self, w):
        frames, self.buf = rt.husky_frames(self.buf + w, self.two)
        for f in frames:
            self.got.append(f)
            self.answer(*f)

    def answer(self, cmd, _data):
        if cmd == 0x20:
            self.say(0x29, struct.pack("<5H", len(self.things), 1, 5, 0, 0))
            for k, v in self.things:
                self.say(k, struct.pack("<5h", *v))
        else:
            self.say(0x2E, b"")

    def give(self, n):
        r, self.out = self.out[:n], self.out[n:]
        return r + b"\0" * (n - len(r))


class Husky2Chip(HuskyChip):
    two, head, things = True, 14, ((0x1C, (1, 0, 480, 120, 64, 48), b"cup"),)

    def answer(self, cmd, _data):
        if cmd == 1:
            self.say(0x1B, struct.pack("<BB4H", 0, 0, len(self.things), 0, 0, 0) + bytes(self.head - 10))
            for k, v, name in self.things:
                self.say(k, struct.pack("<BB4h", *v) + bytes(self.head - 10) + bytes([len(name)]) + name + b"\0")
        else:
            self.say(0x1A, b"\1\0\3\0" + bytes(self.head - 4))


class VoiceChip(Own):
    word = 0

    def give(self, n):
        w, self.word = (self.word, 0) if self.at == 2 else (0, self.word)
        return bytes([w]) + bytes(n - 1)


class PajChip(Own):
    """Two pages of registers, and asleep at first."""

    def __init__(self):
        super().__init__()
        self.fall_asleep()

    def fall_asleep(self):
        self.page, self.pages, self.asleep, self.hand = 0, [{0: 0x20, 1: 0x76}, {}], True, 0

    def take(self, w):
        if self.asleep:
            self.asleep = False
            raise OSError(121, "asleep")
        self.at = w[0]
        for i, v in enumerate(w[1:]):
            if w[0] + i == 0xEF:
                self.page = v
            else:
                self.pages[self.page][w[0] + i] = v

    def give(self, n):
        if self.asleep:
            self.asleep = False
            raise OSError(121, "asleep")
        if self.at == 0x43 and not self.page:
            bits, self.hand = self.hand, 0
            return bits.to_bytes(2, "little")
        return bytes(self.pages[self.page].get(self.at + i, 0) for i in range(n))


class FaceChip(Own):
    words = {6: 0x272, 10: 2, 11: 480, 12: 160, 14: 3}

    def take(self, w):
        self.last = w

    def give(self, n):
        if len(self.last) != 3 or rt._crc8_07(self.last[:2]) != self.last[2]:
            return b"\xFF" * n
        b = self.words.get(self.last[0] << 8 | self.last[1], 0).to_bytes(2, "big")
        return b + bytes([rt._crc8_07(b)])


class ScaleChip(Own):
    load, button, every, n = 6780606, 0, 1, 0                         # (doc) 2236 steps for each gram, too

    def take(self, w):
        self.last = w

    def give(self, n):
        if self.last == b"\x66":
            self.n += 1
            return bytes([0x12 if self.n % self.every == 0 else 0]) + (self.load ^ 0x800000).to_bytes(3, "big")
        if self.last == b"\x67":
            return struct.pack(">f", 2236.0)
        if self.last == b"\x69":
            b, self.button = self.button, 0
            return bytes([b])
        return bytes(n)


class StormChip(Own):
    def __init__(self):
        super().__init__()
        self.preset()
        self.asked = 0

    def preset(self):
        self.set(0, hx("2422C2000000003F00"))

    def take(self, w):
        super().take(w)
        if w == b"\x3C\x96":
            self.preset()

    def give(self, n):
        r = super().give(n)
        if self.at == 3:
            self.asked = time.monotonic() if self.regs[3] else self.asked
            self.regs[3] = 0
        if self.at == 7 and time.monotonic() - self.asked < .002:    # (doc) it works out the distance first
            return b"\x3F"
        return r


class TouchChip(Own):
    def __init__(self):
        super().__init__()
        self.preset()

    def preset(self):
        self.regs = {0x5C: 0x10, 0x5D: 0x24}

    def take(self, w):
        super().take(w)
        if w == b"\x80\x63":
            self.preset()


class ColourChip(Own):
    """While something is near and it follows gestures, it measures no colour."""
    colour, near, swipe = (1000, 700, 150, 150), 0, ()

    def __init__(self):
        super().__init__({0x92: b"\xAB"})

    def give(self, n):
        busy = self.near and self.regs.get(0x80, 0) & 0x40
        if self.at == 0xAE:
            return bytes([len(self.swipe) or (4 if busy else 0)])
        if self.at == 0xFC:
            r, self.swipe = b"".join(self.swipe)[:n], ()
            return r or bytes([self.near] * n)
        return {0x93: b"\0" if busy else b"\3", 0x9C: bytes([self.near]), 0x94: struct.pack("<4H", *self.colour)}.get(self.at) or super().give(n)


def gps_registers(sides=b"NE", sats=9):
    """(doc) for the places of the numbers"""
    r = bytearray(hx("07EA0C1F091E0F280E0055F04E1711000FA045") + bytes([sats]) + hx("000C32000200 00000000 20"))
    r[12], r[18] = sides
    return bytes(r)


class RomChip(Own):
    """A memory chip: any byte after its number would be stored."""

    def __init__(self, data):
        super().__init__({0: data})

    def take(self, w):
        assert len(w) == 1, f"written into the memory: {w}"
        self.at = w[0]


class PortChip(Own):
    """A port expander switches its outputs with every byte."""

    def __init__(self, x):
        super().__init__()
        self.x = x

    def take(self, w):
        raise AssertionError(f"an output was switched: {w}")

    def give(self, n):
        return bytes([self.x]) * n


class VoltChip(Own):
    """MCP4725: two bytes and more change its voltage. (doc) it always answers with 0x80 set"""

    def take(self, w):
        assert len(w) == 1, f"the voltage was changed: {w}"

    def give(self, n):
        return (hx("C08000800000") * 9)[:n]


class Clever(Base):
    def setUp(self):
        super().setUp()
        stop = threading.Event()
        for name, value in (("stopping", stop), ("_devices", {}), ("_cache", {}), ("_scales", {}), ("_smart_silent", {}), ("_memory", {}), ("_scale_file", lambda: os.path.join(self.dir.name, "scale.json"))):
            p = mock.patch.object(rt, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

        def end():                                                   # the threads of these sensors must not talk to the chips of the next test
            stop.set()
            for t in threading.enumerate():
                if isinstance(getattr(getattr(t, "_target", None), "__self__", None), rt.Busy):
                    t.join(5)
        self.addCleanup(end)

    def on(self, cls, addr, chip):
        CHIPS[addr] = chip
        return cls(Bus(1, addr))

    def inv(self, **extras):
        p = mock.patch.object(rt, "inventory", lambda: {"extras": {k: [{"id": x, "label": "It"}] for k, x in extras.items()}, "sources": {}})
        p.start()
        self.addCleanup(p.stop)

    def now(self, d, q):
        return d.read()[q][0]


class WhichSmartChip(Clever):
    def test_each_is_found(self):
        paj = PajChip()
        paj.asleep = False
        paj.page = 1                                                 # left on its other page
        for addr, chip, kind in ((0x32, HuskyChip(), "husky"), (0x64, VoiceChip(), "voice"), (0x73, PajChip(), "paj7620"), (0x73, paj, "paj7620"), (0x72, FaceChip(), "facegesture"),
                                 *((a, ScaleChip(), "weight") for a in range(0x64, 0x68)), *((a, StormChip(), "storm") for a in (1, 2, 3)), *((a, TouchChip(), "mpr121") for a in range(0x5A, 0x5E)),
                                 (0x5A, Chip({0x5C: b"\x10\x20"}), "mpr121"), *((0x39, Chip({0x92: bytes([n])}), "apds9960") for n in (0xAB, 0xA8, 0x9C, 0x9E)), (0x20, Chip(raw=gps_registers()), "gnss"),
                                 *((a, Chip({0: hx("01F63343")}), "rotary") for a in range(0x54, 0x58)), (0x57, Chip({4: hx("002000030000 0100")}), "heart"), (0x1D, Chip({0: hx("C0004373"), 0x0D: b"\x1A"}), "raingauge"),
                                 (0x5C, Chip(answers={b"\x5C": hx("1024"), b"\x5D": hx("1024")}), "bh1750")):
            self.assertEqual(self.found(addr, chip), kind, (hex(addr), kind))
            self.assertIn(kind, rt.DRIVERS)

    def test_nothing_is_written_into_other_parts(self):
        import random
        for data in (b"\xFF" * 256, bytes(256), bytes(range(256)), random.Random(1).randbytes(256)):
            for addr in range(0x50, 0x58):
                if addr not in (0x52, 0x53):                         # there the ENS160 and the ADXL345 are only read, like before
                    self.assertIsNone(self.found(addr, RomChip(data)))
        for x in range(256):
            for addr in range(0x20, 0x28):
                if addr != 0x23:                                     # taken for a BH1750, like before
                    self.assertIsNone(self.found(addr, PortChip(x)))
        for addr in range(0x60, 0x68):
            if addr != 0x62:                                         # the question for the SCD4x, like before
                self.assertIsNone(self.found(addr, VoltChip()))
        self.assertNotIn(0x50, rt.I2C_ADDRS)
        self.assertNotIn(0x24, rt.I2C_ADDRS)

    def test_the_gps_is_found_again(self):
        """It goes on where the last question ended."""
        class Gps(Own):
            def give(self, n):
                r = super().give(n)
                self.at += n
                return r
        chip = Gps({0: gps_registers()})
        self.assertEqual([self.found(0x20, chip) for _ in range(3)], ["gnss"] * 3)
        self.assertTrue(all(w == b"\0" for w in chip.took))

    def test_looking_changes_no_register(self):
        for addr, chip in ((0x57, Chip({4: hx("0020000300000100")})), (0x54, Chip({0: hx("01F63343")})), (0x1D, Chip({0: hx("C0004373")})), (0x1D, Chip({0: b"\xE5"})), (0x39, Chip({0x92: b"\xAB"})),
                           (0x5A, Chip({0x20: b"\x81\x12"})), (0x20, Chip(raw=gps_registers())), (0x5C, Chip(raw=b"\1\2")), (0x76, Chip({0xD0: b"\x60"})), (0x2, StormChip())):
            self.found(addr, chip)
            self.assertEqual([x for x in chip.log if x[1]], [], hex(addr))

    def test_everything_has_its_place(self):
        """In the list of the app, for the search, and in the blocks."""
        with open(os.path.join(ROOT, "static", "sensors.js"), encoding="utf-8") as f:
            listed = set(re.findall(r'kind: "(\w+)", name: "[^"]+", no: "[^"]*", how: "(?:i2c|usb)"', f.read()))
        self.assertEqual({k for k in rt.DRIVERS if k not in listed} - {"pca9685", "ds3231", "ssd1306", "mlx90614"}, set())
        self.assertEqual(set(rt.EXTRAS) - set(rt.DRIVERS), set())
        self.assertEqual({w for l in rt.EXTRAS.values() for w in l}, set(rt.SMART))
        with open(os.path.join(ROOT, "static", "blocks.js"), encoding="utf-8") as f:
            words = f.read()
        for need in rt.SMART:
            self.assertRegex(words, rf'\["{need}", "an? ')
        with open(os.path.join(ROOT, "static", "blocks_defs.js"), encoding="utf-8") as f:
            defs = f.read()
        hears = "".join(re.findall(r'"([^"]*)"', re.search(r'\.\.\.\((".*?")\)\.split', defs, re.S)[1])).split("|")
        self.assertEqual(set(hears) | {"command 28"}, {w for n, w in rt.VOICE.items() if 22 <= n <= 142}, "the blocks offer the words the sensor knows")
        gestures = set(re.findall(r'\["([\w ]+)", "\1"\]', re.search(r"const GESTURES = .*", defs)[0]))
        self.assertEqual(gestures, set(rt.Paj7620.NAMES) | set(rt.FaceGesture.NAMES.values()))


class Mux(Clever):
    """Equal chips in the sockets of a multiplexer. Two of them must never hear the same question."""

    def setUp(self):
        super().setUp()
        self.sockets, self.open = [{} for _ in range(8)], [0]
        sockets, opened = self.sockets, self.open

        class Wires(Bus):
            def xfer(self, write=b"", read=0):
                if self.addr == 0x70:
                    if write:
                        opened[0] = write[-1]
                    return bytes(opened) * read
                there = [x[self.addr] for i, x in enumerate(sockets) if opened[0] >> i & 1 and self.addr in x] + ([CHIPS[self.addr]] if self.addr in CHIPS else [])
                if not there:
                    raise OSError(121, "nobody")
                assert len(there) == 1, "two at once"
                return there[0].xfer(bytes(write), read)
        p = mock.patch.object(rt, "I2cOpen", Wires)
        p.start()
        self.addCleanup(p.stop)

    def test_equal_sensors(self):
        a, b = (Chip({0: hx("01F63343"), 0x08: x}) for x in (b"\3\xFF", b"\0\0"))
        CHIPS[0x39] = ColourChip()
        self.sockets[0][0x54], self.sockets[3][0x54], self.sockets[5][0x76] = a, b, Chip({0xD0: b"\x60"})
        t = time.monotonic()
        got = rt.scan_bus(1)
        self.assertLess(time.monotonic() - t, 2)
        self.assertEqual([(x["bus"], x["addr"], x["kind"]) for x in got], [(1, 0x39, "apds9960"), (1101, 0x54, "rotary"), (1401, 0x54, "rotary"), (1601, 0x76, "bmx280")])
        self.assertTrue(got[2]["label"].endswith("(socket 3)"))
        self.assertEqual([rt._read_source("level", f"i2c:{bus}:0x54:rotary") for bus in (1101, 1401)], [100, 0])
        self.assertTrue(until(lambda: self.open == [0]), "all sockets are closed afterwards")

    def test_a_chip_inside_a_chip(self):
        """A motion sensor with a compass inside asks at two addresses."""
        self.sockets[2][0x68] = Chip({0x75: b"\x71", 0x3B: hx("0000000040000000000000000000")})
        self.sockets[2][0x0C] = Chip({0: b"\x48", 0x10: hx("B08080"), 0x02: hx("01C8006400F5FE10")})
        d = rt.device("mpu9250", 1301, 0x68)
        self.assertAlmostEqual(rt._magnetic(d.read(), "t")["mag_x"], 15)

    @unittest.skipIf(os.name == "nt", "the robot's side")
    def test_two_programs(self):
        """The app may look for sensors while a program reads them: also another process has to wait for its turn."""
        import fcntl
        with open(os.path.join(self.dir.name, "bus"), "w") as mine, open(os.path.join(self.dir.name, "bus")) as other:
            with rt._one_socket(type("D", (), {"fd": mine.fileno()})), self.assertRaises(OSError):
                fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_what_is_no_multiplexer(self):
        for chip in (Chip({0: hx("1104E2E4E800000000")}), Chip({0xD0: b"\x60"}), FaceChip(), PajChip()):
            with mock.patch.object(rt, "I2cOpen", Bus):
                CHIPS[0x70] = chip
                self.assertFalse(rt._mux_at(1, 0x70) or rt._mux_at(1, 0x70))


class Husky(Clever):
    def test_frames(self):
        """(doc) all of them"""
        self.assertEqual(rt.husky_frames(b"\0\x55" + hx("55AA110A2A2C01C8000A001400010058") + hx("55AA11002E3E") + b"\x55"), ([(0x2A, hx("2C01C8000A0014000100")), (0x2E, b"")], b"\x55"))
        self.assertEqual(rt.husky_frames(hx("55AA110A29010001000500000000004A"))[0], [(0x29, hx("01000100050000000000"))])
        self.assertEqual(rt.husky_frames(hx("55AA110A2901000100050000000000 4B"))[0], [], "a wrong sum")
        for cls, algo, cmd, data, want in ((rt.Husky, None, 0x2C, b"", "55AA11002C3C"), (rt.Husky, None, 0x2D, b"\1\0", "55AA11022D010040"), (rt.Husky, None, 0x36, b"\1\0", "55AA110236010049"),
                                           (rt.Husky2, None, 0, b"\1" + bytes(13), "55AA00000E01" + "00" * 13 + "0E")):
            d = cls.__new__(cls)
            d.d, d.algo = Own(), algo
            d.d.xfer = lambda write=b"", read=0, d=d: d.d.took.append(write) or b"\0" * read
            with self.assertRaises(OSError):
                d.ask(cmd, data, seconds=.01)
            self.assertEqual(b"".join(d.d.took), hx(want))

    def test_what_it_sees(self):
        chip = HuskyChip()
        d = self.on(rt.Husky, 0x32, chip)
        first, second = d.read()["things"]
        self.near(first, {"id": 1, "x": 87.5, "y": -66.67, "size": .26})          # a small one that it has learned comes before a big one
        self.assertEqual(second["id"], 0)
        chip.things = ((0x2B, (160, 240, 80, 160, 1)),)                # a line that goes to the left
        self.assertTrue(until(lambda: "turn" in d.read()["things"][0]))
        self.near(d.read()["things"][0], {"turn": 45, "x": -50})
        chip.things = ()
        self.assertTrue(until(lambda: d.read()["things"] == []))

    def test_the_blocks(self):
        chip = CHIPS[0x32] = HuskyChip()
        self.inv(husky="i2c:1:0x32:husky")
        self.assertEqual([rt.husky_sees(1), rt.husky_sees("0"), rt.husky_sees(7), rt.husky_count(), rt.husky_where("x"), rt.husky_where("id"), rt.husky_where("turn")], [True, True, False, 2, 87.5, 1, None])
        rt.husky_look("tags")
        self.assertIn((0x2D, b"\5\0"), chip.got)
        rt.husky_learn(3)
        self.assertIn((0x36, b"\3\0"), chip.got)
        chip.dead = True
        d = rt.device("husky", 1, 0x32)
        self.assertTrue(until(lambda: rt._read_source("things", "i2c:1:0x32:husky") is None and rt._cache["i2c:1:0x32:husky"][1] == {}))
        chip.got.clear()
        self.assertFalse(rt.husky_sees(1))
        rt._smart_silent["i2c:1:0x32:husky"] -= 6
        with self.assertRaises(rt.BlockError):                       # a camera without power is not "it sees nothing"
            rt.husky_sees(1)
        chip.dead = False
        self.assertTrue(until(lambda: d.read()["things"]))
        self.assertIn((0x2D, b"\5\0"), chip.got, "it is told again what to look for")
        time.sleep(.05)
        self.assertTrue(rt.husky_sees(1))

    def test_the_second_one(self):
        for head in (14, 10):                                        # (doc) before and since version 1.4.2
            chip = Husky2Chip()
            chip.head = head
            d = self.on(rt.Husky2, 0x32, chip)
            self.near(d.read()["things"][0], {"id": 1, "x": 50, "y": 50, "size": 1})
            chip.things = ((0x1D, (0, 0, 160, 120, -30, 200), b""),)
            self.assertTrue(until(lambda: "turn" in d.read()["things"][0]))
            self.near(d.read()["things"][0], {"turn": 30, "x": -50, "y": 50, "size": 0})
            d.choose("lines")
            self.assertTrue(until(lambda: d.ok))
            self.assertIn((0x0A, b"\x0C" + bytes(13)), chip.got)


class Hearing(Clever):
    def test_frames(self):
        self.assertEqual(rt.voice_frames(b"\0\xF4" + hx("F4F50100A09105174D01FB") + b"\xF4"), ([(0xA0, 0x91, b"\x17")], b"\xF4"))
        self.assertEqual(rt.voice_frames(hx("F4F50100A09105174E01FB"))[0], [])
        self.assertEqual((rt.VOICE[23], rt.VOICE[103], rt.VOICE[142], rt.VOICE[7]), ("retreat", "turn on the light", "close the door", "own command 3"))
        self.assertEqual(rt._known_by_its_words(hx("F4F50100A09105174D01FB"), 9600), {"kind": "smart", "model": "voice", "baud": 9600})

    def test_the_blocks(self):
        chip = CHIPS[0x64] = VoiceChip()
        self.inv(voice="i2c:1:0x64:voice")
        self.assertEqual((rt.heard("turn on the light"), rt.last_heard()), (False, None))
        chip.word = 103
        self.assertTrue(until(lambda: rt.heard("Turn on the light")))
        self.assertFalse(rt.heard("turn off the light"))
        self.assertTrue(until(lambda: not rt.heard("turn on the light")), "said once is done once")
        self.assertEqual(rt.last_heard(), "turn on the light")


class Hands(Clever):
    def test_paj(self):
        chip = CHIPS[0x73] = PajChip()
        self.inv(gesture="i2c:1:0x73:paj7620")
        self.assertFalse(rt.gesture_made("left"))
        self.assertEqual((chip.page, chip.pages[1][0x7E], chip.pages[0][0x41], chip.pages[0][0xEE]), (0, 1, 0xFF, 7))      # (doc) three of its 219 settings
        chip.hand = 2
        time.sleep(.12)
        chip.hand = 16                                               # near first looks like left
        self.assertTrue(until(lambda: rt.gesture_made("forward")))
        self.assertTrue(until(lambda: not rt.gesture_made("forward"), .5), "soon over, so that the same gesture counts again")
        chip.hand = 256
        self.assertTrue(until(lambda: rt.gesture_made("wave")))
        self.assertEqual(rt.last_gesture(), "wave")
        chip.fall_asleep()                                           # the power dipped
        self.assertTrue(until(lambda: chip.pages[0].get(0x69) == 0xC7))
        time.sleep(.2)
        chip.hand = 1
        self.assertTrue(until(lambda: rt.gesture_made("right")))

    def test_the_settings_are_complete(self):
        s, i, n = rt.Paj7620.SETUP, 0, 0
        while i < len(s):
            n, i = n + s[i + 1], i + 2 + s[i + 1]
        self.assertEqual((n, i), (219, len(s)))                      # (doc)

    def test_faces(self):
        CHIPS[0x72] = chip = FaceChip()
        src = "i2c:1:0x72:facegesture"
        with mock.patch.object(rt, "inventory", lambda: {"sources": {"people": [{"id": src}]}, "extras": {"gesture": [{"id": src, "label": "x"}]}}), mock.patch.object(rt, "_people_seen", {}):
            self.assertEqual((rt.sense("people"), rt.person_here(), rt.person("distance", 1)), (2, True, None))
            self.assertTrue(rt.gesture_made("stop"))
            chip.words = {**chip.words, 10: 0, 14: 0xFFFF}             # it has nothing to say yet: that is not "nobody"
            time.sleep(.3)
            self.assertEqual(rt.device("facegesture", 1, 0x72).vals["people"], 2)
            chip.words = {**chip.words, 14: 0}
            self.assertTrue(until(lambda: not rt.person_here()))
        self.assertEqual(rt._crc8_07(b"\0\6"), 0xC5)

    def test_colour_near_and_swipes(self):
        chip = ColourChip()
        d = self.on(rt.Apds9960, 0x39, chip)
        self.assertTrue(until(lambda: d.read().get("color") == "red"))
        for swipe, way in (((hx("0A0A0A0A"), hx("78285050"), hx("5A5A5050"), hx("28785050")), "up"), ((hx("50502878"), hx("50507828")), "right")):
            chip.swipe = swipe
            self.assertTrue(until(lambda: self.now(d, "hand") == way), way)  # noqa: B023
            self.assertTrue(until(lambda: self.now(d, "hand") is None))
        chip.near, chip.colour = 200, (1000, 150, 700, 150)           # a green thing stays there
        self.assertTrue(until(lambda: d.read()["color"] == "green"), "it goes on measuring")
        self.assertAlmostEqual(d.read()["level"], 78.4, delta=.1)
        chip.near = 0
        self.assertTrue(until(lambda: chip.regs[0x80] == 0x47), "gestures again")
        chip.regs[0x80] = 0
        self.assertTrue(until(lambda: chip.regs[0x80] == 0x47), "the power dipped")


class Body(Clever):
    def test_heart(self):
        chip = Own({4: hx("00200003 0000 0100"), 0x0C: hx("6201000000480001")})
        d = self.on(rt.Heart, 0x57, chip)
        self.assertEqual((d.read(), chip.regs[0x21]), ({"heart": 72, "spo2": 98}, 1))
        chip.set(0x0C, bytes(8))
        self.assertEqual(d.read(), {"heart": None, "spo2": None}, "no finger")
        chip.regs[0x21] = 0
        d.good -= 30
        d.read()
        self.assertEqual(chip.regs[0x21], 1, "it lost its power")
        chip = Own({4: hx("00200003 0000 0201"), 0x0C: hx("6201000000480001"), 0x22: b"\3"})
        d = self.on(rt.Heart, 0x57, chip)
        self.assertEqual(d.read()["heart"], 72)
        chip.regs[0x22] = 4
        self.assertIsNone(d.read()["heart"], "a bad signal")

    def scale(self):
        d = rt.device("weight", 1, 0x64)
        d.where = "1:0x64"
        return d

    def test_weight(self):
        chip = CHIPS[0x64] = ScaleChip()
        d = self.scale()
        self.assertIn(hx("720064"), chip.took)
        self.assertEqual((d.read()["weight"], d.k), (0, 2236))
        chip.load = 7004206
        self.assertTrue(until(lambda: abs(d.read()["weight"] - 100) < .01))
        chip.every = 2                                               # asked faster than it measures
        time.sleep(.4)
        self.assertAlmostEqual(d.read()["weight"], 100, delta=.01)
        chip.every, chip.dead = 1, True
        time.sleep(2.3)
        with self.assertRaises(OSError):
            d.read()
        chip.dead = False
        self.assertTrue(until(lambda: abs(d.read()["weight"] - 100) < .01), "the zero stays after a loose wire")

    def test_the_scale_is_remembered(self):
        chip = CHIPS[0x64] = ScaleChip()
        with mock.patch.object(rt, "inventory", lambda: {"sources": {"weight": [{"id": "i2c:1:0x64:weight"}]}}), mock.patch.object(rt, "note"):
            self.scale()
            chip.load += 50000
            rt.empty_scale()
            self.assertEqual(rt.sense("weight"), 0)
            with self.assertRaises(rt.BlockError):                   # nothing was put on it
                rt.calibrate_scale(50)
            chip.load += 100000
            rt.calibrate_scale("50")
            self.assertEqual(rt.sense("weight"), 50)
            with open(rt._scale_file()) as f:
                self.assertEqual(json.load(f), {"1:0x64": [6830606, 2000]})
            chip.button = 1                                          # the button on its board
            self.assertTrue(until(lambda: abs(rt.device("weight", 1, 0x64).read()["weight"]) < .01))
            with open(rt._scale_file()) as f:
                self.assertEqual(json.load(f), {"1:0x64": [6930606, 2000]})
        rt._scales.clear()                                           # the next program
        bus = Bus(1, 0x64)
        bus.where = "1:0x64"
        chip.load += 20000
        self.assertAlmostEqual(rt.Weight(bus).read()["weight"], 10, delta=.01)

    def test_a_damaged_file_does_no_harm(self):
        for x in ("nonsense", "[]", '{"1:0x64": 5}', '{"1:0x64": [1, 0]}', '{"1:0x64": ["a", 1]}'):
            with open(rt._scale_file(), "w") as f:
                f.write(x)
            rt._scales.clear()
            self.assertIsNone(rt._known_scales().get("1:0x64"), x)


class Things(Clever):
    def test_knob(self):
        chip = CHIPS[0x54] = Own({0: hx("01F63343"), 0x0B: b"\x33"})
        self.inv(knob="i2c:1:0x54:rotary")
        d = rt.device("rotary", 1, 0x54)
        chip.set(8, b"\3\xFF")
        self.assertTrue(until(lambda: d.read()["level"] == 100))
        chip.regs[0x0A] = 1
        self.assertTrue(until(rt.knob_pressed) and until(lambda: chip.regs[0x0A] == 0) and until(lambda: not rt.knob_pressed()))
        chip.set(8, hx("00000033"))                                  # (doc) as it is after it got power
        self.assertTrue(until(lambda: bytes(chip.regs[8 + i] for i in range(4)) == hx("03FF0032")), "it goes on where it was")

    def test_rain(self):
        chip, now = Own({0: hx("C0004373"), 0x0C: struct.pack("<2I", 5588, 27940)}), [1000.0]
        with mock.patch.object(rt.time, "monotonic", lambda: now[0]):
            d = self.on(rt.RainGauge, 0x1D, chip)

            def later(seconds, total):
                now[0] += seconds
                chip.set(0x10, struct.pack("<I", total))
                got = d.read()
                return round(got["rain"], 4), round(got["rain_hour"], 4)
            self.assertEqual([later(0, 27940), later(1800, 30734), later(1900, 30734), later(0, 0), later(1801, 0)],
                             [(2.794, .5588), (3.0734, .8382), (3.0734, .2794), (3.0734, .2794), (3.0734, 0)])

    def test_lightning(self):
        chip = CHIPS[3] = StormChip()
        self.inv(lightning="i2c:1:0x3:storm")
        self.assertEqual((rt.lightning(), rt.storm_distance(), chip.regs[8]), (False, None, 12))
        chip.regs[7] = 14
        chip.regs[3] = 4                                             # something electric nearby
        time.sleep(.6)
        self.assertFalse(rt.lightning())
        chip.regs[3] = 8
        self.assertTrue(until(rt.lightning))
        self.assertEqual(rt.storm_distance(), 14)
        chip.preset()
        self.assertTrue(until(lambda: chip.regs[8] == 12), "the power dipped")

    def test_touch(self):
        chip = CHIPS[0x5A] = TouchChip()
        src = "i2c:1:0x5a:mpr121"
        self.inv(touchpad=src)
        self.assertFalse(rt.pad_touched(4))
        chip.set(0, hx("1008"))
        time.sleep(.05)
        self.assertEqual([n for n in range(-1, 14) if rt.pad_touched(n)], [4, 11])
        self.assertEqual((chip.regs[0x41], chip.regs[0x58]), (12, 6))
        chip.preset()
        time.sleep(.05)
        self.assertFalse(rt.pad_touched(4))
        self.assertEqual(chip.regs[0x5E], 0x8C, "it is set up again")

    def test_place(self):
        d = lambda *a: rt.Gnss.decode(gps_registers(*a))  # noqa: E731
        self.near(d(), {"latitude": 40.237, "longitude": 23.284, "altitude": 12.5, "gps_speed": 3.704, "satellites": 9}, 1e-6)
        self.assertEqual(d(b"NE", 0), {"satellites": 0}, "an old place is none")
        self.assertEqual(d(b"\0\0"), {"satellites": 9})
        for sides, signs in ((b"EN", (1, 1)), (b"WS", (-1, -1)), (b"WN", (1, -1)), (b"NW", (1, -1)), (b"SE", (-1, 1))):       # (doc) the real one has them the other way round
            got = d(sides)
            self.assertEqual((got["latitude"] > 0, got["longitude"] > 0), (signs[0] > 0, signs[1] > 0), sides)
        chip = CHIPS[0x20] = Own({0: gps_registers()})
        src = "i2c:1:0x20:gnss"
        self.assertAlmostEqual(rt._read_source("latitude", src), 40.237)
        self.assertEqual(chip.at, 0, "the app will find it again by listening")
        chip.regs[30] = 0
        rt._cache.clear()
        self.assertIsNone(rt._read_source("latitude", src))
        chip.regs[30], chip.regs[0x22] = 0x20, 0
        rt._cache.clear()
        rt._read_source("latitude", src)
        self.assertEqual(chip.regs[0x22], 7, "it is set up again")


def husky_port(cls):
    chip = cls()

    def answer(x):
        chip.take(x)
        r, chip.out = chip.out, b""
        return r
    return answer


def modbus_port(unit, fn, regs):
    def answer(x):
        if len(x) >= 8 and x[0] == unit and rt.modbus_crc(x[:-2]) == x[-2:]:
            if x[1] == fn:
                r, n = struct.unpack(">HH", x[2:6])
                a = bytes([unit, fn, 2 * n]) + b"".join(regs.get(r + i, 0).to_bytes(2, "big") for i in range(n))
                return a + rt.modbus_crc(a)
            return x if x[1] == 6 else x[:6] + rt.modbus_crc(x[:6])
        return b""
    return answer


def voice_port(x):
    body = hx("A2AA0000")
    return hx("F4F50100") + body + sum(body).to_bytes(2, "little") + b"\xFB" if rt.voice_frames(x)[0] else b""


def card_port(card):
    says = {0x14: hx("15"), 0x02: hx("0332010607"), 0x32: hx("33")}

    def answer(x):
        out = b""
        for i in range(len(x)):
            if x[i:i + 3] == b"\0\0\xFF" and x[i + 3:i + 4] not in (b"", b"\0") and x[i + 5:i + 6] == b"\xD4":
                b = b"\xD5" + says.get(x[i + 6], b"\x4B" + (hx("0101000408") + bytes([len(card[0])]) + card[0] if card[0] else b"\0"))
                out += hx("0000FF00FF00") + b"\0\0\xFF" + bytes([len(b), -len(b) & 255]) + b + bytes([-sum(b) & 255, 0])
        return out
    return answer


@unittest.skipIf(os.name == "nt", "the robot's side")
class SerialSide(Clever):
    def port(self, answer):
        import pty
        import tty
        m, s = pty.openpty()
        tty.setraw(m), tty.setraw(s)
        self.heard, name, quit_ = [], os.ttyname(s), threading.Event()

        def run():
            os.set_blocking(m, False)
            while not quit_.wait(.002):
                try:
                    self.heard.append(os.read(m, 999))
                    os.write(m, answer(self.heard[-1]))
                except OSError:
                    continue
        t = threading.Thread(target=run, daemon=True)
        t.start()
        self.addCleanup(lambda: (quit_.set(), t.join(2), os.close(m), os.close(s)))
        return name

    def ask(self, name):
        fd = rt.open_serial(name, 9600)
        t = time.monotonic()
        try:
            return rt.identify_plug(fd), time.monotonic() - t
        finally:
            os.close(fd)

    def test_sums(self):
        self.assertEqual(rt.modbus_crc(hx("01030000000A")), hx("C5CD"))                       # (doc)
        self.assertEqual((rt.pn_frame(0x14, hx("011401")), rt.pn_frame(2)), (hx("0000FF05FBD4140114010200"), hx("0000FF02FED4022A00")))      # (doc) both
        self.assertEqual(rt.pn_answers(hx("0000FF00FF00") + hx("0000FF02FED5151600") + b"\0"), ([hx("D515")], b"\0"))

    def test_each_is_found_and_works(self):
        gps = gps_registers()
        for kind, answer, q, want in (
                ("husky", husky_port(HuskyChip), "things", None), ("husky2", husky_port(Husky2Chip), "things", None), ("voice", voice_port, "heard", (None, -1e9, None)),
                ("nfc", card_port([b""]), "card", (None, -1e9, None)), ("gnss", lambda x: gps[x[0]:x[0] + x[1]] if len(x) == 2 and x[0] < 0x80 else b"", "satellites", 9),
                ("facegesture", modbus_port(0x72, 4, {0: 0x272, 4: 2, 8: 1}), "people", 2), ("heart", modbus_port(0x20, 3, {2: 0x20, 3: 3, 5: 0x100, 6: 0x6201, 8: 0x48}), "heart", 72),
                ("raingauge", modbus_port(0xC0, 4, {0: 0xC0, 1: 0x7343, 6: 5588, 8: 27940}), "rain", 2.794)):
            name = self.port(answer)
            (got, baud), seconds = self.ask(name)
            self.assertEqual(got, kind)
            self.assertLess(seconds, 2)
            x = rt._read_source(q, f"plug:{kind}:{baud}:{name}")
            self.assertEqual(x if want is not None else x[0]["id"], 1 if want is None else want, kind)

    def test_a_silent_port_does_not_take_long(self):
        got, seconds = self.ask(self.port(lambda x: b""))
        self.assertIsNone(got)
        self.assertLess(seconds, 2.05)

    def test_in_the_inventory(self):
        for kind, need, q in (("husky2", "husky", None), ("facegesture", "gesture", "people"), ("heart", None, "spo2")):
            with mock.patch.object(rt, "sniff_serial", lambda p: {"kind": "smart", "model": kind, "baud": 9600}), mock.patch.object(rt, "scan_i2c", lambda: []), mock.patch.object(rt, "_inventory", None), \
                    mock.patch.object(rt, "find_pins", lambda: {}):  # noqa: B023
                inv = rt.inventory({"serial": [{"path": "/dev/a:b"}]})
            src = f"plug:{kind}:9600:/dev/a:b"
            if need:
                self.assertEqual([x["id"] for x in inv["extras"][need]], [src])
            if q:
                self.assertEqual([x["id"] for x in inv["sources"][q]], [src])
            with mock.patch.object(rt, "device", lambda *a: a):
                self.assertEqual(rt._device_of(src), (kind, "/dev/a:b", 9600))

    def test_only_a_quiet_port_is_asked(self):
        name = self.port(lambda x: b"")
        asked, talk = [], [b"hello\r\n"]
        with mock.patch.object(rt, "identify_plug", lambda fd, face: asked.append(1)), mock.patch.object(rt, "_listen", lambda *a: talk[0]), mock.patch.object(rt, "_hear", lambda *a: time.sleep(.01) or talk[0]):
            rt.sniff_serial(name, .05)
            self.assertEqual(asked, [])
            talk[0] = b""
            rt.sniff_serial(name, .05)
            self.assertEqual(asked, [1])

    def test_cards(self):
        card = [b""]
        name = self.port(card_port(card))
        self.inv(card=f"plug:nfc:115200:{name}")
        self.assertEqual((rt.card_shown(), rt.card_number()), (False, None))
        card[0] = hx("04A1B2C3D4E5F6")
        self.assertTrue(until(rt.card_shown))
        card[0] = b""
        self.assertTrue(until(lambda: not rt.card_shown()))
        self.assertEqual(rt.card_number(), "04A1B2C3D4E5F6", "it is still known")

    def test_pulled_out_and_put_in_again(self):
        name = self.port(husky_port(HuskyChip))
        d = rt.device("husky", name, 9600)
        real, there = rt.open_serial, [False]

        def open_(path, baud=115200):
            if not there[0]:
                raise OSError(2, "gone")
            return real(path, baud)
        with mock.patch.object(rt, "open_serial", open_):
            d.d.close()
            time.sleep(1.1)
            with self.assertRaises(OSError):
                d.read()
            there[0] = True
            self.assertTrue(until(lambda: d.read()["things"]))


class Practice(Clever):
    """Without hardware: usual values, and what the user pretends."""

    def test_everything_can_be_pretended(self):
        with mock.patch.object(rt, "SIM", True), mock.patch.object(rt, "_fake", {}), mock.patch.object(rt, "_faked", {}), mock.patch.object(rt, "note"):
            press = lambda k, x: rt._command({"fake": k, "value": x})  # noqa: E731
            self.assertEqual([rt.sense(q) for q in ("heart", "spo2", "weight", "rain", "rain_hour")], [70, 98, 100, 2.5, .5])
            press("weight", 250)
            rt.empty_scale()
            self.assertEqual(rt.sense("weight"), 0)
            press("weight", 300)
            self.assertEqual(rt.sense("weight"), 50)
            rt.calibrate_scale(20), rt.husky_look("faces"), rt.husky_learn(1)
            self.assertEqual((rt.gesture_made("left"), rt.last_gesture(), rt.heard("retreat"), rt.last_heard(), rt.card_shown(), rt.card_number(), rt.lightning(), rt.knob_pressed(), rt.pad_touched(3)),
                             (False, None, False, None, False, None, False, False, False))
            for k, x, look, last in (("hand", "left", lambda: rt.gesture_made("left"), rt.last_gesture), ("heard", "retreat", lambda: rt.heard("retreat"), rt.last_heard), ("card", "04A1B2C3", rt.card_shown, rt.card_number),
                                     ("lightning", 1, rt.lightning, None), ("pressed", 1, rt.knob_pressed, None), ("pad 3", 1, lambda: rt.pad_touched(3), None)):
                press(k, x)
                self.assertTrue(look(), k)
                press(k, None)
                self.assertFalse(look(), k)
                if last:
                    self.assertEqual(last(), x)
            self.assertEqual((rt.husky_sees(2), rt.husky_count(), rt.husky_where("x"), rt.husky_where("id"), rt.storm_distance()), (False, 1, 30, 1, 12))
            press("husky 2", 1), press("husky x", -40.04)
            self.assertEqual((rt.husky_sees(2), rt.husky_sees(1), rt.husky_where("x"), rt.husky_where("id")), (True, False, -40.0, 2))

    def test_without_the_sensor_it_says_so(self):
        with mock.patch.object(rt, "inventory", lambda: {"extras": {}, "sources": {}}):
            for f in (rt.last_gesture, rt.last_heard, rt.husky_count, lambda: rt.husky_look("faces"), rt.card_shown, lambda: rt.pad_touched(1), rt.lightning, rt.knob_pressed, rt.empty_scale):
                with self.assertRaisesRegex(rt.BlockError, "connected"):
                    f()


if __name__ == "__main__":
    unittest.main()

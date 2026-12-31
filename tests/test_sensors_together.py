"""Tests for what happens where many sensors meet: looking must not switch or disturb anything, a dead sensor is never a free way, and what is old is not shown as new.
Every test stands for a mistake that was found by trying.
"""
import csv
import os
import struct
import tempfile
import threading
import time
import unittest
from unittest import mock

from tests import test_sensors_distance as far
from tests.test_sensors import CHIPS, Base, Bus, Chip, rt

hx = far.hx
WINDOWS = os.name == "nt"


class Relays:
    """PCF8574A: it has no registers, every byte goes to its outputs."""

    def __init__(self, state=0xFF):
        self.state, self.log = state, []

    def xfer(self, write, read):
        for b in write:
            self.state = b
            self.log.append(b)
        return bytes([self.state]) * read


class Display(Chip):
    """HT16K33: 16 bytes of picture; bytes from 0x20 on are orders."""


class Look(far.Wires):
    def test_relays_are_not_switched(self):
        for addr in (0x20, 0x38, 0x39):
            for state in (0xFF, 0xF0):
                chip = Relays(state)
                self.assertIn(self.found(addr, chip), (None, "aht20"))
                self.assertEqual(chip.log, [], hex(addr))
        self.assertEqual(self.found(0x39, Chip({0x92: b"\xAB"})), "apds9960", "a sensor that sleeps says 0")

    def test_displays_keep_their_picture(self):
        for addr in (0x70, 0x72, 0x74, 0x77):
            chip = Display({0: hx("3F 06 5B 4F 66 6D 7D 07 7F 6F 01 02 03 04 05 06")})
            before = dict(chip.regs)
            self.found(addr, chip)
            self.assertEqual({k: v for k, v in chip.regs.items() if k < 16}, before, hex(addr))

    def test_a_laser_is_not_given_another_address(self):
        chip = Chip({0: hx("0102 04D2 00 E8")})                          # SEN0590: 0x05 is its own address
        self.assertIsNone(self.found(0x74, chip))
        self.assertEqual((chip.log, chip.regs[5]), ([], 0xE8))

    def test_a_clock_beside_a_matrix(self):
        clock, matrix = Chip({0: hx("45592304311226")}), far.Matrix()
        CHIPS[0x32], CHIPS[0x33] = clock, matrix
        with mock.patch.object(rt, "_buses", lambda: [1]):
            self.assertEqual(rt._find_named("matrix"), "i2c:1:0x33:matrix")
        self.assertEqual(clock.log, [])
        CHIPS[0x53] = Chip({0: b"\xE5"})                                 # an ADXL345 is no memory chip
        self.assertIn("matrix", [x["kind"] for x in rt.scan_bus(1)])

    def test_a_sonar_that_looks_like_something_else(self):
        for addr, light in ((0x73, 3), (0x70, 0x80)):
            CHIPS.clear()
            CHIPS[addr] = Chip({0: bytes([0x0A, light])})
            with mock.patch.object(rt, "_buses", lambda: [1]):
                self.assertEqual(rt._find_named("srf08"), f"i2c:1:0x{addr:02x}:srf08")

    def test_by_name_behind_a_multiplexer(self):
        sonar, mux = far.Sonar(), far.Switch()

        class Two(Bus):
            def xfer(self, write=b"", read=0):
                if self.addr == 0x71:
                    return mux.xfer(write, read)
                if self.addr == 0x70 and mux.now == 8:
                    return sonar.xfer(write, read)
                raise OSError(6, "nobody")
        with mock.patch.object(rt, "I2cOpen", Two):
            self.assertEqual(rt._find_named("maxsonar"), "i2c:2401:0x70:maxsonar")
        CHIPS[0x70] = mux
        with self.assertRaises(rt.BlockError):
            rt._find_named("maxsonar")
        self.assertEqual(mux.now, 0, "and nothing is measured with a multiplexer")

    def test_looking_while_a_program_has_a_socket_open(self):
        lock, mux, inside = threading.RLock(), far.Switch(), {n: Chip({0xC0: b"\xEE\xAA"}) for n in range(3)}
        busy, turns = threading.Event(), [0]

        class Shared(Bus):
            fd = None

            def xfer(self, write=b"", read=0):
                time.sleep(0.0002)                                       # the wires are slow, and others may get their turn
                with lock:
                    if self.addr == 0x70:
                        return mux.xfer(write, read)
                    there = [c for n, c in inside.items() if mux.now >> n & 1]
                    if self.addr != 0x29 or not there:
                        raise OSError(6, "nobody")
                    return there[0].xfer(bytes(write), read)

        def program():
            d = rt.MuxI2c(1101, 0x29)
            while not busy.wait(0.0005):
                d.xfer(b"\xC0", 1)
                turns[0] += 1
        with mock.patch.object(rt, "I2cOpen", Shared), mock.patch.object(rt, "I2C_ADDRS", [0x28, 0x29, 0x2A]):
            t = threading.Thread(target=program)
            t.start()
            try:
                for _ in range(15):
                    self.assertEqual([x["bus"] for x in rt.scan_bus(1) if x["kind"] == "vl53l0x"], [1101, 1201, 1301])
            finally:
                busy.set()
                t.join()
        self.assertGreater(turns[0], 5)

    def test_two_analog_modules_have_their_own_names(self):
        def names(*chips):
            with mock.patch.object(rt, "scan_i2c", lambda: [{"kind": "ads1115", "label": "ADS1115", **c} for c in chips]), mock.patch.object(rt, "_inventory", None), mock.patch.object(rt, "profile", lambda: None), \
                    mock.patch.object(rt, "find_pins", lambda: {}), mock.patch.object(rt.glob, "glob", lambda _p: []):
                return [x["label"] for x in rt.inventory({"serial": []})["analog"]]
        self.assertEqual(names({"bus": 1, "addr": 0x48})[0], "ADS1115 input A0")
        for two in ([{"bus": 1, "addr": 0x48}, {"bus": 1, "addr": 0x49}], [{"bus": 1101, "addr": 0x48, "label": "ADS1115 (socket 0)"}, {"bus": 1201, "addr": 0x48, "label": "ADS1115 (socket 1)"}], [{"bus": 1, "addr": 0x48}, {"bus": 2, "addr": 0x48}]):
            self.assertEqual(len(set(names(*two))), 8, two)


@unittest.skipIf(WINDOWS, "the robot's side")
class Boards(unittest.TestCase):
    """Somebody's own car may wait for letters at the port: "r" for right."""

    def hear(self, **how):
        a, b = os.openpty()
        self.addCleanup(os.close, a)
        self.addCleanup(os.close, b)
        got, end = [], threading.Event()

        def listen():
            import select
            while not end.is_set():
                if select.select([a], [], [], 0.02)[0]:
                    got.append(os.read(a, 4096))
        t = threading.Thread(target=listen, daemon=True)
        t.start()
        self.assertEqual(rt.sniff_serial(os.ttyname(b), 0.05, **how)["kind"], "serial")
        time.sleep(0.05)
        end.set()
        t.join()
        return b"".join(got)

    def test_a_board_hears_no_orders(self):
        heard = {}
        with mock.patch.object(rt, "_listen", lambda *a: b""):
            ts = [threading.Thread(target=lambda k=k, how=how: heard.update({k: self.hear(**how)})) for k, how in (("board", {"board": True}), ("any", {}), ("face", {"face": True}))]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual(heard["board"].replace(b"\xA5\x50", b"").strip(), b"", heard["board"])
        self.assertNotIn(b"r", heard["any"])
        self.assertIn(b"\x72\x04", heard["face"], "asked for when somebody adds a sensor")


class Dead(far.Wires):
    """What does not answer is never a free way, and never the value from before."""

    def test_the_long_laser_says_why(self):
        d = rt.Vl53l1x.__new__(rt.Vl53l1x)
        say = lambda state: d.result(bytes([state]) + bytes(12) + hx("0BB8") + bytes(4))  # noqa: E731
        for state in (4, 5, 7):
            self.assertEqual(say(state), {"distance": None})
        for state in (8, 9, 19):
            self.assertEqual(say(state), {"distance": 300})
        for state in (1, 2, 3, 6, 18):
            self.fails(lambda s=state: say(s))

    def test_infrared_without_a_signal(self):
        volts = [0.0]
        robot = rt.check_profile({"drive": {"kind": "none"}, "sensors": [{"id": "s1", "kind": "sharp80", "name": "Eye", "at": "i2c:1:0x48:0", "divide": 1}]})
        with mock.patch.object(rt, "profile", lambda: robot), mock.patch.object(rt, "_volts", lambda _at: volts[0]), mock.patch.object(rt, "_own_ok", {}):
            rt._read_source("distance", "own:s1")
            self.assertEqual(rt._answered("own:s1"), -1e9)
            volts[0] = 0.4
            rt._read_source("distance", "own:s1")
            self.assertGreater(rt._answered("own:s1"), 0)

    def test_the_brake_need_not_wait_for_a_slow_start(self):
        ready, go = object(), threading.Event()

        def slow():
            with rt._dev_lock:
                go.set()
                time.sleep(0.5)
        with mock.patch.object(rt, "_serial", {"/dev/x": ready}), mock.patch.object(rt, "_radars", {"radar:x": ready}), mock.patch.object(rt, "_named", {"own:s1": "i2c:1:0x74:sen0590"}), \
                mock.patch.object(rt, "_own_sensor", lambda _s: {"kind": "sen0590"}):
            t = threading.Thread(target=slow)
            t.start()
            go.wait()
            began = time.monotonic()
            self.assertIs(rt.serial_port("/dev/x"), ready)
            self.assertIs(rt._radar_of("radar:x"), ready)
            self.assertEqual(rt._named_source("own:s1"), "i2c:1:0x74:sen0590")
            self.assertLess(time.monotonic() - began, 0.2)
            t.join()

    def feel(self, distance, answered):
        source = "i2c:1:0x70:srf"
        inv = {"sources": {"distance": [{"id": source}], "temperature": [{"id": "t"}]}, "lidars": []}
        with mock.patch.object(rt, "SIM", False), mock.patch.object(rt, "inventory", lambda: inv), mock.patch.object(rt, "_silent", {}), \
                mock.patch.object(rt, "_read_source", lambda q, s: distance if s == source else 21.0), mock.patch.object(rt, "_answered", lambda s: answered):
            return rt._feel_now()

    def test_learning_by_showing(self):
        self.assertEqual(self.feel(None, time.monotonic()), {"distance": 400.0, "temperature": 21.0}, "nothing in range")
        self.assertEqual(self.feel(None, -1e9), {"temperature": 21.0}, "it does not answer")
        free, wall = {"distance": [400.0, 1.0], "temperature": [21.0, 0.1]}, {"distance": [30.0, 1.0], "temperature": [21.03, 0.1]}
        self.assertLess(rt._unlike(free, {"distance": 398.0, "temperature": 21.0}, [free, wall]), 4)
        self.assertEqual(rt._unlike(free, {"temperature": 21.0}, [free, wall]), rt.math.inf, "what told them apart is missing: nothing I know")

    def test_one_silent_sensor_does_not_hold_up_the_others(self):
        asked = []

        def read(q, s):
            asked.append(s)
            if s == "scale":
                raise rt.BlockError("no answer")
            return 20.0
        inv = {"sources": {"temperature": [{"id": "t"}], "weight": [{"id": "scale"}]}, "lidars": []}
        with mock.patch.object(rt, "SIM", False), mock.patch.object(rt, "inventory", lambda: inv), mock.patch.object(rt, "_silent", {}), mock.patch.object(rt, "_read_source", read):
            for _ in range(3):
                self.assertEqual(rt._feel_now(), {"temperature": 20.0})
        self.assertEqual(asked.count("scale"), 1, "not again and again")

    def test_a_knock_sensor_is_no_motion_sensor(self):
        inv = {"sources": {"gforce": [{"id": "x"}]}, "lidars": []}
        with mock.patch.object(rt, "SIM", False), mock.patch.object(rt, "inventory", lambda: inv), mock.patch.object(rt, "_silent", {}), mock.patch.object(rt, "_read_source", lambda q, s: 1.0), \
                mock.patch.object(rt, "_movement", mock.Mock(side_effect=AssertionError("asked"))):
            self.assertNotIn("moving", rt._feel_now())
            with self.assertRaisesRegex(rt.BlockError, "No motion sensor"):
                rt._source("grav_x")

    def test_the_laser_scanner_comes_before_the_weak_eyes(self):
        chips = [{"bus": 1, "addr": 0x29, "kind": "vl6180x", "label": "VL6180X"}]
        with mock.patch.object(rt, "scan_i2c", lambda: chips), mock.patch.object(rt, "sniff_serial", lambda p: {"kind": "lidar", "model": "rplidar", "baud": 115200}), mock.patch.object(rt, "_inventory", None), \
                mock.patch.object(rt, "profile", lambda: None), mock.patch.object(rt, "find_pins", lambda: {}), mock.patch.object(rt.glob, "glob", lambda _p: []):
            got = [x["id"] for x in rt.inventory({"serial": [{"path": "/dev/ttyUSB0"}]})["sources"]["distance"]]
        self.assertTrue(got[0].startswith("lidar:"), got)


class Lasting(unittest.TestCase):
    """ "... for 3 seconds" means: all the time, as far as somebody looked."""

    def test_after_a_pause_it_begins_again(self):
        t = [100.0]
        clock = type("T", (), {"monotonic": staticmethod(lambda: t[0]), "time": time.time, "sleep": time.sleep})
        with mock.patch.object(rt, "time", clock), mock.patch.object(rt, "_memory", {}):
            for _ in range(8):
                x = rt.lasting("k", True, 3)
                t[0] += 0.5
            self.assertTrue(x)
            t[0] += 20                                                   # nobody looked
            self.assertFalse(rt.lasting("k", True, 3))
            got = []
            for _ in range(8):                                           # "every 2 seconds: if ... for 10 seconds" works, too
                got.append(rt.lasting("slow", True, 10))
                t[0] += 2
            self.assertEqual(got, [False] * 5 + [True] * 3)


class Tables(unittest.TestCase):
    def test_a_value_called_time_is_kept(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rt, "data_dir", lambda: d), mock.patch.object(rt, "_tables", {"none": {"at": 0, "row": {}, "lines": 0}}), mock.patch.object(rt, "_told_file", set()), mock.patch.object(rt, "emit", lambda *a, **k: None):
            with open(os.path.join(d, "laps.csv"), "w", encoding="utf-8") as f:
                f.write("time,value\n2026-01-01 10:00:00,7\n")
            rt.save_data("laps", 12.5, "time")
            two = [f"temperature, SHT3x temperature & humidity sensor (socket {n})" for n in (0, 1)]
            for i, name in enumerate(two):
                rt.save_data("rooms", 20 + i, name)
            rt._save_rows(True)
            with open(os.path.join(d, "laps.csv"), newline="", encoding="utf-8-sig") as f:
                self.assertEqual(list(csv.reader(f))[-1][-1], "12.5")
            with open(os.path.join(d, "rooms.csv"), newline="", encoding="utf-8-sig") as f:
                self.assertEqual([r[1:] for r in csv.reader(f)], [two, ["20", "21"]], "a column for each socket")


class Old(Base):
    @unittest.skipIf(WINDOWS, "the robot's side")
    def test_a_knock_that_is_long_over(self):
        r, w = os.pipe()
        self.addCleanup(os.close, r)
        self.addCleanup(os.close, w)
        s = rt._Switch.__new__(rt._Switch)
        s.fd, s.high, s.last, s.pulse = r, True, -1e9, True
        with mock.patch.object(rt, "_line_high", lambda _fd: False):
            os.write(w, struct.pack("QII", time.monotonic_ns() - 5 * 10 ** 9, 1, 0))
            self.assertFalse(s.on())
            os.write(w, struct.pack("QII", time.time_ns() - 10 ** 8, 1, 0))
            self.assertTrue(s.on())

    def test_two_motion_boards_have_their_own_halves(self):
        for addr, half in ((0x18, 0x68), (0x19, 0x69)):
            CHIPS[addr], CHIPS[half] = Chip({0: b"\x1E"}), Chip({0: b"\x0F"})
        for addr, half in ((0x18, 0x68), (0x19, 0x69)):
            d = rt.Bmi088.__new__(rt.Bmi088)
            d.d = Bus(1, addr)
            try:
                d.start()
            except OSError:
                pass
            for c in CHIPS.values():
                c.log.clear()
            asked = []
            real = Bus.xfer
            with mock.patch.object(Bus, "xfer", lambda self, write=b"", read=0: asked.append(self.addr) or real(self, write, read)):
                try:
                    d.start()
                except OSError:
                    pass
            self.assertIn(half, asked)
            self.assertNotIn(0x68 + 0x69 - half, asked)


if __name__ == "__main__":
    unittest.main()

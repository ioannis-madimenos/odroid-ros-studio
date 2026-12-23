"""Tests for blocks_runtime.py: no hardware needed.   python3 -m unittest discover tests"""
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import blocks_runtime as rt  # noqa: E402


class FakeChip:
    """regs: {register: bytes}; other registers read as zero."""

    def __init__(self, regs, raw=b"\0" * 8):
        self.regs, self.raw = regs, raw

    def read(self, reg, n):
        if reg in self.regs:
            return (self.regs[reg] + b"\0" * n)[:n]
        for start, data in self.regs.items():
            if start <= reg < start + len(data):
                return (data[reg - start:] + b"\0" * n)[:n]
        return b"\0" * n


CHIPS = {}


class FakeI2c(rt.I2c):
    def __init__(self, bus, addr):
        self.addr = addr

    def xfer(self, write=b"", read=0):
        chip = CHIPS.get(self.addr)
        if not chip:
            raise OSError(6, "No such device or address")
        if not read:
            return b""
        return chip.read(write[0], read) if write else (chip.raw + b"\0" * read)[:read]

    def close(self):
        pass


rt.I2cOpen = FakeI2c


class Sensors(unittest.TestCase):
    def one(self, addr, regs, raw=b"\0" * 8):
        CHIPS.clear()
        CHIPS[addr] = FakeChip(regs, raw)
        found = rt.scan_bus(1)
        return found[0]["kind"] if found else None

    def test_same_address_different_chip(self):
        self.assertEqual(self.one(0x68, {0x75: b"\x68"}), "mpu")
        self.assertEqual(self.one(0x68, {0x75: b"\x00"}), "ds3231")
        self.assertEqual(self.one(0x29, {0xC0: b"\xEE"}), "vl53l0x")
        self.assertEqual(self.one(0x29, {0x92: b"\x44"}), "tcs34725")
        self.assertEqual(self.one(0x40, {0: b"\x39\x9F"}), "ina219")
        self.assertEqual(self.one(0x40, {0: b"\x11", 0xFE: b"\x1E"}), "pca9685")
        self.assertEqual(self.one(0x48, {2: b"\x80\x00", 3: b"\x7F\xFF"}), "ads1115")
        self.assertEqual(self.one(0x48, {0: b"\x19\x00"}), "lm75")
        self.assertIsNone(self.one(0x76, {0xD0: b"\x00"}))

    def test_mpu_tilt(self):
        CHIPS[0x68] = FakeChip({0x75: b"\x68", 0x3B: struct.pack(">7h", 0, 11585, 11585, 0, 0, 0, 1310)})
        m = rt.Mpu(FakeI2c(1, 0x68)).read()
        self.assertAlmostEqual(m["tilt_lr"], 45, delta=.1)
        self.assertAlmostEqual(m["tilt_fb"], 0, delta=.1)
        self.assertAlmostEqual(m["turn_rate"], 10, delta=.1)

    def test_bmp280_datasheet_example(self):
        # worked example from the Bosch BMP280 datasheet: 25.08 C, 1006.53 hPa
        cal = struct.pack("<HhhHhhhhhhhh", 27504, 26435, -1000, 36477, -10685, 3024, 2855, 140, -7, 15500, -14600, 6000)
        at, ap = 519888, 415148
        raw = bytes([ap >> 12, ap >> 4 & 255, (ap & 15) << 4, at >> 12, at >> 4 & 255, (at & 15) << 4])
        CHIPS[0x76] = FakeChip({0xD0: b"\x58", 0x88: cal, 0xF7: raw})
        m = rt.Bmx280(FakeI2c(1, 0x76)).read()
        self.assertAlmostEqual(m["temperature"], 25.08, delta=.01)
        self.assertAlmostEqual(m["pressure"], 1006.53, delta=.02)

    def test_simple_chips(self):
        CHIPS.update({0x29: FakeChip({0x14: b"\x01", 30: b"\x01\xF4"}), 0x23: FakeChip({}, b"\x01\x2C"),
                      0x44: FakeChip({}, b"\x66\x66\0\x80\0\0"), 0x48: FakeChip({0: b"\x19\x80"})})
        self.assertEqual(rt.Vl53l0x(FakeI2c(1, 0x29)).read()["distance"], 50)
        self.assertEqual(rt.Bh1750(FakeI2c(1, 0x23)).read()["light"], 250)
        self.assertAlmostEqual(rt.Sht3x(FakeI2c(1, 0x44)).read()["temperature"], 25, delta=.1)
        self.assertEqual(rt.Lm75(FakeI2c(1, 0x48)).read()["temperature"], 25.5)

    def test_colors(self):
        for rgb, name in (((200, 30, 30), "red"), ((30, 200, 40), "green"), ((20, 40, 200), "blue"), ((200, 190, 20), "yellow"),
                          ((200, 200, 195), "white"), ((3, 3, 3), "black")):
            self.assertEqual(rt.color_name(*rgb), name)


class Text(unittest.TestCase):
    def test_lines(self):
        self.assertEqual(rt.parse_line("temp: 21.5, hum=40"), {"temp": 21.5, "hum": 40.0})
        self.assertEqual(rt.parse_line(" 12.5 "), {"value": 12.5})
        self.assertEqual(rt.parse_line("hello world"), {})

    def test_gps(self):
        m = rt.parse_nmea("$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47")
        self.assertAlmostEqual(m["latitude"], 48.1173, places=4)
        self.assertEqual(m["satellites"], 8)
        self.assertEqual(rt.parse_nmea("$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*00"), {})

    def test_lidar_packets(self):
        lid = rt.RpLidar.__new__(rt.RpLidar)
        lid.points, lid.stamp = {}, 0
        pkt = b"".join(struct.pack("<BHH", 0b10 | 15 << 2, int(a * 64) << 1 | 1, int(cm * 40)) for a, cm in ((0, 100), (90, 50)))
        self.assertEqual(lid.parse(b"\xFF" + pkt + b"\x3E"), b"\x3E")
        s = lid.scan()
        self.assertEqual((s[0], s[270]), (100, 50))      # the scanner counts clockwise, we count to the left

    def test_forgiving_values(self):
        self.assertFalse(rt.compare(None, "<", 20))
        self.assertTrue(rt.compare("21,5", ">", 20))
        self.assertTrue(rt.compare("Red", "=", "red"))
        self.assertEqual(rt.math_op("a", "+", 2), 2)
        self.assertEqual(rt.math_op(1, "/", 0), 0)
        self.assertEqual(rt.join_text("t=", 21.0, None), "t=21no reading")
        self.assertEqual(rt.scale(50, 0, 100, 0, 180), 90)


def simulate(body, seconds=6, send=()):
    """Run a block program in the practice world and return its events."""
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write("import sys\nsys.path.insert(0, %r)\nfrom blocks_runtime import *\n" % ROOT + textwrap.dedent(body) + "\nrun()\n")
    p = subprocess.Popen([sys.executable, f.name, "--sim"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for m in send:
        p.stdin.write(json.dumps(m) + "\n")
    p.stdin.flush()
    got = {}
    readers = [threading.Thread(target=lambda n=n, h=h: got.__setitem__(n, h.read())) for n, h in (("out", p.stdout), ("err", p.stderr))]
    for t in readers:
        t.start()
    try:
        p.wait(seconds)
    except subprocess.TimeoutExpired:
        p.stdin.write('{"stop":1}\n')
        p.stdin.flush()
        p.wait(5)
    for t in readers:
        t.join(5)
    out, err = got["out"], got["err"]
    for h in (p.stdin, p.stdout, p.stderr):
        h.close()
    os.unlink(f.name)
    return [json.loads(x[1:]) for x in out.split("\n") if x.startswith("\x1e")], err


class Programs(unittest.TestCase):
    def kinds(self, ev, t):
        return [e for e in ev if e["t"] == t]

    def test_drive_and_turn_are_accurate(self):
        ev, err = simulate('''
            @when_started
            def a():
                at("b1"); drive_cm("forward", 40, 80)
                at("b2"); turn_deg("left", 90)
                at("b3"); say("done")
        ''', 15)
        self.assertEqual(err, "")
        last = self.kinds(ev, "robot")[-1]
        self.assertAlmostEqual(last["x"], 100, delta=4)
        self.assertAlmostEqual(math.degrees(last["th"]), 90, delta=8)
        self.assertTrue(self.kinds(ev, "stopped")[-1]["finished"])
        self.assertIn("b1", [b for e in self.kinds(ev, "active") for b in e["blocks"]])

    def test_explore_never_bumps(self):
        ev, err = simulate('''
            @when_started
            def a():
                top_speed(80)
                for _ in doing_for(8): explore(70, 40)
        ''', 30)
        self.assertEqual(err, "")
        self.assertFalse([e for e in self.kinds(ev, "log") if "Bump" in e["text"]])
        xs = [e["x"] for e in self.kinds(ev, "robot")]
        self.assertGreater(max(xs) - min(xs), 60)

    def test_follow_color_reaches_ball(self):
        ev, err = simulate('''
            @when_started
            def a():
                top_speed(80)
                for _ in doing_for(7): follow_color("red", 70)
        ''', 25)
        self.assertEqual(err, "")
        last = self.kinds(ev, "robot")[-1]
        self.assertLess(math.hypot(last["x"] - 345, last["y"] - 60), 60)

    def test_stop_driving_ends_smart_driving(self):
        ev, err = simulate('''
            @when_started
            def a():
                explore(50, 20); say("ended")
            @when_started
            def b():
                wait(0.8); stop_driving()
        ''', 5)
        self.assertEqual([e["text"] for e in self.kinds(ev, "log")], ["ended"], err)
        self.assertTrue(self.kinds(ev, "stopped")[-1]["finished"])

    def test_events_variables_messages(self):
        ev, err = simulate('''
            v = Vars()
            @every(0.2)
            def a():
                v.change("count", 1)
                if compare(v["count"], "=", 3): send_message("go")
            @when_message("go")
            def b():
                say(join_text("count is ", v["count"])); notify("hi")
            @when_true(lambda: screen_button("A"))
            def c():
                say("pressed")
        ''', 2, [{"button": "A", "on": True}])
        texts = [e["text"] for e in self.kinds(ev, "log")]
        self.assertIn("count is 3", texts)
        self.assertIn("pressed", texts)
        self.assertTrue(self.kinds(ev, "notify"))
        self.assertTrue(any("count" in e["values"] for e in self.kinds(ev, "live")))

    def test_stop_interrupts_waiting(self):
        ev, _ = simulate('''
            @when_started
            def a():
                while forever():
                    at("x"); wait(100)
        ''', 1)
        self.assertFalse(self.kinds(ev, "stopped")[-1]["finished"])

    def test_error_names_the_block(self):
        ev, _ = simulate('''
            @when_started
            def a():
                at("bad"); raise BlockError("explained")
        ''')
        e = self.kinds(ev, "error")[0]
        self.assertEqual((e["block"], e["message"]), ("bad", "explained"))

    def test_topics_without_ros(self):
        ev, err = simulate('''
            @when_started
            def a():
                topic_send("my topic", "number", 5)
                say(topic_value("/my_topic"))
        ''')
        self.assertEqual([e["text"] for e in self.kinds(ev, "log")], ["5"], err)


if __name__ == "__main__":
    unittest.main()

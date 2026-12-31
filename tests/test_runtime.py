"""Tests for blocks_runtime.py: no hardware needed.   python3 -m unittest discover tests"""
import contextlib
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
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
        self.assertEqual(self.one(0x68, {0x00: bytes.fromhex("45592307311226"), 0x75: b"\x00"}), "ds3231")
        self.assertIsNone(self.one(0x68, {0x75: b"\x00"}), "no clock shows day 0")
        self.assertEqual(self.one(0x29, {0xC0: b"\xEE\xAA"}), "vl53l0x")
        self.assertEqual(self.one(0x29, {0x92: b"\x44"}), "tcs34725")
        self.assertEqual(self.one(0x40, {0: b"\x39\x9F"}), "ina219")
        self.assertEqual(self.one(0x40, {0: b"\x11", 5: b"\xE0", 0xFE: b"\x1E"}), "pca9685")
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
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write("import sys\nsys.path.insert(0, %r)\nfrom blocks_runtime import *\n" % ROOT + textwrap.dedent(body) + "\nrun()\n")
    p = subprocess.Popen([sys.executable, f.name, "--sim"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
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

    def test_every_follows_a_variable(self):
        ev, _ = simulate('''
            v = Vars()
            @when_started
            def a():
                v["speed"] = 1
            @every(lambda: v["speed"])
            def b():
                say("tick")
        ''', 2.6)
        self.assertIn(len(self.kinds(ev, "log")), (2, 3))

    def test_topics_without_ros(self):
        ev, err = simulate('''
            @when_started
            def a():
                topic_send("my topic", "number", 5)
                say(topic_value("/my_topic"))
        ''')
        self.assertEqual([e["text"] for e in self.kinds(ev, "log")], ["5"], err)


class FakeOut:
    """Stands in for the pins of a real board and remembers what was switched."""

    def __init__(self, bad=()):
        self.log, self.bad = {}, bad

    def write(self, pin, on):
        if pin in self.bad:
            raise rt.BlockError(f"Pin {pin} can't be switched")
        self.log[pin] = bool(on)

    def pulse(self, pin, on_time, period):
        self.log[pin] = on_time


@unittest.skipIf(os.name == "nt", "this part runs on the robot")
class Safety(unittest.TestCase):
    """The robot must stand still when something goes wrong."""

    def setUp(self):
        self.keep = {n: getattr(rt, n) for n in ("robot", "pins", "sense", "set_pin", "inventory", "front_distance", "lidar_scan", "report_error")}
        rt.robot, rt.pins = rt.Robot(), FakeOut()
        rt.robot.motors = [(11, 13, 12), (15, 16, 33)]
        rt.stopping.clear()
        rt._here.__dict__.clear()

    def tearDown(self):
        for n, x in self.keep.items():
            setattr(rt, n, x)
        rt.stopping.clear()
        rt._heard[0] = 0.0

    def test_wrong_motor_pin_is_reported_before_moving(self):
        rt.pins = FakeOut(bad=(33,))
        with self.assertRaises(rt.BlockError):
            rt.drive("forward", 50)
        self.assertEqual(rt.robot.goal, (0.0, 0.0))
        self.assertFalse(any(rt.pins.log.values()))

    def test_motor_failure_ends_the_program(self):
        seen = []
        rt.report_error = lambda e, m: (seen.append(m), rt.stopping.set())
        rt.drive("forward", 50)
        rt.robot.output = lambda *a: (_ for _ in ()).throw(OSError(5, "gone"))
        t = threading.Thread(target=rt.robot.loop, daemon=True)
        t.start(), t.join(2)
        self.assertEqual((len(seen), rt.robot.goal, rt.stopping.is_set()), (1, (0.0, 0.0), True))

    def test_quiet_link_stops_the_wheels(self):
        sent = []
        rt.robot.output = lambda lin, ang: sent.append(lin)
        rt.drive("forward", 50)
        t = threading.Thread(target=rt.robot.loop, daemon=True)
        t.start()
        rt._heard[0] = time.monotonic()
        time.sleep(0.2)
        self.assertGreater(sent[-1], 0)
        rt._heard[0] = time.monotonic() - 3
        time.sleep(0.2)
        self.assertEqual(sent[-1], 0)
        rt.stopping.set(), t.join(1)

    def test_controller_disconnect_lets_go_of_the_stick(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "js0")
        os.mkfifo(path)
        t = threading.Thread(target=rt._pad_loop, args=(path,), daemon=True)
        t.start()
        with open(path, "wb", buffering=0) as f:
            f.write(struct.pack("IhBB", 0, -32767, 2, 1) + struct.pack("IhBB", 0, 1, 1, 0))
            time.sleep(0.3)
            self.assertEqual((rt._pad["axes"].get("left stick ↕"), rt._pad["buttons"].get("A")), (100, 1))
        t.join(2)
        self.assertEqual((rt._pad["axes"], rt._pad["buttons"]), ({}, {}))

    def test_stop_then_drive_wins_over_a_smart_block(self):
        for _ in range(5):
            t = threading.Thread(target=lambda: rt._behave(lambda: rt.steer(50, 0)), daemon=True)
            t.start(), time.sleep(0.06)
            rt.stop_driving(), rt.drive("backward", 50)
            t.join(1)
            self.assertLess(rt.robot.goal[0], 0)

    def test_stop_driving_ends_smart_block_in_for(self):
        def smart():
            for _ in rt.doing_for(20):
                rt._behave(lambda: rt.steer(50, 0))
        t = threading.Thread(target=smart, daemon=True)
        t.start(), time.sleep(0.15)
        rt.stop_driving()
        t.join(1)
        self.assertEqual((t.is_alive(), rt.robot.goal), (False, (0.0, 0.0)))

    def test_for_seconds_stops_the_wheels(self):
        for _ in rt.doing_for(0.1):
            rt.drive("forward", 50)
        self.assertEqual(rt.robot.goal, (0.0, 0.0))
        for _ in rt.doing_for(0.1):
            rt.drive("forward", 50)
            for _ in rt.doing_for(0.15):
                pass
        self.assertEqual(rt.robot.goal, (0.0, 0.0))

    def other(self, *steps):
        t = threading.Thread(target=lambda: [f() for f in steps], daemon=True)
        t.start(), t.join(1)

    def test_stop_driving_ends_every_kind_of_for(self):
        def plain():
            for _ in rt.doing_for(20):
                rt.drive("forward", 50)

        def nested():
            for _ in rt.doing_for(20):
                for _ in rt.doing_for(10):
                    rt.drive("forward", 50)

        def smart_then_drive():
            for _ in rt.doing_for(20):
                rt._behave(lambda: rt.steer(50, 0))
                rt.drive("backward", 50)

        def timed():
            for _ in rt.doing_for(20):
                rt.drive_for("forward", 50, 0.1), rt.wait(0.05)

        def inner_without_driving():
            for _ in rt.doing_for(20):
                rt.drive("forward", 50)
                for _ in rt.doing_for(0.3):
                    pass
        for body in (plain, nested, smart_then_drive, timed, inner_without_driving):
            t = threading.Thread(target=body, daemon=True)
            t.start(), time.sleep(0.15)
            self.other(rt.stop_driving)
            t.join(1)
            self.assertEqual((body.__name__, t.is_alive(), rt.robot.goal), (body.__name__, False, (0.0, 0.0)))

    def test_an_early_stop_does_not_end_a_for_that_starts_driving_later(self):
        rounds = []

        def later():
            for _ in rt.doing_for(1):
                rt.wait(0.15), rt.drive_for("forward", 50, 0.05), rounds.append(1)
        t = threading.Thread(target=later, daemon=True)
        t.start(), time.sleep(0.05)
        self.other(rt.stop_driving)
        t.join(2)
        self.assertGreater(len(rounds), 2)

    def test_own_stop_does_not_end_the_for(self):
        rounds = []
        for _ in rt.doing_for(0.3):
            rt.drive("forward", 50), rt.stop_driving(), rounds.append(1)
        self.assertGreater(len(rounds), 5)

    def test_timed_move_leaves_the_next_driver_alone(self):
        t = threading.Thread(target=lambda: rt.drive_for("forward", 50, 0.4), daemon=True)
        t.start(), time.sleep(0.1)
        self.other(rt.stop_driving, lambda: rt.drive("backward", 50))
        t.join(1)
        self.assertLess(rt.robot.goal[0], 0)

    def test_turn_to_compass(self):
        rt.sense = lambda q: None
        t = threading.Thread(target=lambda: rt.go_to_light_or_heading(90), daemon=True)
        t.start(), time.sleep(0.15)
        self.assertEqual(rt.robot.goal, (0.0, 0.0))          # no reading: stand still
        rt.sense = lambda q: 0
        time.sleep(0.15)
        self.assertNotEqual(rt.robot.goal, (0.0, 0.0))
        self.other(rt.stop_driving)
        t.join(1)
        self.assertEqual((t.is_alive(), rt.robot.goal), (False, (0.0, 0.0)))

    def test_turn_without_a_reading_counts_by_time(self):
        keep, rt._read_source = rt._read_source, lambda q, s: None
        rt.inventory = lambda *a, **k: {"sources": {"turn_rate": [{"id": "i2c:1:0x68:mpu"}]}}
        try:
            t = time.monotonic()
            rt.turn_deg("left", 45)
            self.assertLess(time.monotonic() - t, 1.6)
        finally:
            rt._read_source = keep

    def test_open_space_is_not_a_dead_scanner(self):
        rt.inventory = lambda *a, **k: {"lidars": [{"id": "topic:/scan"}], "sources": {}}
        rt.lidar_scan = lambda *a: {}
        rt.ros.latest["/scan"] = (time.monotonic(), "all infinite")
        self.assertFalse(rt._blind())
        rt.ros.latest["/scan"] = (time.monotonic() - 2, "old")
        self.assertTrue(rt._blind())

    def test_servo_board_keeps_the_program_stoppable(self):
        p = self.real('''
            class Dev:
                class d:
                    put = staticmethod(lambda *a: print("CHIP", *a, flush=True))
            @when_started
            def a():
                rt._devices[("pca9685", 1, 0x40)] = Dev
        ''')
        time.sleep(1)
        self.assertIsNone(p.poll())
        out = p.communicate('{"stop": 1}\n', timeout=5)[0]
        self.assertIn("CHIP 253 16", out)

    def test_negative_or_missing_distance(self):
        self.assertIsNone(rt.math_op(None, "-", 20))
        seen = []
        keep, rt.drive_for = rt.drive_for, lambda d, s, t: seen.append((d, round(t, 2)))
        try:
            rt.drive_cm("forward", -8, 50), rt.drive_cm("forward", None, 50)
        finally:
            rt.drive_for = keep
        self.assertEqual((seen[0][0], seen[1][1]), ("backward", 0))

    def test_thermostat(self):
        switched, value = [], [10]
        rt.sense = lambda q: value[0]
        rt.set_pin = lambda p, on: switched.append(on)
        t = threading.Thread(target=lambda: rt.regulate("temperature", 25, 7, "raises"), daemon=True)
        t.start(), time.sleep(0.3)
        rt.stop_driving()                            # has nothing to do with the heater
        time.sleep(0.3)
        self.assertTrue(t.is_alive() and switched[-1])
        value[0] = None
        time.sleep(3.4)
        self.assertFalse(switched[-1])
        value[0] = 10
        time.sleep(0.4)
        self.assertTrue(switched[-1])
        rt.stopping.set(), t.join(2)
        self.assertFalse(switched[-1])

    def test_smart_driving_waits_when_the_sensor_is_gone(self):
        rt.inventory = lambda *a, **k: {"lidars": [], "sources": {"distance": [{"id": "i2c:1:0x29:vl53l0x"}]}}
        rt.front_distance = lambda: None
        rt.drive("forward", 50)
        rt._cache["i2c:1:0x29:vl53l0x"] = (0, {})
        self.assertTrue(rt._blind())
        self.assertEqual(rt.robot.goal, (0.0, 0.0))
        rt._cache["i2c:1:0x29:vl53l0x"] = (0, {"distance": None})      # nothing in range is fine
        self.assertFalse(rt._blind())
        rt.inventory = lambda *a, **k: {"lidars": [], "sources": {"distance": [{"id": "topic:/range"}]}}
        rt.ros.latest["/range"] = (time.monotonic() - 2, "old")
        self.assertTrue(rt._blind())
        rt.ros.latest["/range"] = (time.monotonic(), "new")
        self.assertFalse(rt._blind())

    def test_frozen_camera(self):
        cam = type("C", (), {"stamp": time.monotonic() - 3})()
        rt._cams["/dev/video99"] = cam
        with self.assertRaises(rt.BlockError):
            rt.camera("/dev/video99")
        cam.stamp = time.monotonic()
        self.assertIs(rt.camera("/dev/video99"), cam)

    def test_reading_an_output_keeps_it(self):
        p = rt.Pins()
        p.open[11], p.state[11] = ("out", -1), True
        self.assertTrue(p.read(11))
        p.pwm[11] = [0, 0.01]
        self.assertFalse(p.read(11))
        self.assertEqual(p.open[11][0], "out")

    def real(self, body, args=("--inv", "none.json"), ping=True):
        """A program in robot mode, with pins that only write down what happens."""
        code = "import sys, time\nsys.path.insert(0, %r)\nimport blocks_runtime as rt\nfrom blocks_runtime import *\n" % ROOT + textwrap.dedent('''
            class P:
                pwm, open = {}, {}
                def out(self, *words):                       # a whole line at once: other threads write with emit()
                    with rt._out_lock:
                        sys.stdout.write(" ".join(map(str, words)) + "\\n")
                        sys.stdout.flush()
                def write(self, p, on): self.out("PIN", p, int(on))
                def pulse(self, p, t, per): self.out("PWM", p, t)
                def all_off(self): self.out("ALLOFF")
            rt.pins = P()
            motor_pins(11, 13, 12, 15, 16, 33)
        ''') + textwrap.dedent(body) + "\nrun()\n"
        p = subprocess.Popen([sys.executable, "-c", code, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        if ping:
            p.stdin.write('{"ping": 1}\n'), p.stdin.flush()
        return p

    FOREVER = '''
        @when_started
        def a():
            while forever():
                drive("forward", 50); wait(0.1)
    '''

    def ended_safely(self, p, limit):
        t = time.monotonic()
        out = p.communicate(timeout=limit)[0].split("\n") if p.stdin.closed else p.stdout.read().split("\n")
        p.wait(limit)
        p.stdout.close()
        off = out.index("ALLOFF")
        last = {}
        for line in out[:off]:
            if line.startswith(("PIN", "PWM")):
                last[line.split()[1]] = float(line.split()[2])
        self.assertIn("PIN 11 1", out)               # it did drive
        self.assertFalse(any(last.values()), last)
        return time.monotonic() - t

    def test_lost_wifi_ends_the_program(self):
        p = self.real(self.FOREVER)                  # stdin stays open, but nothing is sent any more
        took = self.ended_safely(p, 12)
        self.assertLess(took, 8)
        p.stdin.close()

    def test_kill_signal_ends_through_the_safe_stop(self):
        for args in (("--inv", "none.json"), ("--service",)):
            p = self.real(self.FOREVER, args)
            time.sleep(0.8)
            p.terminate()
            self.assertLess(self.ended_safely(p, 5), 2.5)
            p.stdin.close()


@unittest.skipIf(os.name == "nt", "this part runs on the robot")
class Hardware(unittest.TestCase):
    def chip(self, addr, regs, raw=b"\0" * 8):
        CHIPS.clear()
        CHIPS[addr] = FakeChip(regs, raw)
        found = rt.scan_bus(1)
        return found[0]["kind"] if found else None

    def test_lookalike_chips(self):
        self.assertEqual(self.chip(0x44, {0: b"\x39\x9F"}, b"\x39\x9F\0"), "ina219")
        self.assertEqual(self.chip(0x44, {0: b"\x11"}, b"\xBE\xEF\x92"), "sht3x")      # checksum example from the data sheet
        self.assertIsNone(self.chip(0x44, {0: b"\x11"}, b"\xBE\xEF\x00"))
        self.assertIsNone(self.chip(0x40, {0: b"\x41\x27", 0xFE: b"\x54\x49"}))         # from the maker of the INA226, but not a servo board
        self.assertIsNone(self.chip(0x68, {0x75: b"\x44", 0x0F: b"\xFF", 0x12: b"\xFF"}))

    def test_ads1115_range(self):
        wrote = []
        a = rt.Ads1115.__new__(rt.Ads1115)
        a.lock = threading.Lock()
        a.d = type("D", (), {"put": lambda s, *b: wrote.append(b), "s16": lambda s, r: 13200})()
        self.assertAlmostEqual(a.percent(0), 50, delta=.1)
        self.assertEqual((wrote[0][1] >> 1) & 7, 1)      # +-4.096 V

    def test_not_a_number_is_no_reading(self):
        keep = rt._read_source
        rt._read_source = lambda q, s: math.nan
        try:
            self.assertIsNone(rt.sense("distance", "topic:/x"))
        finally:
            rt._read_source = keep

    def test_open_space_is_free(self):
        keep = rt.lidar_scan
        rt.lidar_scan = lambda *a: {b: 40 for b in range(-60, 60, 5) for b in [b % 360]}
        try:
            self.assertGreater(abs(rt.lidar_freest()), 60)
        finally:
            rt.lidar_scan = keep

    def test_slow_arduino_is_recognised(self):
        import pty
        import tty
        m, s = pty.openpty()
        tty.setraw(s)
        threading.Thread(target=lambda: [(os.write(m, b"temp: 21.5\r\n"), time.sleep(2)) for _ in range(5)], daemon=True).start()
        r = rt.sniff_serial(os.ttyname(s))
        self.assertEqual((r["kind"], r.get("names")), ("values", ["temp"]))

    def test_9600_baud_after_gibberish(self):
        import pty
        import tty
        m, s = pty.openpty()
        tty.setraw(s)
        os.set_blocking(m, False)
        noise = b"\xf8\x00\x80\xfe\x78\x00\xe6\xf8\x1e\x06\xff\x00"

        def arduino():
            t = time.monotonic()
            while time.monotonic() - t < 13:
                os.write(m, noise if time.monotonic() - t < 7 else b"temp: 21.5\r\nhum: 40\r\nlight: 300\r\ndist: 25\r\n")
                time.sleep(1)
        threading.Thread(target=arduino, daemon=True).start()
        r = rt.sniff_serial(os.ttyname(s))
        self.assertEqual((r["kind"], r["baud"], r.get("names")), ("values", 9600, ["dist", "hum", "light", "temp"]))

    def pad(self, axes, first_button, n_buttons):
        keep = rt.fcntl.ioctl

        def ioctl(f, code, buf):
            data = {0x80016A11: bytes([len(axes)]), 0x80406A32: bytes(axes),
                    0x84006A34: struct.pack(f"{n_buttons}H", *range(first_button, first_button + n_buttons))}[code]
            buf[:len(data)] = data
        rt.fcntl = type("F", (), {"ioctl": staticmethod(ioctl)})
        try:
            buttons, sticks = rt._pad_layout(None)
        finally:
            import fcntl
            rt.fcntl = fcntl
            self.assertIs(keep, fcntl.ioctl)
        return buttons, {n: i for i, (n, _s) in sticks.items()}

    def test_controller_layouts(self):
        xbox = self.pad([0, 1, 2, 3, 4, 5, 16, 17], 0x130, 11)[1]
        self.assertEqual((xbox["right stick ↔"], xbox["right stick ↕"]), (3, 4))
        bluetooth = self.pad([0, 1, 2, 5, 9, 10, 16, 17], 0x130, 15)[1]
        self.assertEqual((bluetooth["right stick ↔"], bluetooth["right stick ↕"]), (2, 3))
        buttons, ps = self.pad([0, 1, 2, 3, 4, 5, 16, 17], 0x130, 14)
        self.assertEqual((ps["right stick ↔"], ps["right stick ↕"], buttons[1]), (2, 5, "A"))

    def test_cmd_vel_waits_for_a_listener(self):
        """Jazzy bases want TwistStamped; the first type published on a topic can't be changed afterwards."""
        import types
        twist = lambda: types.SimpleNamespace(linear=types.SimpleNamespace(), angular=types.SimpleNamespace())  # noqa: E731
        msg = types.ModuleType("geometry_msgs.msg")
        msg.Twist = type("Twist", (), {"__init__": lambda s: s.__dict__.update(vars(twist()))})
        msg.TwistStamped = type("TwistStamped", (), {"__init__": lambda s: s.__dict__.update(header=types.SimpleNamespace(), twist=twist())})
        sent, listeners, kinds = [], [], []
        node = types.SimpleNamespace(
            get_subscriptions_info_by_topic=lambda t: listeners,
            create_publisher=lambda k, t, q: (kinds.append(k.__name__), types.SimpleNamespace(publish=sent.append))[1],
            get_clock=lambda: types.SimpleNamespace(now=lambda: types.SimpleNamespace(to_msg=lambda: "now")))
        ros = rt.Ros()
        ros.start, ros.node = lambda: True, node
        sys.modules["geometry_msgs"], sys.modules["geometry_msgs.msg"] = types.ModuleType("geometry_msgs"), msg
        try:
            ros.twist(0.2, 0)
            listeners.append(types.SimpleNamespace(topic_type="geometry_msgs/msg/TwistStamped"))
            ros.twist(0.2, 0)
        finally:
            del sys.modules["geometry_msgs"], sys.modules["geometry_msgs.msg"]
        self.assertEqual((kinds, len(sent), sent[0].twist.linear.x, sent[0].header.stamp), (["TwistStamped"], 1, 0.2, "now"))

    def test_count_down(self):
        self.assertEqual([list(rt.count_range(*x)) for x in ((3, 1), (1, 3), (1, 0), (2, 2))], [[3, 2, 1], [1, 2, 3], [], [2]])


# ==========================================================================
# 3.1: practice rooms, the robot's profile, the brake, why a program ended
# ==========================================================================
NODE = shutil.which("node")


def js_worlds():
    out = subprocess.run([NODE, "-e", "const w=require(process.argv[1]);console.log(JSON.stringify([w.WORLDS,w.WORLD_ORDER]))",
                          os.path.join(ROOT, "static", "worlds.js")], capture_output=True, text=True, timeout=20, check=True)
    return json.loads(out.stdout)


class Play:
    """A block program in a practice room, running in the background. send: [(seconds after the start, message)]"""

    def __init__(self, body, world=None, send=(), limit=40, args=("--sim",)):
        self.dir = tempfile.mkdtemp()
        prog, room = os.path.join(self.dir, "program.py"), os.path.join(self.dir, "world.json")
        with open(prog, "w", encoding="utf-8") as f:
            f.write("import sys\nsys.path.insert(0, %r)\nfrom blocks_runtime import *\n" % ROOT + textwrap.dedent(body) + "\nrun()\n")
        args = list(args)
        if world is not None:
            with open(room, "w", encoding="utf-8") as f:
                f.write(world if isinstance(world, str) else json.dumps(world))
            args += ["--world", room]
        self.p = subprocess.Popen([sys.executable, "-u", prog, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  encoding="utf-8", env={**os.environ, "HOME": self.dir, "USERPROFILE": self.dir, "PYTHONIOENCODING": "utf-8"})
        self.events, self.plain, self.err, self.began = [], [], "", threading.Event()
        self.threads = [threading.Thread(target=f, daemon=True) for f in (self._read, self._errors)]
        for t in self.threads:
            t.start()
        self.feeder = threading.Thread(target=self._feed, args=(sorted([*send, (limit, {"stop": 1})], key=lambda x: x[0]),), daemon=True)
        self.feeder.start()
        self.limit = limit

    def _read(self):
        for line in self.p.stdout:
            if line.startswith("\x1e"):
                e = json.loads(line[1:])
                self.events.append(e)
                if e["t"] == "started":
                    self.began.set()
            else:
                self.plain.append(line.rstrip("\n"))

    def _errors(self):
        self.err = self.p.stderr.read()

    def _feed(self, plan):
        self.began.wait(20)
        t0 = time.monotonic()
        for t, m in plan:
            while time.monotonic() - t0 < t:
                if self.p.poll() is not None:
                    return
                time.sleep(0.02)
            try:
                self.p.stdin.write(json.dumps(m) + "\n"), self.p.stdin.flush()
            except (OSError, ValueError):
                return

    def done(self):
        self.p.wait(self.limit + 25)
        for t in self.threads + [self.feeder]:
            t.join(5)
        for h in (self.p.stdin, self.p.stdout, self.p.stderr):
            try:
                h.close()
            except OSError:
                pass
        shutil.rmtree(self.dir, ignore_errors=True)
        return self

    def all(self, kind):
        return [e for e in self.events if e["t"] == kind]

    @property
    def last(self):
        return self.all("robot")[-1]

    @property
    def texts(self):
        return [e["text"] for e in self.all("log")]

    def path(self):
        p = [(e["x"], e["y"]) for e in self.all("robot")]
        return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def start(body):
    return "@when_started\ndef a():\n" + textwrap.indent(textwrap.dedent(body).strip("\n"), "    ")


AVOID2 = start('''
    while forever():
        if compare(sense("distance"), "<", 30):
            drive_for("backward", 40, 0.5)
            turn_deg("right", 70)
        else:
            drive("forward", 50)
''')


@unittest.skipUnless(NODE, "needs node to read static/worlds.js")
class Rooms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worlds, cls.order = js_worlds()

    def test_long_drives_through_every_room(self):
        """One test on purpose: all these programs run at the same time."""
        runs = {}
        for name, w in self.worlds.items():
            for speed, cm in ((60, 30), (50, 20)):
                runs["explore", name, speed] = Play(start(f"explore({speed}, {cm})"), w, limit=40)
            runs["avoid2", name, 0] = Play(AVOID2, w, limit=40)
            for speed in (30, 60, 100):
                runs["brake", name, speed] = Play("brake_before(15)\n" + start(f'''
                    drive("forward", {speed}); wait({31 if speed == 30 else 16})
                    say("back"); drive_cm("backward", 12, 50); wait(0.3)
                    say("turn"); turn_deg("left", 90); wait(0.3)
                    say("again")
                    for _ in range(4):
                        drive_for("forward", {speed}, 3); turn_deg("left", 100)
                '''), w, limit=42)
        for color in rt.LIVING["balls"]:
            runs["follow", color, 0] = Play(start(f'follow_color("{color}", 60)'), limit=25)
        for r in runs.values():
            r.done()
        for key, r in runs.items():
            with self.subTest(key):
                self.assertEqual((r.err, r.all("bump")), ("", []))
                getattr(self, "check_" + key[0])(r, key[1])

    def check_explore(self, r, _room):                            # it does not get stuck
        late = [e for e in r.all("robot") if e["s"] > 20]
        self.assertGreater(sum(max(e[k] for e in late) - min(e[k] for e in late) for k in "xy"), 60)

    check_avoid2 = check_explore

    def check_brake(self, r, _room):                              # it stops, and can still back up and turn
        braked = [t for t in r.texts if t.startswith("I braked: something is ")]
        self.assertTrue(0 < len(braked) < 7, braked)              # once per stop, not all the time
        self.assertTrue([e for e in r.all("brake") if e["on"]])
        marks = {e["text"]: i for i, e in enumerate(r.events) if e["t"] == "log"}
        wall, back, turned = ([e for e in r.events[:marks[m]] if e["t"] == "robot"][-1] for m in ("back", "turn", "again"))
        self.assertGreater(wall["d"], 12)
        self.assertAlmostEqual(math.dist((back["x"], back["y"]), (wall["x"], wall["y"])), 12, delta=0.3)
        self.assertAlmostEqual((turned["th"] - back["th"]) % (2 * math.pi), math.pi / 2, delta=0.01)

    def check_follow(self, r, color):
        self.assertLess(math.dist((r.last["x"], r.last["y"]), rt.LIVING["balls"][color]), 45)

    def test_the_same_living_room_in_the_page(self):
        self.assertEqual(self.worlds["living"], rt.LIVING)
        self.assertEqual(sorted(self.worlds), sorted(self.order))

    def test_rooms_are_valid(self):
        for name, w in self.worlds.items():
            with self.subTest(name):
                self.assertEqual((w["v"], w["id"]), (1, name))
                self.assertTrue(100 <= w["w"] <= 1000 and 100 <= w["h"] <= 1000)
                self.assertLessEqual(len(w["boxes"]), 80)
                self.assertLessEqual(len(w["zones"]), 12)
                self.assertLessEqual(set(w["balls"]), {"red", "green", "blue", "yellow", "orange", "purple"})
                for x, y, bw, bh in w["boxes"]:
                    self.assertTrue(bw > 0 and bh > 0 and x >= 0 and y >= 0 and x + bw <= w["w"] and y + bh <= w["h"])
                for z in w["zones"]:
                    self.assertTrue(z["x"] >= 0 and z["y"] >= 0 and z["x"] + z["w"] <= w["w"] and z["y"] + z["h"] <= w["h"])

    def test_every_ball_and_zone_can_be_reached(self):
        for name, w in self.worlds.items():
            s = rt.SimWorld(w)
            self.assertEqual([s.x, s.y], [float(x) for x in w["start"][:2]], name)       # not moved away: the start is free
            seen, todo = {(s.x, s.y)}, [(s.x, s.y)]
            while todo:
                x, y = todo.pop()
                for p in ((x + 5, y), (x - 5, y), (x, y + 5), (x, y - 5)):
                    if p not in seen and not s._blocked(*p):
                        seen.add(p), todo.append(p)
            for color, (bx, by) in w["balls"].items():
                ok = False
                for x, y in seen:
                    if math.dist((x, y), (bx, by)) < 35:
                        s.x, s.y, s.th = x, y, math.atan2(y - by, bx - x)
                        ok = ok or s.ball(color) is not None
                self.assertTrue(ok, (name, color))
            for z in w["zones"]:
                self.assertTrue(any(z["x"] < x < z["x"] + z["w"] and z["y"] < y < z["y"] + z["h"] for x, y in seen), (name, z["id"]))


class Practice(unittest.TestCase):
    def play(self, *a, **k):
        return Play(*a, **k).done()

    def test_a_square_closes(self):
        runs = [Play(start('''
            for _ in range(4):
                drive_cm("forward", 45, 60); turn_deg("left", 90)
        '''), limit=30) for _ in range(3)]
        for r in runs:
            r.done()
            self.assertLess(math.dist((r.last["x"], r.last["y"]), (60, 135)), 1)
            self.assertLess(abs((r.last["th"] + math.pi) % (2 * math.pi) - math.pi), math.radians(1))
            e = r.all("stopped")[-1]
            self.assertEqual((e["finished"], e["reason"], e["cm"]), (True, "done", 180))
            self.assertGreater(e["seconds"], 10)

    def test_stop_driving_is_not_followed_by_a_jump(self):
        r = self.play('''
            @when_started
            def a():
                drive_cm("forward", 48, 100)
            @when_started
            def b():
                wait(1.12); stop_driving(); show_value("off", 1); wait(0.5)
        ''', limit=10)                                            # 3 cm before the end: near enough to be tempted
        self.assertLess(r.last["x"], 60 + 47)
        self.assertGreater(r.last["x"], 60 + 40)

    def test_another_driver_or_a_bump_is_not_corrected(self):
        r = self.play(start('drive_cm("forward", 60, 60)') + '\n@when_started\ndef b():\n    wait(0.3); steer(0, 100); wait(0.2); drive("forward", 60)', limit=10)
        self.assertGreater(abs(r.last["y"] - 135), 5)
        r = self.play(start('at("b7"); drive_cm("forward", 300, 100)'), {**rt.LIVING, "boxes": [[150, 100, 20, 80]]}, limit=12)
        self.assertLess(r.last["x"], 150 - 10.9)
        e = r.all("bump")
        self.assertEqual((len(e), e[0]["blocks"]), (1, ["b7"]))
        self.assertLess(abs(e[0]["x"] - 139), 4)
        self.assertTrue([t for t in r.texts if t.startswith("Bump!")])

    def test_one_push_is_one_bump(self):
        w = rt.SimWorld({**rt.LIVING, "boxes": [[150, 100, 20, 80]]})
        for dt in (0.05, 0.05, 0.016, 0.003, 0.03, 0.047, 0.016, 0.062) * 20:      # steps of different length, like those of a coarse clock
            w.step(0.4, 0, dt)
        self.assertGreater(w.x, 136)
        self.assertEqual(len(w.hits), 1)
        w.step(0, 0, 0.05), w.step(0.4, 0, 0.05)                  # it stood still, and pushes again
        self.assertEqual(len(w.hits), 2)
        w.step(-0.4, 0, 0.5), [w.step(0.4, 0, 0.05) for _ in range(20)]      # away, and back
        self.assertEqual(len(w.hits), 3)

    def test_blue_is_not_there(self):
        w = {**rt.LIVING, "balls": {"red": [345, 60]}}
        r = self.play(start('follow_color("blue", 60)'), w, limit=21)
        self.assertEqual(r.texts, ["I turned all the way round and can't see anything blue."])
        late = [e["th"] for e in r.all("robot") if e["s"] > 17]
        self.assertGreater(len(late), 20)
        self.assertEqual(len(set(late)), 1)

    def test_a_ball_that_comes_later_is_still_followed(self):
        w = {**rt.LIVING, "boxes": [], "balls": {"red": [20, 20]}}
        keep = rt.SIM, rt.world, rt.robot
        rt.SIM, rt.world, rt.robot = True, rt.SimWorld({**w, "balls": {}}), rt.Robot()
        rt.stopping.clear(), rt._here.__dict__.clear()
        rt.robot.top_ang = 60.0                                   # a full turn takes half a second
        rt.robot.changing = lambda *a: None
        said, keep_emit, rt.emit = [], rt.emit, lambda k, **d: said.append(k)
        try:
            t = threading.Thread(target=lambda: rt.follow_color("red", 60), daemon=True)
            t.start(), time.sleep(1.2)
            self.assertEqual((rt.robot.goal, said), ((0.0, 0.0), ["log"]))
            rt.world.balls = {"red": [200, 135]}
            time.sleep(0.3)
            self.assertGreater(rt.robot.goal[0], 0)
            rt.stop_driving(), t.join(2)
        finally:
            rt.emit = keep_emit
            rt.SIM, rt.world, rt.robot = keep

    def test_moving_things_by_hand(self):
        r = self.play(start("wait(3)"), send=[(0.3, {"place": ["robot", 200, 100, 90]}), (0.6, {"place": ["robot", 290, 180, 0]}),
                                              (0.7, {"place": ["ball:red", 999, -5]}), (0.8, {"place": ["box:1", 300, 20]}),
                                              (0.9, {"place": ["box:0", 190, 90]}), (1.0, {"place": ["ball:pink", 10, 10]}),
                                              (1.1, {"place": ["box:9", 1, 1]}), (1.2, {"place": 5}), (1.3, {"place": ["robot", "x", None]}),
                                              (1.4, {"place": ["robot", 5, float("nan")]}), (1.5, 7)], limit=9)
        self.assertEqual((r.last["x"], r.last["y"], r.last["th"]), (200, 100, round(math.pi / 2, 3)))
        w = r.all("world")[-1]
        self.assertEqual((w["balls"]["red"], w["boxes"][1], w["boxes"][0]), ([400, 0], [300, 20, 40, 70], [130, 45, 42, 38]))
        self.assertTrue(r.all("stopped")[-1]["finished"], r.err)      # nonsense did not hurt

    def test_place_without_practice_changes_nothing(self):
        rt._command({"place": ["robot", 200, 100, 90]})
        self.assertIsNone(rt.world)

    def test_place_ends_the_exactness_of_a_move(self):
        r = self.play(start('drive_cm("forward", 50, 60)'), {**rt.LIVING, "boxes": []}, [(1.0, {"place": ["robot", 86, 140, 0]})], limit=8)
        self.assertAlmostEqual(r.last["y"], 140, delta=0.2)

    def test_pretend_values_from_the_start(self):
        r = self.play('@when_started\ndef a():\n    say(sense("temperature"))', {**rt.LIVING, "fakes": {"temperature": 50, "motion": True, "bad": [1]}})
        self.assertEqual(r.texts, ["50"])

    def test_zones_and_name_reach_the_page(self):
        z = [{"id": "star", "name": "Star", "x": 250, "y": 100, "w": 60, "h": 60, "color": "#fff"}]
        r = self.play(start('drive_cm("forward", 200, 100)'), {**rt.LIVING, "boxes": [], "zones": z, "start": [60, 135]})
        self.assertEqual((r.all("world")[0]["zones"], r.all("world")[0]["start"]), (z, [60, 135, 0]))
        self.assertAlmostEqual(r.last["x"], 260, delta=1)         # an area on the floor is not solid

    def test_a_damaged_room_becomes_the_living_room(self):
        for bad in ("{", "[]", "3", '{"w": 1e999, "h": 300}', '{"w":400,"h":300,"start":[1,2,3],"boxes":[[1,2]]}'):
            r = self.play(start("wait(0.1)"), bad)
            self.assertEqual((r.err, r.all("world")[0]["boxes"], len(r.texts)), ("", rt.LIVING["boxes"], 1), bad)

    def test_start_inside_a_box(self):
        w = rt.SimWorld({**rt.LIVING, "start": [150, 60, 0]})
        self.assertFalse(w._blocked(w.x, w.y))
        self.assertLess(math.dist((w.x, w.y), (150, 60)), 40)

    def test_front_is_never_more_than_the_free_way(self):
        w = rt.SimWorld({**rt.LIVING, "boxes": [[200, 100, 6, 6]]})
        w.x, w.y, w.th = 100, 116, 0.0                            # the leg is beside the middle line, but the robot is wide
        self.assertAlmostEqual(w._way(0, w.R), 200 - 11 - 100)
        self.assertLessEqual(w.front(), 89)
        self.assertEqual(w.front(back=True), 100 - 11)
        self.assertEqual(w.step(2.0, 0, 0.6), 0.0)                # a big step doesn't jump over it
        self.assertTrue(w.hits)

    def test_a_program_with_its_own_limit_reaches_it(self):
        r = self.play(start('''
            while not compare(sense("distance"), "<", 10):
                drive("forward", 40); wait(0.02)
            stop_driving(); wait(0.2)
        '''), {**rt.LIVING, "boxes": [[160, 100, 40, 70]]}, limit=12)
        self.assertEqual((r.all("bump"), r.all("brake"), r.all("stopped")[-1]["reason"]), ([], [], "done"))
        self.assertTrue(5 < r.last["d"] < 10, r.last)

    def test_the_fixed_brief_program_really_moves(self):
        r = self.play(start('drive_for("forward", 50, 1); turn_deg("left", 90)'), limit=8)
        self.assertGreater(math.dist((r.last["x"], r.last["y"]), (60, 135)), 15)

    def test_the_end_of_a_move_does_not_touch_the_next_driver(self):
        keep = rt.SIM, rt.world, rt.robot
        rt.SIM, rt.world, rt.robot = True, rt.SimWorld(), rt.Robot()
        rt.stopping.clear(), rt._here.__dict__.clear()
        try:
            for others in ((rt.stop_driving, lambda: rt.drive("forward", 50)), (lambda: rt.drive("forward", 50),)):
                rt.drive("forward", 50)
                mark = rt.robot.timed(0.1)
                t = threading.Thread(target=lambda others=others: [f() for f in others])
                t.start(), t.join(2)
                x = rt.world.x
                rt.robot.arrive(mark, 0.1)
                self.assertLess(rt.world.x - x, 1)                # not put where the first move would have ended
                self.assertGreater(rt.robot.goal[0], 0)           # and the other one still drives
        finally:
            rt.stop_driving()
            rt.SIM, rt.world, rt.robot = keep

    def test_a_busy_computer_does_not_make_moves_longer(self):
        keep = rt.SIM, rt.world, rt.robot
        rt.SIM, rt.world, rt.robot = True, rt.SimWorld(), rt.Robot()
        rt.stopping.clear(), rt._here.__dict__.clear()
        try:
            rt.drive("forward", 100)
            rt.robot.timed(0.05), time.sleep(0.15)                # wakes up much too late
            rt.robot.advance()
            self.assertAlmostEqual(rt.world.x, 60 + 40 * 0.05, delta=1e-6)
        finally:
            rt.stop_driving()
            rt.SIM, rt.world, rt.robot = keep

    def test_driving_exactly_to_the_wall_is_not_a_bump(self):
        r = self.play(start('drive_cm("forward", 89, 100); drive_cm("backward", 89, 100)'), {**rt.LIVING, "boxes": [[160, 100, 40, 70]]}, limit=9)
        self.assertEqual((r.all("bump"), round(r.last["x"], 1)), ([], 60))

    def test_measuring_a_robot_that_is_faster_than_it_thinks(self):
        w = {**rt.LIVING, "boxes": [], "real": {"lin": 1.4, "ang": 0.7}}
        a, b = Play(start('drive_for("forward", 50, 2)'), w), Play(start('drive_for("left", 45, 3)'), w)
        a.done(), b.done()
        cm_s, deg_s = (a.last["x"] - 60) / (2 * 0.5), math.degrees(b.last["th"]) / (3 * 0.45)
        self.assertAlmostEqual(cm_s, 56, delta=2)
        r = self.play(f"top_speed({cm_s})\nrobot.top_ang = math.radians({deg_s})\n".replace("math", "__import__('math')")
                      + start('drive_cm("forward", 40, 50); wait(0.3); say("x"); turn_deg("left", 90)'), w)
        self.assertAlmostEqual(r.last["x"], 100, delta=2)
        self.assertAlmostEqual(math.degrees(r.last["th"]), 90, delta=5)
        untold = self.play(start('drive_cm("forward", 40, 50)'), w)
        self.assertGreater(untold.last["x"], 110)                 # without measuring it really is wrong

    def test_no_reversing_into_a_wall(self):
        r = self.play(start("explore(60, 60)"), {**rt.LIVING, "start": [14, 135, 0], "boxes": [[60, 80, 30, 110]]}, limit=8)
        self.assertEqual(r.all("bump"), [])
        self.assertGreater(r.path(), 20)

    def test_message_names_ignore_capitals(self):
        r = self.play('@when_message("Go Now")\ndef a():\n    say("heard"); stop_program()\n@when_started\ndef b():\n    send_message(" go now")', limit=4)
        self.assertIn("heard", r.texts)

    def test_save_data_says_once_where(self):
        r = self.play(start('save_data("temp 1", 1); save_data("temp 1", 2); save_data("other", 3)'))
        self.assertEqual(r.texts, ["Saving to blocks_data/temp_1.csv in your home folder on this computer.",
                                   "Saving to blocks_data/other.csv in your home folder on this computer."])


class Endings(unittest.TestCase):
    def reason(self, body, send=(), limit=5, **k):
        r = Play(body, send=send, limit=limit, **k).done()
        return r, r.all("stopped")[-1]

    def test_each_reason(self):
        loop = start("while forever(): wait(0.1)")
        self.assertEqual(self.reason(start("wait(0.1)"))[1]["reason"], "done")
        e = self.reason(loop, [(0.3, {"stop": 1})])[1]
        self.assertEqual((e["reason"], e["finished"]), ("stop", False))
        self.assertEqual(self.reason(start("stop_program()"))[1]["reason"], "block")
        self.assertEqual(self.reason(start("raise BlockError('x')"))[1]["reason"], "error")
        for how, why in ((lambda p: p.p.terminate(), "killed"), (lambda p: p.p.stdin.close(), "closed"))[os.name == "nt":]:      # Windows ends it without asking
            p = Play(loop, limit=30)
            p.began.wait(10), time.sleep(0.3), how(p), p.done()
            self.assertEqual(p.all("stopped")[-1]["reason"], why)

    def test_the_first_reason_wins(self):
        self.assertEqual(self.reason(start("try:\n    end('error')\nfinally:\n    end('stop'); end('done')"))[1]["reason"], "error")

    def test_the_log_of_a_program_that_starts_with_the_robot(self):
        r, e = self.reason(start('say("hello"); drive_cm("forward", 20, 100); wait(0.6)'), args=("--sim", "--service"))
        self.assertEqual(r.plain, ["hello", f"Finished: all steps are done ({e['seconds']:.0f} s, 20 cm driven)."])
        r, e = self.reason(start('raise BlockError("no wheels")'), args=("--sim", "--service"))
        self.assertEqual(r.plain[0], "no wheels")
        self.assertIn("problem above", r.plain[1])


@unittest.skipUnless(os.path.exists("/dev/full"), "needs /dev/full")
class FullDisk(unittest.TestCase):
    def test_an_error_still_ends_the_program(self):
        keep = rt.SERVICE, rt.emit
        rt.SERVICE, rt.emit = True, lambda *a, **k: None
        rt.stopping.clear(), rt._why.clear()
        try:
            with open("/dev/full", "w") as full, contextlib.redirect_stdout(full):
                rt.report_error(rt.BlockError("x"), "x")
                self.assertTrue(rt.stopping.is_set())
        except OSError:                                           # closing the pretend full disk
            self.assertTrue(rt.stopping.is_set())
        finally:
            rt.SERVICE, rt.emit = keep
            rt.stopping.clear(), rt._why.clear()


class PwmOut(FakeOut):
    def __init__(self, bad=()):
        super().__init__(bad)
        self.pwm, self.peak = {}, 0

    def pulse(self, pin, on_time, period):
        super().pulse(pin, on_time, period)
        self.peak = max(self.peak, on_time / period)


PROFILE = {"v": 1, "name": "Robbie", "drive": {"kind": "pins", "left": [29, 31, 32], "right": [35, 36, 26], "topic": "/cmd_vel", "top_cm_s": 50,
           "top_deg_s": 90}, "front": "auto", "ultra": {"trig": 13, "echo": 15}, "parts": [{"name": "lamp", "pin": 11}], "brake_cm": 15}
EMPTY = {"lidars": [], "sources": {}}


@unittest.skipIf(os.name == "nt", "this part runs on the robot")
class Real(unittest.TestCase):
    """The robot side, with pretend pins and sensors in this process."""

    def setUp(self):
        self.keep = {n: getattr(rt, n) for n in ("robot", "pins", "inventory", "report_error", "ping", "brake", "emit", "_inventory", "lidar_scan", "_lidar")}
        self.argv = list(sys.argv)
        rt.robot, rt.pins, rt.brake = rt.Robot(), PwmOut(), rt.Brake()
        self.errors, self.said = [], []
        rt.report_error = lambda e, m: (self.errors.append(m), rt.end("error"))
        rt.emit = lambda k, **d: self.said.append((k, d))
        for d in (rt._profile, rt._ultra, rt._ultra_read, rt._ultra_missed, rt._echo_rose, rt._cache, rt.ros.latest):
            d.clear()
        rt.stopping.clear(), rt._why.clear(), rt._here.__dict__.clear()
        self.threads = []

    def tearDown(self):
        rt.stopping.set()
        for t in self.threads:
            t.join(3)
        for n, x in self.keep.items():
            setattr(rt, n, x)
        sys.argv[:] = self.argv
        rt._profile.clear(), rt._why.clear(), rt._here.__dict__.clear()
        rt.ros.topic = "/cmd_vel"
        rt._heard[0] = 0.0
        rt.stopping.clear()

    def go(self, fn):
        t = threading.Thread(target=lambda: self.quietly(fn), daemon=True)
        t.start(), self.threads.append(t)
        return t

    def quietly(self, fn):
        try:
            fn()
        except rt.StopProgram:
            pass
        except rt.BlockError as e:
            self.errors.append(str(e))

    def told(self, d):
        """The program has this profile."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write(d if isinstance(d, str) else json.dumps(d))
        self.addCleanup(os.unlink, f.name)
        sys.argv[:] = [*self.argv, "--robot", f.name]
        rt._profile.clear()
        rt.use_profile()

    def texts(self):
        return [d["text"] for k, d in self.said if k == "log"]

    # --- found in review
    def test_no_speed_wire_still_has_a_speed(self):
        self.told({**PROFILE, "drive": {**PROFILE["drive"], "left": [29, 31, 0], "right": [35, 36, 0]}})
        self.go(rt.robot.loop)
        for percent in (20, 100):
            rt.drive("forward", percent), time.sleep(0.15)
            self.assertAlmostEqual(rt.pins.log[29], percent * 0.0001, places=5)
            self.assertFalse(rt.pins.log[31])
        rt.steer(50, 30), time.sleep(0.15)
        self.assertGreater(rt.pins.log[29], rt.pins.log[35])       # it can steer

    def test_waiting_for_the_driver_is_not_driving_time(self):
        keep = rt.SERVICE, rt.ros.start, rt.ros.wait_for_driver
        rt.SERVICE, rt.ros.start, rt.ros.wait_for_driver = True, lambda: True, lambda s: time.sleep(0.6)
        rounds = []

        def drive():
            for _ in rt.doing_for(0.5):
                rt.drive("forward", 50), rounds.append(1)
        try:
            self.go(drive).join(4)
        finally:
            rt.SERVICE, rt.ros.start, rt.ros.wait_for_driver = keep
        self.assertGreater(len(rounds), 5)

    # --- profile
    def test_wheels_from_the_profile(self):
        self.told(PROFILE)
        self.assertEqual((rt.robot.top_lin, round(rt.robot.top_ang, 3)), (0.5, round(math.radians(90), 3)))
        self.go(rt.robot.loop)
        rt.drive("forward", 50), time.sleep(0.15)
        self.assertEqual({p: rt.pins.log[p] for p in (29, 31, 35, 36)}, {29: True, 31: False, 35: True, 36: False})
        self.assertAlmostEqual(rt.pins.log[32], 0.005)

    def test_blocks_win_over_the_profile(self):
        rt.motor_pins(3, 5, 7, 8, 10, 12), rt.top_speed(80)
        self.told(PROFILE)
        self.assertEqual((rt.robot.motors[0], rt.robot.top_lin), ((3, 5, 7), 0.8))

    def test_a_motor_block_while_driving_switches_the_old_pins_off(self):
        self.told(PROFILE)
        self.go(rt.robot.loop)
        rt.drive("forward", 50), time.sleep(0.12)
        self.assertTrue(rt.pins.log[29])
        rt.motor_pins(3, 5, 7, 8, 10, 12), time.sleep(0.12)
        self.assertFalse(any(rt.pins.log.values()), rt.pins.log)
        rt.drive("forward", 50), time.sleep(0.12)
        self.assertEqual((rt.pins.log[3], rt.pins.log[29]), (True, False))

    def test_a_damaged_profile_is_not_used(self):
        d = PROFILE["drive"]
        bad = ["{", "[]", {**PROFILE, "drive": {**d, "left": [29, 31, 35]}}, {**PROFILE, "ultra": {"trig": 29, "echo": 15}}, {**PROFILE, "parts": [{"pin": 13}]},
               {**PROFILE, "drive": {**d, "left": ["29", 31, 32]}}, {**PROFILE, "drive": {**d, "top_cm_s": 0}}, {**PROFILE, "drive": {**d, "top_deg_s": "fast"}},
               {**PROFILE, "drive": {**d, "left": [29, 0, 32]}}, {**PROFILE, "drive": {**d, "left": [True, 31, 32]}}, {**PROFILE, "drive": {"kind": "wings"}},
               {**PROFILE, "drive": {"kind": "pins"}}, {**PROFILE, "ultra": {"trig": 13}}, {**PROFILE, "drive": {**d, "topic": "/a b"}}]
        keep = rt.ros.start
        rt.ros.start = lambda: None
        try:
            for x in bad:
                self.said.clear()
                self.told(x)
                self.assertIsNone(rt.profile(), x)
                self.assertEqual(len(self.texts()), 1)
                with self.assertRaises(rt.BlockError):
                    rt.drive("forward", 50)
                self.assertEqual((rt.robot.goal, rt.pins.log), ((0.0, 0.0), {}))
        finally:
            rt.ros.start = keep
        self.told({**PROFILE, "drive": {**d, "left": [29, 31, 0], "right": [35, 36, None]}})      # no speed pin is fine
        self.assertEqual(rt.robot.motors, [(29, 31, 0), (35, 36, 0)])

    def test_no_wheels(self):
        self.told({**PROFILE, "drive": {"kind": "none"}})
        with self.assertRaisesRegex(rt.BlockError, "no wheels"):
            rt.drive("forward", 50)
        rt.motor_pins(3, 5, 7, 8, 10, 12), rt.drive("forward", 50)      # the block wins

    def test_profile_next_to_the_runtime(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        shutil.copy(os.path.join(ROOT, "blocks_runtime.py"), d)
        with open(os.path.join(d, "robot.json"), "w") as f:
            json.dump(PROFILE, f)
        code = "import blocks_runtime as rt; print(rt.profile() and rt.profile()['name'])"
        for flags, name in (([], "Robbie"), (["--sim"], "None")):
            out = subprocess.run([sys.executable, "-c", code, *flags], cwd=d, capture_output=True, text=True, timeout=20)
            self.assertEqual(out.stdout.strip(), name, out.stderr)

    def test_merging_twice_leaves_one_ultra(self):
        self.told(PROFILE)
        inv = {"lidars": [], "sources": {"distance": [{"id": "ultra:1:2", "label": "old"}, {"id": "topic:/x", "label": "x"}]}}
        rt.merge_profile(rt.merge_profile(inv))
        self.assertEqual([s["id"] for s in inv["sources"]["distance"]], ["ultra:13:15", "topic:/x"])
        self.assertEqual(inv["robot"]["name"], "Robbie")
        self.told({**PROFILE, "ultra": None})
        self.assertEqual([s["id"] for s in rt.merge_profile(inv)["sources"]["distance"]], ["topic:/x"])

    def test_the_inventory_file_gets_the_profile(self):
        self.told(PROFILE)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"lidars": [], "sources": {}}, f)
        self.addCleanup(os.unlink, f.name)
        sys.argv += ["--inv", f.name]
        rt._inventory = None
        self.assertEqual(rt.front_source(), "ultra:13:15")

    # --- front sensor
    def test_only_the_chosen_front_sensor_is_read(self):
        inv = {"lidars": [], "sources": {"distance": [{"id": "topic:/back_sonar"}, {"id": "topic:/front_sonar"}]}}
        rt.inventory = lambda *a, **k: inv
        asked = []
        keep, rt._read_source = rt._read_source, lambda q, s: (asked.append(s), 50)[1]
        try:
            self.told({**PROFILE, "ultra": None, "front": "topic:/front_sonar"})
            rt.front_distance(), rt.sense("distance"), rt._front_now(rt.front_source())
            self.assertEqual(set(asked), {"topic:/front_sonar"})
            rt.ros.latest["/front_sonar"] = (time.monotonic() - 5, "old")
            rt.ros.latest["/back_sonar"] = (time.monotonic(), "new")
            self.assertTrue(rt._blind())
            inv["sources"]["distance"].pop()
            for f in (rt.front_distance, rt._blind, lambda: rt.sense("distance"), lambda: rt.explore(50, 20)):
                with self.assertRaisesRegex(rt.BlockError, "isn't connected"):
                    f()
        finally:
            rt._read_source = keep

    def test_a_laser_can_be_the_chosen_one_by_either_name(self):
        rt.inventory = lambda *a, **k: {"lidars": [{"id": "topic:/a"}, {"id": "topic:/b"}], "sources": {"distance": [{"id": "lidar:topic:/a"}, {"id": "lidar:topic:/b"}]}}
        for front, want in (("auto", "a"), ("topic:/b", "b"), ("lidar:topic:/b", "b")):
            self.told({**PROFILE, "front": front, "ultra": None})
            self.assertEqual(rt.front_source(), "lidar:topic:/" + want)

    def test_explore_with_an_ultrasonic_sensor(self):
        self.told(PROFILE)
        inv = rt.merge_profile({"lidars": [], "sources": {}})
        rt.inventory = lambda *a, **k: inv
        answer = ["far", None]
        rt.ping = lambda t, e: (time.sleep(0.01), tuple(answer))[1]
        self.go(lambda: rt.explore(50, 30))
        time.sleep(0.5)
        self.assertGreater(rt.robot.goal[0], 0)                   # open space: drive on
        answer[:] = ["dead", None]
        time.sleep(0.85)
        self.assertEqual(rt.robot.goal, (0.0, 0.0))
        self.assertTrue(rt._blind())
        time.sleep(0.4)
        self.assertEqual(rt.robot.goal, (0.0, 0.0))
        answer[:] = ["far", None]
        time.sleep(0.4)
        self.assertGreater(rt.robot.goal[0], 0)                   # and it goes on by itself
        answer[:] = ["ok", 20.0]
        time.sleep(0.3)
        self.assertLess(rt.robot.goal[0], 0)                      # backs up ...
        time.sleep(0.4)
        self.assertNotEqual(rt.robot.goal[1], 0)                  # ... and turns away

    def test_first_verdict_after_three_pings(self):
        self.told(PROFILE)
        n = []
        rt.ping = lambda t, e: (n.append(1), ("dead", None) if len(n) < 3 else ("far", None))[1]
        self.assertFalse(rt._blind("ultra:13:15"))
        rt._ultra.clear(), rt._ultra_missed.clear(), n.clear()
        rt.ping = lambda t, e: (n.append(1), ("dead", None))[1]
        self.assertTrue(rt._blind("ultra:13:15"))
        self.assertEqual(len(n), 3)

    def edge(self, rise=None, fall=None, high=False):
        """A pretend echo pin: rise and fall in seconds after the trigger."""
        r, w = os.pipe()

        class P(PwmOut):
            def _raw(s, pin, on):
                if not on and rise is not None:
                    os.write(w, struct.pack("QII", int(1e9), 1, 0)[:16].ljust(16, b"\0"))
                    if fall is not None:
                        os.write(w, struct.pack("QII", int(1e9 + fall * 1e9), 2, 0)[:16].ljust(16, b"\0"))
        rt.pins = P()
        rt.pins.lock = threading.RLock()
        keep = rt._echo_line, rt._line_high
        rt._echo_line, rt._line_high = lambda e: (e, r), lambda fd: high
        try:
            return self.keep["ping"](13, 15)
        finally:
            rt._echo_line, rt._line_high = keep
            os.close(w)

    def test_ping_states(self):
        state, cm = self.edge(0, 0.002)
        self.assertEqual((state, round(cm, 1)), ("ok", 34.3))
        self.assertEqual(self.edge(), ("dead", None))             # never rose
        self.assertEqual(self.edge(high=True), ("dead", None))    # high although nobody asked: wrong wiring
        self.assertEqual(self.edge(0, 0.038), ("far", None))      # 6.5 m: more than it can measure
        self.assertEqual(self.edge(0), ("far", None))             # rose and did not end
        self.assertEqual(self.edge(high=True), ("far", None))     # still holding from the last one
        time.sleep(0.3)
        self.assertEqual(self.edge(high=True), ("dead", None))    # but not that long
        self.assertEqual(self.edge(0, 0.002)[0], "ok")

    # --- brake
    def braking(self, cm=15):
        rt.brake_before(cm)
        self.go(rt.brake.watch)
        self.assertTrue(rt.brake.ready.wait(3))

    def test_brake_with_a_real_sensor(self):
        self.told(PROFILE)
        inv = rt.merge_profile({"lidars": [], "sources": {}})
        rt.inventory = lambda *a, **k: inv
        answer = ["ok", 200.0]
        rt.ping = lambda t, e: (time.sleep(0.01), tuple(answer))[1]
        self.braking()
        self.go(rt.robot.loop)
        rt.drive("forward", 60), time.sleep(0.3)
        self.assertEqual(rt.robot.now, rt.robot.goal)
        answer[:] = ["far", None]                                 # None from a living sensor: open space
        time.sleep(1.5)
        self.assertGreater(rt.robot.now[0], 0)
        answer[:] = ["ok", 14.0]
        time.sleep(0.4)
        goal = rt.robot.goal
        self.assertEqual((rt.robot.now, goal[0] > 0), ((0.0, 0.0), True))
        self.assertFalse(any(rt.pins.log.values()), rt.pins.log)
        self.assertEqual(self.texts(), ["I braked: something is 14 cm in front of me."])
        rt.drive("left", 50), time.sleep(0.15)
        self.assertEqual(rt.robot.now, rt.robot.goal)
        rt.drive("backward", 50), time.sleep(0.15)
        self.assertEqual(rt.robot.now, rt.robot.goal)
        rt.drive("forward-left", 50), time.sleep(0.15)
        self.assertEqual(rt.robot.now, (0.0, rt.robot.goal[1]))
        self.assertEqual([d["on"] for k, d in self.said if k == "brake"][0], True)

    def test_brake_when_the_sensor_dies(self):
        self.told(PROFILE)
        inv = rt.merge_profile({"lidars": [], "sources": {}})
        rt.inventory = lambda *a, **k: inv
        answer = ["ok", 200.0]
        rt.ping = lambda t, e: tuple(answer)
        self.braking()
        self.go(rt.robot.loop)
        rt.drive("forward", 60), time.sleep(0.3)
        answer[:] = ["dead", None]
        t = time.monotonic()
        while rt.robot.now[0] and time.monotonic() - t < 3:
            time.sleep(0.01)
        self.assertLess(time.monotonic() - t, 1.2)
        time.sleep(0.4)
        self.assertEqual(len([x for x in self.texts() if "doesn't answer" in x]), 1)
        rt.drive("backward", 60), time.sleep(0.12)
        self.assertLess(rt.robot.now[0], 0)

    def test_brake_when_reading_hangs_or_fails(self):
        for trouble in (lambda: rt.stopping.wait(9), lambda: (_ for _ in ()).throw(OSError(5, "gone"))):
            rt.brake, self.n = rt.Brake(), 0
            rt._ultra.clear(), rt._ultra_read.clear(), rt._ultra_missed.clear()
            self.told(PROFILE)
            inv = rt.merge_profile({"lidars": [], "sources": {}})
            rt.inventory = lambda *a, **k: inv

            def ping(t, e, trouble=trouble):
                self.n += 1
                if self.n > 3:
                    trouble()
                return "ok", 200.0
            rt.ping = ping
            rt.brake_before(15)
            watching = self.go(rt.brake.watch)
            rt.brake.ready.wait(2)
            self.assertGreater(rt.brake.allows(0.2), 0)
            time.sleep(1.5)
            self.assertEqual(rt.brake.allows(0.2), 0.0)
            rt.stopping.set(), watching.join(2), rt.stopping.clear()

    def test_brake_only_takes_speed_away(self):
        b = rt.Brake()
        b.cm = 15.0
        for seen in (None, 0.0, 5.0, 20.0, 500.0):
            for heard in (0, 5):
                b.seen, b.heard = (seen, time.monotonic() - heard), time.monotonic() - heard
                for lin in (-1.0, -0.1, 0.0, 0.05, 0.4, 2.0):
                    out = b.allows(lin)
                    self.assertIn(out, (0.0, lin))
                    if lin <= 0:
                        self.assertEqual(out, lin)
        b.cm = 0.0
        self.assertEqual(b.allows(0.4), 0.4)
        b.cm, b.seen, b.heard = 15.0, (None, -1e9), -1e9
        self.assertEqual(b.allows(0.4), 0.0)                      # not a single look yet

    def test_brake_without_a_front_sensor_does_nothing(self):
        self.told({**PROFILE, "ultra": None})
        rt.inventory = lambda *a, **k: EMPTY
        self.braking()
        self.assertEqual(rt.brake.allows(0.4), 0.4)

    def test_brake_with_the_chosen_sensor_missing_ends_the_program(self):
        self.told({**PROFILE, "ultra": None, "front": "topic:/front"})
        rt.inventory = lambda *a, **k: EMPTY
        rt.brake_before(15), rt.brake.watch()
        self.assertIn("isn't connected", self.errors[0])
        self.assertEqual((rt.brake.allows(0.4), rt._why), (0.0, ["error"]))

    # --- wheel test
    def jog(self, motors=((29, 31, 32), (35, 36, 26))):
        rt.motor_pins(*motors[0], *motors[1])
        self.go(rt.robot.loop), self.go(rt.wheel_test)
        time.sleep(0.15)
        self.assertFalse(any(rt.pins.log.values()))

    def hold(self, motor, way, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rt._command({"jog": [motor, way]})
            time.sleep(0.1)

    def test_one_wheel_at_a_time(self):
        self.jog()
        self.hold(1, -1, 0.35)
        self.assertEqual({p for p, x in rt.pins.log.items() if x}, {36, 26})
        self.assertAlmostEqual(rt.pins.log[26], 0.004)
        self.hold(0, 1, 0.3)
        self.assertEqual({p for p, x in rt.pins.log.items() if x}, {29, 32})
        rt._command({"jog": [0, 1]})
        time.sleep(0.45)
        self.assertFalse(any(rt.pins.log.values()), rt.pins.log)
        for bad in ([2, 1], [0, 5], [0, 0]):
            rt._command({"jog": bad})
        time.sleep(0.1)
        self.assertFalse(any(rt.pins.log.values()))
        self.assertLessEqual(rt.pins.peak, 0.4001)

    def test_holding_too_long(self):
        self.jog()
        self.hold(0, 1, 2.7)
        self.assertTrue(rt.pins.log[29])
        self.hold(0, 1, 0.6)
        self.assertFalse(any(rt.pins.log.values()))
        time.sleep(0.4)
        self.hold(0, 1, 0.2)                                      # let go and pressed again
        self.assertTrue(rt.pins.log[29])

    def test_quiet_link_ends_the_wheel_test_movement(self):
        self.jog()
        rt._heard[0] = time.monotonic() - 3
        rt.robot.press(0, 1), time.sleep(0.12)
        self.assertFalse(any(rt.pins.log.values()))

    def test_wheel_test_without_a_speed_pin_is_slow_too(self):
        self.jog(((29, 31, 0), (35, 36, 0)))
        self.hold(0, 1, 0.3)
        self.assertEqual({p: x for p, x in rt.pins.log.items() if x}, {29: 0.004})
        time.sleep(0.45)
        self.assertFalse(any(rt.pins.log.values()))

    def test_wheel_test_ends_everything(self):
        self.jog()
        self.hold(0, 1, 0.2)
        rt.end("stop")
        for t in self.threads:
            t.join(2)
        self.assertIsNone(rt.robot.direct)
        rt.robot.output(0.0, 0.0)
        self.assertFalse(any(rt.pins.log.values()))

    def test_wheel_test_needs_motors(self):
        with self.assertRaises(rt.BlockError):
            rt.wheel_test()

    # --- ROS
    def fake_ros(self, listeners, published):
        import types
        twist = lambda: types.SimpleNamespace(linear=types.SimpleNamespace(), angular=types.SimpleNamespace())  # noqa: E731
        msg = types.ModuleType("geometry_msgs.msg")
        msg.Twist = type("Twist", (), {"__init__": lambda s: s.__dict__.update(vars(twist()))})
        msg.TwistStamped = msg.Twist
        ros = rt.Ros()
        ros.start = lambda: True
        self.topics = []
        ros.node = types.SimpleNamespace(get_subscriptions_info_by_topic=lambda t: (self.topics.append(t), listeners)[1],
                                         create_publisher=lambda k, t, q: types.SimpleNamespace(publish=published.append))
        keep = rt.ros
        rt.ros = ros

        def undo():
            rt.ros = keep
            del sys.modules["geometry_msgs"], sys.modules["geometry_msgs.msg"]
        self.addCleanup(undo)
        sys.modules["geometry_msgs"], sys.modules["geometry_msgs.msg"] = types.ModuleType("geometry_msgs"), msg
        return types.SimpleNamespace(topic_type="geometry_msgs/msg/Twist")

    def test_nobody_listens(self):
        sent = []
        self.fake_ros([], sent)
        self.told({**PROFILE, "drive": {"kind": "ros", "topic": "/base/cmd"}})
        self.go(rt.robot.loop)
        t = time.monotonic()
        rt.drive("forward", 50)
        while not self.errors and time.monotonic() - t < 7:
            time.sleep(0.02)
        self.assertTrue(3.8 < time.monotonic() - t < 5, time.monotonic() - t)
        self.assertIn("Nothing listens for drive commands on /base/cmd", self.errors[0])
        self.assertEqual((rt.robot.goal, sent, set(self.topics)), ((0.0, 0.0), [], {"/base/cmd"}))

    def test_topics_with_a_driver(self):
        import types
        ros, listens = rt.Ros(), {"/base/cmd", "/cmd_vel", "/text"}
        ros.node = types.SimpleNamespace(
            get_topic_names_and_types=lambda: [("/text", ["std_msgs/msg/String"]), ("/cmd_vel", ["geometry_msgs/msg/TwistStamped"]),
                                               ("/base/cmd", ["geometry_msgs/msg/Twist"]), ("/joy_vel", ["geometry_msgs/msg/Twist"])],
            get_subscriptions_info_by_topic=lambda t: [1] if t in listens else [])
        self.assertEqual(ros.drive_topics(), ["/base/cmd", "/cmd_vel"])

    def test_a_program_that_starts_with_the_robot_waits_for_the_driver(self):
        sent, listeners = [], []
        one = self.fake_ros(listeners, sent)
        keep, rt.SERVICE = rt.SERVICE, True
        self.addCleanup(setattr, rt, "SERVICE", keep)
        self.go(rt.robot.loop)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            t = self.go(lambda: rt.drive_for("forward", 50, 0.5))
            time.sleep(5)                                         # longer than the 4 s after which driving to nobody is an error
            self.assertEqual((t.is_alive(), rt.robot.goal, self.errors), (True, (0.0, 0.0), []))
            listeners.append(one)
            t.join(3)
        self.assertGreater(len(sent), 6)                          # the whole move, not what was left of it
        self.assertEqual(out.getvalue().count("Waiting for"), 1)

    def test_listener_comes_and_goes(self):
        sent, listeners = [], []
        one = self.fake_ros(listeners, sent)
        self.go(rt.robot.loop)
        rt.drive("forward", 50), time.sleep(1)
        listeners.append(one)
        time.sleep(3.6)
        self.assertEqual(self.errors, [])
        self.assertGreater(len(sent), 20)
        listeners.clear()                                         # the driver crashed
        time.sleep(5)
        self.assertEqual(len(self.errors), 1)


class RealPrograms(Safety):
    """Whole programs in robot mode (uses the pretend pins of Safety.real)."""

    def test_stop_during_a_wheel_test(self):
        p = self.real('''
            rt.pins.pwm = {}
            @when_started
            def a():
                wheel_test()
        ''')
        while "PIN 33 0" not in p.stdout.readline():               # it is ready
            pass
        for _ in range(8):
            p.stdin.write('{"jog": [0, 1]}\n'), p.stdin.flush()
            time.sleep(0.1)
        out = p.communicate('{"stop": 1}\n', timeout=6)[0].split("\n")
        self.assertIn("PIN 11 1", out)
        last = {x.split()[1]: float(x.split()[2]) for x in out[:out.index("ALLOFF")] if x.startswith(("PIN", "PWM"))}
        self.assertFalse(any(last.values()), last)
        self.assertEqual(json.loads(out[-2][1:])["reason"], "stop")

    def test_the_lost_link_is_the_reason(self):
        p = self.real(self.FOREVER)
        out = p.stdout.read()
        p.wait(12), p.stdout.close(), p.stdin.close()
        self.assertEqual(json.loads(out.strip().split("\n")[-1][1:])["reason"], "link")

    def test_no_driving_before_the_first_look(self):
        """brake_before in a whole program: the front sensor needs 0.7 s for its first answer."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(PROFILE, f)
        self.addCleanup(os.unlink, f.name)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as g:
            json.dump(EMPTY, g)
        self.addCleanup(os.unlink, g.name)
        p = self.real('''
            rt.ping = lambda t, e: (time.sleep(0.7 if not rt._ultra else 0.01), print("PING", flush=True), ("ok", 10.0))[2]
            @when_started
            def a():
                drive_cm("forward", 20, 50)
            brake_before(15)
        ''', ("--inv", g.name, "--robot", f.name))
        out = p.stdout.read()                         # stdin stays open: the app is there
        p.wait(9), p.stdout.close(), p.stdin.close()
        self.assertIn("PING", out)
        self.assertNotIn("PIN 11 1", out)
        self.assertIn("I got 0 of 20 cm.", out)


# only the new tests of RealPrograms: the inherited ones already run in Safety
for _name in [n for n in dir(Safety) if n.startswith("test_")]:
    setattr(RealPrograms, _name, None)


if __name__ == "__main__":
    unittest.main()

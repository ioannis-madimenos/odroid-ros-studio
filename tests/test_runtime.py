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
        self.assertEqual(self.one(0x68, {0x75: b"\x00"}), "ds3231")
        self.assertEqual(self.one(0x29, {0xC0: b"\xEE"}), "vl53l0x")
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
                def write(self, p, on): print("PIN", p, int(on), flush=True)
                def pulse(self, p, t, per): print("PWM", p, t, flush=True)
                def all_off(self): print("ALLOFF", flush=True)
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
        self.assertIsNone(self.chip(0x40, {0: b"\x41\x27", 0xFE: b"\x54\x49"}))         # INA226, not a servo board
        self.assertIsNone(self.chip(0x68, {0x75: b"\x42", 0x0F: b"\xFF", 0x12: b"\xFF"}))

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
            while time.monotonic() - t < 10:
                os.write(m, noise if time.monotonic() - t < 5.3 else b"temp: 21.5\r\nhum: 40\r\nlight: 300\r\ndist: 25\r\n")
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


if __name__ == "__main__":
    unittest.main()

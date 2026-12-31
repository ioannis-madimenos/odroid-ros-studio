"""Tests for what is learned, what lasts, sensors picked from the list, on/off sensors and saved tables."""
import csv
import os
import struct
import sys
import tempfile
import time as real_time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import blocks_runtime as rt  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def put(self, name, value, on=rt):
        p = mock.patch.object(on, name, value)
        p.start()
        self.addCleanup(p.stop)
        return value

    def setUp(self):
        self.clock = Clock()
        self.put("monotonic", self.clock, rt.time)
        self.put("_memory", {})
        self.notes = []
        self.put("note", lambda text, level="warn": self.notes.append(text))
        self.put("show_live", lambda *a: None)


class Smart(Base):
    def test_something_that_lasts(self):
        out = []
        for now in (1, 1, 1, 0, 1, 1, 1, 1):
            self.clock.t += 1
            out.append(rt.lasting("k", now, 2))
        self.assertEqual(out, [False, False, True, False, False, False, True, True], "a break starts the time again")

    def test_unusual(self):
        def feed(values):
            out = []
            for x in values:
                self.clock.t += 0.5
                out.append(rt.unusual("k", x))
            return out
        calm = [21 + (i * 7 % 5) * 0.05 for i in range(60)]
        self.assertFalse(any(feed(calm)), "small changes are normal")
        self.assertEqual(feed([26, 26.1, None, 21.1]), [True, True, False, False])
        self.assertTrue(all(feed([30] * 55)), "unusual for half a minute")
        self.assertFalse(any(feed([30] * 40)[10:]), "then it is the new normal")

    def test_learns_situations(self):
        feel, t = {"distance": 100.0, "light": 300.0, "temperature": 21.0}, self.clock
        self.put("_states", {})
        self.put("_keep_states", lambda: None)
        self.put("_feel", lambda: dict(feel))
        self.put("wait", lambda s: setattr(t, "t", t.t + s))
        with self.assertRaises(rt.BlockError):
            rt.state_now()
        rt.learn_state("empty", 2)
        feel["distance"], feel["temperature"] = 20.0, 21.4                      # it also got a little warmer meanwhile
        rt.learn_state("hand", 2)
        feel["temperature"] = 23.0                                             # the day goes on: that must not matter
        self.assertEqual((rt.state_now(), rt.looks_like("hand"), rt.looks_like("empty")), ("hand", True, False))
        feel["distance"] = 96.0
        self.assertEqual(rt.state_now(), "empty")
        feel["distance"] = 60.0
        self.assertEqual(rt.state_now(), "nothing I know")
        feel.update(distance=20.0, temperature=21.4)
        rt.learn_state("hand again", 2)
        self.assertIn("looks the same as “hand”", self.notes[-1])
        rt.forget_states()
        self.assertEqual(rt._states, {})


class Picked(Base):
    ROBOT = {"drive": {"kind": "none"}, "parts": [], "sensors": [{"id": "s1", "kind": "soil", "name": "Plant", "at": "i2c:1:0x48:2", "cal": {"dry": 2.6, "wet": 1.4}},
             {"id": "s2", "kind": "sharp80", "name": "Eye", "at": "i2c:1:0x48:0", "supply": 5}, {"id": "s3", "kind": "pir", "name": "Door", "pin": 16}, {"id": "s4", "kind": "vibration", "name": "Knock", "pin": 18, "flip": True}]}

    def setUp(self):
        super().setUp()
        self.put("_profile", {"robot": rt.check_profile(self.ROBOT), "problem": ""})
        self.put("_inventory", rt.merge_profile({"sources": {"distance": [{"id": "i2c:1:0x29:vl53l0x", "label": "x"}]}, "lidars": []}))
        self.volts = {"i2c:1:0x48:2": 2.0, "i2c:1:0x48:0": 1.0}
        self.put("_volts", lambda at: self.volts[at] if self.volts[at] is not None else (_ for _ in ()).throw(OSError(6, "gone")))

    def test_measures(self):
        self.assertEqual(rt.sense("moisture"), 50)
        self.assertAlmostEqual(rt.sense("distance"), 27.61, places=1, msg="what the user picked comes first")
        self.assertEqual([s["id"] for s in rt.inventory()["sources"]["distance"]], ["own:s2", "i2c:1:0x29:vl53l0x"])
        self.volts["i2c:1:0x48:0"] = 0.2
        self.assertIsNone(rt.sense("distance"))
        self.assertLess(rt.time.monotonic() - rt._answered("own:s2"), 1, "nothing in range is an answer")
        self.volts["i2c:1:0x48:0"] = None
        self.assertIsNone(rt.sense("distance"))
        self.assertGreater(rt.time.monotonic() - rt._answered("own:s2"), 100, "a loose wire is none: the brake has to know")
        with self.assertRaises(rt.BlockError):
            rt._read_own("own:s9")

    def test_formulas(self):
        def value(kind, v, **c):
            q, usual, fn = rt.PICKED[kind]
            return fn(v, {"s": 5.0 if kind in ("sharp80", "amps20") else 3.3, "t": 25.0, **usual, **c})
        for kind, v, want in (("soil", 2.54, 0), ("soil", 1.27, 100), ("soil", 3, 0), ("sound", 1.0, 50), ("ph", 1.5, 7), ("ph", 2.03244, 4), ("ph_5v", 1.0, 3.5), ("tds", 2.3, 1123), ("turbidity", 4.2, 0.9), ("turbidity", 2, 3000),
                              ("co2_ir", 1.0, 1875), ("co2_hot", 2.8, 400), ("uv", 0.5, 5), ("sharp30", 1.27, 9.8), ("sharp150", 1.0, 61.3), ("lm35", 0.25, 25), ("pt100", 0.25, 30.9), ("pt100", 2.54, 350), ("ir_temp", 0.6, 20), ("wind", 2, 12),
                              ("amps20", 2.7, 2000), ("volt25", 2.4, 12), ("stick", 1.66, 0), ("stick", 3.3, 100), ("water_o2", 1.6, 8.25), ("ec", 0.2317, 1.413), ("orp", 1.8, 200), ("water_press", 1.5, 400), ("knob", 1.65, 150)):
            self.assertAlmostEqual(value(kind, v), want, delta=max(0.02 * abs(want), 0.1), msg=(kind, v))
        self.assertEqual((value("co2_ir", 0.1), value("co2_hot", 1.0)), (None, None), "still warming up")
        for kind, (q, usual, fn) in rt.PICKED.items():
            self.assertIn(q, rt.QUANTITIES)
            for v in (0.0, 0.5, 1.7, 3.3, 5.0):
                x = fn(v, {"s": 3.3, "t": 25.0, **usual})
                self.assertTrue(x is None or isinstance(x, (int, float)) and x == x, (kind, v))

    def test_on_or_off(self):
        """The kernel reports every change. A pulse that is over long ago still counts for half a second."""
        r, w = os.pipe()
        self.addCleanup(os.close, r)
        self.addCleanup(os.close, w)
        made, level = [], [False]
        self.put("fcntl", type("F", (), {"ioctl": staticmethod(lambda fd, code, buf: struct.pack_into("i", buf, 44, r) if code == rt._LINEEVENT else None)}))
        self.put("_line_high", lambda fd: level[0])
        self.put("_switches", {})
        self.put("map", {16: {"chip": os.devnull, "line": 1}, 18: {"chip": os.devnull, "line": 2}}, rt.pins)
        self.assertFalse(rt.noticed("own:s3"))
        level[0] = True
        self.assertTrue(rt.noticed("auto"), "the first one")
        level[0] = False
        knock = rt._Switch(rt._own_sensor("own:s4"))
        self.assertTrue(knock.high, "flipped: this one goes up")
        os.write(w, struct.pack("QII", real_time.monotonic_ns(), 1, 0) + struct.pack("QII", real_time.monotonic_ns(), 2, 0))
        self.assertTrue(knock.on())
        self.clock.t += 0.4
        self.assertTrue(knock.on())
        self.clock.t += 0.2
        self.assertFalse(knock.on())
        del made

    def test_a_damaged_list_is_refused(self):
        for bad in ({"id": "s1", "kind": "nonsense", "name": "x"}, {"id": "s1", "kind": "pir", "name": "x", "pin": 99}, {"id": "s1", "kind": "soil", "name": "x", "cal": {"dry": float("nan")}}):
            with self.assertRaises((ValueError, KeyError, TypeError)):
                rt.check_profile({"drive": {"kind": "none"}, "sensors": [bad]})


class Tables(Base):
    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.put("data_dir", lambda: self.dir)
        self.put("_tables", {"none": {"at": 0, "row": {}, "lines": 0}})         # no thread: the test says when
        self.put("_told_file", set())
        self.put("emit", lambda *a, **k: None)

    def rows(self, name):
        with open(os.path.join(self.dir, name + ".csv"), newline="", encoding="utf-8-sig") as f:
            return [r[1:] if i else r for i, r in enumerate(csv.reader(f))]

    def test_one_line_for_what_belongs_together(self):
        for i in range(2):
            rt.save_data("station", 20 + i, "temperature")
            self.clock.t += 0.1
            rt.save_data("station", 600 + i, "CO2")
            self.clock.t += 2
        rt._save_rows(True)
        self.assertEqual(self.rows("station"), [["time", "temperature", "CO2"], ["20", "600"], ["21", "601"]])
        rt.save_data("station", 5, "dust, fine")                                # something new later: a new column, and nothing is lost
        rt._save_rows(True)
        self.assertEqual(self.rows("station"), [["time", "temperature", "CO2", "dust, fine"], ["20", "600", ""], ["21", "601", ""], ["", "", "5"]])

    def test_a_table_of_an_older_version(self):
        with open(os.path.join(self.dir, "old.csv"), "w", encoding="utf-8") as f:
            f.write("time,value\n2026-01-01 10:00:00,7\n")
        rt.save_data("old", 8)
        rt._save_rows(True)
        self.assertEqual(self.rows("old"), [["time", "value"], ["7"], ["8"]])


if __name__ == "__main__":
    unittest.main()

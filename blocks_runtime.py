#!/usr/bin/env python3
"""Runtime for ODROID Studio block programs.

The app turns building blocks into a small Python program that uses the functions in this
file. It runs on the robot's board (or on the laptop, in practice mode) and:

  * finds sensors, pins, cameras, controllers and ROS topics by itself ("auto"),
  * talks to I2C, GPIO and serial devices directly: no extra Python packages needed,
  * uses ROS 2 when it is installed, and still works without it,
  * can pretend to be a robot in a room (--sim), so programs can be tried without hardware,
  * reports what it is doing to the app as JSON lines on stdout (prefix 0x1e).

    python3 program.py [--sim] [--service]      run a block program
        --world FILE   the practice room             --robot FILE   the robot's profile (else robot.json next to this file)
    python3 blocks_runtime.py --probe [json]    print what is connected, as JSON
"""
from __future__ import annotations

import base64
import collections
import contextlib
import copy
import csv
import ctypes
import glob
import json
import math
import os
import random
import re
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

try:
    import fcntl
    import termios
except ImportError:              # Windows: only the practice world runs there
    fcntl = termios = None

SIM = "--sim" in sys.argv
SERVICE = "--service" in sys.argv
WINDOWS = os.name == "nt"        # the user's computer, in practice; a robot runs Linux


# --------------------------------------------------------------------------
# Talking to the app
# --------------------------------------------------------------------------
_out_lock = threading.Lock()


def emit(kind, **data):
    line = "\x1e" + json.dumps({"t": kind, **data}, ensure_ascii=False, default=str) + "\n"
    with _out_lock:
        try:
            sys.stdout.write(line)
            sys.stdout.flush()
        except (OSError, ValueError):
            end("closed")


def _log_file(message):
    """A program that started with the robot has no app: its words go into a file. A full disk must never keep it from stopping."""
    if SERVICE:
        try:
            print(message, flush=True)
        except (OSError, ValueError):
            pass


def note(message, level="warn"):
    """A line in the app's log and in the log file."""
    emit("log", text=message, level=level)
    _log_file(message)


class StopProgram(BaseException):
    """Raised inside block code when the program is asked to stop."""


class BlockError(Exception):
    """A problem explained in plain words."""


stopping = threading.Event()
_why = []                        # why the program ends; the first reason counts


def end(reason):
    """done, stop (the Stop button), block ("stop the program"), error, killed, closed (the app is gone) or link (it went quiet)."""
    _why.append(reason)
    stopping.set()


_here = threading.local()        # block currently executed by this thread
_active = {}                     # thread id -> block id (for highlighting)
_live = {}                       # values shown in the app: label -> (value, unit)
_changed_live = set()
START = time.monotonic()
_began = [START]                 # when the program really started, set by run()


def at(block_id):
    """Called before every block: remembers where we are and lets Stop work anywhere."""
    if stopping.is_set():
        raise StopProgram
    _here.block = block_id
    _active[threading.get_ident()] = block_id


def show_live(label, value, unit=""):
    if isinstance(value, float):
        value = round(value, 2)
    if _live.get(label) != (value, unit):
        _live[label] = (value, unit)
        _changed_live.add(label)


def wait(seconds):
    if stopping.wait(max(0.0, num(seconds))):
        raise StopProgram


def forever():
    wait(0.02)
    return True


def count_range(a, b):
    a, b = int(num(a)), int(num(b))
    return range(a, b + 1) if a <= b or (a, b) == (1, 0) else range(a, b - 1, -1)      # "1 to 0" = an empty list


_asked = threading.local()


def wait_until(condition):
    _asked.since = time.monotonic()                              # "... for 3 seconds" counts from here: what was so before is over
    try:
        while not condition():
            wait(0.03)
    finally:
        _asked.since = 0


# --------------------------------------------------------------------------
# Forgiving values: block programs never crash on "no reading" or text/number mix-ups
# --------------------------------------------------------------------------
def num(x):
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, (int, float)):
        return x if x == x else 0
    try:
        return float(str(x).strip().replace(",", "."))
    except ValueError:
        return 0


def _isnum(x):
    if isinstance(x, (int, float)):
        return True
    try:
        float(str(x).strip().replace(",", "."))
        return True
    except ValueError:
        return False


def compare(a, op, b):
    if a is None or b is None:          # a sensor without a reading is never "less than" anything
        return op == "!="
    if _isnum(a) and _isnum(b):
        a, b = num(a), num(b)
    else:
        a, b = text(a).lower(), text(b).lower()
    return {"<": a < b, ">": a > b, "=": a == b, "!=": a != b, "<=": a <= b, ">=": a >= b}[op]


def math_op(a, op, b):
    if a is None or b is None:           # no reading in, no reading out: "distance - 20" must not become -20
        return None
    a, b = num(a), num(b)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if b == 0:
        return 0
    return a / b if op == "/" else a % b


def text(x):
    if x is None:
        return "no reading"
    if x is True or x is False:
        return "yes" if x else "no"
    if isinstance(x, float):
        return str(int(x)) if x == int(x) and abs(x) < 1e15 else f"{x:.2f}".rstrip("0").rstrip(".")
    return str(x)


def join_text(*parts):
    return "".join(text(p) for p in parts)


def pick_random(a, b):
    a, b = num(a), num(b)
    lo, hi = min(a, b), max(a, b)
    return random.randint(int(lo), int(hi)) if lo == int(lo) and hi == int(hi) else random.uniform(lo, hi)


def scale(x, a1, b1, a2, b2):
    a1, b1, a2, b2 = num(a1), num(b1), num(a2), num(b2)
    if a1 == b1:
        return a2
    return a2 + (min(max(num(x), min(a1, b1)), max(a1, b1)) - a1) * (b2 - a2) / (b1 - a1)


def limit(x, lo, hi):
    return max(num(lo), min(num(hi), num(x)))


def math_fn(fn, x):
    x = num(x)
    return {"round": lambda: round(x), "abs": lambda: abs(x), "sqrt": lambda: math.sqrt(abs(x)),
            "down": lambda: math.floor(x), "up": lambda: math.ceil(x),
            "sin": lambda: math.sin(math.radians(x)), "cos": lambda: math.cos(math.radians(x))}[fn]()


_memory = {}


def smooth(key, x, n):
    """Average of the last n readings: takes the jitter out of a sensor."""
    if x is None:
        q = _memory.get(key)
        return sum(q) / len(q) if q else None
    q = _memory.setdefault(key, collections.deque(maxlen=max(1, int(num(n)))))
    if q.maxlen != max(1, int(num(n))):
        q = _memory[key] = collections.deque(q, maxlen=max(1, int(num(n))))
    q.append(num(x))
    return sum(q) / len(q)


def changed_by(key, x, amount):
    """True once each time x moved by at least `amount` since the last time it was true."""
    if x is None:
        return False
    last = _memory.get(key)
    if last is None:
        _memory[key] = num(x)
        return False
    if abs(num(x) - last) >= abs(num(amount)):
        _memory[key] = num(x)
        return True
    return False


_timers = {"": START}


def timer():
    return round(time.monotonic() - _timers[""], 2)


def reset_timer():
    _timers[""] = time.monotonic()


def clock(part):
    t = time.localtime()
    return {"hour": t.tm_hour, "minute": t.tm_min, "second": t.tm_sec, "time": time.strftime("%H:%M", t),
            "date": time.strftime("%Y-%m-%d", t), "weekday": time.strftime("%A", t)}[part]


class Vars:
    """The program's variables. Every change shows up live in the app."""

    def __init__(self):
        object.__setattr__(self, "_d", {})

    def __getitem__(self, name):
        return self._d.get(name, 0)

    def __setitem__(self, name, value):
        self._d[name] = value
        show_live(name, value, "var")

    def change(self, name, by):
        self[name] = num(self[name]) + num(by)


v = Vars()
_lists = collections.defaultdict(list)


def list_add(name, x):
    _lists[name].append(x)
    del _lists[name][:-10000]
    show_live(name, f"{len(_lists[name])} items", "list")


def list_clear(name):
    _lists[name].clear()
    show_live(name, "0 items", "list")


def list_item(name, i):
    items, i = _lists[name], int(num(i))
    return items[i - 1] if 1 <= i <= len(items) else None


def list_info(name, what):
    items = _lists[name]
    if what == "length":
        return len(items)
    if not items:
        return None
    nums = [num(x) for x in items]
    return {"average": sum(nums) / len(nums), "smallest": min(nums), "biggest": max(nums), "last": items[-1]}[what]


# --------------------------------------------------------------------------
# Events: each "when ..." stack runs in its own thread
# --------------------------------------------------------------------------
_starters, _watchers, _messages = [], [], collections.defaultdict(list)


class _Stack:
    def __init__(self, fn):
        self.fn, self.busy = fn, False

    def fire(self):
        if self.busy or stopping.is_set():
            return
        self.busy = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self.fn()
        except StopProgram:
            pass
        except BlockError as e:
            report_error(e, str(e))
        except Exception as e:                                   # noqa: BLE001
            report_error(e, f"Something went wrong here: {e or type(e).__name__}")
        finally:
            _active.pop(threading.get_ident(), None)
            self.busy = False


def report_error(exc, message):
    emit("error", block=getattr(_here, "block", None), message=message)
    end("error")
    _log_file(message)
    if not isinstance(exc, BlockError):
        import traceback
        sys.stderr.write(traceback.format_exc())
        sys.stderr.flush()


def when_started(fn):
    _starters.append(_Stack(fn))
    return fn


def every(seconds):
    """seconds may be a function: then it is read again each time (a variable or a slider can change it)."""
    def deco(fn):
        s = _Stack(fn)

        def loop():
            while not stopping.is_set():
                try:
                    period = num(seconds() if callable(seconds) else seconds)
                except StopProgram:
                    return
                except BlockError as e:
                    return report_error(e, str(e))
                except Exception as e:                           # noqa: BLE001
                    return report_error(e, f"Something went wrong here: {e}")
                if period > 0:
                    s.fire()
                stopping.wait(max(0.02, period))
        _watchers.append(loop)
        return fn
    return deco


def when_true(condition, start=False):
    """Fires each time the condition changes from false to true. start: what it counts as before the first look ("somebody leaves" is no news when nobody was there)."""
    def deco(fn):
        s = _Stack(fn)

        def loop():
            before = start
            while not stopping.is_set():
                try:
                    now = bool(condition())
                except StopProgram:
                    return
                except BlockError as e:
                    return report_error(e, str(e))
                except Exception as e:                           # noqa: BLE001
                    return report_error(e, f"Something went wrong here: {e}")
                if now and not before:
                    s.fire()
                before = now
                stopping.wait(0.04)
        _watchers.append(loop)
        return fn
    return deco


def _message_key(name):
    return text(name).strip().lower()                            # "Go" and "go" are the same message


def when_message(name):
    def deco(fn):
        _messages[_message_key(name)].append(_Stack(fn))
        return fn
    return deco


def send_message(name):
    emit("log", text=f"message: {name}", level="msg")
    for s in _messages[_message_key(name)]:
        s.fire()


# --------------------------------------------------------------------------
# Showing things
# --------------------------------------------------------------------------
def say(x):
    note(text(x), "say")


def show_value(name, x):
    show_live(text(name), x, "show")


def notify(x):
    emit("notify", text=text(x))


def speak(x):
    say(x)
    if SIM:
        emit("speak", text=text(x))
        return
    exe = next((e for e in ("espeak-ng", "espeak", "spd-say") if shutil.which(e)), None)
    if not exe:
        raise BlockError("The robot can't speak yet: the program “espeak-ng” is missing. Press “Install helpers” in the app.")
    subprocess.run([exe, text(x)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False)


def beep(freq, seconds):
    freq, seconds = limit(freq, 30, 12000), limit(seconds, 0.02, 10)
    if SIM:
        emit("beep", freq=freq, seconds=seconds)
        return wait(seconds)
    if not shutil.which("aplay"):
        raise BlockError("The robot has no sound player (aplay). Press “Install helpers” in the app, or use a buzzer block.")
    path = os.path.join(tempfile.gettempdir(), "studio_beep.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050)
        w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / 22050)))
                               for i in range(int(22050 * seconds))))
    subprocess.run(["aplay", "-q", path], stderr=subprocess.DEVNULL, timeout=seconds + 5, check=False)


def data_dir():
    d = os.path.expanduser("~/blocks_data")
    os.makedirs(d, exist_ok=True)
    return d


_told_file = set()


_tables, _tables_lock = {}, threading.RLock()                    # file -> {"at", "row": {what: text}}: a line that is still being filled


def save_data(name, x, what="value"):
    """Each thing gets its own column. What is saved within a second goes into the same line."""
    safe = re.sub(r"[^\w-]+", "_", text(name))[:80] or "data"
    if WINDOWS and re.fullmatch(r"(?i)con|prn|aux|nul|(com|lpt)\d", safe):
        safe += "_"              # names of devices there
    path, what, now = os.path.join(data_dir(), safe + ".csv"), text(what)[:80] or "value", time.monotonic()
    if what == "time":
        what = "time (value)"                                    # the first column is the date
    with _tables_lock:
        t = _tables.get(path)
        if t is None:
            t = _tables[path] = {"at": now, "when": time.time(), "row": {}, "lines": 0}
            _write_row(path, None)                               # says at once when the file can't be written
            if len(_tables) == 1:
                threading.Thread(target=_save_rows, daemon=True).start()
        if t["row"] and (what in t["row"] or now - t["at"] > 1):
            _write_row(path, t)
        if not t["row"]:
            t["at"], t["when"] = now, time.time()
        t["row"][what] = text(x)
    if path not in _told_file:
        _told_file.add(path)
        note(f"Saving to blocks_data/{safe}.csv in your home folder on {'this computer' if SIM else 'the robot'}.", "msg")
        emit("file", name=safe, path=path, lines=0)


def _write_row(path, t):
    """Appends the line. A new thing gets a new column: then the file is written again with it."""
    code = "utf-8-sig" if WINDOWS else "utf-8"
    try:
        head = []
        if os.path.exists(path):
            with open(path, newline="", encoding="utf-8-sig") as f:
                head = next(csv.reader(f), [])
        if t is None:
            with open(path, "a", encoding=code):
                return
        want = head + [k for k in t["row"] if k not in head[1:]] if head else ["time", *t["row"]]
        if head and want != head:
            with open(path, newline="", encoding="utf-8-sig") as f, open(path + ".tmp", "w", newline="", encoding=code) as out:
                w, old = csv.writer(out), csv.reader(f)
                next(old, None)
                w.writerow(want)
                w.writerows(line + [""] * (len(want) - len(line)) for line in old)
            os.replace(path + ".tmp", path)
        with open(path, "a", newline="", encoding=code if not head else "utf-8") as f:
            w = csv.writer(f)
            if not head:
                w.writerow(want)
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t["when"])), *(t["row"].get(k, "") for k in want[1:])])
    except PermissionError:
        if not WINDOWS:
            raise
        raise BlockError(f"I can't write to blocks_data/{os.path.basename(path)}. If it is open in another program, like Excel, close it there first.") from None
    t["row"] = {}
    t["lines"] += 1
    if t["lines"] in (1, 5) or t["lines"] % 20 == 0:
        emit("file", name=os.path.basename(path)[:-4], path=path, lines=t["lines"])


def _save_rows(everything=False):
    while True:
        with _tables_lock:
            for path, t in _tables.items():
                if t["row"] and (everything or time.monotonic() - t["at"] > 1):
                    try:
                        _write_row(path, t)
                    except (OSError, BlockError) as e:
                        t["row"] = {}
                        note(str(e))
                if everything and t["lines"]:
                    emit("file", name=os.path.basename(path)[:-4], path=path, lines=t["lines"])
        if everything or stopping.wait(0.3):
            return


# controls on the app's screen -------------------------------------------------
_buttons, _sliders = {}, {}
_pad = {"axes": {}, "buttons": {}}
_fake = {}
_faked = {}                          # the last value of each, also when it is over


def screen_button(name):
    return bool(_buttons.get(name))


def screen_slider(name):
    return _sliders.get(name, 50)


# --------------------------------------------------------------------------
# Practice world: a robot in a room (cm and degrees; y points down, 0 degrees is to the right, turning left counts up)
# --------------------------------------------------------------------------
LIVING = {"v": 1, "id": "living", "name": "Living room", "w": 400, "h": 300, "start": [60, 135, 0],      # = WORLDS.living in static/worlds.js
          "boxes": [[130, 45, 42, 38], [270, 150, 40, 70], [90, 200, 60, 35]],
          "balls": {"red": [345, 60], "green": [40, 270], "blue": [215, 205], "yellow": [105, 30], "orange": [245, 105], "purple": [150, 190]},
          "zones": []}


def _finite(values, n):
    """n plain numbers, or ValueError."""
    out = [float(x) for x in values if not isinstance(x, (bool, str))]
    if len(out) != n or not all(math.isfinite(x) for x in out):
        raise ValueError(f"{n} numbers expected")
    return out


class SimWorld:
    R = 11.0

    def __init__(self, data=None):
        try:
            self._load(LIVING if data is None else data)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            note("The practice room could not be read, so this is the living room.")
            self._load(LIVING)
        self.visits = self.met = None                # somebody who comes by: see visitor()
        self.bumped, self.hits, self.near = False, [], 0.0       # hits: bumps that still have to be reported

    def _load(self, d):
        self.W, self.H = _finite((d["w"], d["h"]), 2)
        if not (100 <= self.W <= 1000 and 100 <= self.H <= 1000):
            raise ValueError("size")
        self.id, self.name = str(d.get("id") or ""), str(d.get("name") or "")
        self.boxes = [_finite(b, 4) for b in d.get("boxes") or []]
        self.balls = {str(c): _finite(p, 2) for c, p in (d.get("balls") or {}).items()}
        self.zones = [dict(z) for z in d.get("zones") or []]              # painted on the floor: nothing to bump into
        self.fakes = {str(q): x for q, x in (d.get("fakes") or {}).items() if isinstance(x, (int, float, str))}
        real = d.get("real") or {}                   # imitates a robot that is faster or slower than it thinks
        self.k_lin, self.k_ang = _finite((real.get("lin", 1), real.get("ang", 1)), 2)
        x, y, deg = _finite((list(d["start"]) + [0])[:3], 3)
        self.x, self.y = self._free_near(x, y)
        self.th = math.radians(deg) % (2 * math.pi)
        self.start = [self.x, self.y, deg]

    def _free_near(self, x, y):
        x, y = self._inside(x, y)
        if not self._blocked(x, y):
            return x, y
        spots = [(i, j) for i in range(15, int(self.W - 14), 5) for j in range(15, int(self.H - 14), 5) if not self._blocked(i, j)]
        return min(spots, key=lambda p: math.hypot(p[0] - x, p[1] - y), default=(x, y))

    def _inside(self, x, y, margin=R):
        return min(max(x, margin), self.W - margin), min(max(y, margin), self.H - margin)

    def _blocked(self, x, y, boxes=None):
        r = self.R
        if not (r <= x <= self.W - r and r <= y <= self.H - r):
            return True
        return any(bx - r < x < bx + w + r and by - r < y < by + h + r for bx, by, w, h in (self.boxes if boxes is None else boxes))

    def step(self, lin, ang, dt):
        """Move for dt seconds. Returns the cm driven."""
        self.th = (self.th + ang * dt) % (2 * math.pi)
        d = lin * 100 * dt
        way = self._way(0 if d > 0 else 180, self.R)
        hit = d != 0 and abs(d) > way + 1e-7         # just touching is not a bump
        if hit and not self.bumped:
            self.hits.append({"x": round(self.x, 1), "y": round(self.y, 1), "blocks": sorted(set(_active.values()))})
        # steps differ in length, on Windows a lot: one that still fits before the wall does not end this bump
        self.bumped = hit or self.bumped and d != 0 and way < self.near
        if hit:
            self.near = abs(d)
            return 0.0
        self.x, self.y = self.x + math.cos(self.th) * d, self.y - math.sin(self.th) * d
        return abs(d)

    def _way(self, deg, grow=0.0):
        """How far a thin line from the robot's middle gets. With grow = R: how far the robot itself can drive that way."""
        a = self.th + math.radians(deg)
        dx, dy = math.cos(a), -math.sin(a)
        best = 1e9
        for p, d, size in ((self.x, dx, self.W), (self.y, dy, self.H)):
            if abs(d) > 1e-9:
                best = min(best, max(0.0, ((size - grow if d > 0 else grow) - p) / d))
        for bx, by, w, h in self.boxes:
            t0, t1 = -1e9, 1e9
            for p, d, lo, hi in ((self.x, dx, bx - grow, bx + w + grow), (self.y, dy, by - grow, by + h + grow)):
                if abs(d) < 1e-9:
                    if not lo < p < hi:
                        t0 = 1e9
                else:
                    a0, a1 = sorted(((lo - p) / d, (hi - p) / d))
                    t0, t1 = max(t0, a0), min(t1, a1)
            if t0 <= t1 and t1 > 1e-6:               # touching it and driving away is free
                best = min(best, max(0.0, t0))
        return best

    def ray(self, deg):
        """Distance in cm from the robot's edge in a direction (0 = front, 90 = left)."""
        return max(0.0, self._way(deg) - self.R)

    def front(self, back=False):
        """What a distance sensor sees: the nearest thing in a cone, and never more than the way the robot can really drive."""
        mid = 180 if back else 0
        return min(self._way(mid, self.R), *(self.ray(mid + a) for a in range(-16, 17, 4)))

    # ---- somebody who comes by now and then, for programs that look for people
    VISIT = 14.0                                     # seconds from one visit to the next: 4 without anybody, 10 to come and go

    def visitor(self):
        """(x, y) of a person in the room, or None. The first visit begins a few seconds after somebody asked."""
        if self.visits is None:
            far = lambda p: math.hypot(p[0] - self.x, p[1] - self.y)  # noqa: E731
            ahead = lambda p: abs(_side_of(math.degrees(math.atan2(self.y - p[1], p[0] - self.x) - self.th))) < 40  # noqa: E731
            free = [(i, j) for i in range(20, int(self.W - 19), 10) for j in range(20, int(self.H - 19), 10) if not self._blocked(i, j)]
            clear = lambda a, b: not any(self._blocked(a[0] + (b[0] - a[0]) * k / 20, a[1] + (b[1] - a[1]) * k / 20) for k in range(21))  # noqa: E731
            near = min([p for p in free if ahead(p) and far(p) > 60] or free or [(self.W / 2, self.H / 2)], key=lambda p: abs(far(p) - 90))
            door = max([p for p in free if clear(near, p)] or [near], key=lambda p: math.dist(p, near))
            self.visits = time.monotonic(), door, near
        since, door, near = self.visits
        t = (time.monotonic() - since) % self.VISIT - 4
        if t < 0:
            return None
        k = (1 - math.cos(t / 10 * 2 * math.pi)) / 2             # in, and out again
        return door[0] + (near[0] - door[0]) * k, door[1] + (near[1] - door[1]) * k

    def people(self):
        """What a radar in front of the robot reports: it sees 60 degrees to both sides."""
        p, now = self.visitor(), time.monotonic()
        _view["who"] = [round(p[0]), round(p[1])] if p else None
        if not p:
            self.met = None
            return []
        d, a = math.hypot(p[0] - self.x, p[1] - self.y), _side_of(math.degrees(math.atan2(self.y - p[1], p[0] - self.x) - self.th))
        old = self.met
        if old is None or now - old[0] > 0.2:
            self.met = now, d, (old[1] - d) / (now - old[0]) if old and now - old[0] < 1 else 0.0
        return [(d, a, self.met[2])] if abs(a) <= 60 else []

    def visitor_ray(self, deg):
        """How far the laser gets until it hits the visitor (as in ray). Only when somebody comes by at all."""
        p = self.visits and self.visitor()
        _view["who"] = [round(p[0]), round(p[1])] if p else None
        if not p:
            return 1e9
        d, a = math.hypot(p[0] - self.x, p[1] - self.y), _side_of(math.degrees(math.atan2(self.y - p[1], p[0] - self.x) - self.th) - deg)
        side = d * math.sin(math.radians(a))
        return 1e9 if abs(a) > 90 or abs(side) > 14 else max(0.0, d * math.cos(math.radians(a)) - math.sqrt(14 ** 2 - side ** 2) - self.R)

    def ball(self, color):
        """(position -100..100, size %) of a coloured ball in the practice camera, or None."""
        if color not in self.balls:
            return None
        bx, by = self.balls[color]
        dist = math.hypot(bx - self.x, by - self.y)
        ang = math.degrees(math.atan2(-(by - self.y), bx - self.x) - self.th)
        ang = (ang + 180) % 360 - 180
        if abs(ang) > 32 or self.ray(ang) + self.R < dist - 8:
            return None
        return -ang / 32 * 100, min(100.0, 900 / max(dist, 9))

    def place(self, what, x, y, deg=None):
        """Put the robot, "ball:red" or "box:0" somewhere else, as far as that is possible."""
        x, y = _finite((x, y), 2)
        kind, _, which = str(what).partition(":")
        if kind == "robot":
            x, y = self._inside(x, y)
            if not self._blocked(x, y):
                self.th = self.th if deg is None else math.radians(_finite((deg,), 1)[0]) % (2 * math.pi)
                self.x, self.y, self.bumped = x, y, False
        elif kind == "ball" and which in self.balls:
            self.balls = {**self.balls, which: list(self._inside(x, y, 0))}
        elif kind == "box" and which.isdigit() and int(which) < len(self.boxes):
            _x, _y, w, h = self.boxes[int(which)]
            box = [max(0.0, min(x, self.W - w)), max(0.0, min(y, self.H - h)), w, h]
            if not self._blocked(self.x, self.y, [box]):         # never on top of the robot: it could not get out
                self.boxes = [box if i == int(which) else b for i, b in enumerate(self.boxes)]


def _file_arg(flag):
    """The JSON file named after a flag on the command line, or None without that flag. ValueError when it can't be read."""
    if flag not in sys.argv:
        return None
    try:
        with open(sys.argv[sys.argv.index(flag) + 1], encoding="utf-8") as f:
            return json.load(f)
    except (OSError, IndexError) as e:
        raise ValueError(str(e)) from None


def _practice_world():
    try:
        return SimWorld(_file_arg("--world"))
    except ValueError:
        return SimWorld({"w": 0})                    # says so and takes the living room


world = _practice_world() if SIM else None
if SIM:
    _fake.update(world.fakes)


# --------------------------------------------------------------------------
# GPIO pins (Linux character device, no library needed)
# --------------------------------------------------------------------------
N2_LINES = {44: 49, 46: 50, 45: 51, 47: 52, 26: 53, 42: 60, 32: 61, 7: 62, 27: 63, 28: 64, 16: 65, 18: 66, 22: 67, 11: 68,
            13: 69, 33: 70, 35: 71, 15: 72, 19: 73, 21: 74, 24: 75, 23: 76, 8: 77, 10: 78, 29: 79, 31: 80, 12: 81, 3: 82,
            5: 83, 36: 84}
SPECIAL_PINS = {3: "I2C data", 5: "I2C clock", 27: "I2C data 2", 28: "I2C clock 2", 8: "serial TX", 10: "serial RX"}
_CHIPINFO, _LINEINFO, _LINEHANDLE, _LINEEVENT = 0x8044B401, 0xC048B402, 0xC16CB403, 0xC030B404
_GETVAL, _SETVAL = 0xC040B408, 0xC040B409


def find_pins():
    """{pin number: {"chip", "line", "used"}} for every header pin the kernel names."""
    pins, model = {}, _read("/proc/device-tree/model")
    for chip in sorted(glob.glob("/dev/gpiochip*")):
        try:
            fd = os.open(chip, os.O_RDWR | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            info = bytearray(68)
            fcntl.ioctl(fd, _CHIPINFO, info)
            label, lines = info[32:64].split(b"\0")[0].decode(), struct.unpack_from("I", info, 64)[0]
            names = {}
            for i in range(lines):
                li = bytearray(struct.pack("II32s32s", i, 0, b"", b""))
                fcntl.ioctl(fd, _LINEINFO, li)
                _o, flags, name, who = struct.unpack("II32s32s", bytes(li))
                ours = who.split(b"\0")[0] in (b"blocks", b"echo")      # the program that started by itself: it ends before another one runs
                names[i] = (name.split(b"\0")[0].decode(), bool(flags & 1) and not ours)
            for i, (name, used) in names.items():
                m = re.fullmatch(r"(?:PIN_?|GPIO)(\d+)", name)
                if m:
                    pins[int(m.group(1))] = {"chip": chip, "line": i, "used": used}
            if "ODROID-N2" in model.upper() and lines >= 85 and not any(n.startswith("PIN_") for n, _ in names.values()):
                off = 1 if lines == 86 else 0                # Hardkernel's 4.9 kernel has an extra line at the start
                for pin, line in N2_LINES.items():          # older kernels don't name the pins
                    pins[pin] = {"chip": chip, "line": line + off, "used": names[line + off][1]}
            _ = label
        except OSError:
            pass
        finally:
            os.close(fd)
    return pins


def _read(path):
    try:
        with open(path, errors="replace") as f:
            return f.read().replace("\0", "").strip()
    except OSError:
        return ""


class Pins:
    def __init__(self):
        self.lock = threading.RLock()
        self.map = None
        self.open = {}          # pin -> (mode, fd)
        self.pwm = {}           # pin -> [on seconds, period]
        self.state = {}

    def _where(self, pin):
        pin = int(num(pin))
        if self.map is None:
            self.map = find_pins()
        if pin not in self.map:
            if not self.map:
                raise BlockError("I can't reach the robot's pins. Open Robot and fix “Access to USB devices and sensors”, then reconnect.")
            raise BlockError(f"Pin {pin} can't be switched (it may be power, ground or analog). Usable pins: "
                             + ", ".join(str(p) for p in sorted(self.map)))
        return pin, self.map[pin]

    def _handle(self, pin, mode):
        pin, where = self._where(pin)
        have = self.open.get(pin)
        if have and have[0] == mode:
            return have[1]
        if have:
            os.close(have[1])
            del self.open[pin]
        flag_sets = {"out": (2,), "in": (1,), "button": (1 | 1 << 5, 1)}[mode]     # button: ask for the pull-up resistor
        err = None
        chip = os.open(where["chip"], os.O_RDWR | os.O_CLOEXEC)
        try:
            for flags in flag_sets:
                req = bytearray(364)
                struct.pack_into("I", req, 0, where["line"])
                struct.pack_into("I", req, 256, flags)
                req[324:336] = b"blocks\0\0\0\0\0\0"
                struct.pack_into("I", req, 356, 1)
                try:
                    fcntl.ioctl(chip, _LINEHANDLE, req)
                    fd = struct.unpack_from("i", req, 360)[0]
                    self.open[pin] = (mode, fd)
                    return fd
                except OSError as e:
                    err = e
        finally:
            os.close(chip)
        raise BlockError(f"Pin {pin} is in use by something else ({err.strerror}).")

    def write(self, pin, on):
        pin = int(num(pin))
        if self.state.get(pin) != bool(on):
            self.state[pin] = bool(on)
            show_live(f"pin {pin}", "on" if on else "off", "pin")
        if SIM:
            return
        with self.lock:
            data = bytearray(64)
            data[0] = 1 if on else 0
            fcntl.ioctl(self._handle(pin, "out"), _SETVAL, data)

    def _raw(self, pin, on):
        data = bytearray(64)
        data[0] = on
        fcntl.ioctl(self.open[pin][1], _SETVAL, data)

    def read(self, pin, mode="in"):
        pin = int(num(pin))
        if SIM:
            x = bool(_fake.get(f"pin {pin}", self.state.get(pin, 0) if mode == "in" else 0))
            return (not x) if mode == "button" else x
        with self.lock:
            have = self.open.get(pin)
            if mode == "in" and have and have[0] == "out":       # our own output: say what we set, don't let go of it
                p = self.pwm.get(pin)
                return bool(p[0]) if p else self.state.get(pin, False)
            data = bytearray(64)
            fcntl.ioctl(self._handle(pin, mode), _GETVAL, data)
            return bool(data[0])

    def pulse(self, pin, on_time, period):
        """Repeating pulses in the background (dimming, motor speed, servos)."""
        pin = int(num(pin))
        if SIM:
            return
        with self.lock:
            self._handle(pin, "out")
            fresh = pin not in self.pwm
            self.pwm[pin] = [on_time, period]
        if fresh:
            threading.Thread(target=self._pulser, args=(pin,), daemon=True).start()

    def _pulser(self, pin):
        nxt = time.perf_counter()
        while not stopping.is_set():
            on_time, period = self.pwm[pin]
            if on_time is None:
                del self.pwm[pin]
                return
            if on_time > 0:
                self._raw(pin, 1)
                end = nxt + on_time
                if on_time < period:
                    slack = end - time.perf_counter() - 0.0004
                    if slack > 0:
                        time.sleep(slack)
                    while time.perf_counter() < end:
                        pass
            if on_time < period:
                self._raw(pin, 0)
            nxt += period
            rest = nxt - time.perf_counter()
            if rest > 0:
                time.sleep(rest)
            else:
                nxt = time.perf_counter()

    def all_off(self):
        for pin, (mode, _fd) in list(self.open.items()):
            if mode == "out":
                try:
                    self._raw(pin, 0)
                except OSError:
                    pass


pins = Pins()


def set_pin(pin, on):
    p = int(num(pin))
    if p in pins.pwm:
        pins.pwm[p][0] = None
        time.sleep(0.03)
    pins.write(pin, on)


def toggle_pin(pin):
    set_pin(pin, not pins.state.get(int(num(pin)), False))


def blink_pin(pin, times, seconds):
    for _ in range(int(num(times))):
        set_pin(pin, True)
        wait(num(seconds) / 2)
        set_pin(pin, False)
        wait(num(seconds) / 2)


def pin_is_on(pin):
    return pins.read(pin)


def button_pressed(pin):
    """A push button between the pin and ground (the computer's internal resistor pulls the pin up)."""
    x = not pins.read(pin, "button")
    show_live(f"button on pin {int(num(pin))}", "pressed" if x else "not pressed", "")
    return x


def dim_pin(pin, percent):
    percent = limit(percent, 0, 100)
    show_live(f"pin {int(num(pin))}", percent, "%")
    pins.pulse(pin, percent / 100 * 0.01, 0.01)


def buzzer(pin, freq, seconds):
    freq = limit(freq, 30, 4000)
    if SIM:
        emit("beep", freq=freq, seconds=num(seconds))
    pins.pulse(pin, 0.5 / freq, 1 / freq)
    wait(seconds)
    set_pin(pin, False)


_servo_at = {}


def servo(target, angle):
    """target: a pin number, or "i2c:<bus>:<addr>:<channel>" for a PCA9685 servo board."""
    angle = limit(angle, 0, 180)
    name = f"servo {str(target).rsplit(':', 1)[-1]}"
    show_live(name, angle, "°")
    _servo_at[str(target)] = angle
    if SIM:
        return
    width = 0.0005 + angle / 180 * 0.0019
    if str(target).startswith("i2c:"):
        _tag, bus, addr, ch = str(target).split(":")
        device("pca9685", int(bus), int(addr, 16)).pulse(int(ch), width)
    else:
        pins.pulse(target, width, 0.02)


def servo_slowly(target, angle, seconds):
    a0, a1 = _servo_at.get(str(target), 90), limit(angle, 0, 180)
    steps = max(1, int(num(seconds) / 0.04))
    for i in range(1, steps + 1):
        servo(target, a0 + (a1 - a0) * i / steps)
        wait(num(seconds) / steps)


_echo_rose = {}                  # echo pin -> when an echo began that did not end yet
_ping_lock = threading.Lock()


def _echo_line(echo):
    """(pin, file) that reports when the echo pin changes, with the kernel's exact time stamps."""
    pin, where = pins._where(echo)
    if pin in pins.open:
        os.close(pins.open.pop(pin)[1])
    chip = os.open(where["chip"], os.O_RDWR | os.O_CLOEXEC)
    req = bytearray(struct.pack("III32si", where["line"], 1, 3, b"echo", 0))
    try:
        fcntl.ioctl(chip, _LINEEVENT, req)
    except OSError as e:
        raise BlockError(f"Pin {pin} is in use by something else ({e.strerror}).") from None
    finally:
        os.close(chip)
    return pin, struct.unpack_from("i", req, 44)[0]


def _line_high(fd):
    data = bytearray(64)
    fcntl.ioctl(fd, _GETVAL, data)
    return bool(data[0])


def ping(trig, echo):
    """One measurement of an HC-SR04 style sensor: ("ok", cm), ("far", None) = open space, or ("dead", None) = it doesn't answer."""
    with _ping_lock:                                 # one at a time: they would hear each other
        with pins.lock:                              # not while waiting for the echo: the motors use the pins too
            pins.write(trig, False)
            pin, fd = _echo_line(echo)
        try:
            time.sleep(0.002)
            if _line_high(fd):                       # cheap sensors hold the line for up to 0.2 s when nothing came back
                return ("far" if time.monotonic() - _echo_rose.get(pin, -1e9) < 0.3 else "dead"), None
            _echo_rose.pop(pin, None)
            with pins.lock:
                tp = int(num(trig))
                pins._raw(tp, 1)
                stop = time.perf_counter() + 0.00001
                while time.perf_counter() < stop:
                    pass
                pins._raw(tp, 0)
            rise, until = None, time.monotonic() + 0.06
            while time.monotonic() < until:
                if select.select([fd], [], [], 0.05)[0]:
                    stamp, kind = struct.unpack_from("QI", os.read(fd, 16))
                    if kind == 1:
                        rise = stamp
                        _echo_rose[pin] = time.monotonic()
                    elif rise is not None:
                        _echo_rose.pop(pin, None)
                        cm = (stamp - rise) / 1e9 * 34300 / 2
                        if cm < 1.5:                             # a spark from the motors, not an echo: keep listening
                            rise = None
                            continue
                        return ("ok", cm) if cm < 450 else ("far", None)
            return ("dead" if rise is None else "far"), None
        finally:
            os.close(fd)


def ultrasonic(trig, echo):
    """HC-SR04 style sensor. Uses the kernel's edge timestamps, so it is accurate even in Python."""
    if SIM:
        d = _sim_value("distance")
    else:
        d = ping(trig, echo)[1]
        time.sleep(0.02)
    show_live("distance", d, "cm")
    return d


_ultra, _ultra_read, _ultra_missed, _ultra_lock = {}, {}, {}, threading.Lock()      # by source id; _ultra: when it last answered


def _ultra_distance(source):
    """The robot's own ultrasonic sensor: a new measurement at most every 60 ms, whoever asks."""
    with _ultra_lock:
        t, d = _ultra_read.get(source, (-1e9, None))
        if time.monotonic() - t > 0.06:
            state, d = ping(*source.split(":")[1:3])
            t = time.monotonic()
            _ultra_read[source] = t, d
            if state == "dead":
                _ultra_missed[source] = _ultra_missed.get(source, 0) + 1
            else:
                _ultra[source], _ultra_missed[source] = t, 0
        return d


def _adc(at):
    """The chip of "i2c:bus:address:input", and the number of the input. Other chips than the ADS1115 stand at the end: ":dfr0566"."""
    _t, bus, addr, ch, *kind = str(at).split(":")
    return device(kind[0] if kind else "ads1115", int(bus), int(addr, 16)), int(ch)


def analog(source):
    """0-100 % from an analog input (the computer's own ADC pins, an ADS1115 module or DFRobot's expansion hat)."""
    if source == "auto" and not SIM:
        source = next((a["id"] for a in inventory()["analog"]), "")
    if SIM:
        x = _fake.get("analog", 60)
    elif str(source).startswith("i2c:"):
        chip, ch = _adc(source)
        x = chip.percent(ch)
    else:
        m = re.fullmatch(r"iio:(\d+):(\d+)", str(source))
        found = m and _read(f"/sys/bus/iio/devices/iio:device{m[1]}/in_voltage{m[2]}_raw")
        if not found:
            raise BlockError("No analog input found. The N2 has two (pins 37 and 40, up to 1.8 V), or add an ADS1115 module.")
        x = num(found) / 4095 * 100
    show_live("analog", x, "%")
    return round(x, 1)


def _volts(at):
    """The voltage at an analog input."""
    if str(at).startswith("i2c:"):
        chip, ch = _adc(at)
        return chip.volts(ch)
    m = re.fullmatch(r"iio:(\d+):(\d+)", str(at))
    raw = m and _read(f"/sys/bus/iio/devices/iio:device{m[1]}/in_voltage{m[2]}_raw")
    if not raw:
        raise OSError(6, "this analog input is gone")
    each = _read(f"/sys/bus/iio/devices/iio:device{m[1]}/in_voltage{m[2]}_scale") or _read(f"/sys/bus/iio/devices/iio:device{m[1]}/in_voltage_scale")
    return num(raw) * (num(each) / 1000 if each else 1.8 / 4095)


# Sensors that can't say who they are. The user picks them from a list (static/sensors.js has the same names) and they are kept in robot.json.
# kind: (what it measures, usual voltages of the calibration, volts -> value). c also has s: the voltage that feeds the sensor
def _between(v, a, b):
    return max(0.0, min(100.0, (v - a) / (b - a) * 100)) if a != b else 0.0


def _tds(v, c):
    return (133.42 * v ** 3 - 255.86 * v ** 2 + 857.39 * v) * 0.5 / (1 + 0.02 * (c["t"] - 25))


O2_WATER = [14.46, 14.22, 13.82, 13.44, 13.09, 12.74, 12.42, 12.11, 11.81, 11.53, 11.26, 11.01, 10.77, 10.53, 10.30, 10.08, 9.86, 9.66, 9.46, 9.27, 9.08, 8.90, 8.73, 8.57,
            8.41, 8.25, 8.11, 7.96, 7.82, 7.69, 7.56, 7.43, 7.30, 7.18, 7.07, 6.95, 6.84, 6.73, 6.63, 6.53, 6.41]      # mg/L that water holds at 0 to 40 °C


def _pt100(v, boil):
    """boil: the voltage in boiling water. The boards differ a little."""
    k = boil * 279.726
    ohm = (1800.0 * v + 18 * k) / ((0.18 * k - v) or 1)
    return (-3.9083e-3 + math.sqrt(max(0.0, 3.9083e-3 ** 2 + 4 * 5.775e-7 * (1 - ohm / 100)))) / (-2 * 5.775e-7)


PICKED = {
    "soil": ("moisture", {"dry": 2.54, "wet": 1.27}, lambda v, c: _between(v, c["dry"], c["wet"])),
    "soil_long": ("moisture", {"dry": 2.6, "wet": 0.0}, lambda v, c: _between(v, c["dry"], c["wet"])),
    "soil_prongs": ("moisture", {"dry": 0.0, "wet": 2.5}, lambda v, c: _between(v, c["dry"], c["wet"])),
    "lux": ("light", {}, lambda v, c: v * 200),
    "bright": ("level", {"dark": 0.0, "bright": None}, lambda v, c: _between(v, c["dark"], c["bright"] or c["s"])),
    "sound": ("sound", {}, lambda v, c: v * 50),
    "mic": ("level", {}, lambda v, c: min(100.0, v / c["s"] * 100)),
    "ph": ("ph", {"ph7": 1.5, "ph4": 2.03244}, lambda v, c: 7 - (v - c["ph7"]) * 3 / ((c["ph4"] - c["ph7"]) or 1)),
    "ph_5v": ("ph", {"ph7": 2.0}, lambda v, c: 7 + 3.5 * (v - c["ph7"])),
    "tds": ("tds", {}, _tds),
    "turbidity": ("turbidity", {"clean": 4.2}, lambda v, c: (lambda x: 3000.0 if x < 2.5 else max(0.0, min(3000.0, -1120.4 * x * x + 5742.3 * x - 4352.9)))(v * 4.2 / (c["clean"] or 4.2))),
    "ec": ("ec", {"ec1413": 0.2317}, lambda v, c: v / (c["ec1413"] or 0.2317) * 1.413 / (1 + 0.0185 * (c["t"] - 25))),
    "ec10": ("ec", {"ec1288": 0.2932}, lambda v, c: v / (c["ec1288"] or 0.2932) * 12.9 / (1 + 0.0185 * (c["t"] - 25))),
    "water_o2": ("water_o2", {"air": 1.6}, lambda v, c: None if c["air"] + 0.035 * (c["t"] - 25) < 0.1 else v / (c["air"] + 0.035 * (c["t"] - 25)) * O2_WATER[int(max(0, min(40, c["t"])))]),
    "orp": ("orp", {"zero": 2.0}, lambda v, c: (c["zero"] - v) * 1000), "orp_pro": ("orp", {"zero": 2.48}, lambda v, c: (v - c["zero"]) * 1000),
    "water_press": ("water_press", {"zero": 0.5}, lambda v, c: max(0.0, (v - c["zero"]) * 400)),
    "co2_ir": ("co2", {}, lambda v, c: None if v < 0.39 else max(0.0, (v - 0.4) * 3125)),
    "co2_hot": ("co2", {"fresh": 2.754}, lambda v, c: 400.0 if v >= c["fresh"] else None if v < c["fresh"] - 0.502 else min(10000.0, 10 ** (2.602 + (c["fresh"] - v) / 8.5 / 0.0422))),
    "uv": ("uv", {}, lambda v, c: max(0.0, v * 10)),
    "sharp80": ("distance", {}, lambda v, c: None if v < 0.36 else max(5.0, 27.61 * v ** -1.17)),
    "sharp150": ("distance", {}, lambda v, c: None if v < 0.41 else max(15.0, 62.389 / v - 1.1)),
    "sharp30": ("distance", {}, lambda v, c: None if v < 0.4 else max(3.0, 13.0 / v - 0.42)),
    "sonar_analog": ("distance", {}, lambda v, c: None if v / c["s"] > 0.985 else v / c["s"] * 520),
    "flame": ("level", {"usual": 0.0}, lambda v, c: _between(v, c["usual"], c["s"])),
    "lm35": ("temperature", {}, lambda v, c: v * 100), "pt100": ("temperature", {"boil": 0.7897}, lambda v, c: _pt100(v, c["boil"])), "ir_temp": ("hottest", {}, lambda v, c: v * 150 - 70),
    "wind": ("wind", {}, lambda v, c: v * 6), "vane": ("angle", {"north": 0.0}, lambda v, c: ((v - c["north"]) / c["s"] * 360) % 360),
    "gas": ("gas", {"clean": 0.0}, lambda v, c: _between(v, c["clean"], c["s"])),
    "rain": ("level", {"dry": 0.0, "wet": None}, lambda v, c: _between(v, c["dry"], c["wet"] or 0.9 * c["s"])),
    "knob": ("angle", {}, lambda v, c: v / c["s"] * 300), "knob10": ("angle", {}, lambda v, c: v / c["s"] * 3600), "slider": ("level", {}, lambda v, c: _between(v, 0, c["s"])),
    "stick": ("level", {"middle": None}, lambda v, c: (lambda x: 0.0 if abs(x) < 5 else max(-100.0, min(100.0, x)))((v - (c["middle"] or c["s"] / 2)) / (c["s"] / 2) * 100)),
    "grey": ("level", {"black": 0.0, "white": None}, lambda v, c: _between(v, c["black"], c["white"] or c["s"])),
    "force": ("level", {"none": 0.0, "hard": 3.0}, lambda v, c: _between(v, c["none"], c["hard"])),
    **{f"amps{a}": ("current", {"zero": None}, lambda v, c, k=k: (v - (c["zero"] or c["s"] / 2)) / (k * c["s"] / 5) * 1000) for a, k in ((5, 0.185), (20, 0.1), (30, 0.066), (50, 0.04))},
    **{f"clamp{a}": ("current", {}, lambda v, c, a=a: v * 353.5 * a) for a in (5, 10, 20)},
    "ma420": ("current", {}, lambda v, c: v / 0.12), "volt25": ("voltage", {}, lambda v, c: v * 5),
    "other": ("level", {"low": 0.0, "high": None}, lambda v, c: _between(v, c["low"], c["high"] or c["s"])),
}
# on/off sensors on a pin. kind: (the level when it notices something, does it need the resistor inside the computer, is it only a short pulse)
SWITCHES = {"pir": (1, 0, 0), "microwave": (0, 0, 0), "radar_out": (1, 0, 0), "tilt": (1, 0, 0), "vibration": (0, 0, 1), "shake_arrow": (0, 1, 1), "sw420": (1, 0, 1), "hall": (0, 1, 0), "reed": (0, 1, 0),
            "touch": (1, 0, 0), "bumper": (0, 1, 0), "button": (1, 0, 0), "button_gnd": (0, 1, 0), "line": (0, 0, 0), "obstacle": (0, 1, 0), "obstacle_pnp": (1, 0, 0), "edge": (1, 0, 0),
            "liquid": (1, 0, 0), "dirty_water": (0, 0, 0), "conductor": (1, 0, 0), "gas_alarm": (0, 0, 0), "flame_do": (0, 0, 0), "sound_do": (1, 0, 1), "other_pin": (1, 0, 0)}


def _own_sensor(source):
    """The entry of robot.json for "own:<id>"."""
    x = next((x for x in (profile() or {}).get("sensors") or [] if "own:" + x["id"] == source), None)
    if x is None:
        raise BlockError("This sensor is not in the list of the robot any more. Add it again on the Robot page.")
    return x


_own_ok = {}                         # source -> did the last reading work


def _read_own(source):
    """What a picked sensor measures, or None when it gives no reading."""
    x = _own_sensor(source)
    _q, usual, fn = PICKED[x["kind"]]
    c = {"s": x.get("supply", 3.3), "t": 25.0, **usual, **x.get("cal", {})}
    try:
        if x["kind"] == "mic":                                   # how far the signal swings
            got = [_volts(x["at"]) for _ in range(12)]
            v = max(got) - min(got)
        else:
            v = _volts(x["at"])
            if x["kind"].startswith("sharp") and v * x.get("divide", 1) < 0.03:
                raise OSError(5, "no signal")
        _own_ok[source] = True
        return fn(v * x.get("divide", 1), c)
    except (OSError, BlockError, ZeroDivisionError):
        _own_ok[source] = False
        return None


def own_volts(source):
    """For calibrating: the voltage a picked sensor gives now."""
    x = _own_sensor(source)
    return _volts(x["at"]) * x.get("divide", 1)


class _Switch:
    """An on/off sensor. The kernel notes every change, so a pulse of a thousandth of a second is not missed."""

    def __init__(self, x):
        self.high, pull, self.pulse = SWITCHES[x["kind"]]
        self.high = self.high != bool(x.get("flip"))
        self.pin, where = pins._where(x["pin"])
        if self.pin in pins.open:
            os.close(pins.open.pop(self.pin)[1])
        self.last, err = -9.0, None
        chip = os.open(where["chip"], os.O_RDWR | os.O_CLOEXEC)
        try:
            for flags in (1 | 1 << 5, 1) if pull else (1,):
                req = bytearray(struct.pack("III32si", where["line"], flags, 3, b"blocks", 0))
                try:
                    fcntl.ioctl(chip, _LINEEVENT, req)
                    self.fd = struct.unpack_from("i", req, 44)[0]
                    return
                except OSError as e:
                    err = e
        finally:
            os.close(chip)
        raise BlockError(f"Pin {self.pin} is in use by something else ({err.strerror}).")

    def on(self):
        now = time.monotonic()
        while select.select([self.fd], [], [], 0)[0]:
            if len(e := os.read(self.fd, 16)) == 16 and (struct.unpack("QI", e[:12])[1] == 1) == self.high:      # 1: it went up
                at = struct.unpack("Q", e[:8])[0]
                if ((time.time_ns() if at > 10 ** 18 else time.monotonic_ns()) - at) < 2e9:
                    self.last = now
        return _line_high(self.fd) == self.high or now - self.last < (0.5 if self.pulse else 0.1)


_switches, _switches_lock = {}, threading.Lock()


def noticed(source="auto"):
    """Does an on/off sensor (somebody moves, a magnet, water ...) notice something now?"""
    if SIM:
        x, name = bool(_fake.get("notice " + source, _fake.get("notice", 0))), "sensor on a pin"
        l = (profile() or {}).get("sensors") or []
        name = next((y["name"] for y in l if "own:" + y["id"] == source), name)
    else:
        if source == "auto":
            source = next((y["id"] for y in inventory()["switches"]), "")
            if not source:
                raise BlockError("No on/off sensor is set up. Press “Add a sensor” on the Robot page and choose yours.")
        y = _own_sensor(source)
        name = y["name"]
        with _switches_lock:
            if source not in _switches:
                _switches[source] = _Switch(y)
            x = _switches[source].on()
    show_live(name, "yes" if x else "no", "")
    return x


# --------------------------------------------------------------------------
# I2C bus and sensors
# --------------------------------------------------------------------------
class _I2cMsg(ctypes.Structure):
    _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16), ("len", ctypes.c_uint16), ("buf", ctypes.c_void_p)]


class _I2cRdwr(ctypes.Structure):
    _fields_ = [("msgs", ctypes.POINTER(_I2cMsg)), ("n", ctypes.c_uint32)]


class I2c:
    """One device on an I2C bus."""

    def __init__(self, bus, addr):
        self.addr, self.where = addr, f"{bus}:0x{addr:02x}"
        self.fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR | os.O_CLOEXEC)

    def xfer(self, write=b"", read=0):
        msgs, w, r = [], ctypes.create_string_buffer(bytes(write), max(1, len(write))), ctypes.create_string_buffer(max(1, read))
        if write:
            msgs.append(_I2cMsg(self.addr, 0, len(write), ctypes.addressof(w)))
        if read:
            msgs.append(_I2cMsg(self.addr, 1, read, ctypes.addressof(r)))
        arr = (_I2cMsg * len(msgs))(*msgs)
        fcntl.ioctl(self.fd, 0x0707, _I2cRdwr(arr, len(msgs)))
        return r.raw[:read]

    def get(self, reg, n=1):
        return self.xfer(bytes([reg]), n)

    def u8(self, reg):
        return self.get(reg)[0]

    def u16(self, reg):
        return int.from_bytes(self.get(reg, 2), "big")

    def s16(self, reg):
        return int.from_bytes(self.get(reg, 2), "big", signed=True)

    def put(self, reg, *vals):
        self.xfer(bytes([reg, *vals]))

    def close(self):
        os.close(self.fd)


I2cOpen = I2c        # tests replace this with a pretend bus


class Sensor:
    label, quantities = "sensor", ()

    def __init__(self, dev):
        self.d, self.lock = dev, threading.RLock()               # one for each: a slow sensor must not hold up a fast one
        self.wake()

    def wake(self):
        self.awake = False                                       # stays so when a loose wire interrupts it: then it is tried again
        self.start()
        self.awake = True

    def start(self):
        pass


GRAVITY = ("gforce", "grav_x", "grav_y", "grav_z")
MAGNETIC = ("heading", "magnet", "mag_x", "mag_y", "mag_z")
ACC = ("tilt_fb", "tilt_lr", "shake", *GRAVITY)
IMU = ("tilt_fb", "tilt_lr", "turn_rate", "shake", *GRAVITY)


class Mpu(Sensor):
    label, quantities = "MPU motion sensor", IMU

    def start(self):
        self.d.put(0x6B, 0)
        time.sleep(0.05)
        self.d.put(0x1B, 0), self.d.put(0x1C, 0)                 # ±250 °/s, ±2 g: the ROS node this app makes counts on that range

    def read(self):
        raw = struct.unpack(">7h", self.d.get(0x3B, 14))
        ax, ay, az = (x / 16384 for x in raw[:3])
        return _motion(ax, ay, az, raw[6] / 131)


def _motion(ax, ay, az, gz=0.0):
    g = math.sqrt(ax * ax + ay * ay + az * az)
    return {"tilt_fb": math.degrees(math.atan2(-ax, math.hypot(ay, az))), "tilt_lr": math.degrees(math.atan2(ay, az)),
            "turn_rate": gz, "shake": abs(g - 1) * 100, "gforce": g, "grav_x": ax, "grav_y": ay, "grav_z": az}


class Adxl345(Sensor):
    label, quantities = "ADXL345 tilt sensor", ACC

    def start(self):
        self.d.put(0x31, 0x0B), self.d.put(0x2C, 0x0C), self.d.put(0x2D, 8)      # ±16 g in full detail, 400 per second, on
        time.sleep(0.03)

    def read(self):
        m = _motion(*(x / 256 for x in struct.unpack("<3h", self.d.get(0x32, 6))))
        m.pop("turn_rate")
        return m


class Bno055(Sensor):
    label, quantities = "BNO055 smart motion sensor", ("heading", "tilt_fb", "tilt_lr", "turn_rate")

    def start(self):
        self.d.put(0x3D, 0x0C)
        time.sleep(0.03)

    def read(self):
        h, r, p = (x / 16 for x in struct.unpack("<3h", self.d.get(0x1A, 6)))
        return {"heading": h % 360, "tilt_lr": r, "tilt_fb": p, "turn_rate": struct.unpack("<h", self.d.get(0x18, 2))[0] / 16}


class Bmx280(Sensor):
    label, quantities = "BMP280/BME280 weather sensor", ("temperature", "pressure", "humidity")

    def start(self):
        self.has_h = self.d.u8(0xD0) == 0x60
        if not self.has_h:
            self.quantities = ("temperature", "pressure")
        c = self.d.get(0x88, 26)
        self.T = struct.unpack_from("<Hhh", c, 0)
        self.P = struct.unpack_from("<Hhhhhhhhh", c, 6)
        if self.has_h:
            e = self.d.get(0xE1, 7)
            self.H = (c[25], struct.unpack_from("<h", e, 0)[0], e[2],
                      (struct.unpack_from("b", e, 3)[0] << 4) | (e[4] & 15), (struct.unpack_from("b", e, 5)[0] << 4) | (e[4] >> 4),
                      struct.unpack_from("b", e, 6)[0])
            self.d.put(0xF2, 1)
        self.d.put(0xF4, 0x27)
        time.sleep(0.05)

    def read(self):
        r = self.d.get(0xF7, 8 if self.has_h else 6)
        ap, at_ = (r[0] << 12) | (r[1] << 4) | (r[2] >> 4), (r[3] << 12) | (r[4] << 4) | (r[5] >> 4)
        t1, t2, t3 = self.T
        fine = (at_ / 16384 - t1 / 1024) * t2 + (at_ / 131072 - t1 / 8192) ** 2 * t3
        p1, p2, p3, p4, p5, p6, p7, p8, p9 = self.P
        a = fine / 2 - 64000
        b = a * a * p6 / 32768 + a * p5 * 2
        b = b / 4 + p4 * 65536
        a = (1 + (p3 * a * a / 524288 + p2 * a) / 524288 / 32768) * p1
        out = {"temperature": fine / 5120}
        if a:
            p = (1048576 - ap - b / 4096) * 6250 / a
            out["pressure"] = (p + (p9 * p * p / 2147483648 + p * p8 / 32768 + p7) / 16) / 100
        if self.has_h:
            h1, h2, h3, h4, h5, h6 = self.H
            h = fine - 76800
            h = ((r[6] << 8 | r[7]) - (h4 * 64 + h5 / 16384 * h)) * (h2 / 65536 * (1 + h6 / 67108864 * h * (1 + h3 / 67108864 * h)))
            out["humidity"] = max(0, min(100, h * (1 - h1 * h / 524288)))
        return out


class Vl53l0x(Sensor):
    label, quantities = "VL53L0X distance sensor", ("distance",)

    def read(self):
        self.d.put(0x00, 1)
        for _ in range(40):
            time.sleep(0.005)
            if self.d.u8(0x14) & 1:
                break
        else:
            raise OSError(110, "it does not measure")
        state, mm = self.d.u8(0x14) >> 3 & 15, self.d.u16(0x14 + 10)
        if state in (8, 10):                                     # closer than it can measure
            return {"distance": 0.0}
        return {"distance": mm / 10 if (0 if state == 11 else 21) <= mm < 2000 else None}        # 11: a good measurement, also when it is very close


class Tcs34725(Sensor):
    label, quantities = "TCS34725 colour sensor", ("color", "light")

    def start(self):
        self.d.put(0x80 | 0x01, 0xEB)
        self.d.put(0x80 | 0x0F, 1)
        self.d.put(0x80, 3)
        time.sleep(0.06)

    def read(self):
        c, r, g, b = struct.unpack("<4H", self.d.get(0x80 | 0x20 | 0x14, 8))
        return {"color": color_name(r, g, b, c), "light": max(0.0, -0.32466 * r + 1.57837 * g - 0.73191 * b)}


def color_name(r, g, b, clear=None):
    top, low = max(r, g, b), min(r, g, b)
    if (clear if clear is not None else top) < 30:
        return "black"
    if top - low < 0.22 * top:
        return "white"
    if top == r:
        h = (60 * (g - b) / (top - low)) % 360
    elif top == g:
        h = 60 * (b - r) / (top - low) + 120
    else:
        h = 60 * (r - g) / (top - low) + 240
    return next(n for lim, n in ((18, "red"), (42, "orange"), (75, "yellow"), (165, "green"), (260, "blue"), (330, "purple"), (361, "red")) if h < lim)


class Ina219(Sensor):
    label, quantities = "INA219 power sensor", ("voltage", "current")

    def read(self):
        return {"voltage": (self.d.u16(2) >> 3) * 0.004, "current": self.d.s16(1) * 0.1}      # 0.1 ohm shunt -> mA


class Ads1115(Sensor):
    label, quantities = "ADS1115 analog inputs", ()

    def __init__(self, dev):
        super().__init__(dev)
        self.lock = threading.Lock()

    def percent(self, ch):
        with self.lock:
            self.d.put(1, 0xC3 | (ch << 4), 0xE3)     # one shot, +-4.096 V, 860/s
            time.sleep(0.003)
            return max(0.0, min(100.0, self.d.s16(0) * 0.000125 / 3.3 * 100))

    def volts(self, ch):
        with self.lock:
            self.d.put(1, 0xC3 | (ch << 4), 0xE3)
            time.sleep(0.003)
            return max(0.0, self.d.s16(0) * 0.000125)


class Lm75(Sensor):
    label, quantities = "LM75/TMP102 temperature sensor", ("temperature",)

    def read(self):
        return {"temperature": self.d.s16(0) / 256}


class Bh1750(Sensor):
    label, quantities = "BH1750 light sensor", ("light",)

    def start(self):
        self.d.xfer(b"\x10")
        time.sleep(0.18)

    def read(self):
        return {"light": int.from_bytes(self.d.xfer(read=2), "big") / 1.2}


class Sht3x(Sensor):
    label, quantities = "SHT3x temperature & humidity sensor", ("temperature", "humidity")

    def read(self):
        self.d.xfer(b"\x24\x00")
        time.sleep(0.016)
        r = self.d.xfer(read=6)
        return {"temperature": -45 + 175 * (r[0] << 8 | r[1]) / 65535, "humidity": 100 * (r[3] << 8 | r[4]) / 65535}


class Aht20(Sensor):
    label, quantities = "AHT20 temperature & humidity sensor", ("temperature", "humidity")

    def start(self):
        self.d.put(0xBE, 0x08, 0x00)
        time.sleep(0.02)

    def read(self):
        self.d.put(0xAC, 0x33, 0x00)
        time.sleep(0.085)
        r = self.d.xfer(read=6)
        return {"humidity": (r[1] << 12 | r[2] << 4 | r[3] >> 4) / 10485.76,
                "temperature": ((r[3] & 15) << 16 | r[4] << 8 | r[5]) / 1048576 * 200 - 50}


class Compass(Sensor):
    """field(): µT (x, y, z), x to the front, y to the left, z up. None: a magnet too strong to measure."""
    label, quantities = "compass", MAGNETIC

    def read(self):
        f = self.field()
        return dict(zip(("mag_x", "mag_y", "mag_z"), f)) if f else {"too_strong": True}          # _magnetic() adds direction and strength


class Hmc5883(Compass):
    label = "HMC5883L compass"

    def start(self):
        self.d.put(0x00, 0x70), self.d.put(0x01, 0x20), self.d.put(0x02, 0x00)       # 1090 per gauss
        time.sleep(0.07)

    def field(self):
        x, z, y = struct.unpack(">3h", self.d.get(0x03, 6))
        return None if -4096 in (x, y, z) else (x / 10.9, y / 10.9, z / 10.9)


class Qmc5883(Compass):
    label = "QMC5883L compass"

    def start(self):
        self.d.put(0x0B, 1), self.d.put(0x09, 0x1D)              # 8 gauss: 3000 per gauss
        time.sleep(0.05)

    def field(self):
        *m, status = struct.unpack("<3hB", self.d.get(0x00, 7))  # all six bytes, or the chip stops updating
        return None if status & 2 else tuple(v / 30 for v in m)


class Qmc5883p(Compass):
    label = "QMC5883P compass"

    def start(self):
        for reg, v, s in ((0x0B, 0, 0.005), (0x0A, 0, 0), (0x29, 0x06, 0), (0x0B, 0x08, 0), (0x0A, 0xC5, 0.06)):       # 0x0B = 0 first: while a restart is held it ignores the rest
            self.d.put(reg, v)
            time.sleep(s)
        self.k = (10, 25, 37.5, 150)[self.d.u8(0x0B) >> 2 & 3]   # per µT, for the range it really has
        self.s = 1 if self.d.u8(0x29) & 6 == 6 else -1           # else y and z point the other way

    def field(self):
        over = self.d.u8(0x09) & 2
        x, y, z = struct.unpack("<3h", self.d.get(0x01, 6))
        return None if over else (x / self.k, self.s * y / self.k, self.s * z / self.k)


class Lis3mdl(Compass):
    label = "LIS3MDL compass"

    def start(self):
        for reg, v in ((0x20, 0xFC), (0x21, 0), (0x23, 0x0C), (0x24, 0x40), (0x22, 0)):     # 4 gauss, 80 per second
            self.d.put(reg, v)
        time.sleep(0.04)

    def field(self):
        m = struct.unpack("<3h", self.d.get(0x80 | 0x28, 6))
        return None if max(map(abs, m)) > 32700 else tuple(v / 68.42 for v in m)


class Mmc5603(Compass):
    label = "MMC5603 compass"

    def start(self):
        for reg, v, s in ((0x1C, 0x80, 0.02), (0x1B, 0x08, 0.001), (0x1B, 0x10, 0.001), (0x1D, 0, 0)):
            self.d.put(reg, v)
            time.sleep(s)

    def field(self):
        self.d.put(0x1B, 1)
        for _ in range(20):
            time.sleep(0.002)
            if self.d.u8(0x18) & 0x40:
                break
        r = self.d.get(0x00, 9)
        m = [(r[2 * i] << 12 | r[2 * i + 1] << 4 | r[6 + i] >> 4) - 524288 for i in range(3)]
        return None if max(map(abs, m)) > 524000 else tuple(v / 163.84 for v in m)


class Bmm150(Compass):
    label = "BMM150 compass"

    def start(self):
        self.d.put(0x4B, 1)
        time.sleep(0.005)
        self.t = struct.unpack("<2b3xh2b2xhHHhbB", self.d.get(0x5D, 21))         # what the factory measured
        for reg, v in ((0x51, 7), (0x52, 13), (0x4C, 0x38)):     # 30 per second
            self.d.put(reg, v)
        time.sleep(0.05)

    def field(self, data=None):
        x1, y1, z4, x2, y2, z2, z1, xyz1, z3, xy2, xy1 = self.t
        x, y, z, hall = struct.unpack("<3hH", data or self.d.get(0x42, 8))
        x, y, z, hall = x >> 3, y >> 3, z >> 1, hall >> 2
        if -4096 in (x, y) or z == -16384 or not hall or not z2:
            return None
        xyz1 &= 0x7FFF
        k = xyz1 * 16384 / hall - 16384
        k = xy2 * k * k / 268435456 + k * xy1 / 16384 + 256
        return ((x * k * (x2 + 160) / 8192 + x1 * 8) / 16, -(y * k * (y2 + 160) / 8192 + y1 * 8) / 16,      # its z points down: y and z turned over
                -((z - z4) * 131072 - z3 * (hall - xyz1)) / ((z2 + z1 * hall / 32768) * 4) / 16)


class Ak8963(Compass):
    """The compass inside an MPU9250; its axes turned to those of the motion sensor."""

    def start(self):
        if self.d.u8(0x00) != 0x48:
            raise OSError(6, "No compass inside")
        self.d.put(0x0A, 0x00), time.sleep(0.01), self.d.put(0x0A, 0x0F), time.sleep(0.01)
        self.k = [0.15 * ((a - 128) / 256 + 1) if 0 < a < 255 else 0.15 for a in self.d.get(0x10, 3)]
        self.d.put(0x0A, 0x00), time.sleep(0.01), self.d.put(0x0A, 0x16), time.sleep(0.02)       # 16 bit, 100 per second

    def field(self):
        _st1, *m, st2 = struct.unpack("<B3hB", self.d.get(0x02, 8))      # the last byte frees the registers again
        x, y, z = (v * k for v, k in zip(m, self.k))
        return None if st2 & 8 else (y, x, -z)


class Ak09916(Compass):
    """The compass inside an ICM20948; its axes turned to those of the motion sensor."""

    def start(self):
        if self.d.get(0x00, 2) != b"\x48\x09":
            raise OSError(6, "No compass inside")
        self.d.put(0x32, 1), time.sleep(0.01), self.d.put(0x31, 0x08), time.sleep(0.02)          # 100 per second

    def field(self):
        _st1, x, y, z, st2 = struct.unpack("<B3hxB", self.d.get(0x10, 9))
        return None if st2 & 8 else (x * 0.15, -y * 0.15, -z * 0.15)


class Mpu9250(Sensor):
    label, quantities = "MPU9250 motion sensor with compass", (*IMU, *MAGNETIC)
    MAG, WAKE = Ak8963, ((0x6B, 0), (0x1B, 0), (0x1C, 0), (0x6A, 0), (0x37, 0x02))       # awake, ±250 °/s, ±2 g, the compass onto our bus

    def start(self):
        for reg, v in self.WAKE:
            self.d.put(reg, v)
            time.sleep(0.03)
        inside = copy.copy(self.d)
        inside.addr = 0x0C
        for _ in range(3):                   # it may need a moment after a restart
            try:
                self.mag = self.MAG(inside)
                return
            except OSError:
                time.sleep(0.05)
        if getattr(self, "mag", None):
            raise OSError(6, "the compass inside doesn't answer")
        self.mag, self.quantities = None, IMU        # some boards are sold as MPU9250 and have none

    def motion(self):
        r = struct.unpack(">7h", self.d.get(0x3B, 14))
        return [v / 16384 for v in r[:3]], r[6] / 131

    def read(self):
        a, gz = self.motion()
        return {**_motion(*a, gz), **(self.mag.read() if self.mag and any(a) else {})}       # all zero: it has restarted, _read_source() wakes it


class Icm20948(Mpu9250):
    label, MAG = "ICM20948 motion sensor with compass", Ak09916
    WAKE = ((0x7F, 0), (0x06, 0x80), (0x7F, 0), (0x7F, 0), (0x7F, 0), (0x06, 0x01), (0x7F, 0x20), (0x01, 0x01), (0x14, 0x0B), (0x7F, 0), (0x03, 0), (0x0F, 0x02))

    def motion(self):
        r = struct.unpack(">6h", self.d.get(0x2D, 12))
        return [v / 8192 for v in r[:3]], r[5] / 131


class Lis3dh(Sensor):
    label, quantities = "LIS3DH gravity sensor", ACC

    def start(self):
        self.d.put(0x24, 0), self.d.put(0x23, 0x98), self.d.put(0x20, 0x77)      # ±4 g, 12 bits, 400 per second
        time.sleep(0.02)

    def read(self):
        return _motion(*(x / 8000 for x in struct.unpack("<3h", self.d.get(0x28 | 0x80, 6))))


class Mma845x(Sensor):
    label, quantities = "MMA8451/8452 gravity sensor", ACC

    def start(self):
        for reg, v in ((0x2A, 0), (0x0E, 1), (0x2B, 2), (0x2A, 0x09)):           # settings only take while asleep; ±4 g, 400 per second
            self.d.put(reg, v)
        time.sleep(0.02)

    def read(self):
        return _motion(*(x / 8192 for x in struct.unpack(">3h", self.d.get(0x01, 6))))


class Lsm6ds(Sensor):
    label, quantities = "LSM6DS motion sensor", IMU

    def start(self):
        self.d.put(0x12, 0x01)
        time.sleep(0.02)
        self.d.put(0x12, 0x44), self.d.put(0x10, 0x68), self.d.put(0x11, 0x44)   # ±4 g 416 per second, ±500 °/s 104 per second
        time.sleep(0.15)
        self.k = 0.000122
        if self.d.u8(0x0F) == 0x6C and 0.4 < math.hypot(*self.motion()[0]) < 0.6:
            self.k *= 2                      # LSM6DSO32: the same name, twice the range

    def motion(self):
        v = struct.unpack("<6h", self.d.get(0x22, 12))
        return [x * self.k for x in v[3:]], v[2] * 0.0175

    def read(self):
        a, gz = self.motion()
        return _motion(*a, gz)


class Bmi160(Sensor):
    label, quantities = "BMI160 motion sensor", IMU

    def start(self):
        for v, s in ((0xB6, 0.015), (0x11, 0.01), (0x15, 0.09)):                 # restart, wake the gravity part, wake the turning part
            self.d.put(0x7E, v)
            time.sleep(s)
        for reg, v in ((0x40, 0x2A), (0x41, 0x05), (0x42, 0x28), (0x43, 0x02)):  # ±4 g 400 per second, ±500 °/s 100 per second
            self.d.put(reg, v)
        time.sleep(0.05)

    def read(self):
        v = struct.unpack("<6h", self.d.get(0x0C, 12))
        return _motion(*(x / 8192 for x in v[3:]), v[2] * 500 / 32768)


class Amg8833(Sensor):
    label, quantities = "AMG8833 heat camera (8 x 8)", ("hottest", "temperature")

    def start(self):
        self.d.put(0x00, 0)
        time.sleep(0.05)
        self.d.put(0x01, 0x3F)
        time.sleep(0.003)
        self.d.put(0x01, 0x30), self.d.put(0x02, 0), self.d.put(0x03, 0)         # 10 pictures per second
        time.sleep(0.2)

    def read(self):
        t = int.from_bytes(self.d.get(0x0E, 2), "little")
        p = [((x & 0xFFF ^ 0x800) - 0x800) / 4 for x in struct.unpack("<64H", self.d.get(0x80, 64) + self.d.get(0xC0, 64))]
        return {"temperature": (t & 0x7FF) / 16 * (-1 if t & 0x800 else 1), "hottest": max(p)}


# ---- distance by light (time of flight)
class Wide(Sensor):
    """Chips with 16-bit register numbers."""

    def r(self, reg, n=1):
        return self.d.xfer(reg.to_bytes(2, "big"), n)

    def w(self, reg, *vals):
        self.d.xfer(bytes([reg >> 8, reg & 255, *vals]))

    def wait(self, ready, seconds=0.3):
        until = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > until:
                raise OSError(110, "it does not measure")
            time.sleep(0.003)


class Vl53l1x(Wide):
    label, quantities = "VL53L1X distance sensor (4 m)", ("distance",)
    SETUP = bytes.fromhex("0000000102000208000810010100000000ff000f0000000000200b0000020a2100000500000000c8000038ff010008000001cc0f01"
                          "f10d0168008008b8000000000f8900000000000000010f0d0e0e000002c7ff9b000000010000")          # registers 0x2D to 0x87

    def start(self):
        self.wait(lambda: self.r(0xE5)[0] & 1, 0.5)
        self.w(0x87, 0)                                          # stop, if it still runs
        self.w(0x2D, *self.SETUP)
        self.w(0x87, 0x40)                                       # one measurement for the temperature
        self.wait(self.ready, 1)
        self.w(0x86, 1), self.w(0x87, 0), self.w(0x08, 9), self.w(0x0B, 0)
        self.w(0x5E, 0x00, 0xAD), self.w(0x61, 0x00, 0xC6)       # 50 ms for each measurement, long range
        clock = int.from_bytes(self.r(0xDE, 2), "big") & 0x3FF
        self.w(0x6C, *(clock * 50 * 1075 // 1000).to_bytes(4, "big"))        # and the next one at once
        self.w(0x87, 0x40)
        self.last = 0

    def ready(self):
        return self.r(0x31)[0] & 1

    def read(self):
        if self.r(0x30)[0] != 1:                                 # it lost its settings (the power dipped), and would say "nothing there" for ever
            self.wake()                                          # not start(): when that is interrupted half way, it must be done again
        if time.monotonic() - self.last > 0.15:                  # an old measurement may be waiting
            self.w(0x86, 1)
        self.wait(self.ready)
        b = self.r(0x89, 15)
        self.w(0x86, 1)
        self.last = time.monotonic()
        return self.result(b)

    def result(self, b):
        st = b[0] & 0x1F
        if st in (4, 5, 7):
            return {"distance": None}
        if st not in (8, 9, 19):
            raise OSError(5, "dazzled")
        return {"distance": int.from_bytes(b[13:15], "big") / 10}


class Vl53l4cd(Vl53l1x):
    label = "VL53L4CD/VL53L4CX distance sensor (1.3 m)"
    SETUP = bytes.fromhex("1200000102000208000810010100000000ff000f0000000000200b000002142100000500000000c8000038ff010008000001cc0701"
                          "f10500a000800838000000000f89000000000000000107050606000002c7ff9b000000010000")          # registers 0x2D to 0x87

    def start(self):
        self.wait(lambda: self.r(0xE5)[0] == 3, 0.5)
        self.w(0x87, 0)                                          # stop, if it still runs
        self.w(0x2D, *self.SETUP)
        self.w(0x87, 0x40)                                       # one measurement for the temperature
        self.wait(self.ready, 1)
        self.w(0x86, 1), self.w(0x87, 0), self.w(0x08, 9), self.w(0x0B, 0), self.w(0x24, 5, 0)
        clock = int.from_bytes(self.r(0x06, 2), "big")
        if not clock:
            raise OSError(5, "bad answer")
        for reg, k in ((0x5E, 16), (0x61, 12)):                  # 50 ms for each measurement
            step = (2304 * (0x40000000 // clock) >> 6) * k >> 6
            low, high = ((47500 << 12) + (step >> 1)) // step - 1, 0
            while low > 255:
                low, high = low >> 1, high + 1
            self.w(reg, high, low)
        self.w(0x6C, 0, 0, 0, 0)                                 # and the next one at once
        self.w(0x87, 0x21)
        self.last = 0

    def result(self, b):
        st = b[0] & 0x1F
        if st in (4, 5, 7, 23):                                  # too little light came back, or from too far away
            return {"distance": None}
        if st not in (8, 9, 19) or not b[3]:                     # 6: too much noise, others: broken or disturbed
            raise OSError(5, "dazzled")
        return {"distance": 0.0 if st == 8 else int.from_bytes(b[13:15], "big") / 10}            # 8: closer than it can measure


class Vl6180x(Wide):
    label, quantities = "VL6180X distance sensor (only up to 10 cm)", ("distance",)
    SETUP = bytes.fromhex("0207010208010096000097fd00e30000e40400e50200e60100e70300f50200d90500dbce00dc0300ddf8009f0000a33c00b70000bb3c"
                          "00b20900ca0901980101b01701ad0000ff0501000501990501a61b01ac3e01a71f003000001110010a30003f460031ff00406300"
                          "2e01001b09003e31001424")

    def start(self):
        self.w(0x38, 0)
        for i in range(0, len(self.SETUP), 3):
            self.w(int.from_bytes(self.SETUP[i:i + 2], "big"), self.SETUP[i + 2])
        self.w(0x16, 0), self.w(0x15, 7)

    def read(self):
        if self.r(0x16)[0] & 1:                                  # it has restarted
            self.wake()
        self.wait(lambda: self.r(0x4D)[0] & 1)
        self.w(0x18, 1)
        self.wait(lambda: self.r(0x4F)[0] & 7 == 4)
        err, mm = self.r(0x4D)[0] >> 4, self.r(0x62)[0]
        self.w(0x15, 7)
        return {"distance": mm / 10 if err == 0 else 0.0 if err in (12, 14) else None}           # 12, 14: closer than zero


class TfLuna(Sensor):
    label, quantities = "TF-Luna distance sensor (8 m)", ("distance",)

    def start(self):
        if self.d.u8(0x23) == 1:                                 # it was left in "measure when asked"
            self.d.put(0x23, 0)

    def read(self):
        now = None
        for _ in range(5):                                       # it may change the numbers while they are read: two equal answers are right
            now, before = self.d.get(0x00, 4), now
            if now == before:
                cm = _tf_cm(*struct.unpack("<HH", now))
                if cm is False:
                    raise OSError(5, "dazzled")
                return {"distance": cm}
        raise OSError(5, "no steady answer")


class TfMini(Sensor):
    label, quantities = "TFmini distance sensor (12 m)", ("distance",)

    def read(self):
        self.d.xfer(b"\x5A\x05\x00\x01\x60")
        time.sleep(0.002)
        frames, _rest = tf_frames(self.d.xfer(read=9))
        if not frames or frames[0] is False:
            raise OSError(5, "bad answer")
        return {"distance": frames[0]}


def _tf_cm(cm, strength):
    """None: nothing in range. False: it can't measure now, because it is dazzled or something shiny is too close. That must not look like a free way."""
    return None if strength < 100 else cm if 0 < cm < 65000 and strength < 65535 else False


def tf_frames(buf):
    """TF-Luna and TFmini: 59 59, distance, strength, temperature, sum -> [cm, None or False: see _tf_cm()], rest"""
    out, i = [], 0
    while i + 9 <= len(buf):
        f = buf[i:i + 9]
        if f[:2] == b"YY" and sum(f[:8]) & 255 == f[8]:
            out.append(_tf_cm(*struct.unpack("<HH", f[2:6])))
            i += 9
        else:
            i += 1
    return out, buf[i:]


# ---- slow distance sensors: ultrasonic ones, and a small computer with a laser
class Paced(Sensor):
    """A thread measures all the time, read() gives the newest. Nothing good for KEEP seconds: no answer, never "nothing in range"."""
    quantities, KEEP, PAUSE = ("distance",), 0.5, 0.02
    vals, when, began = {}, -1e9, False

    def start(self):
        if not self.began:
            self.d.xfer(read=1)                                  # is anybody there? The thread could not say it
            self.began = True
            threading.Thread(target=self.loop, daemon=True).start()
            until = time.monotonic() + 0.4                       # must not raise: the thread uses the bus already
            while self.when < 0 and time.monotonic() < until:
                time.sleep(0.01)

    def loop(self):
        while not stopping.wait(self.PAUSE):
            try:
                vals = self.measure()
                self.vals, self.when = vals, time.monotonic()
            except OSError:                                      # a loose wire, or a measurement that failed: try again
                stopping.wait(0.05)

    def read(self):
        if time.monotonic() - self.when > self.KEEP:
            raise OSError(110, "it does not measure")
        return self.vals


class MatrixLidar(Paced):
    """8 x 8 distances. The nearest of the 4 x 4 in the middle counts: 15 degrees to each side, however it is turned."""
    label, KEEP = "8 x 8 distance matrix SEN0628 (4 m)", 1.0
    bad, picture = 0, ()

    def ask(self, cmd, *args, seconds=0.6):
        for _ in range(10):                                      # an old answer that nobody fetched
            if set(self.d.xfer(read=32)) == {0xFF}:
                break
        self.d.xfer(bytes([0x55, 0, len(args) + 1, cmd, *args]))
        until = time.monotonic() + seconds
        while time.monotonic() < until and not stopping.wait(0.015):
            ok = self.d.xfer(read=1)[0]
            if ok in (0x53, 0x63):
                c, n = self.d.xfer(read=1)[0], int.from_bytes(self.d.xfer(read=2), "little")
                if c != cmd or n > 256 or ok == 0x63:
                    raise OSError(5, "bad answer")
                return b"".join(self.d.xfer(read=min(32, n - i)) for i in range(0, n, 32))
        raise OSError(110, "it does not answer")

    def measure(self):
        try:
            if self.bad > 3:                                     # new, or without power for a moment: ask for 8 x 8
                self.bad = 0
                self.ask(1, 0, 0, 0, 8, seconds=1)
                stopping.wait(5)
            r = self.ask(2)
            if len(r) != 128:
                self.bad = 9
                raise OSError(5, "not 8 x 8")
        except OSError:
            self.bad += 1
            raise
        self.bad, p = 0, struct.unpack("<64H", r)
        mid = [p[y * 8 + x] for y in range(2, 6) for x in range(2, 6)]
        near = [mm for mm in mid if 20 <= mm < 4000]
        if not near and set(mid) != {4000}:                      # 4000: nothing seen
            raise OSError(5, "it could not measure")
        self.picture = p
        return {"distance": min(near) / 10 if near else None}


class Srf(Paced):
    label = "SRF02/SRF08/SRF10 ultrasonic sensor (6 m)"
    near = (0.0, -1e9)

    def measure(self):
        self.d.put(0x00, 0x51)                                   # measure in cm
        stopping.wait(0.066)                                     # it does not listen meanwhile
        for _ in range(8):
            try:
                if 0 < self.d.u8(0x00) < 255:                    # its version: it is done
                    break
            except OSError:
                pass
            time.sleep(0.005)
        else:
            raise OSError(110, "it does not measure")
        cm, now = self.d.u16(0x02), time.monotonic()
        if cm > 1100:
            raise OSError(5, "bad answer")
        if cm:
            self.near = float(cm), now
        elif self.near[0] < 30 and now - self.near[1] < 10:       # it was close a moment ago: now it is too close to be heard
            cm = self.near[0]
        return {"distance": float(cm) or None}


class MaxSonar(Paced):
    label = "MaxBotix I2C ultrasonic sensor (7 m)"

    def measure(self):
        self.d.xfer(b"\x51")
        stopping.wait(0.1)
        cm = int.from_bytes(self.d.xfer(read=2), "big")
        if not 0 < cm < 1100:
            raise OSError(5, "bad answer")
        return {"distance": float(cm)}


class Sen0590(Paced):
    label = "SEN0590 laser distance sensor (4 m)"

    def measure(self):
        self.d.put(0x10, 0xB0)                                   # measure once
        stopping.wait(0.05)
        mm = self.d.u16(0x02)
        if not 0 < mm <= 4100:                                   # 65535: it could not measure. Nobody says why, so it is not a free way
            raise OSError(5, "it could not measure")
        return {"distance": (mm + 10) / 10}                      # DFRobot adds 10 mm in its own example


class Urm09(Sensor):
    label, quantities = "URM09 ultrasonic sensor (5 m)", ("distance", "temperature")
    CONF, WANT, MASK, FAR, MAX = 0x07, 0xA0, 0x80, 0xFFFF, 500   # measures by itself, 5 m (V3.0 ignores the range)

    def start(self):
        if self.d.u8(self.CONF) & self.MASK != self.WANT & self.MASK:
            self.d.put(self.CONF, self.WANT)
        time.sleep(0.25)                                         # the first measurement

    def read(self):
        if self.d.u8(self.CONF) & self.MASK != self.WANT & self.MASK:        # it lost its settings (the power dipped)
            self.start()
        for _ in range(4):                                       # it may change the number while it is read
            r = self.d.get(0x03, 4)
            if r[:2] == self.d.get(0x03, 2):
                break
        else:
            raise OSError(5, "no steady answer")
        if r == b"\xFF" * 4:                                     # nobody drives the bus: that is not "nothing in range"
            raise OSError(5, "bad answer")
        cm, t = struct.unpack(">Hh", r)
        if cm != self.FAR and not 0 < cm <= self.MAX:
            raise OSError(5, "no echo")
        return {"distance": None if cm == self.FAR else float(cm), "temperature": t / 10}


class Urm13(Urm09):
    """0 means "not measured within the range": also when something is too close. So it counts as no answer."""
    label = "URM13 ultrasonic sensor (40 cm to 9 m)"
    CONF, WANT, MASK, FAR, MAX = 0x09, 0x00, 0x17, None, 900     # by itself, own thermometer, long range


# ---- a radar that finds people, on the I2C wires
class C4001(Sensor):
    """Speed mode: it knows how far and how fast. Every order keeps it busy for a while; until then there is no answer."""
    label, quantities = "C4001 radar", ("people", "person_dist", "person_speed")
    busy, tries, tuned, seen, last = 0, 0, False, -1e9, (None, None)

    def order(self, reg, x, seconds):
        self.d.put(reg, x)
        self.busy = time.monotonic() + seconds
        raise OSError(11, "it is starting")

    def read(self):
        now = time.monotonic()
        if now < self.busy:
            raise OSError(11, "it is starting")
        st = self.d.u8(0x00)
        if not st & 0x80 or st == 0xFF:
            raise OSError(11, "it is starting")
        if not st & 2 and self.tries < 3:
            self.tries, self.tuned = self.tries + 1, False
            self.order(0x02, 0x3B, 1.5)                          # the other mode
        if st & 2 and not self.tuned:
            small = self.d.u8(0x26)
            if small != 1:                                       # also small movements. It remembers this for ever
                self.d.put(0x26, 1)
            self.tries, self.tuned = 0, True                     # only now: a loose wire must not leave it half done
            if small != 1:
                self.order(0x02, 0x5C, 0.5)
        if not st & 1:
            self.order(0x01, 0x55, 0.2)                          # begin to measure
        n, cm, speed = struct.unpack("<Bhh", self.d.get(0x10, 7)[:5])
        if not st & 2:                                           # it does not change its mode: it only knows whether somebody is there
            return {"people": n & 1, "person_dist": None, "person_speed": None}
        if n == 1 and 0 < cm <= 2600:
            self.seen, self.last = now, (float(cm), float(-speed))           # positive: comes closer
        here = now - self.seen < 1                               # it loses people for a moment
        return {"people": int(here), "person_dist": self.last[0] if here else None, "person_speed": self.last[1] if here else None}

    def people(self):
        """As Radar.people()"""
        until = time.monotonic() + 5
        while True:
            try:
                with self.lock:
                    v = self.read()
                return [(v["person_dist"], None, v["person_speed"])] if v["people"] else []
            except OSError:
                if stopping.wait(0.1):
                    raise StopProgram from None
                if time.monotonic() > until:
                    raise BlockError("The radar sends nothing. Check its cable and power.") from None


# ---- air
def _words(d, cmd, n, pause=0.002):
    """Sensirion chips: send a 16-bit command, wait, read n words that each carry a check byte."""
    d.xfer(cmd.to_bytes(2, "big"))
    time.sleep(pause)
    r = d.xfer(read=3 * n)
    if any(crc8(r[i:i + 2]) != r[i + 2] for i in range(0, 3 * n, 3)):
        raise OSError(5, "bad checksum")
    return [r[i] << 8 | r[i + 1] for i in range(0, 3 * n, 3)]


class AirSensor(Sensor):
    """These chips measure at their own pace: keep the newest reading, forget it after 30 s without another."""
    seen, vals = -1e9, {}

    def keep(self, **vals):
        self.seen, self.vals = time.monotonic(), vals

    def read(self):
        self.poll()
        return self.vals if time.monotonic() - self.seen < 30 else {}

    def poll(self):
        pass


class Scd4x(AirSensor):
    label, quantities = "SCD40/SCD41 CO2 sensor", ("co2", "temperature", "humidity")

    def start(self):
        self.d.xfer(b"\x3F\x86")                                 # stop, in case an earlier program left it measuring
        time.sleep(0.5)
        self.d.xfer(b"\x21\xB1")                                 # a new reading every 5 s
        self.began = time.monotonic()

    def poll(self):
        if _words(self.d, 0xE4B8, 1)[0] & 0x7FF:
            c, t, h = _words(self.d, 0xEC05, 3)
            if c:
                self.keep(co2=c, temperature=-45 + 175 * t / 65535, humidity=100 * h / 65535)
        elif time.monotonic() - max(self.began, self.seen) > 30:         # it lost power: begin again
            self.start()


class Sgp30(AirSensor):
    label, quantities = "SGP30 air sensor (guesses the CO2)", ("co2", "tvoc")

    def start(self):
        self.begin()
        threading.Thread(target=self.loop, daemon=True).start()

    def begin(self):
        self.d.xfer(b"\x20\x03")
        self.began = time.monotonic()
        time.sleep(0.012)

    def loop(self):                                              # it wants to be asked once a second, or it learns wrong values
        bad = 0
        while not stopping.wait(1):
            try:
                with self.lock:
                    c, v = _words(self.d, 0x2008, 2, 0.012)
                bad = 0
                if time.monotonic() - self.began > 16:           # the first 15 s it always says 400 and 0
                    self.keep(co2=c, tvoc=v)
            except OSError:
                bad += 1
                if bad % 5 == 0:                                 # it lost power: begin again
                    try:
                        self.begin()
                    except OSError:
                        pass


class Ccs811(AirSensor):
    label, quantities = "CCS811 air sensor (guesses the CO2)", ("co2", "tvoc")

    def start(self):
        if not self.d.u8(0x00) & 0x80:                           # still in its boot program
            self.d.xfer(b"\xF4")
            time.sleep(0.1)
        if self.d.u8(0x01) != 0x10:                              # measure every second
            self.d.put(0x01, 0x10)

    def poll(self):
        st = self.d.u8(0x00)
        if not st & 0x80:                                        # it lost power: begin again
            self.start()
        elif st & 1:
            self.d.u8(0xE0)                                      # reading the error clears it
        elif st & 8:
            c, v = struct.unpack(">2H", self.d.get(0x02, 4))
            if 400 <= c <= 64000:
                self.keep(co2=c, tvoc=v)


class Ens160(AirSensor):
    label, quantities = "ENS160 air sensor (guesses the CO2)", ("co2", "tvoc")

    def start(self):
        if self.d.u8(0x10) != 2:                                 # already measuring: it stays warm
            self.d.put(0x10, 1)
            time.sleep(0.011)
            self.d.put(0x10, 2)
            time.sleep(0.011)

    def poll(self):
        st = self.d.u8(0x20)
        if not st & 0x80 and self.d.u8(0x10) != 2:               # it lost power: begin again
            self.start()
        elif st & 2 and st >> 2 & 3 in (0, 2):                   # 1: warming up (3 minutes), 3: no valid result
            _quality, v, c = struct.unpack("<B2H", self.d.get(0x21, 5))
            self.keep(co2=c, tvoc=v)


class Pmsa003i(AirSensor):
    label, quantities = "PMSA003I dust sensor", ("dust",)

    @staticmethod
    def frame(r):
        """The 12 numbers in a frame of 32 bytes, or None."""
        return struct.unpack(">12H", r[4:28]) if len(r) == 32 and r[:4] == b"BM\0\x1c" and sum(r[:30]) == r[30] << 8 | r[31] else None

    def poll(self):
        f = self.frame(self.d.xfer(read=32))
        if f:
            self.keep(dust=f[4])                                 # PM2.5


class Slow(AirSensor):
    """Chips that need long for an answer: a thread asks them, read() tells the newest."""
    pace, thread = 1, None

    def start(self):
        self.begin()
        if not self.thread:
            self.thread = threading.Thread(target=self.loop, daemon=True)
            self.thread.start()
            until = time.monotonic() + 0.3                       # so that the first question already gets an answer
            while not self.vals and time.monotonic() < until:
                time.sleep(0.005)

    def begin(self):
        pass

    def loop(self):                                              # nobody else talks to the chip, so reading never has to wait for it
        bad = 0
        while not stopping.is_set():
            try:
                vals = self.ask()
                bad = 0
                if vals:
                    self.keep(**vals)
            except OSError:
                bad += 1
                if bad >= 3:                                     # gone: say nothing instead of something old
                    self.seen = -1e9
                if bad % 5 == 0:                                 # it lost power: begin again
                    try:
                        self.begin()
                    except OSError:
                        pass
            stopping.wait(self.pace)

    def later(self, cmd, n, pause):
        """Send a command, wait, read n bytes."""
        self.d.xfer(cmd)
        time.sleep(pause)
        return self.d.xfer(read=n)


GASES = {0x05: ("o2", "oxygen"), 0x04: ("co", "carbon monoxide"), 0x03: ("h2s", "hydrogen sulfide"), 0x31: ("cl2", "chlorine"), 0x02: ("nh3", "ammonia"),
         0x2B: ("so2", "sulfur dioxide"), 0x2C: ("no2", "nitrogen dioxide"), 0x2A: ("o3", "ozone"), 0x06: ("h2", "hydrogen"),
         0x2E: ("hcl", "hydrogen chloride"), 0x33: ("hf", "hydrogen fluoride"), 0x45: ("ph3", "phosphine")}      # what the probe on the board calls itself: (quantity, name)


def _gas_sum(f):
    return -sum(f[1:7]) & 255                                    # only bytes 1 to 6: the maker's program leaves out byte 7, too


def gas_values(r):
    """A frame of 9 bytes -> {quantity: value}. Oxygen in %, ozone in ppb, the others in ppm. The maker's correction for warm and cold air is left out: for some gases it makes 0 or nonsense."""
    if r[4] not in GASES or r[5] > 2:
        raise OSError(5, "not a gas reading")
    x = (r[2] << 8 | r[3]) / 10 ** r[5]
    return {GASES[r[4]][0]: x * 1000 if r[4] == 0x2A else x}


def _gas_ask(d, cmd, arg=0):
    q = bytes([0xFF, 1, cmd, arg, 0, 0, 0, 0])
    d.put(0, *q, _gas_sum(q))
    time.sleep(0.1)
    d.xfer(b"\0")                                                # with a stop in between, like the maker's program
    r = d.xfer(read=9)
    if cmd != 0x78 and (r[0] != 0xFF or r[1] != cmd or _gas_sum(r) != r[8]):       # what it says to 0x78 may differ, and the maker's program does not check it either
        raise OSError(5, "bad answer")
    return r


class GasSensor(Slow):
    """DFRobot's boards for one gas, SEN0465 to SEN0476. DRIVERS has one kind for each gas, so everybody knows from the kind what it measures."""
    code = 0

    def begin(self):
        _gas_ask(self.d, 0x78, 4)                                # only talk when asked

    def ask(self):
        r = _gas_ask(self.d, 0x88)
        if r[4] != self.code:
            raise OSError(5, "another probe")
        t, vals = r[6] << 8 | r[7], gas_values(r)
        if 0 < t < 1024:                                         # its own thermometer: 10 kOhm, B = 3380
            vals["temperature"] = 1 / (1 / 298.15 + math.log(t / (1024 - t)) / 3380.13) - 273.15
        return vals


def _o2_key(r):
    """Two bytes on new boards. Old ones know only the first, and may say FF for what they don't know."""
    return r[0] if r[1] == 0xFF else r[0] | r[1] << 8


class Sen0322(Slow):
    label, quantities = "SEN0322 oxygen sensor", ("o2",)

    def ask(self):
        key = _o2_key(self.later(b"\x0A", 2, 0.05))
        a, b, c = self.later(b"\x03", 3, 0.1)
        x = (key / 1000 if key else 20.9 / 120) * (a + b / 10 + c / 100)
        if b > 9 or c > 9 or not 0 < x <= 40:                    # exactly nothing: it has not measured yet, or its probe is used up
            raise OSError(5, "nonsense")
        return {"o2": x}


class Sen0321(Slow):
    label, quantities = "ozone sensor (probably SEN0321)", ("o3",)       # it has no name inside

    def begin(self):
        self.d.put(0x03, 0)                                      # it measures by itself

    def ask(self):
        if self.d.u8(0x03):                                      # it lost power
            self.begin()
        self.d.put(0x04, 0)
        time.sleep(0.1)
        x = int.from_bytes(self.later(b"\x09", 2, 0.1), "big")
        if x > 10000:
            raise OSError(5, "nonsense")
        return {"o3": x}


class Sen0460(AirSensor):
    label, quantities = "SEN0460 dust sensor", ("dust",)

    def start(self):
        self.d.put(0x01, 2)                                      # awake

    @staticmethod
    def words(d):
        """The 12 numbers, or None when they make no sense: more dust below 2.5 um than below 10, more big grains than small ones."""
        w = [d.u16(r) for r in range(0x05, 0x1D, 2)]
        return w if w[6] > w[11] and w[2] < 2000 and w[:3] == sorted(w[:3]) and w[3:6] == sorted(w[3:6]) and w[6:] == sorted(w[6:], reverse=True) else None

    def poll(self):
        if time.monotonic() - self.seen > 0.9:
            w = self.words(self.d)
            if w:
                self.keep(dust=w[4])                             # PM2.5


class VocIndex:
    """Sensirion's gas index algorithm 3.2.0 for VOC, once a second: 100 is the usual air of the last day, up to 500 is worse."""

    def __init__(self):
        self.up = self.mean = self.off = self.up_gamma = self.up_gate = self.gate_min = self.index = 0.0
        self.std, self.known, self.x = 50.0, False, None

    @staticmethod
    def sig(x, x0, k):
        return 1 / (1 + math.exp(max(-50, min(50, k * (x - x0)))))

    def add(self, raw):
        """The index, or None in the first 45 s."""
        if self.up <= 45:
            self.up += 1
            return None
        s = min(max(raw, 20001), 52767) - 20000
        g = (s - self.mean - self.off) / -(self.std + 220) * 230
        g = 500 * self.sig(g, 213, -0.0065)
        x1, x2, x3 = self.x or (g, g, g)
        x1, x2 = x1 + (g - x1) / 21, x2 + (g - x2) / 501
        x3 += (g - x3) / (1 + 480 * math.exp(-0.2 * abs(x1 - x2)) + 20)
        self.x, self.index = (x1, x2, x3), max(0.5, x3)
        self.learn(s)
        return int(self.index + 0.5)

    def learn(self, s):
        if not self.known:
            self.known, self.off, self.mean = True, s, 0.0
            return
        if abs(self.mean) >= 100:
            self.off, self.mean = self.off + self.mean, 0.0
        s -= self.off
        self.up_gamma, self.up_gate = min(self.up_gamma + 1, 32767), min(self.up_gate + 1, 32767)
        slow, h = 64 / 3600 / (12 + 1 / 3600), self.sig
        m = h(self.up_gamma, 2700, 0.01)
        gm = 8 * slow + (8 * 64 / 21 - 8 * slow) * m
        open_m = h(self.index, 340 + 170 * h(self.up_gate, 2700, 0.01), 0.09)
        gv = slow + (64 / 2501 - slow) * (h(self.up_gamma, 5220, 0.01) - m)
        gv *= h(self.index, 340 + 170 * h(self.up_gate, 5220, 0.01), 0.09)
        self.gate_min = max(0, self.gate_min + ((1 - open_m) * 1.3 - 0.3) / 60)
        if self.gate_min > 180:
            self.up_gate = 0.0
        d = (s - self.mean) / 64
        c = self.std + abs(d)
        k = (c / 1440) ** 2 if c > 1440 else 1
        self.std = math.sqrt(k * (64 - gv)) * math.sqrt(self.std ** 2 / (64 * k) + gv * d * d / k)
        self.mean += open_m * gm * d / 8


class Sgp40(Slow):
    label, quantities, pace = "SGP40/SGP41 air sensor", ("voc_index",), 0.96
    AIR = b"\x80\x00\xA2\x66\x66\x93"                            # 50 % humidity, 25 C

    def begin(self):
        self.two = _words(self.d, 0x202F, 1, 0.012)[0] & 0x1FF == 0x40       # SGP41
        self.warm = time.monotonic() + 10
        if not hasattr(self, "voc"):
            self.voc = VocIndex()

    def ask(self):
        warm = self.two and time.monotonic() < self.warm         # the SGP41 wants 10 s of another command first
        n = 2 if self.two and not warm else 1
        r = self.later((b"\x26\x12" if warm else b"\x26\x19" if self.two else b"\x26\x0F") + self.AIR, 3 * n, 0.055 if self.two else 0.03)
        if any(crc8(r[i:i + 2]) != r[i + 2] for i in range(0, 3 * n, 3)):
            raise OSError(5, "bad checksum")
        raw = r[0] << 8 | r[1]
        if not 0 < raw < 65000:
            raise OSError(5, "nonsense")
        x = self.voc.add(raw)
        return {"voc_index": x} if self.voc.up_gamma > 180 else None         # it counts up from 1 first


# ---- weather
class Sen0501(Sensor):
    label, quantities = "SEN0500/SEN0501 weather and light sensor", ("temperature", "humidity", "pressure", "light")

    def read(self):
        n, t, h, p = (self.d.u16(r) for r in (0x12, 0x14, 0x16, 0x18))
        if not 300 <= p <= 1100 or not t:
            raise OSError(5, "it is still starting")
        return {"temperature": -45 + 175 * t / 65536, "humidity": 100 * h / 65536, "pressure": p,
                "light": n * (1.0023 + n * (8.1488e-5 + n * (-9.3924e-9 + n * 6.0135e-13)))}


class Bme680(Slow):
    label, quantities = "BME680/BME688 weather sensor", ("temperature", "humidity", "pressure")

    def begin(self):
        if self.d.u8(0xD0) != 0x61:
            raise OSError(5, "not a BME680")
        c, e = self.d.get(0x8A, 23), self.d.get(0xE1, 14)
        self.T = struct.unpack_from("<H", e, 8) + struct.unpack_from("<hb", c, 0)
        p1, p2, p3, p4, p5, p7, p6, p8, p9, p10 = struct.unpack("<HhbxhhbbxxhhB", c[4:])
        self.P = p1, p2, p3, p4, p5, p6, p7, p8, p9, p10
        self.H = (e[2] << 4 | e[1] & 15, e[0] << 4 | e[1] >> 4, *struct.unpack_from("<bbbBb", e, 3))
        if not self.T[0] or not p1:
            raise OSError(5, "it is still starting")

    def ask(self):
        self.d.put(0x75, 0), self.d.put(0x71, 0), self.d.put(0x72, 1)        # no filter, the gas heater stays off
        self.d.put(0x74, 0x55)                                   # temperature x2, pressure x16, measure once
        time.sleep(0.05)
        r = self.d.get(0x1D, 17)
        if not r[0] & 0x80:
            raise OSError(110, "it does not measure")
        return self.values(r[2] << 12 | r[3] << 4 | r[4] >> 4, r[5] << 12 | r[6] << 4 | r[7] >> 4, r[8] << 8 | r[9])

    def values(self, ap, at_, ah):
        t1, t2, t3 = self.T
        fine = (at_ / 16384 - t1 / 1024) * t2 + (at_ / 131072 - t1 / 8192) ** 2 * t3 * 16
        p1, p2, p3, p4, p5, p6, p7, p8, p9, p10 = self.P
        a = fine / 2 - 64000
        b = (a * a * p6 / 131072 + a * p5 * 2) / 4 + p4 * 65536
        a = (1 + (p3 * a * a / 16384 + p2 * a) / 524288 / 32768) * p1
        p = (1048576 - ap - b / 4096) * 6250 / a
        p += (p9 * p * p / 2147483648 + p * p8 / 32768 + (p / 256) ** 3 * p10 / 131072 + p7 * 128) / 16
        h1, h2, h3, h4, h5, h6, h7 = self.H
        t = fine / 5120
        h = (ah - (h1 * 16 + h3 / 2 * t)) * (h2 / 262144 * (1 + h4 / 16384 * t + h5 / 1048576 * t * t))
        h += (h6 / 16384 + h7 / 2097152 * t) * h * h
        return {"temperature": t, "humidity": max(0, min(100, h)), "pressure": p / 100}


class Bmp388(Sensor):
    label, quantities = "BMP388/BMP390 air pressure sensor", ("temperature", "pressure")

    def start(self):
        if self.d.u8(0x00) not in (0x50, 0x60):
            raise OSError(5, "not a BMP388")
        self.c = struct.unpack("<HHbhhbbHHbbhbb", self.d.get(0x31, 21))
        self.d.put(0x1B, 0)
        time.sleep(0.005)                                        # it needs that to stop, when it was measuring
        self.d.put(0x1C, 0x03), self.d.put(0x1D, 0x03), self.d.put(0x1F, 0x04)        # pressure x8, 25 per second, a little smoothing
        self.d.put(0x1B, 0x33)                                   # both, all the time
        time.sleep(0.05)

    def read(self):
        if self.d.u8(0x1B) != 0x33:                              # it lost power
            self.start()
        r = self.d.get(0x04, 6)
        p, t = int.from_bytes(r[:3], "little"), int.from_bytes(r[3:], "little")
        if t in (0, 0x800000) or p in (0, 0x800000):
            raise OSError(5, "nothing measured yet")
        t1, t2, t3, p1, p2, p3, p4, p5, p6, p7, p8, p9, p10, p11 = self.c
        x = t - t1 * 256
        t = x * t2 / 2 ** 30 + x * x * t3 / 2 ** 48
        off = p5 * 8 + p6 * t / 64 + p7 * t * t / 256 + p8 * t ** 3 / 32768
        k = (p1 - 16384) / 2 ** 20 + (p2 - 16384) * t / 2 ** 29 + p3 * t * t / 2 ** 32 + p4 * t ** 3 / 2 ** 37
        return {"temperature": t, "pressure": (off + p * k + p * p * (p9 + p10 * t) / 2 ** 48 + p ** 3 * p11 / 2 ** 65) / 100}


class Lps22(Sensor):
    label, quantities = "LPS22 air pressure sensor", ("temperature", "pressure")

    def read(self):
        self.d.put(0x11, 0x11)                                   # measure once: nothing to lose when the power dips
        for _ in range(12):
            time.sleep(0.005)
            if self.d.u8(0x27) & 3 == 3:
                break
        else:
            raise OSError(110, "it does not measure")
        r = self.d.get(0x28, 5)
        return {"pressure": int.from_bytes(r[:3], "little") / 4096, "temperature": struct.unpack("<h", r[3:])[0] / 100}


class Sht4x(Sensor):
    label, quantities = "SHT4x temperature & humidity sensor", ("temperature", "humidity")

    @staticmethod
    def ask(d, cmd):
        d.xfer(bytes([cmd]))
        time.sleep(0.01)
        r = d.xfer(read=6)
        if crc8(r[:2]) != r[2] or crc8(r[3:5]) != r[5]:
            raise OSError(5, "bad checksum")
        return r[0] << 8 | r[1], r[3] << 8 | r[4]

    def read(self):
        t, h = self.ask(self.d, 0xFD)
        return {"temperature": -45 + 175 * t / 65535, "humidity": max(0, min(100, -6 + 125 * h / 65535))}


class Sht2x(Slow):
    label, quantities = "SHT20/HTU21D/Si7021 temperature & humidity sensor", ("temperature", "humidity")

    def begin(self):
        self.d.xfer(b"\xFE")                                     # reset
        time.sleep(0.05)

    def word(self, cmd, pause):
        r = self.later(cmd, 3, pause)
        if crc8(r[:2], 0) != r[2] or r == b"\0\0\0":
            raise OSError(5, "bad checksum")
        return (r[0] << 8 | r[1]) & 0xFFFC

    def ask(self):
        t, h = self.word(b"\xF3", 0.085), self.word(b"\xF5", 0.05)
        return {"temperature": -46.85 + 175.72 * t / 65536, "humidity": max(0, min(100, -6 + 125 * h / 65536))}


class Hdc1080(Slow):
    label, quantities = "HDC1080/CHT8305 temperature & humidity sensor", ("temperature", "humidity")

    def begin(self):
        self.d.put(0x02, 0x10, 0x00)                             # both in one go, 14 bits
        time.sleep(0.015)

    def ask(self):
        t, h = struct.unpack(">2H", self.later(b"\0", 4, 0.025))         # the CHT8305 needs more than 20 ms
        return {"temperature": 165 * t / 65536 - 40, "humidity": 100 * h / 65536}


class Mlx90614(Sensor):
    label, quantities = "MLX90614 touch-free thermometer", ("temperature",)

    def read(self):
        return {"temperature": int.from_bytes(self.d.get(0x07, 3)[:2], "little") * 0.02 - 273.15}


class Ds3231(Sensor):
    label, quantities = "DS3231 clock (with thermometer)", ("temperature",)

    def read(self):
        r = self.d.get(0x11, 2)
        return {"temperature": struct.unpack("b", r[:1])[0] + (r[1] >> 6) / 4}


class Pca9685(Sensor):
    label = "PCA9685 servo board (16 servos)"

    def start(self):
        self.d.put(0x00, 0x10), self.d.put(0xFE, 121), self.d.put(0x00, 0x20)      # 50 Hz
        time.sleep(0.005)

    def pulse(self, ch, width):
        n = int(width / 0.02 * 4096)
        self.d.put(0x06 + 4 * ch, 0, 0, n & 255, n >> 8)


class Ssd1306(Sensor):
    label = "SSD1306 display"

    def start(self):
        for c in (0xAE, 0xD5, 0x80, 0xA8, 63, 0xD3, 0, 0x40, 0x8D, 0x14, 0x20, 0, 0xA1, 0xC8, 0xDA, 0x12, 0x81, 0xCF, 0xD9, 0xF1,
                  0xDB, 0x40, 0xA4, 0xA6, 0xAF):
            self.d.put(0x00, c)
        self.lines = [""] * 4

    def show(self, line, txt):
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            raise BlockError("Writing on the display needs “python3-pil” on the robot. Press “Install helpers” in the app.") from None
        self.lines[line] = txt
        img = Image.new("1", (128, 64))
        draw, font = ImageDraw.Draw(img), ImageFont.load_default()
        for i, t in enumerate(self.lines):
            draw.text((0, i * 16 + 1), t, font=font, fill=1)
        px = img.load()
        for c in (0x21, 0, 127, 0x22, 0, 7):
            self.d.put(0x00, c)
        buf = bytes(sum((1 << b) if px[x, p * 8 + b] else 0 for b in range(8)) for p in range(8) for x in range(128))
        for i in range(0, 1024, 32):
            self.d.xfer(b"\x40" + buf[i:i + 32])


# ---- light
class Lux(Sensor):
    """Light chips with several ranges (RANGES, the one for sunlight first). They pick the right one themselves; while a new one settles, the last value stays."""
    quantities, RANGES, WAIT = ("light",), (), 0.25

    asked = -1e9

    def start(self):
        self.vals = {}
        self.use(0)
        time.sleep(self.WAIT)

    def use(self, n):
        self.n = n
        self.set(*self.RANGES[n])
        self.ready = time.monotonic() + self.WAIT

    def read(self):
        if not self.same(*self.RANGES[self.n]):                  # it lost power: begin again
            self.start()
        if time.monotonic() - self.asked > 2:
            self.vals = {}
        self.asked = time.monotonic()
        for _ in self.RANGES:
            if stopping.wait(max(0.0, self.ready - time.monotonic()) if not self.vals else 0):
                break
            self.step()
            if self.vals:
                break
        self.asked = time.monotonic()
        return self.vals

    def step(self):
        if time.monotonic() >= self.ready:
            full, vals = self.look(*self.RANGES[self.n])         # full: how much of the range is used, 0 to 1
            if full < 1:
                self.vals = vals
            elif not self.n:                                     # brighter than it can measure
                self.vals = {**vals, "light": 100000.0}
            step = -1 if full > 0.9 and self.n else 1 if full < 0.02 and self.n < len(self.RANGES) - 1 else 0
            if step:
                self.use(self.n + step)


class Veml7700(Lux):
    label, RANGES = "VEML7700 light sensor", ((0x1000, 0.5376), (0x0800, 0.0336))        # gain 1/8 and 2, 100 ms

    def set(self, conf, _k):
        self.d.put(0x03, 0, 0), self.d.put(0x00, conf & 255, conf >> 8)

    def same(self, conf, _k):
        return int.from_bytes(self.d.get(0x00, 2), "little") == conf

    def look(self, _conf, k):
        raw = int.from_bytes(self.d.get(0x04, 2), "little")
        x = raw * k                                              # it bends in bright light: the maker's correction
        x *= 1.0023 + x * (8.1488e-5 + x * (-9.3924e-9 + x * 6.0135e-13))
        return raw / 65535, {"light": min(x, 150000.0)}


class Tsl2591(Lux):
    label, RANGES = "TSL2591 light sensor", ((0x00, 1), (0x10, 25), (0x20, 428))         # 100 ms

    def set(self, gain, _k):
        self.d.put(0xA0, 3), self.d.put(0xA1, gain)

    def same(self, gain, _k):
        return self.d.u8(0xA0) & 3 == 3 and self.d.u8(0xA1) == gain

    def look(self, _gain, k):
        a, b = struct.unpack("<2H", self.d.get(0xB4, 4))         # everything, infrared
        return max(a, b) / 36863, {"light": max(0.0, (a - b) * (1 - b / a) * 408 / (100 * k)) if a else 0.0}


class Tsl2561(Lux):
    label, RANGES = "TSL2561 light sensor", ((0x00, 16 / 0.034, 4900), (0x01, 16 / 0.252, 37000), (0x11, 1 / 0.252, 37000))

    def set(self, timing, *_):
        self.d.put(0x80, 3), self.d.put(0x81, timing)

    def same(self, timing, *_):
        return self.d.u8(0x80) & 3 == 3 and self.d.u8(0x81) & 0x13 == timing

    def look(self, _timing, k, top):
        a, b = (int.from_bytes(self.d.get(r, 2), "little") for r in (0xAC, 0xAE))
        r = b / a if a else 9
        x = (0.0304 * a - 0.062 * a * r ** 1.4 if r <= 0.5 else 0.0224 * a - 0.031 * b if r <= 0.61 else
             0.0128 * a - 0.0153 * b if r <= 0.8 else 0.00146 * a - 0.00112 * b if r <= 1.3 else 0)
        return max(a, b) / top, {"light": max(0.0, x * k)}


class Ltr329(Lux):
    label, RANGES = "LTR329/LTR303 light sensor", ((0x01, 0x09, 0.5), (0x0D, 0x01, 8), (0x1D, 0x01, 96))        # on and gain, 50 or 100 ms, gain x time

    def set(self, gain, rate, _k):
        self.d.put(0x85, rate), self.d.put(0x80, gain)

    def same(self, gain, rate, _k):
        return self.d.u8(0x80) == gain and self.d.u8(0x85) == rate

    def look(self, _gain, _rate, k):
        b, a = struct.unpack("<2H", self.d.get(0x88, 4))         # infrared, everything
        r = b / (a + b) if a + b else 1
        x = 1.7743 * a + 1.1059 * b if r < 0.45 else 4.2785 * a - 1.9548 * b if r < 0.64 else 0.5926 * a + 0.1185 * b if r < 0.85 else 0
        return max(a, b) / 65535, {"light": max(0.0, x / k)}


class Bh1745(Lux):
    label, quantities, RANGES = "BH1745 colour sensor", ("color", "light"), ((0x10, 1), (0x12, 16))
    WAIT = 0.4                                                   # 160 ms for each measurement

    def set(self, gain, _k):
        self.d.put(0x41, 0), self.d.put(0x44, 2), self.d.put(0x42, gain)

    def same(self, gain, _k):
        return self.d.u8(0x42) & 0x7F == gain

    def look(self, _gain, k):
        r, g, b, c = struct.unpack("<4H", self.d.get(0x50, 8))
        lux = (0.202 * r + 0.766 * g if c * 25 < g * 4 else 0.159 * r + 0.646 * g) / k
        return max(r, g, b, c) / 65535, {"color": color_name(r * 2.2, g, b * 1.8), "light": lux}


class Max44009(Sensor):
    label, quantities = "MAX44009 light sensor", ("light",)

    def start(self):
        self.d.put(0x02, 0x80)                                   # without a break, range by itself
        time.sleep(0.2)

    def read(self):
        for _ in range(4):
            hi, lo = self.d.u8(0x03), self.d.u8(0x04)
            if self.d.u8(0x03) == hi:                            # else it changed in between
                return {"light": 188006.0 if hi >> 4 == 15 else (1 << (hi >> 4)) * ((hi & 15) << 4 | lo & 15) * 0.045}
        raise OSError(5, "no steady answer")


class Ltr390(Sensor):
    """Measures light and ultraviolet by turns."""
    label, quantities, WAIT = "LTR390 light and UV sensor", ("light", "uv"), 0.25
    TURNS = (("light", 0x02, 0, 0x0D, 0.6), ("uv", 0x0A, 4, 0x10, 1 / 575))      # what, mode, gain 1 or 18, where, value of 1 count (18 bits, 100 ms)

    def start(self):
        self.vals = {}
        self.setup()
        for n in reversed(range(len(self.TURNS))):               # ends with the light
            self.turn(n)
            time.sleep(self.WAIT)
            self.take()

    def setup(self):
        self.d.put(0x04, 0x22)

    def turn(self, n):
        self.n, (_q, mode, gain, _reg, _k) = n, self.TURNS[n]
        self.d.put(0x05, gain), self.d.put(0x00, mode)
        self.ready = time.monotonic() + self.WAIT

    def lost(self):
        return self.d.u8(0x00) & 0x1A != self.TURNS[self.n][1] or self.d.u8(0x05) != self.TURNS[self.n][2]

    def raw(self, reg):
        return int.from_bytes(self.d.get(reg, 3), "little") & 0xFFFFF

    def take(self):
        q, _mode, _gain, reg, k = self.TURNS[self.n]
        self.vals = {**self.vals, q: self.raw(reg) * k}

    def read(self):
        if self.lost():
            self.start()
        old = time.monotonic() - self.ready > 1                 # nobody asked for a while: the other value would be from then
        if time.monotonic() >= self.ready:
            self.take()
            if len(self.TURNS) > 1:
                self.turn(1 - self.n)
                if old:
                    time.sleep(self.WAIT)
                    self.take()
                    self.turn(1 - self.n)
        return self.vals


class Ltr308(Ltr390):
    """Its brother without UV."""
    label, quantities, TURNS = "LTR308 light sensor", ("light",), Ltr390.TURNS[:1]


class Sen0540(Ltr390):
    """The same chip behind a small computer that speaks 16-bit words, low byte first. turn() says its settings again each time, so it recovers by itself."""
    label, WAIT = "DFRobot SEN0540 light and UV sensor", 0.8
    TURNS = (("light", 0x02, 0, 0x07, 0.6), ("uv", 0x0A, 4, 0x09, 1 / 575))

    def setup(self):
        self.d.put(0x12, 0x22, 0)
        time.sleep(0.02)

    def turn(self, n):
        self.n, (_q, mode, gain, _reg, _k) = n, self.TURNS[n]
        self.d.put(0x0B, gain, 0)
        time.sleep(0.02)
        self.d.put(0x13, mode, 0)
        self.ready = time.monotonic() + self.WAIT

    def lost(self):
        if self.d.get(0x02, 2) != b"\x1C\0":
            raise OSError(5, "bad answer")

    def raw(self, reg):
        x = int.from_bytes(self.d.get(reg, 4), "little")
        if x > 0xFFFFF:
            raise OSError(5, "bad answer")
        return x


class Veml6075(Sensor):
    label, quantities = "VEML6075 UV sensor", ("uv",)

    def start(self):
        self.d.put(0x00, 0x10, 0)                                # on, 100 ms
        time.sleep(0.25)

    def read(self):
        def w(reg):
            return int.from_bytes(self.d.get(reg, 2), "little")
        if w(0x00) != 0x10:
            self.start()
        c1, c2 = w(0x0A), w(0x0B)
        a, b = w(0x07) - 2.22 * c1 - 1.33 * c2, w(0x09) - 2.95 * c1 - 1.74 * c2
        return {"uv": max(0.0, (a * 0.001111 + b * 0.00125) / 2)}


class As7341(Sensor):
    """Eleven colours of light, measured in two halves of 25 ms."""
    label, quantities = "AS7341 colour sensor (11 colours)", ("color", "light")
    HALVES = (bytes.fromhex("3001000000420000500000002004003001500006"), bytes.fromhex("0000004002001003501003000000240000500006"))
    X = (0.39814, 1.29540, 0.36956, 0.10902, 0.71942, 1.78180, 1.10110, -0.03991, -0.27597, -0.02347)        # F1 to F8, near infrared, clear
    Y = (0.01396, 0.16748, 0.23538, 1.42750, 1.88670, 1.14200, 0.46497, -0.02702, -0.24468, -0.01993)
    Z = (1.95010, 6.45490, 2.78010, 0.18501, 0.15325, 0.09539, 0.10563, 0.08866, -0.61140, -0.00938)
    LUX = (0.005261294, 0.242615252, 0.174482552, 1.479499075, 1.906818555, 1.162058142, 0.462374845, -0.017794572, -0.260730901, -0.022604075)

    def start(self):
        self.gain = 5                                            # 2 ** gain / 2: 16 times
        self.d.put(0x80, 1)
        self.d.put(0xA9, 0x10), self.d.put(0x70, 0), self.d.put(0xA9, 0)         # its lamp off
        self.d.put(0x81, 29), self.d.put(0xCA, 299 & 255, 299 >> 8)              # 25 ms, up to 9000

    def until(self, reg, bit, on):
        for _ in range(30):
            if bool(self.d.u8(reg) & bit) == on:
                return
            time.sleep(0.002)
        raise OSError(110, "it does not measure")

    def half(self, smux):
        self.d.put(0x80, 1), self.d.put(0xAF, 0x10), self.d.put(0x00, *smux), self.d.put(0x80, 0x11)
        self.until(0x80, 0x10, False)
        self.d.put(0x80, 3)
        time.sleep(0.024)
        self.until(0xA3, 0x40, True)
        return struct.unpack("<6H", self.d.get(0x94, 13)[1:])

    def read(self):
        if not self.d.u8(0x80) & 1 or self.d.u8(0x81) != 29:     # it lost power
            self.start()
        self.d.put(0x80, 1), self.d.put(0xAA, self.gain)
        a, b = self.half(self.HALVES[0]), self.half(self.HALVES[1])
        top, k = max(*a, *b), 2 ** self.gain / 2 * 25.02
        if top >= 8900 and self.gain > 1 or top < 300 and self.gain < 9:         # another gain for the next time
            self.gain += -4 if top >= 8900 else 4
        if top >= 9000:
            if 2 * k > 50.1:                                     # not yet the smallest gain
                return self.read()
            return {"light": 100000.0}
        c = [x / k for x in (*a[:4], *b[:4], b[5], b[4])]
        x, y, z = (sum(m * n for m, n in zip(t, c)) for t in (self.X, self.Y, self.Z))
        rgb = [max(0.0, n) for n in (3.2406 * x - 1.5372 * y - 0.4986 * z, -0.9689 * x + 1.8758 * y + 0.0415 * z, 0.0557 * x - 0.2040 * y + 1.0570 * z)]
        return {"color": color_name(*rgb, 99 if top > 100 and any(rgb) else 0), "light": max(0.0, 683 * sum(m * n for m, n in zip(self.LUX, c)))}


# ---- motion
LOST = {"gforce": 0}                 # it sleeps after its power dipped: _read_source() and _gravity() wake it


def _g3(d, reg, k, form="<3h"):
    return [v / k for v in struct.unpack(form, d.get(reg, 6))]


class Lis2dw12(Sensor):
    label, quantities = "LIS2DW12 gravity sensor", ACC

    def start(self):
        self.d.put(0x21, 0x0C), self.d.put(0x25, 0x14), self.d.put(0x20, 0x64)   # ±4 g, 200 per second, best quality
        time.sleep(0.03)

    def read(self):
        return _motion(*_g3(self.d, 0x28, 8192)) if self.d.u8(0x20) == 0x64 else LOST


class Lis331(Sensor):
    """Four chips with one name (0x32): LIS331DLH, LIS331HH and the H3LIS for hard knocks. How big 1 g looks tells them apart, so it must lie still at the first start."""
    label, quantities, k, hard = "LIS331 gravity sensor", ACC, 0, False

    def start(self):
        self.d.put(0x23, 0x80), self.d.put(0x20, 0x37)           # the smallest range, 400 per second
        time.sleep(0.03)
        if self.k:                                               # woken after a power dip: it is still the same chip, and the robot may be moving
            return
        sizes = []
        for _ in range(5):
            sizes.append(math.hypot(*_g3(self.d, 0xA8, 1)))
            time.sleep(0.005)
        m = sorted(sizes)[2]
        self.k, self.hard = (326.5, True) if m < 1300 else (5461.3, False) if m < 9000 else (16000, False)
        if self.hard:                                            # 1 g is smaller than its own error: no good for tilt
            self.label, self.quantities = "H3LIS200DL/H3LIS331DL knock sensor (100 g)", ("gforce",)

    def read(self):
        if self.d.u8(0x20) != 0x37:
            return LOST
        m = _motion(*_g3(self.d, 0xA8, self.k))
        return {"gforce": max(0.01, m["gforce"])} if self.hard else m


class Bma220(Sensor):
    label, quantities = "BMA220 gravity sensor", ACC

    def start(self):                                             # its register numbers are doubled on this kind of bus
        for reg in (0x30, 0x32):                                 # reading these two switches it: asleep/awake, held/free. 0xFF: now it is awake, or free
            if self.d.u8(reg) != 0xFF and self.d.u8(reg) != 0xFF:
                raise OSError(5, "it doesn't wake up")
            time.sleep(0.002)
        self.d.put(0x22, 0), self.d.put(0x20, 4), self.d.put(0x2E, 4)            # ±2 g, 64 Hz, frees a stuck bus
        time.sleep(0.03)

    def read(self):
        return _motion(*(((self.d.u8(r) ^ 0x80) - 0x80 >> 2) / 16 for r in (0x04, 0x06, 0x08)))


class Bma400(Sensor):
    label, quantities = "BMA400 gravity sensor", ACC

    def start(self):
        self.d.put(0x19, 2)
        time.sleep(0.01)
        self.d.put(0x1A, 0x4A)                                   # ±4 g, 400 per second
        time.sleep(0.02)

    def read(self):
        if self.d.u8(0x1A) != 0x4A:
            return LOST
        return _motion(*(((v & 0xFFF ^ 0x800) - 0x800) / 512 for v in struct.unpack("<3H", self.d.get(0x04, 6))))


class Bmi088(Sensor):
    label, quantities = "BMI088 motion sensor", IMU

    def start(self):                                             # two chips in one: gravity here, turning at 0x68 or 0x69
        self.d.put(0x7E, 0xB6)
        time.sleep(0.01)
        self.d.put(0x7D, 4)
        time.sleep(0.05)
        self.d.put(0x7C, 0)
        time.sleep(0.005)
        self.d.put(0x40, 0xAA), self.d.put(0x41, 1)              # 400 per second, ±6 g
        had, self.turn = getattr(self, "turn", None), None
        for addr in (0x69, 0x68) if self.d.addr == 0x19 else (0x68, 0x69):
            d = copy.copy(self.d)
            d.addr = addr
            try:
                if d.u8(0x00) == 0x0F and d.u8(0x75) not in MPUS:
                    d.put(0x0F, 2), d.put(0x10, 7), d.put(0x11, 0)               # ±500 °/s, 100 per second, awake
                    self.turn = d
                    break
            except OSError:
                pass
        if had and not self.turn:
            self.turn = had
            raise OSError(6, "its turning half doesn't answer")
        self.quantities = IMU if self.turn else ACC
        time.sleep(0.04)

    def read(self):
        if self.d.u8(0x7D) != 4 or self.d.u8(0x41) != 1:
            return LOST
        if self.turn and self.turn.u8(0x0F) & 7 != 2:
            return LOST
        m = _motion(*_g3(self.d, 0x12, 32768 / 6))
        m["turn_rate"] = _g3(self.turn, 0x02, 32768 / 500)[2] if self.turn else None
        return m


class Bmx160(Bmi160):
    label, quantities = "BMX160 motion sensor with compass", (*IMU, *MAGNETIC)

    def inside(self, reg, v):                                    # writes into the BMM150 compass inside
        self.d.put(0x4F, v), self.d.put(0x4E, reg)
        time.sleep(0.003)

    def start(self):
        super().start()
        self.d.put(0x7E, 0x19)
        time.sleep(0.01)
        self.d.put(0x4C, 0x83)                                   # by hand, 8 bytes at a time
        self.inside(0x4B, 1)
        time.sleep(0.005)
        t = b""
        for reg in (0x5D, 0x65, 0x6D):                           # what the factory measured
            self.d.put(0x4D, reg)
            time.sleep(0.01)
            t += self.d.get(0x04, 8)
        self.mag = Bmm150.__new__(Bmm150)                        # only for its arithmetic
        self.mag.t = struct.unpack("<2b3xh2b2xhHHhbB", t[:21])
        self.inside(0x51, 4), self.inside(0x52, 14), self.inside(0x4C, 2)
        self.d.put(0x4D, 0x42), self.d.put(0x44, 7), self.d.put(0x4C, 3)         # from now on by itself, 50 per second
        time.sleep(0.05)

    def read(self):
        r = self.d.get(0x04, 20)
        v = struct.unpack("<6h", r[8:])
        out = _motion(*(x / 8192 for x in v[3:]), v[2] * 500 / 32768)
        if any(v[3:]) and any(r[:8]):
            f = self.mag.field(r[:8])
            out.update({"mag_x": f[0], "mag_y": -f[1], "mag_z": -f[2]} if f else {"too_strong": True})           # here its axes are those of the motion sensor
        return out


class Bmi323(Sensor):
    label, quantities = "BMI323 motion sensor", IMU

    def start(self):                                             # 16-bit words, and two empty bytes before each answer
        self.d.put(0x7E, 0xAF, 0xDE)
        time.sleep(0.02)
        self.d.put(0x20, 0x1A, 0x40), self.d.put(0x21, 0x29, 0x40)               # ±4 g 400 per second, ±500 °/s 200 per second
        time.sleep(0.08)

    def read(self):
        v = struct.unpack("<6h", self.d.get(0x03, 14)[2:])
        return LOST if -32768 in v[:3] and len(set(v[:3])) == 1 else _motion(*(x / 8192 for x in v[:3]), v[5] * 500 / 32768)


class Icm426xx(Sensor):
    """ICM42688-P and ICM42605."""
    label, quantities = "ICM42688 motion sensor", IMU
    SETUP, DATA, POWER = ((0x76, 0), (0x11, 1), (0x4F, 0x47), (0x50, 0x47), (0x4E, 0x0F)), 0x1F, 0x4E    # ±500 °/s and ±4 g, 200 per second

    def start(self):
        for reg, v in self.SETUP:
            self.d.put(reg, v)
            time.sleep(0.005)
        time.sleep(0.06)

    def read(self):
        if self.d.u8(self.POWER) != 0x0F:
            return LOST
        v = struct.unpack(">6h", self.d.get(self.DATA, 12))
        return _motion(*(x / 8192 for x in v[:3]), v[5] * 500 / 32768)


class Icm42670(Icm426xx):
    label = "ICM42670 motion sensor"
    SETUP, DATA, POWER = ((0x02, 0x10), (0x1F, 0x0F), (0x20, 0x48), (0x21, 0x48)), 0x0B, 0x1F


class Qmi8658(Sensor):
    label, quantities = "QMI8658 motion sensor", IMU

    def start(self):
        self.d.put(0x60, 0xB0)
        time.sleep(0.02)
        for reg, v in ((0x02, 0x40), (0x03, 0x15), (0x04, 0x55), (0x06, 0), (0x08, 3)):          # ±4 g and ±512 °/s, about 225 per second
            self.d.put(reg, v)
        time.sleep(0.15)

    def read(self):
        if self.d.u8(0x08) & 3 != 3:
            return LOST
        v = struct.unpack("<6h", self.d.get(0x35, 12))
        return _motion(*(x / 8192 for x in v[:3]), v[5] / 64)


class Lsm9ds1Mag(Compass):
    """The compass inside an LSM9DS1, turned to the axes of the motion sensor (y to the left)."""

    def start(self):
        if self.d.u8(0x0F) != 0x3D:
            raise OSError(6, "No compass inside")
        for reg, v in ((0x20, 0x7C), (0x21, 0), (0x23, 0x0C), (0x24, 0x40), (0x22, 0)):          # 4 gauss, 80 per second
            self.d.put(reg, v)
        time.sleep(0.04)

    def field(self):
        m = struct.unpack("<3h", self.d.get(0xA8, 6))
        return None if max(map(abs, m)) > 32700 else (-m[0] * 0.014, -m[1] * 0.014, m[2] * 0.014)


class Lsm9ds1(Sensor):
    label, quantities = "LSM9DS1 motion sensor with compass", (*IMU, *MAGNETIC)

    def start(self):
        self.d.put(0x22, 0x05)
        time.sleep(0.02)
        self.d.put(0x22, 0x44), self.d.put(0x10, 0x68), self.d.put(0x1F, 0x38), self.d.put(0x20, 0x70)           # ±500 °/s, ±4 g, 119 per second
        had, self.mag = getattr(self, "mag", None), None
        for addr in (0x1C, 0x1E) if self.d.addr == 0x6A else (0x1E, 0x1C):
            d = copy.copy(self.d)
            d.addr = addr
            try:
                self.mag = Lsm9ds1Mag(d)
                break
            except OSError:
                pass
        if had and not self.mag:
            self.mag = had
            raise OSError(6, "the compass inside doesn't answer")
        self.quantities = (*IMU, *MAGNETIC) if self.mag else IMU
        time.sleep(0.05)

    def read(self):
        if self.d.u8(0x20) != 0x70 or self.mag and self.mag.d.u8(0x22) & 3:
            return LOST
        x, y, z = _g3(self.d, 0xA8, 1 / 0.000122)
        gz = struct.unpack("<h", self.d.get(0x9C, 2))[0] * 0.0175
        return {**_motion(x, -y, z, gz), **(self.mag.read() if self.mag else {})}


class Bno08x(Sensor):
    """BNO080/BNO085/BNO086: sends packets by itself. Gravity, turning and the magnetic field, cleaned by the chip (reports 1, 2 and 3)."""
    label, quantities = "BNO085 smart motion sensor", (*IMU, *MAGNETIC)
    SIZES = {0xFB: 5, 0xFA: 5, 1: 10, 2: 10, 3: 10}

    def start(self):
        self.seen, self.got = {}, {}
        self.drain(0.3)                                          # what it says after a start
        for n, report in enumerate((1, 2, 3)):
            self.d.xfer(struct.pack("<HBBBB3xI8x", 21, 2, n, 0xFD, report, 10000 if report == 1 else 40000))       # every 10 or 40 ms: a tap is short
            time.sleep(0.01)
        until = time.monotonic() + 0.6
        while len(self.got) < 3 and time.monotonic() < until:
            time.sleep(0.02)
            self.drain(0.05)
        if 1 not in self.got:
            raise OSError(110, "it does not measure")

    def packet(self):
        """(channel, contents), or None when it has nothing to say."""
        n = int.from_bytes(self.d.xfer(read=4)[:2], "little") & 0x7FFF
        if not 4 < n < 2048:
            return None
        r = self.d.xfer(read=n)                                  # it says the 4 first bytes again
        return r[2], r[4:n]

    def drain(self, seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                p = self.packet()
            except OSError:                                      # it doesn't answer when it has nothing to say
                p = None
            if not p:
                return
            if p[0] in (3, 4):
                self.take(p[1])

    def take(self, b):
        while b and len(b) >= (n := self.SIZES.get(b[0], 999)):
            if b[0] < 4:
                self.got[b[0]] = struct.unpack("<3h", b[4:10])
                self.seen[b[0]] = time.monotonic()
            b = b[n:]

    def read(self):
        self.drain(0.06)
        now = time.monotonic()
        if now - self.seen.get(1, -9) > 0.5:
            time.sleep(0.05)                                     # nobody asked for a while: is something new coming?
            self.drain(0.06)
            if time.monotonic() - self.seen.get(1, -9) > 0.5:
                self.start()                                     # it lost power: ask again
        a = [v / 256 / 9.80665 for v in self.got[1]]
        fresh = {n for n, t in self.seen.items() if time.monotonic() - t < 1}
        out = {**_motion(*a), "turn_rate": math.degrees(self.got[2][2] / 512) if 2 in fresh else None}
        if 3 in fresh:
            out.update(zip(("mag_x", "mag_y", "mag_z"), (v / 16 for v in self.got[3])))
        return out


# ---- more compasses
class Bmm350(Compass):
    label = "BMM350 compass"

    def get(self, reg, n=1):
        return self.d.get(reg, n + 2)[2:]                        # two empty bytes before each answer

    def start(self):
        self.d.put(0x7E, 0xB6)
        time.sleep(0.03)
        w = []
        for a in range(0x19):                                    # what the factory measured
            self.d.put(0x50, 0x20 | a)
            for _ in range(20):
                time.sleep(0.0005)
                st = self.get(0x55)[0]
                if st & 0xE1:
                    break
            if st & 0xE1 != 1:
                raise OSError(5, "it can't read its own memory")
            w.append(int.from_bytes(self.get(0x52, 1) + self.get(0x53, 1), "big"))
        self.d.put(0x50, 0x80)

        def s(x, bits=8):
            x &= (1 << bits) - 1
            return x - (1 << bits) if x >> bits - 1 else x
        self.off = s(w[14], 12), s((w[14] & 0xF000) >> 4 | w[15] & 255, 12), s(w[15] & 0xF00 | w[16] & 255, 12)
        self.sens = [s(x) / 256 for x in (w[16] >> 8, w[17], w[17] >> 8)]
        self.tco, self.tcs = [s(x) / 32 for x in w[18:21]], [s(x >> 8) / 16384 for x in w[18:21]]
        self.toff, self.tsens, self.t0 = s(w[13]) / 5, s(w[13] >> 8) / 512, s(w[24], 16) / 512 + 23
        self.xy, self.yx, self.zx, self.zy = (s(x) / 800 for x in (w[21], w[21] >> 8, w[22], w[22] >> 8))
        for cmd, pause in ((7, 0.014), (5, 0.018)):              # remove what a strong magnet left behind
            self.d.put(0x06, cmd)
            time.sleep(pause)
        self.d.put(0x04, 0x24), self.d.put(0x06, 2)              # 100 per second, each the average of 4
        time.sleep(0.002)
        self.d.put(0x05, 7), self.d.put(0x06, 1)
        time.sleep(0.05)

    def field(self):
        if not self.get(0x07)[0] & 8:                            # it lost power and sleeps
            self.start()
        r = self.get(0x31, 12)
        x, y, z, t = (int.from_bytes(r[i:i + 3], "little", signed=True) for i in (0, 3, 6, 9))
        t = (t * 0.000981282 - 25.49) * (1 + self.tsens) + self.toff - self.t0
        m = [(v * k * (1 + a) + b + c * t) / (1 + e * t) for v, k, a, b, c, e in
             zip((x, y, z), (0.007069979, 0.007069979, 0.007174964), self.sens, self.off, self.tco, self.tcs)]
        if max(map(abs, m)) > 2000:
            return None
        n = 1 - self.yx * self.xy
        return ((m[0] - self.xy * m[1]) / n, -(m[1] - self.yx * m[0]) / n,       # like the BMM150: its z points down
                -(m[2] + (m[0] * (self.yx * self.zy - self.zx) - m[1] * (self.zy - self.xy * self.zx)) / n))


class Ist8310(Compass):
    label = "IST8310 compass"

    def start(self):
        self.d.put(0x0B, 1)
        time.sleep(0.05)
        self.d.put(0x41, 0x24), self.d.put(0x42, 0xC0), self.d.put(0x0D, 0x70)   # average of 16, 1320 per gauss

    def field(self):
        if self.d.u8(0x41) != 0x24 or self.d.u8(0x0D) & 0x70 != 0x70:            # it lost power
            self.start()
        self.d.put(0x0A, 1)
        for _ in range(20):
            time.sleep(0.002)
            if self.d.u8(0x02) & 1:
                break
        else:
            raise OSError(110, "it does not measure")
        x, y, z = (v / 13.2 for v in struct.unpack("<3h", self.d.get(0x03, 6)))
        return None if max(abs(x), abs(y)) > 1600 or abs(z) > 2400 else (x, -y, z)               # 16 bits end at 2482


class Mlx90393(Compass):
    label = "MLX90393 magnet sensor"

    def start(self):
        self.d.xfer(b"\x80", 1)
        time.sleep(0.002)
        self.d.xfer(b"\xF0", 1)
        time.sleep(0.005)
        for reg, v in ((0, 0x007C), (1, 0), (2, 0x000C)):        # least gain, asked one by one, filter 3
            self.d.xfer(bytes([0x60, v >> 8, v & 255, reg << 2]))
            if self.d.xfer(read=1)[0] & 0x10:
                raise OSError(5, "it refused")

    def field(self):
        self.d.xfer(b"\x50\x08")
        if self.d.xfer(read=3)[1:] != b"\0\x0C":                 # it lost power, and with it the settings
            self.start()
        st = self.d.xfer(b"\x3E", 1)[0]
        time.sleep(0.013)                                        # 2.6 ms by the book, but Adafruit found that it needs 10 more
        r = self.d.xfer(b"\x4E", 7)
        if st & 0x10 or r[0] & 0x10:
            raise OSError(5, "it could not measure")
        x, y, z = struct.unpack(">3h", r[1:])
        return None if max(map(abs, (x, y, z))) > 32700 else (x * 0.150, y * 0.150, z * 0.242)


# ---- angle, power and analog inputs
class As5600(Sensor):
    label, quantities = "AS5600 angle sensor", ("angle",)

    def read(self):
        if not self.d.u8(0x0B) & 0x20:
            return {}                                            # no magnet above it
        return {"angle": (self.d.u16(0x0C) & 0xFFF) * 360 / 4096}


class Ina226(Sensor):
    label, quantities, OHM = "INA226 power sensor", ("voltage", "current"), 0.1

    def start(self):
        self.d.put(0x00, 0x45, 0x27)                             # average of 16, without a break. After a power dip it measures by itself too

    def read(self):
        return {"voltage": self.d.u16(2) * 0.00125, "current": self.d.s16(1) * 0.0025 / self.OHM}


class Ina260(Sensor):
    label, quantities = "INA260 power sensor", ("voltage", "current")

    def start(self):
        self.d.put(0x00, 0x65, 0x27)

    def read(self):
        return {"voltage": self.d.u16(2) * 0.00125, "current": self.d.s16(1) * 1.25}


class Ina3221(Sensor):
    label, OHM = "INA3221 power sensor (3 channels)", 0.1
    quantities = ("voltage", "current", "voltage2", "current2", "voltage3", "current3")

    def start(self):
        self.d.put(0x00, 0x71, 0x27)

    def read(self):
        v = [self.d.s16(r) >> 3 for r in range(1, 7)]
        return {q: v[i ^ 1] * (0.04 / self.OHM if i & 1 else 0.008) for i, q in enumerate(self.quantities)}


class Ina228(Sensor):
    """INA228, INA237, INA238"""
    label, quantities, OHM = "INA228 power sensor", ("voltage", "current"), 0.015

    def start(self):
        self.wide = self.d.u16(0x3F) >> 4 == 0x228               # 20 bits instead of 16
        self.d.put(0x00, 0, 0), self.d.put(0x01, 0xFB, 0x6A)

    def read(self):
        if self.wide:
            a, v = (int.from_bytes(self.d.get(r, 3), "big", signed=True) >> 4 for r in (4, 5))
            return {"voltage": v * 0.0001953125, "current": a * 0.0003125 / self.OHM}
        return {"voltage": self.d.s16(5) * 0.003125, "current": self.d.s16(4) * 0.005 / self.OHM}


class Max1704x(Sensor):
    label, quantities = "MAX17043/MAX17048 battery gauge", ("battery", "voltage")

    def start(self):
        c = self.d.u16(0x0C)
        if c & 0x80:                                             # asleep
            self.d.put(0x0C, c >> 8, c & 0x7F)

    def read(self):
        v = self.d.u16(0x02) * 78.125e-6
        if not v:
            raise OSError(5, "no battery")
        return {"battery": min(100.0, self.d.u16(0x04) / 256), "voltage": v}


class Dfr0566(Sensor):
    label, NAME = "DFRobot IO expansion hat", b"\xDF\x10"

    def start(self):
        self.d.put(0x0E, 1)
        time.sleep(0.02)

    def percent(self, ch):
        with self.lock:
            if self.d.get(0x01, 2) != self.NAME:
                raise OSError(5, "bad answer")
            if self.d.u8(0x0E) != 1:                             # it lost power
                self.start()
            return min(100.0, self.d.u16(0x0F + 2 * ch) / 4095 * 100)

    def volts(self, ch):
        return self.percent(ch) * 0.033


# ---- sensors that think
class Busy(Sensor):
    """Its chip answers slowly, or tells things only once: a thread asks it, read() gives the newest and never waits.
    look() returns the values. An event (a gesture, a word) counts as "now" for HOLD seconds, so that no block misses it."""
    EVERY, OLD, HOLD = 0.1, 2.0, 0.25
    event, when = None, -1e9

    def __init__(self, dev):
        self.talk = threading.RLock()                            # for commands from a block; read() never needs it
        super().__init__(dev)
        self.vals, self.seen, self.ok = self.look(), time.monotonic(), True
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while not stopping.wait(self.EVERY if self.ok else 0.3):
            try:
                with self.talk:
                    if not self.ok:
                        self.start()                             # it lost its power, or a wire was loose
                    self.vals, self.seen, self.ok = self.look(), time.monotonic(), True
            except (OSError, ValueError, IndexError, struct.error):
                self.ok = False

    def happens(self, what):
        self.event, self.when = what, time.monotonic()

    def told(self):
        """(what happens now, when the last thing happened, what it was)"""
        return self.event if time.monotonic() - self.when < self.HOLD else None, self.when, self.event

    def read(self):
        if time.monotonic() - self.seen > self.OLD:
            raise OSError(110, "it does not answer")
        return self.vals


def husky_frames(buf, two=False):
    """HUSKYLENS: 55 AA 11 length command data sum. HUSKYLENS 2: 55 AA command algorithm length data sum. -> [(command, data)], rest"""
    out, i = [], 0
    while (i := buf.find(b"\x55\xAA", i)) >= 0 and len(buf) >= i + 5:
        n = buf[i + (4 if two else 3)] + 6
        if len(buf) < i + n:
            break
        f = buf[i:i + n]
        good = sum(f[:-1]) & 255 == f[-1]
        if good:
            out.append((f[2 if two else 4], f[5:-1]))
        i += n if good else 2
    return out, buf[i:] if i >= 0 else buf[-1:]


class Husky(Busy):
    """things: what it sees, learned things first, then the biggest. x and y go from -100 to 100 like in see_color(), + is right and up."""
    label = "HUSKYLENS camera"
    ALGOS = {"faces": 0, "one object": 1, "objects": 2, "lines": 3, "colours": 4, "tags": 5}
    W, H, OK, TWO, WAIT = 320, 240, 0x2E, False, 0.15
    EVERY, OLD = 0.03, 1.0
    algo, buf, queue = None, b"", ()

    def ask(self, cmd, data=b"", answer=None, seconds=None):
        f = b"\x55\xAA" + (bytes([cmd, self.algo or 0, len(data)]) if self.TWO else bytes([0x11, len(data), cmd])) + data
        f, self.queue = f + bytes([sum(f) & 255]), []
        for i in range(0, len(f), 32):                           # an Arduino sends no more than 32 bytes at once, and that is what it knows
            self.d.xfer(f[i:i + 32])
        return self.hear((self.OK if answer is None else answer,), seconds)[1]

    def hear(self, answers, seconds=None):
        until = time.monotonic() + (seconds or self.WAIT)
        while True:
            while self.queue:
                c, data = self.queue.pop(0)
                if c in answers:
                    return c, data
                if not self.TWO and c in (0x3D, 0x3E):
                    raise OSError(16, "it is busy" if c == 0x3D else "only a HUSKYLENS PRO can do this")
            if time.monotonic() > until:
                raise OSError(110, "no answer")
            self.queue, self.buf = husky_frames(self.buf + self.d.xfer(read=16), self.TWO)
            if not self.queue:
                time.sleep(0.003)

    def start(self):
        self.buf = b""
        for left in (3, 2, 1, 0):
            try:
                self.ask(0x2C)                                   # knock, knock
                break
            except OSError:
                if not left:
                    raise
        if self.algo is not None:                                # what the program chose
            self.ask(0x2D, struct.pack("<H", self.algo), seconds=1)

    def look(self):
        n = struct.unpack("<H", self.ask(0x20, answer=0x29)[:2])[0]
        return self.tell([(c == 0x2B, *struct.unpack("<5h", data)) for c, data in (self.hear((0x2A, 0x2B)) for _ in range(n))])

    def tell(self, raw):
        """raw: (is it an arrow, x, y, width or where it points to: x, height or y, number)"""
        out = []
        for arrow, x, y, w, h, n in raw:
            t = {"id": n, "size": 0.0 if arrow else 100 * w * h / self.W / self.H}
            if arrow:                                            # 0 is straight ahead, + to the left. Its place is its head
                t["turn"], x, y = math.degrees(math.atan2(x - w, y - h)), w, h
            t["x"], t["y"] = 200 * x / self.W - 100, 100 - 200 * y / self.H
            out.append(t)
        return {"things": sorted(out, key=lambda t: (t["id"] > 0, t["size"]), reverse=True)}

    def choose(self, what):
        with self.talk:                                          # the thread sets it up again, and tries until it works
            self.algo, self.ok = self.ALGOS[what], False

    def learn(self, n):
        """Learns what it sees now as number n."""
        with self.talk:
            self.ask(0x36, struct.pack("<H", n), seconds=1)


class Husky2(Husky):
    """Only on its serial wires: on I2C it has the address of memory chips, and every question to it would write into them."""
    label = "HUSKYLENS 2 camera"
    ALGOS = {"faces": 1, "objects": 2, "one object": 3, "colours": 4, "lines": 12, "tags": 16}
    W, H, OK, TWO, WAIT, OLD = 640, 480, 0x1A, True, 2.0, 4.0    # the maker waits 2 to 5 s for an answer

    def ask(self, cmd, data=b"", answer=None, seconds=None):
        r = super().ask(cmd, data, answer, seconds)
        if answer is None and r[1]:                              # 1A: how many numbers, 0 = done, the numbers
            raise OSError(5, "it could not do that")
        return r

    def start(self):
        self.buf = b""
        self.ask(0x00, b"\x01" + bytes(13), seconds=1)
        if self.algo:
            algo, self.algo = self.algo, 0                       # this one goes to algorithm 0
            try:
                self.ask(0x0A, bytes([algo]) + bytes(13), seconds=5)
            finally:
                self.algo = algo

    def look(self):
        info, out = self.ask(0x01, answer=0x1B), []
        for _ in range(info[2] | info[3] << 8):
            c, d = self.hear((0x1C, 0x1D))
            who, _level, a, b, w, h = struct.unpack("<BB4h", d[:10])
            if c == 0x1D:                                        # an arrow: where its head is, angle (0 = straight up, + = clockwise), length
                out.append((True, a - math.sin(math.radians(w)), b + math.cos(math.radians(w)), a, b, who))
            else:
                out.append((False, a, b, w, h, who))
        return self.tell(out)

    def learn(self, n):                                          # it gives the number itself
        with self.talk:
            self.ask(0x22, seconds=5)


_FIXED = ("go forward|retreat|park a car|turn left ninety degrees|turn left forty five degrees|turn left thirty degrees||"
          "turn right forty five degrees|turn right thirty degrees|shift down a gear|line tracking mode|light tracking mode|bluetooth mode|"
          "obstacle avoidance mode|face recognition|object tracking|object recognition|line tracking|color recognition|tag recognition|"
          "object sorting|qr code recognition|general settings|clear screen|learn once|forget|load model|save model|"
          "take photos and save them|save and return|display number zero|display number one|display number two|display number three|"
          "display number four|display number five|display number six|display number seven|display number eight|display number nine|"
          "display smiley face|display crying face|display heart|turn off dot matrix|read current posture|read ambient light|read compass|"
          "read temperature|read acceleration|reading sound intensity|calibrate electronic gyroscope|turn on the camera|turn off the camera|"
          "turn on the fan|turn off the fan|turn fan speed to gear one|turn fan speed to gear two|turn fan speed to gear three|"
          "start oscillating|stop oscillating|reset|set servo to ten degrees|set servo to thirty degrees|set servo to forty five degrees|"
          "set servo to sixty degrees|set servo to ninety degrees|turn on the buzzer|turn off the buzzer|turn on the speaker|"
          "turn off the speaker|play music|stop playing|the last track|the next track|repeat this track|volume up|volume down|"
          "change volume to maximum|change volume to minimum|change volume to medium|play poem|turn on the light|turn off the light|"
          "brighten the light|dim the light|adjust brightness to maximum|adjust brightness to minimum|increase color temperature|"
          "decrease color temperature|adjust color temperature to maximum|adjust color temperature to minimum|daylight mode|moonlight mode|"
          "color mode|set to red|set to orange|set to yellow|set to green|set to cyan|set to blue|set to purple|set to white|turn on ac|"
          "turn off ac|increase temperature|decrease temperature|cool mode|heat mode|auto mode|dry mode|fan mode|enable blowing up down|"
          "disable blowing up down|enable blowing right left|disable blowing right left|open the window|close the window|open curtain|"
          "close curtain|open the door|close the door")
VOICE = {1: "your own wake word", 2: "hello robot", **{4 + i: f"own command {i}" for i in range(1, 18)}, **dict(enumerate(_FIXED.split("|"), 22)),
         200: "learning wake word", 201: "learning command word", 202: "re-learn", 203: "exit learning", 204: "i want to delete", 205: "delete wake word",
         206: "delete command word", 207: "exit deleting", 208: "delete all"}
VOICE[28] = "command 28"                                         # missing in the maker's list


def voice_frames(buf):
    """F4 F5, length (2), type, command, number, data, sum (2), FB -> [(type, command, data)], rest"""
    out, i = [], 0
    while (i := buf.find(b"\xF4\xF5", i)) >= 0 and len(buf) >= i + 4:
        n = buf[i + 2] | buf[i + 3] << 8
        if n > 64:
            i += 2
            continue
        f = buf[i:i + n + 10]
        if len(f) < n + 10:
            break
        good = sum(f[4:-3]) & 0xFFFF == f[-3] | f[-2] << 8 and f[-1] == 0xFB
        if good:
            out.append((f[4], f[5], f[7:-3]))
        i += n + 10 if good else 2
    return out, buf[i:] if i >= 0 else buf[-1:]


class Voice(Busy):
    label = "voice recognition sensor"
    EVERY, OLD, HOLD, buf = 0.15, 1.5, 0.5, b""                  # asked more often, it hears less well

    def look(self):
        if isinstance(self.d, SerialDev):
            frames, self.buf = voice_frames(self.buf + self.d.xfer(read=1))
            ids = [data[0] for kind, _cmd, data in frames if kind == 0xA0 and data]
        else:
            ids = [self.d.u8(0x02)]                              # 0: nothing new
        for n in filter(None, ids):
            self.happens(VOICE.get(n, f"command {n}"))
        return {"heard": self.told()}


class Paj7620(Busy):
    label = "PAJ7620 gesture sensor"
    EVERY = 0.05
    NAMES = ("right", "left", "up", "down", "forward", "backward", "clockwise", "anticlockwise", "wave")          # bit 0 to 8
    # first register, how many, values
    SETUP = bytes.fromhex("ef010032092901000100071706123f040002ff01460d2d0f3c001e0020001a140010005c0f0200103f27280003f703d90301c8406d0904000080000000f0"
                          "00802c4244042020001000051810013700f08106061e0d0a0a0c050a41140a3f33aef9481310083019100824041e1ecc07190b1364210f88e00a010441d6"
                          "000c0a000000ee020701001f1e1e0f100200b0040d0e9c04050f021202020001050705070104050c2a0100210300000025050100397f08300b03001a1a07"
                          "0701ff3607003e0bff0077400030a05c0000584a0b1e1e0000a08000000000005701805909100894e8083d994540630d2d0296009701cd01b0042c013271"
                          "07000135003331017c03840301")
    hint, since = -1, 0

    def start(self):
        for left in (2, 1, 0):                                   # it sleeps: the first question only wakes it
            try:
                self.d.put(0xEF, 0)
                if self.d.get(0x00, 2) != b"\x20\x76":
                    raise OSError(5, "not a PAJ7620")
                break
            except OSError:
                if not left:
                    raise
                time.sleep(0.002)
        i = 0
        while i < len(self.SETUP):
            reg, n = self.SETUP[i:i + 2]
            for k in range(n):
                self.d.put(reg + k, self.SETUP[i + 2 + k])
            i += 2 + n
        self.d.put(0xEF, 0)
        self.d.put(0x69, 0xC7)                                   # not used for gestures: shows that the settings are still there
        self.d.get(0x43, 2)

    def look(self):
        if self.d.u8(0x69) != 0xC7:
            raise OSError(5, "it lost its settings")
        a, b = self.d.get(0x43, 2)                               # reading clears them
        bits = a | (b & 1) << 8
        if bits:
            if self.hint < 0:
                self.since = time.monotonic()
            self.hint = max(self.hint, bits.bit_length() - 1)
        if self.hint >= 0 and time.monotonic() - self.since > 0.3:       # a hand that comes near first looks like left, right, up or down
            self.happens(self.NAMES[self.hint])
            self.hint = -1
        return {"hand": self.told()}


def _crc8_07(data):
    c = 0xFF
    for x in data:
        c ^= x
        for _ in range(8):
            c = (c << 1 ^ 7 if c & 0x80 else c << 1) & 0xFF
    return c


def _face_word(d, reg, pause=0.02):
    """One number of the SEN0626: 16-bit register, check byte; the answer has a check byte, too."""
    q = reg.to_bytes(2, "big")
    d.xfer(q + bytes([_crc8_07(q)]))
    time.sleep(pause)
    r = d.xfer(read=3)
    if _crc8_07(r[:2]) != r[2]:
        raise OSError(5, "bad checksum")
    return r[0] << 8 | r[1]


class FaceGesture(Busy):
    label, quantities = "gesture and face sensor (SEN0626)", ("people",)
    HOLD, NAMES = 0.5, {1: "thumbs up", 2: "OK", 3: "stop", 4: "yes", 5: "six"}

    def reg(self, n):
        for left in (2, 1, 0):
            try:
                return int.from_bytes(self.d.words(n), "big") if isinstance(self.d, SerialDev) else _face_word(self.d, 6 + n, 0.02 if left == 2 else 0.05)
            except OSError:
                if not left:
                    raise

    def start(self):
        if self.reg(0) != 0x0272:
            raise OSError(5, "not a SEN0626")

    def look(self):
        n, g = self.reg(4), self.reg(8)
        if n > 10 or g == 0xFFFF:                                # it can see ten; FFFF: it has nothing to say yet
            raise OSError(5, "no steady answer")
        if g in self.NAMES:
            self.happens(self.NAMES[g])
        return {"people": n, "hand": self.told()}


class Heart(Sensor):
    """SEN0344: a MAX30102 with a processor."""
    label, quantities = "heart and oxygen sensor", ("heart", "spo2")

    def start(self):
        if self.d.get(0x04, 2) != b"\x00\x20":
            raise OSError(5, "not a SEN0344")
        self.new = self.d.get(0x0A, 2) > b"\x02\x00"             # these tell whether there is a finger
        self.d.put(0x20, 0, 1)                                   # measure
        self.good = time.monotonic()

    def read(self):
        r = self.d.get(0x0C, 8)
        oxygen, pulse = r[0], int.from_bytes(r[2:6], "big")
        ok = 0 < oxygen <= 100 and 20 <= pulse <= 250
        if self.new:
            st = self.d.u8(0x22)                                 # 0 stopped, 1 no finger, 2 measuring, 3 valid, 4 bad signal
            ok = ok and st == 3
            if st == 0 and time.monotonic() - self.good > 1:
                self.start()
        if ok:
            self.good = time.monotonic()
        elif time.monotonic() - self.good > 20:                  # no finger, or it lost its power and stands still
            self.start()
        return {"heart": pulse if ok else None, "spo2": oxygen if ok else None}


_scales = {}                         # where a scale is -> [its number for nothing, steps for each gram], kept in scale.json


def _scale_file():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "scale.json")


def _known_scales():
    if not _scales:
        _scales[""] = None
        try:
            with open(_scale_file(), encoding="utf-8") as f:
                _scales.update({str(k): _finite(v, 2) for k, v in json.load(f).items() if v[1]})
        except (OSError, ValueError, TypeError, AttributeError, IndexError):
            pass
    return _scales


class Weight(Busy):
    label, quantities = "weight sensor (HX711 on I2C)", ("weight",)
    EVERY, zero, k, got = 0.05, None, None, 0

    def ask(self, reg, n):
        self.d.xfer(bytes([reg]))
        time.sleep(0.025)
        return self.d.xfer(read=n)

    def raw(self):
        r = self.ask(0x66, 4)
        v = int.from_bytes(r[1:], "big") ^ 0x800000
        if r[0] != 0x12 or v in (0, 0xFFFFFF):                   # not ready, or the load cell is not connected or overloaded
            raise OSError(5, "no measurement")
        return v

    def several(self, n):
        out, until = [], time.monotonic() + 2
        while len(out) < n:
            try:
                out.append(self.raw())
            except OSError:
                if time.monotonic() > until:
                    raise
        return sorted(out)[n // 2]

    def factor(self):
        k = struct.unpack(">f", self.ask(0x67, 4))[0]
        return k if 1 < abs(k) < 1e6 else None

    def start(self):
        self.d.xfer(b"\x70\x65")
        for reg, grams in (0x72, 100), (0x71, 10):               # its CAL button: calibrate with 100 g, begin when 10 g are on it
            time.sleep(0.05)
            self.d.put(reg, grams >> 8, grams & 255)
        time.sleep(0.05)
        self.where = getattr(self.d, "where", "")
        if self.k is None:                                       # not again after a loose wire: something may lie on it
            self.zero, self.k = _known_scales().get(self.where) or (None, self.factor() or 2210.0)       # 2210: the 1 kg cell that comes with it
        self.line, self.got = [self.several(5)] * 5, time.monotonic()
        if self.zero is None:
            self.zero = self.line[0]

    def look(self):
        flag = self.ask(0x69, 1)[0]                              # its two buttons
        try:
            self.line, self.got = self.line[1:] + [self.raw()], time.monotonic()
        except OSError:                                          # it was asked faster than it measures
            if time.monotonic() - self.got > 1:
                raise
        if flag in (1, 129):
            self.empty()
        elif flag == 2:
            self.k = self.factor() or self.k
            self.keep()
        return {"weight": (sorted(self.line)[2] - self.zero) / self.k}

    def empty(self):
        with self.talk:
            self.zero = self.several(9)
            self.line = [self.zero] * 5
            self.keep()                                          # first: who sees the 0 can rely on it
            self.vals = {"weight": 0.0}

    def calibrate(self, grams):
        """With a known weight on it, after empty()."""
        with self.talk:
            k = (self.several(9) - self.zero) / grams
            if abs(k) < 1:
                raise BlockError("The scale did not notice the weight. First “the scale is empty now”, then put the weight on it.")
            self.k, self.vals = k, {"weight": float(grams)}
            self.keep()

    def keep(self):
        """For all programs, like the calibration of the compass."""
        if not self.where:
            return
        _known_scales()[self.where] = [self.zero, self.k]
        try:
            with open(_scale_file() + ".tmp", "w", encoding="utf-8") as f:
                json.dump({k: v for k, v in _scales.items() if k}, f)
            os.replace(_scale_file() + ".tmp", _scale_file())
        except OSError as e:
            note(f"The scale is set for this run, but I could not save it: {e.strerror}.")


class Rotary(Busy):
    label, quantities = "turning knob with lamps (SEN0502)", ("level",)
    EVERY, GAIN, n = 0.05, 50, None                              # 1 to 51: how much one click counts. 50: once around is about everything

    def start(self):
        if self.d.get(0x00, 4) != b"\x01\xF6\x33\x43":
            raise OSError(5, "not a SEN0502")
        self.d.put(0x0B, self.GAIN)
        if self.n is not None:                                   # it lost its power: go on where it was
            self.d.put(0x08, self.n >> 8, self.n & 255)

    def look(self):
        hi, lo, key, gain = self.d.get(0x08, 4)
        if gain != self.GAIN or hi > 3:
            raise OSError(5, "it lost its settings")
        self.n = hi << 8 | lo
        if key == 1:
            self.d.put(0x0A, 0)
            self.happens(True)
        return {"level": self.n / 10.23, "pressed": self.told()}


class RainGauge(Sensor):
    label, quantities = "rain gauge (SEN0575)", ("rain", "rain_hour")
    before, last, log = 0.0, None, None

    def start(self):
        self.check()
        self.d.put(0x26, 1)                                      # "rain in the last hour"
        time.sleep(0.05)                                         # it writes that down, and is deaf meanwhile
        hour, total = self.sums()
        self.looked = time.monotonic()
        self.last, self.log = total, [(time.monotonic(), total - hour), (time.monotonic(), total)]       # (since when, the sum)

    def check(self):
        if self.d.get(0x00, 4) != b"\xC0\x00\x43\x73":
            raise OSError(5, "not a SEN0575")

    def sums(self):
        return [x / 10000 for x in struct.unpack("<2I", self.d.get(0x0C, 8))]

    def read(self):
        """The hour is counted here: the gauge only renews its own when it is told the 1 again, and that wears out its memory."""
        self.check()
        total, now = self.sums()[1], time.monotonic()
        if total < self.last:                                    # it lost its power and counts from 0
            self.before += self.last
        if total != self.last and now - self.looked > 3600:
            self.d.put(0x26, 1)
            time.sleep(0.05)
            hour, total = self.sums()
            self.log = [(now, self.before + total - hour), (now, self.before + total)]
        self.looked = now
        self.last, rain = total, self.before + total
        if rain != self.log[-1][1]:
            self.log.append((now, rain))
        while len(self.log) > 1 and now - self.log[1][0] > 3600:
            self.log.pop(0)
        return {"rain": rain, "rain_hour": rain - self.log[0][1]}


class Storm(Busy):
    label = "lightning sensor (AS3935)"
    EVERY, HOLD, CAP, km = 0.25, 1.0, 96 >> 3, None              # the capacitor that DFRobot gives for its antenna: 96 pF

    def start(self):
        self.d.put(0x3C, 0x96)                                   # everything as new
        time.sleep(0.003)
        self.d.put(0x3D, 0x96)                                   # tune its clocks
        time.sleep(0.003)
        self.d.put(0x08, 0x20 | self.CAP)
        time.sleep(0.003)
        self.d.put(0x08, self.CAP)
        self.d.put(0x00, 0x24)                                   # indoors

    def look(self):
        if self.d.u8(0x08) != self.CAP:
            raise OSError(5, "it lost its settings")
        if self.d.u8(0x03) & 0x0F == 8:                          # 4: something electric nearby, 1: too much noise. Reading clears it
            time.sleep(0.003)                                    # it needs 2 ms to work out how far away
            self.km = self.d.u8(0x07) & 0x3F
            self.happens(True)
        return {"lightning": self.told(), "storm": self.km if time.monotonic() - self.when < 900 and self.km != 0x3F else None}          # 0x3F: too far away to tell


class Gnss(Sensor):
    label, quantities = "GPS receiver (TEL0157)", ("latitude", "longitude", "altitude", "gps_speed", "satellites")

    def start(self):
        if self.d.get(0x1E) != b"\x20":
            raise OSError(5, "not a TEL0157")
        self.d.put(0x23, 0)                                      # receiver on
        time.sleep(0.05)
        self.d.put(0x22, 7)                                      # GPS + BeiDou + GLONASS
        time.sleep(0.05)

    @staticmethod
    def decode(r):
        """Registers 0 to 30. The real TEL0157 has E or W behind the latitude and N or S behind the longitude; newer boards may have it the right way round."""
        sides = r[12], r[18]

        def deg(b, minus):
            return (b[0] + (b[1] + int.from_bytes(b[2:5], "big") / 1e5) / 60) * (-1 if ord(minus) in sides else 1)
        out = {"satellites": r[19]}                              # without any, the place is an old one
        if any(c in b"NS" for c in sides) and any(c in b"EW" for c in sides) and r[19] and any(r[7:12]) and r[7] <= 90 and r[13] <= 180:
            out.update(latitude=deg(r[7:12], "S"), longitude=deg(r[13:18], "W"), altitude=((r[20] & 0x7F) << 8 | r[21]) + r[22] / 100,
                       gps_speed=(((r[23] & 0x7F) << 8 | r[24]) + r[25] / 100) * 1.852)
        return out

    def read(self):
        try:
            r = self.d.get(0x00, 31)
            if r[30] != 0x20:
                raise OSError(5, "no steady answer")
            if not isinstance(self.d, SerialDev):
                self.d.xfer(b"\0")                               # identify() only listens here: let the next look begin at the first register
        except OSError:
            self.awake = False                                   # maybe its power dipped: set it up again
            raise
        return self.decode(r)


class Mpr121(Sensor):
    label = "MPR121 touch sensor (12 pads)"

    def start(self):
        self.d.put(0x80, 0x63)                                   # everything as new
        time.sleep(0.002)
        self.d.put(0x5E, 0)
        if self.d.u8(0x5D) != 0x24:
            raise OSError(5, "not an MPR121")
        for i in range(12):
            self.d.put(0x41 + 2 * i, 12), self.d.put(0x42 + 2 * i, 6)            # touched, let go
        for reg, v in zip((*range(0x2B, 0x36), 0x5B), (1, 1, 14, 0, 1, 5, 1, 0, 0, 0, 0, 0)):
            self.d.put(reg, v)
        self.d.put(0x5E, 0x8C)                                   # 12 pads, on

    def read(self):
        if self.d.u8(0x5E) != 0x8C:                              # it lost its settings
            self.start()
            raise OSError(5, "it has restarted")
        return {"pads": int.from_bytes(self.d.get(0x00, 2), "little") & 0x0FFF}


class Apds9960(Busy):
    """level: how much of its light comes back, so how near something is (no cm)."""
    label, quantities = "APDS9960 colour, near and gesture sensor", ("color", "light", "level")
    EVERY, first, last, heard, seeing, since, mode = 0.04, None, None, 0, {}, 0, 0x47

    def start(self):
        if self.d.u8(0x92) not in (0xAB, 0xA8, 0x9C, 0x9E):
            raise OSError(5, "not an APDS9960")
        self.d.put(0x80, 0)
        time.sleep(0.025)
        for reg, v in ((0x81, 184), (0x8F, 0x01), (0xA0, 5), (0xA1, 30), (0xA2, 0x82), (0xA3, 0x41), (0xA6, 0x85), (0xAB, 0x04)):     # colour: 200 ms, 4x
            self.d.put(reg, v)
        self.d.put(0x80, 0x01)
        time.sleep(0.01)
        self.gestures(True)
        self.seeing = {}

    def gestures(self, on):
        """While it follows a hand it measures neither colour nor near. So a thing that stays there switches the gestures off, until it is gone."""
        self.mode, self.since, self.first, self.last = 0x47 if on else 0x07, time.monotonic(), None, None
        if not on:
            self.d.put(0xAB, 0x04)                               # leave the gesture, forget its data
        self.d.put(0x80, self.mode)                              # on: colour, near (, gestures)

    def look(self):
        if self.d.u8(0x80) != self.mode:
            raise OSError(5, "it lost its settings")
        if self.d.u8(0x93) & 1:
            c, r, g, b = struct.unpack("<4H", self.d.get(0x94, 8))
            self.seeing = {"color": color_name(r, g, b, c), "light": max(0.0, -0.32466 * r + 1.57837 * g - 0.73191 * b) / 4}      # as the TCS34725 does it, which looks for 50 ms
        near = self.d.u8(0x9C)
        t, n = time.monotonic(), min(32, self.d.u8(0xAE)) if self.mode == 0x47 else 0
        if n:
            raw = self.d.get(0xFC, 4 * n)                        # up, down, left, right
            self.heard = t
            for i in range(0, 4 * n, 4):
                s = raw[i:i + 4]
                if min(s) >= 30 and min(s) < 255:
                    if not self.first:
                        self.first, self.since = s, t
                    self.last = s
            if self.first and t - self.since > 1:
                self.gestures(False)
        elif self.first and t - self.heard > 0.08:               # the hand is gone
            if way := self.way(self.first, self.last):
                self.happens(way)
            self.first = self.last = None
        elif self.mode == 0x07 and near < 20 and t - self.since > 0.5:
            self.gestures(True)
        return {**self.seeing, "level": near / 2.55, "hand": self.told()}

    @staticmethod
    def way(a, b):
        """Which side saw the hand first, and which one last?"""
        ud, lr = (100 * ((b[i] - b[i + 1]) / (b[i] + b[i + 1]) - (a[i] - a[i + 1]) / (a[i] + a[i + 1])) for i in (0, 2))
        if max(abs(ud), abs(lr)) < 30:
            return None
        return ("up" if ud < 0 else "down") if abs(ud) > abs(lr) else "left" if lr < 0 else "right"


def pn_frame(cmd, data=b""):
    b = bytes([0xD4, cmd]) + data
    return b"\0\0\xFF" + bytes([len(b), -len(b) & 255]) + b + bytes([-sum(b) & 255, 0])


def pn_answers(buf):
    """-> [what it answers, from D5 on], rest. An "understood" (00 FF 00 FF 00) has no content and is left out."""
    out, i = [], 0
    while (i := buf.find(b"\0\xFF", i)) >= 0 and len(buf) >= i + 4:
        n = buf[i + 2]
        if not n or (n + buf[i + 3]) & 255:
            i += 2
            continue
        if len(buf) < i + n + 5:
            break
        b = buf[i + 4:i + 4 + n]
        good = (sum(b) + buf[i + 4 + n]) & 255 == 0
        if good and b[0] == 0xD5:
            out.append(b)
        i += n + 5 if good else 2
    return out, buf[i:] if i >= 0 else buf[-1:]


class Nfc(Busy):
    """PN532, only on its serial wires: on I2C it has the address of port expanders, and every question to it would switch their outputs."""
    label = "card reader (PN532)"
    EVERY, missed, card = 0.15, 0, None

    def ask(self, cmd, data=b"", seconds=0.5):
        self.d.xfer(pn_frame(cmd, data))
        buf, until = b"", time.monotonic() + seconds
        while time.monotonic() < until:
            got, buf = pn_answers(buf + self.d.xfer(read=1))
            for b in got:
                if b[1] == cmd + 1:
                    return b[2:]
        raise OSError(110, "no answer")

    def start(self):
        self.d.xfer(b"\x55\x55" + bytes(14))                     # wake up
        for left in (2, 1, 0):
            try:
                self.ask(0x14, b"\x01\x14\x01")
                break
            except OSError:
                if not left:
                    raise
        if self.ask(0x02)[0] != 0x32:
            raise OSError(5, "not a PN532")
        self.ask(0x32, b"\x05\xFF\x01\x02")                      # look for a card only for a moment, not for ever

    def look(self):
        r = self.ask(0x4A, b"\x01\x00")                          # one card of the common kind (106 kbit/s, type A)
        self.missed = 0 if r[0] else self.missed + 1
        if r[0] and 4 <= r[5] <= 10 and len(r) >= 6 + r[5]:
            self.card = r[6:6 + r[5]].hex().upper()
            self.happens(self.card)
        elif self.missed > 2:                                    # one miss says nothing
            self.card = None
        return {"card": (self.card, self.when, self.event)}


# ---- the same sensors on their serial wires. xfer() sends, and returns what came in meanwhile
class SerialDev:
    def __init__(self, path, baud):
        self.path, self.baud = path, baud
        self.fd = open_serial(path, baud)

    def xfer(self, write=b"", read=0):
        if self.fd is None:                                      # it was pulled out: is it there again?
            self.fd = open_serial(self.path, self.baud)
        try:
            if write:
                os.write(self.fd, write)
            got = _hear(self.fd, 0.03) if read else b""
        except OSError:
            got = None
        if got is None:
            self.close()
            raise OSError(19, "unplugged")
        return got

    def fresh(self):
        """Forget what came in before."""
        try:
            if self.fd is not None:
                _flush(self.fd)
        except OSError:
            self.close()

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def modbus_crc(data):
    c = 0xFFFF
    for x in data:
        c ^= x
        for _ in range(8):
            c = c >> 1 ^ 0xA001 if c & 1 else c >> 1
    return c.to_bytes(2, "little")


class Modbus(SerialDev):
    """words(): n registers of 16 bits, as bytes."""

    def __init__(self, path, baud, unit, fn=4):
        super().__init__(path, baud)
        self.unit, self.fn = unit, fn

    def ask(self, body, n, seconds=0.3):
        q = bytes([self.unit]) + body
        self.fresh()
        self.xfer(q + modbus_crc(q))
        buf, until = b"", time.monotonic() + seconds
        while time.monotonic() < until:
            buf += self.xfer(read=1)
            i = buf.find(q[:2])
            if i >= 0 and len(buf) >= i + n and modbus_crc(buf[i:i + n - 2]) == buf[i + n - 2:i + n]:
                return buf[i:i + n]
        raise OSError(110, "no answer")

    def words(self, reg, n=1):
        return self.ask(struct.pack(">BHH", self.fn, reg, n), 5 + 2 * n)[3:-2]


class HeartSerial(Modbus):
    def __init__(self, path, baud=9600):
        super().__init__(path, baud, 0x20, 3)

    def get(self, reg, n=1):
        return self.words(reg // 2, (n + 1) // 2)[:n]

    def u8(self, reg):
        return self.get(reg)[0]

    def put(self, reg, hi, lo):
        self.ask(struct.pack(">BHBB", 6, reg // 2, hi, lo), 8)


class RainSerial(Modbus):
    def __init__(self, path, baud=9600):
        super().__init__(path, baud, 0xC0, 4)

    def get(self, reg, n):
        b = self.words(reg // 2, n // 2)
        return b"".join(b[i:i + 2][::-1] for i in range(0, n, 2))        # on I2C the low byte comes first

    def put(self, _reg, value):                                  # only 0x26, the hours: register 6
        self.ask(struct.pack(">BHHBH", 0x10, 6, 1, 2, value), 8)


class GnssSerial(SerialDev):
    """Not NMEA: register, how many -> the bytes. With 0x80: register, value."""

    def get(self, reg, n=1):
        self.fresh()
        self.xfer(bytes([reg, n]))
        buf, until = b"", time.monotonic() + 0.3
        while len(buf) < n:
            if time.monotonic() > until:
                raise OSError(110, "no answer")
            buf += self.xfer(read=n)
        return buf[:n]

    def put(self, reg, value):
        self.xfer(bytes([reg | 0x80, value]))


PLUGS = {"husky": SerialDev, "husky2": SerialDev, "voice": SerialDev, "nfc": SerialDev, "gnss": GnssSerial, "heart": HeartSerial, "raingauge": RainSerial,
         "facegesture": lambda path, baud: Modbus(path, baud, 0x72)}             # what identify_plug() can find


DRIVERS = {"mpu": Mpu, "adxl345": Adxl345, "bno055": Bno055, "bmx280": Bmx280, "vl53l0x": Vl53l0x, "tcs34725": Tcs34725,
           "ina219": Ina219, "ads1115": Ads1115, "lm75": Lm75, "bh1750": Bh1750, "sht3x": Sht3x, "aht20": Aht20, "hmc5883": Hmc5883,
           "qmc5883": Qmc5883, "mlx90614": Mlx90614, "ds3231": Ds3231, "pca9685": Pca9685, "ssd1306": Ssd1306,
           "qmc5883p": Qmc5883p, "lis3mdl": Lis3mdl, "mmc5603": Mmc5603, "bmm150": Bmm150, "mpu9250": Mpu9250, "icm20948": Icm20948, "bmi160": Bmi160,
           "lsm6ds": Lsm6ds, "lis3dh": Lis3dh, "mma845x": Mma845x, "amg8833": Amg8833, "vl53l1x": Vl53l1x, "vl6180x": Vl6180x, "tfluna": TfLuna,
           "tfmini": TfMini, "vl53l4cd": Vl53l4cd, "matrix": MatrixLidar, "srf": Srf, "srf08": Srf, "maxsonar": MaxSonar, "sen0590": Sen0590, "urm09": Urm09, "urm13": Urm13, "c4001i2c": C4001,
           "scd4x": Scd4x, "sgp30": Sgp30, "ccs811": Ccs811, "ens160": Ens160, "pmsa003i": Pmsa003i,
           "sen0322": Sen0322, "sen0321": Sen0321, "sen0460": Sen0460, "sgp40": Sgp40, "sen0501": Sen0501, "bme680": Bme680, "bmp388": Bmp388, "lps22": Lps22,
           "sht4x": Sht4x, "sht2x": Sht2x, "hdc1080": Hdc1080,
           **{"gas_" + q: type("Gas_" + q, (GasSensor,), {"code": c, "label": f"DFRobot {name} sensor", "quantities": (q, "temperature")}) for c, (q, name) in GASES.items()},
           "veml7700": Veml7700, "tsl2591": Tsl2591, "tsl2561": Tsl2561, "ltr329": Ltr329, "bh1745": Bh1745, "max44009": Max44009, "ltr390": Ltr390, "ltr308": Ltr308,
           "sen0540": Sen0540, "veml6075": Veml6075, "as7341": As7341, "lis2dw12": Lis2dw12, "lis331": Lis331, "bma220": Bma220, "bma400": Bma400, "bmi088": Bmi088,
           "bmx160": Bmx160, "bmi323": Bmi323, "icm42688": Icm426xx, "icm42670": Icm42670, "qmi8658": Qmi8658, "lsm9ds1": Lsm9ds1, "bno08x": Bno08x, "bmm350": Bmm350,
           "ist8310": Ist8310, "mlx90393": Mlx90393, "as5600": As5600, "ina226": Ina226, "ina260": Ina260, "ina3221": Ina3221, "ina228": Ina228, "max1704x": Max1704x,
           "dfr0566": Dfr0566,
           "husky": Husky, "husky2": Husky2, "voice": Voice, "paj7620": Paj7620, "facegesture": FaceGesture, "heart": Heart, "weight": Weight, "rotary": Rotary,
           "raingauge": RainGauge, "storm": Storm, "gnss": Gnss, "mpr121": Mpr121, "apds9960": Apds9960, "nfc": Nfc}
ADCS = {"ads1115": "ADS1115 input A", "dfr0566": "expansion hat input A"}        # chips with four analog inputs. blocks_api.py knows them, too


def crc8(data, c=0xFF):
    for x in data:
        c ^= x
        for _ in range(8):
            c = ((c << 1) ^ 0x31 if c & 0x80 else c << 1) & 0xFF
    return c


# Sensors with four wires that can't say who they are, or not for certain: the user picks them by name (robot.json), and only then are they asked. kind -> where they can be
NAMED = {"matrix": range(0x30, 0x34), "srf08": range(0x70, 0x78), "maxsonar": (0x70,), "sen0590": (0x74,)}
EXTRAS = {"husky": ("husky",), "husky2": ("husky",), "voice": ("voice",), "paj7620": ("gesture",), "facegesture": ("gesture",), "apds9960": ("gesture",), "rotary": ("knob",),
          "storm": ("lightning",), "mpr121": ("touchpad",), "nfc": ("card",)}     # driver -> what it can do besides measuring, for the blocks that need it


def _is_heart(d):
    """Only register numbers are sent, together with the reading: a memory chip at this address keeps its data."""
    def once():
        return d.get(0x04, 2), d.get(0x06, 2), d.get(0x0A, 2)
    a = once()
    return a == once() and a[0] == b"\x00\x20" and a[1][0] == 0 and a[1][1] in (0, 1, 3, 5, 6, 7, 8) and 1 <= a[2][0] <= 9


def _is_weight(d):
    d.xfer(b"\x66")
    time.sleep(0.025)
    return d.xfer(read=4)[0] == 0x12


def _is_storm(d):
    r = [d.u8(i) for i in (0x00, 0x01, 0x02, 0x03, 0x08)]
    return r[0] & 0xC1 == 0 and r[0] >> 1 in (0x12, 0x0E) and r[1] < 0x80 and r[3] & 0x10 == 0 and r[4] & 0x10 == 0 and len(set(r)) > 2


def _is_clock(r):
    """Seconds, minutes, hours, weekday, day, month, year, as clock chips keep them (each digit in four bits)"""
    lows = (0, 0, 0, 0, 1, 1, 0)
    return len(r) == 7 and all(x & 15 < 10 and lo <= (x >> 4) * 10 + (x & 15) <= hi for i, (x, lo, hi) in enumerate(zip(r, lows, (59, 59, 23, 99, 31, 12, 99))) if i != 3)


def _is_husky(d):
    if _is_clock(d.get(0x00, 7)):                                # some clock chips have this address, and the knock would write into them
        return False
    buf = b""
    for i in range(12):
        if i % 6 == 0:
            d.xfer(b"\x55\xAA\x11\x00\x2C\x3C")                  # knock, knock
        time.sleep(0.01)
        frames, buf = husky_frames(buf + d.xfer(read=16))
        if any(c == 0x2E for c, _ in frames):
            return True
    return False


def _is_paj(d):
    return d.get(0x00, 2) == b"\x20\x76"


def _first_registers(d):
    """The first 16 registers of a chip at 0x70 to 0x77. None: it is a multiplexer, which says back what it is sent; it stays as it was."""
    was = d.xfer(read=1)
    r = bytes(d.u8(i) for i in range(16))
    if all(x & 3 == i & 3 for i, x in enumerate(r)):
        d.xfer(was)
        return None
    return r


def identify_smart(d, addr):
    """The sensors that think. At 0x54 to 0x57 there may be a memory chip, at 0x64 to 0x67 something with a voltage output: only one byte at a time is sent, which changes nothing there."""
    def is_(fn):
        try:
            return fn()
        except OSError:
            return False
    if addr in (1, 2, 3):
        return "storm" if is_(lambda: _is_storm(d)) else None
    if addr == 0x1D:
        return "raingauge" if is_(lambda: d.get(0x00, 4) == b"\xC0\x00\x43\x73") else None
    if addr == 0x20:                                             # only listen: on a port expander every byte sent switches something
        r = is_(lambda: d.xfer(read=31))
        if not (r and r[30] == 0x20 and 2020 <= r[0] << 8 | r[1] <= 2099 and r[2] <= 12 and r[3] <= 31 and r[4] < 24):
            return None
        is_(lambda: d.xfer(b"\0"))                               # it is this one: let the next look begin at the first register, too
        return "gnss"
    if addr == 0x32:
        return "husky" if is_(lambda: _is_husky(d)) else None
    if addr == 0x39:
        return "apds9960" if is_(lambda: d.u8(0x92) in (0xAB, 0xA8, 0x9C, 0x9E)) else None
    if 0x54 <= addr <= 0x57:
        if is_(lambda: d.get(0x00, 4) == b"\x01\xF6\x33\x43"):
            return "rotary"
        return "heart" if addr == 0x57 and is_(lambda: _is_heart(d)) else None
    if 0x5A <= addr <= 0x5D:                                     # the second question: a BH1750 at 0x5C says the same light twice
        return "mpr121" if is_(lambda: d.get(0x5C, 2) in (b"\x10\x24", b"\x10\x20") and d.u8(0x5D) in (0x24, 0x20)) else None
    if 0x64 <= addr <= 0x67:
        if is_(lambda: _is_weight(d)) or is_(lambda: _is_weight(d)):
            return "weight"
        if addr == 0x64:                                         # it has no name inside. A voltage output has 0x80 set in every answer
            return "voice" if any(is_(lambda: time.sleep(0.05) or d.get(0x02) == b"\0") for _ in range(3)) else None
    if addr == 0x72:
        r = is_(lambda: _first_registers(d))
        if r is None or r and len(set(r)) > 1:                                # it has registers, so it is another chip, and the question would write into it. This one only knows whole questions
            return None
        if is_(lambda: _face_word(d, 6) == 0x0272) or is_(lambda: _face_word(d, 6, 0.05) == 0x0272):
            return "facegesture"
        _put_back(d, bytes(16), b"\x06\xC5")
        return None
    if addr == 0x73:
        if is_(lambda: _is_paj(d)) or is_(lambda: _is_paj(d)):   # it may have been asleep
            return "paj7620"
        r = is_(lambda: _first_registers(d))
        if not r or r[:8] == r[8:] and any(r):                              # a port expander has only a few registers, and they repeat: the 0 below would switch it
            return None
        return "paj7620" if is_(lambda: d.put(0xEF, 0) or _is_paj(d)) else None          # left on its other page
    return None


def identify_plug(fd, face=True):
    """Which of the sensors that think is at this serial port? Only for devices that say nothing by themselves. -> (kind, baud) or None"""
    def q(baud, *parts, wait=0.13):
        set_baud(fd, baud)
        _flush(fd)
        for p in parts:
            os.write(fd, p)
            time.sleep(0.01)
        buf, until = b"", time.monotonic() + wait
        while (left := until - time.monotonic()) > 0:
            buf += _hear(fd, min(left, 0.03)) or b""
        return buf

    def unit(n, fn, reg, count, answer):
        m = bytes([n, fn]) + struct.pack(">HH", reg, count)
        a = bytes([n, fn, 2 * count]) + answer
        return a + modbus_crc(a) in q(9600, m + modbus_crc(m))
    r = q(9600, b"\x00\x1F")
    if len(r) == 31 and r[30] == 0x20 and r[2] <= 12 and r[4] < 24:
        return "gnss", 9600
    for baud in (115200, 9600):                                  # the second camera first: it takes the knock of the first one for the start of something long
        k = b"\x55\xAA\x00\x00\x0E\x01" + bytes(13)
        if any(c == 0x1A for c, _ in husky_frames(q(baud, k + bytes([sum(k) & 255]), wait=0.3), True)[0]):
            return "husky2", baud
        if any(c == 0x2E for c, _ in husky_frames(q(baud, b"\x55\xAA\x11\x00\x2C\x3C"))[0]):
            return "husky", baud
    if any(b[:3] == b"\xD5\x03\x32" for b in pn_answers(q(115200, b"\x55\x55" + bytes(14), pn_frame(0x14, b"\x01\x14\x01"), b"", pn_frame(0x02)))[0]):
        return "nfc", 115200
    for kind, *question in (("facegesture", 0x72, 4, 0, 1, b"\x02\x72"), ("heart", 0x20, 3, 2, 1, b"\x00\x20"), ("raingauge", 0xC0, 4, 0, 1, b"\x00\xC0")):
        if (face or kind != "facegesture") and unit(*question):
            return kind, 9600
    body = b"\xA1\x94\x00\x80"                                   # "which version are you?" Whether it answers is not proven; else it is known by the first word it hears
    if voice_frames(q(9600, b"\xF4\xF5\x01\x00" + body + sum(body).to_bytes(2, "little") + b"\xFB"))[0]:
        return "voice", 9600
    return None


MPUS = (0x68, 0x70, 0x71, 0x73, 0x98, 0x19, 0x11, 0x12, 0x74, 0x78, 0xA9, 0xAE, 0xAF)        # the names of the MPU6050 family


def _tell(fn):
    """What a question to a chip gives. False: no answer."""
    try:
        return fn()
    except OSError:
        return False


def identify(d, addr):
    """Which chip is it? Several sensors share an address, so ask the chip itself."""
    kind = _by_name(d, addr)
    if kind == "port":
        return None
    kind = kind or _by_address(d, addr)
    return kind if kind not in (None, "lm75", "qmc5883") else _by_shape(d, addr) or kind         # these two are only a guess from the address


def _by_name(d, addr):
    """Chips with a name of their own that _by_address() would take for another one. Only reads: nothing here writes a value into any chip."""
    is_ = _tell

    def name(reg, kinds):                                        # the same answer twice: not a measurement that looks like a name
        who = is_(lambda: d.u8(reg))
        return kinds.get(who) if who is not False and who == is_(lambda: d.u8(reg)) else None
    if addr in (0x0A, 0x0B):
        return name(0x00, {0xDD: "bma220"})
    if 0x0C <= addr <= 0x0F:                                     # at 0x0D a QMC5883L says 0xFF in register 0x0D
        return "ist8310" if name(0x00, {0x10: 1}) and is_(lambda: d.u8(0x0D) != 0xFF and d.u8(0x0A) & 0xF0 == 0) else None
    if addr == 0x10:
        if is_(lambda: d.get(0x01, 2) == Dfr0566.NAME):
            return "dfr0566"
        if is_(lambda: d.get(0x0C, 2) == b"\x26\0"):
            return "veml6075"
        return "veml7700" if is_(lambda: d.get(0x07, 2)[0] == 0x81 and d.get(0x03, 2)[0] & 0xF8 == 0 and d.get(0x03, 2)[1] == 0) else None
    if addr in (0x14, 0x15):
        return name(0x00, {0x90: "bma400"}) or ("bmm350" if is_(lambda: d.get(0x00, 3)[2] == 0x33) else None)
    if addr in (0x18, 0x19):
        return name(0x0F, {0x44: "lis2dw12", 0x32: "lis331"}) or name(0x00, {0x1E: "bmi088"})
    if addr == 0x1C:
        return "sen0540" if is_(lambda: d.get(0x02, 2) == b"\x1C\0" and d.get(0x01, 2) == b"\x43\x33" and d.get(0x06, 2)[0] >> 4 == 0xB) else None
    if addr == 0x29:                                             # before the questions that write
        if is_(lambda: d.get(0xC0, 2) == b"\xEE\xAA"):
            return "vl53l0x"
        if is_(lambda: d.u8(0xB2) == 0x50 and d.u8(0xB1) & 0x30 == 0):
            return "tsl2591"
        if is_(lambda: d.u8(0x86) == 0xA0 and d.u8(0x87) == 0x05):
            return "ltr329"
    if addr == 0x36:                                             # the AS5600 has no name: one of its three "magnet" bits, and numbers of 12 bits
        if is_(lambda: 0 < d.u16(0x08) < 0x20 and d.u16(0x0C)):
            return "max1704x"
        return "as5600" if is_(lambda: d.u8(0x0B) & 0x38 and d.u8(0x0B) != 0xFF and d.u8(0x0C) < 16 and d.u8(0x0E) < 16 and d.u8(0x1B) < 16) else None
    if addr in (0x38, 0x39) and is_(lambda: _is_port(d, addr)):
        return "aht20" if addr == 0x38 else "port"
    if addr in (0x38, 0x39) and is_(lambda: d.u8(0x40) & 0x3F == 0x0B and d.u8(0x92) == 0xE0):
        return "bh1745"
    if addr == 0x39 and is_(lambda: d.u8(0x92) & 0xFC == 0x24):
        return "as7341"
    if addr in (0x29, 0x39, 0x49) and is_(lambda: d.u8(0x8A) >> 4 in (1, 5) and d.u8(0x80) & 0xFC == 0 and d.u8(0x81) & 0xE4 == 0):
        return "tsl2561"
    if addr == 0x53:                                             # may be a memory chip: all of these must fit
        fits = is_(lambda: d.u8(0x04) & 0x88 == 0 and d.u8(0x05) < 5 and d.u8(0x07) & 0xC7 == 0 and d.u8(0x00) & 0xE5 == 0)
        return name(0x06, {0xB2: "ltr390", 0xB1: "ltr308"}) if fits else None
    if 0x40 <= addr <= 0x4F:                                     # 0xFF before 0xFE: some climate sensors restart when they hear 0xFE
        kind = {0x2260: "ina226", 0x2270: "ina260", 0x3220: "ina3221"}.get(is_(lambda: d.u16(0xFF)) & 0xFFF0)
        if kind and is_(lambda: d.u16(0xFE) == 0x5449):
            return kind
        if is_(lambda: d.u16(0x3E) == 0x5449 and d.u16(0x3F) >> 4 in (0x228, 0x237, 0x238)):
            return "ina228"
    if addr in (0x4A, 0x4B):
        if is_(lambda: d.u8(0x06) == 0 and d.u8(0x07) == 0xFF and d.u8(0x02) & 0x30 == 0 and d.u8(0x00) < 2 and d.u8(0x01) < 2):
            return "max44009"
    if addr in (0x68, 0x69):
        if is_(lambda: d.u8(0x75) in MPUS):                      # they have any number at 0x00
            return None
        if name(0x00, {0xD8: 1}):                                # no clock shows such a second
            return "bmx160"
        if is_(lambda: _is_ds3231(d, 0)):                        # a clock may answer with anything at the others
            return None
        return name(0x75, {0x47: "icm42688", 0x42: "icm42688", 0x67: "icm42670"}) or ("bmi323" if is_(lambda: d.get(0x00, 4)[2] == 0x43 and d.get(0x00, 4)[2] == 0x43) else None)
    if addr in (0x6A, 0x6B):
        return name(0x0F, {0x68: "lsm9ds1"}) or ("qmi8658" if name(0x00, {0x05: 1}) and is_(lambda: d.u8(0x01) not in (0, 0xFF)) else None)
    return None


def _is_port(d, addr):
    """A port expander (PCF8574A) says one byte for ever, and every byte sent to it switches something. 0: a sensor that sleeps. Below 0x60 at 0x39: maybe a TSL2561."""
    r = b"".join(d.xfer(read=6) for _ in range(3))
    return len(set(r)) == 1 and r[0] >= (0x60 if addr == 0x39 else 1)


def _by_shape(d, addr):
    """Chips without a name, when nothing else fits."""
    if addr == 0x10:                                             # a VEML7700 from before it had a name: its unused limit keeps what is written, and the one beside it doesn't change
        def keeps():
            if d.get(0x01, 2) != b"\0\0" or d.get(0x03, 2)[1]:
                return False
            beside = d.get(0x02, 2)
            d.put(0x01, 0x34, 0x12)
            ok = d.get(0x01, 2) == b"\x34\x12" and d.get(0x02, 2) == beside
            d.put(0x01, 0, 0)
            return ok
        return "veml7700" if _tell(keeps) else None
    if 0x0C <= addr <= 0x0F:                                     # one-byte questions: for any other chip here only the choice of a register
        def melexis():
            if d.u8(0x00) == 0x48 or d.u8(0x0D) == 0xFF or d.xfer(b"\x3E", 1)[0] & 0xF0 != 0x20:
                return False
            time.sleep(0.25)                                     # it measures once
            return d.xfer(b"\x4E", 7)[0] & 0xF0 == 0 and d.xfer(b"\x80", 1)[0] & 0xF0 == 0
        return "mlx90393" if _tell(melexis) else None
    if addr in (0x4A, 0x4B):
        same = len({_tell(lambda r=r: d.get(r, 2)) for r in (0, 1, 2, 3)}) == 1          # it has no registers: always the beginning of what it wants to say, or nothing
        return "bno08x" if same and _tell(lambda: _is_bno08x(d)) else None
    return None


def _is_bno08x(d):
    def hear(n):                                                 # it may not answer when it has nothing to say
        return _tell(lambda: d.xfer(read=n)) or bytes(n)
    for _ in range(8):                                           # empty what it has to say
        n = int.from_bytes(hear(4)[:2], "little") & 0x7FFF
        if not n:
            break
        if n > 1024:
            return False
        if n > 4:
            hear(n)
    d.xfer(b"\x06\x00\x02\x00\xF9\x00")                          # "who are you?"
    for _ in range(20):
        time.sleep(0.005)
        r = hear(9)
        n = int.from_bytes(r[:2], "little") & 0x7FFF
        if 4 < n < 1024:
            hear(n)
            if r[2] == 2 and r[4] == 0xF8:
                return True
    return False


def _by_address(d, addr):
    is_ = _tell
    if not 0x70 <= addr <= 0x77 and (kind := identify_smart(d, addr)):
        return kind
    if addr in (0x68, 0x69):
        who = is_(lambda: d.u8(0x75))
        if who in (0x71, 0x73):
            return "mpu9250"
        if who in MPUS and not (who < 0x20 and is_(lambda: _is_ds3231(d))):       # a clock may answer with a date
            return "mpu"
        kind = {0xEA: "icm20948", 0xD1: "bmi160"}.get(is_(lambda: d.u8(0x00)))
        if kind or is_(lambda: _is_amg8833(d)):
            return kind or "amg8833"
        if addr == 0x68 and is_(lambda: _is_ds3231(d, 0)):
            return "ds3231"
        return "icm20948" if is_(lambda: d.put(0x7F, 0) or d.u8(0x00) == 0xEA) else None      # left on another page by a program that was stopped
    if 0x70 <= addr <= 0x77:
        if addr == 0x73:
            if is_(lambda: _first_registers(d)) is None:
                return None
            if is_(lambda: _is_paj(d)) or is_(lambda: _is_paj(d)):         # the first question may only wake it
                return "paj7620"
        return is_(lambda: _identify_70(d, addr)) or identify_smart(d, addr)          # its questions write something: not before the others are ruled out
    if addr == 0x22:
        return "sen0501" if is_(lambda: _is_sen0501(d)) else None
    if addr == 0x28:
        return "bno055" if is_(lambda: d.u8(0x00) == 0xA0) else None
    if addr == 0x29:                         # chips with 8-bit register numbers first: a question with 16 bits would write into them
        if is_(lambda: d.get(0xC0, 2) == b"\xEE\xAA"):
            return "vl53l0x"
        if is_(lambda: d.u8(0x00) == 0xA0 and d.u8(0x00) == 0xA0):
            return "bno055"
        if is_(lambda: d.u8(0x92) in (0x44, 0x4D, 0x10) and d.u8(0x92) in (0x44, 0x4D, 0x10)):
            return "tcs34725"
        if is_(lambda: d.put(0xFF, 0) or d.get(0xC0, 2) == b"\xEE\xAA"):         # a program that was stopped while it measured left it on another page
            return "vl53l0x"
        name = is_(lambda: d.xfer(b"\x01\x0F", 2))
        if name in (b"\xEA\xCC", b"\xEB\xAA"):
            return "vl53l1x" if name == b"\xEA\xCC" else "vl53l4cd"
        return "vl6180x" if is_(lambda: d.xfer(b"\x00\x00", 1) == b"\xB4") else None
    if addr == 0x10:
        if is_(lambda: d.u8(0x40) == 0x32):  # only when it is awake
            return "bmm150"
        if is_(lambda: d.get(0x3C, 4) == b"LUNA" or d.u8(0x22) == 0x10 and all(32 < c < 127 for c in d.get(0x10, 14))):
            return "tfluna"
        return "tfmini" if is_(lambda: _is_tfmini(d)) or is_(lambda: _is_tfmini(d)) else None
    if addr == 0x12 and any(is_(lambda: Pmsa003i.frame(d.xfer(read=32))) for _ in range(3)):
        return "pmsa003i"
    if addr in (0x11, 0x12) and (kind := is_(lambda: is_urm(d, addr))):          # before the BMM150, which is woken by writing
        return kind
    if 0x11 <= addr <= 0x13:
        return "bmm150" if is_(lambda: _is_bmm150(d)) else None
    if addr in (0x18, 0x19):
        if is_(lambda: d.u8(0x0F) == 0x33):
            return "lis3dh"
        return "sen0460" if addr == 0x19 and is_(lambda: (Sen0460.words(d) or [0] * 12)[7] > 0) else None      # more than one size of grains, as in any real air
    if addr in (0x1C, 0x1D, 0x1E, 0x53):
        if addr == 0x1E and is_(lambda: d.get(0x0A, 3) == b"H43"):
            return "hmc5883"
        if addr != 0x1D and addr != 0x53 and is_(lambda: d.u8(0x0F) == 0x3D):
            return "lis3mdl"
        if addr in (0x1D, 0x53) and is_(lambda: d.u8(0x00) == 0xE5):
            return "adxl345"
        if addr == 0x53:
            return "ens160" if is_(lambda: d.get(0x00, 2) == b"\x60\x01") else None
        return "mma845x" if addr != 0x1E and is_(lambda: d.u8(0x0D) in (0x1A, 0x2A, 0x3A, 0x4A, 0x5A, 0x6A)) else None
    if addr == 0x52:
        return "ens160" if is_(lambda: d.get(0x00, 2) == b"\x60\x01") else None
    if addr in (0x2A, 0x2B):
        return "c4001i2c" if is_(lambda: is_c4001(d)) else None
    if addr == 0x2C:
        return "qmc5883p" if is_(lambda: d.u8(0x00) == 0x80) else None
    if addr == 0x30:
        return "mmc5603" if is_(lambda: d.u8(0x39) == 0x10) else None
    if addr in (0x6A, 0x6B):
        return "lsm6ds" if is_(lambda: d.u8(0x0F) in (0x69, 0x6A, 0x6B, 0x6C, 0x6D)) else None
    if addr in (0x5A, 0x5B):
        if is_(lambda: d.u8(0x20) == 0x81 and d.u8(0x21) >> 4 == 1):
            return "ccs811"
        return "mlx90614" if addr == 0x5A else None
    if addr == 0x58:                         # not an AW9523 (0x23): the question would switch one of its lamps
        return "sgp30" if not is_(lambda: d.u8(0x10) == 0x23) and is_(lambda: _words(d, 0x202F, 1, 0.012)[0] >> 12 == 0) else None
    if addr == 0x59:                         # the same lamp driver may sit here
        return "sgp40" if not is_(lambda: d.u8(0x10) == 0x23) and is_(lambda: _words(d, 0x202F, 1, 0.012)[0] & 0x1FF in (0x20, 0x40)) else None
    if addr in (0x5C, 0x5D):
        return "lps22" if is_(lambda: _is_lps22(d)) else "bh1750" if addr == 0x5C else None
    if addr == 0x62:                         # only this question: others would move the output of an MCP4725
        return "scd4x" if is_(lambda: bool(_words(d, 0xE4B8, 1))) else None
    if 0x48 <= addr <= 0x4B:
        return "ads1115" if is_(lambda: (d.u16(2), d.u16(3)) in ((0x8000, 0x7FFF), (0x0000, 0x8000))) else "lm75"        # the second: as Adafruit's Arduino library leaves it
    if 0x40 <= addr <= 0x45:
        def sht():
            d.xfer(b"\xF3\x2D")
            r = d.xfer(read=3)
            return crc8(r[:2]) == r[2]
        if addr < 0x44 and not is_(lambda: [d.xfer(b"\xE7")]) and not is_(lambda: [d.xfer(read=1)]):
            return None                      # nobody there, and the questions below take their time. E7 is a command all SHT2x know, for the others just a register
        if is_(lambda: d.u16(0) in (0x399F, 0x019F)):
            return "ina219"
        if addr >= 0x44 and is_(sht):
            return "sht3x"
        if is_(lambda: d.u8(0x05) == 0xE0 and 3 <= d.u8(0xFE) <= 0xFE):
            return "pca9685"
        if addr >= 0x44:
            return "sht4x" if is_(lambda: Sht4x.ask(d, 0x89)) else None
        return "hdc1080" if is_(lambda: _is_hdc(d)) else "sht2x" if addr == 0x40 and is_(lambda: _is_sht2x(d)) else None
    return {0x23: "bh1750", 0x38: "aht20", 0x0D: "qmc5883", 0x3C: "ssd1306", 0x3D: "ssd1306"}.get(addr)


def _is_ds3231(d, first=1):
    """A clock shows a day that exists. Several motion sensors look like a clock at midnight of day 0. first: some programs count the days of the week from 0."""
    r = d.get(0x00, 7)
    return first <= r[3] <= 7 and 1 <= r[4] <= 0x31 and 1 <= r[5] & 0x1F <= 0x12 and d.u8(0x12) & 0x3F == 0 and d.u8(0x0F) & 0x70 == 0


def _is_amg8833(d):
    """It has no name inside: 64 believable temperatures, not far from its own."""
    if d.u8(0x00) not in (0, 0x10, 0x20, 0x21) or d.u8(0x02) > 1:
        return False
    t, p = int.from_bytes(d.get(0x0E, 2), "little"), struct.unpack("<64H", d.get(0x80, 64) + d.get(0xC0, 64))
    v = sorted(((x ^ 0x800) - 0x800) / 4 for x in p)
    return 0 < t < 0x550 and max(p) < 0x1000 and v[0] != v[-1] and v[0] >= -20 and abs(v[32] - t / 16) < 50


def _is_tfmini(d):
    d.xfer(b"\x5A\x04\x01\x5F")            # "which version are you?"
    time.sleep(0.1)
    r = d.xfer(read=7)
    return r[:3] == b"\x5A\x07\x01" and sum(r[:6]) & 255 == r[6]


def _is_bmm150(d):
    if d.u8(0x40) == 0 and d.u8(0x4B) == 0:  # asleep: it only tells its name when awake
        d.put(0x4B, 1)
        time.sleep(0.005)
        if d.u8(0x40) != 0x32:
            d.put(0x4B, 0)
    return d.u8(0x40) == 0x32


def is_c4001(d):
    """It has no name inside: a status that exists, and settings that make sense in the mode it is in. Only reads."""
    st, num = d.u8(0x00), lambda reg: int.from_bytes(d.get(reg, 2), "little")
    if not st & 0x80 or st & 0x7C or d.u8(0x00) != st:
        return False
    if st & 2:
        return num(0x22) < num(0x24) <= 2600 and num(0x24) >= 240 and d.u8(0x26) < 2
    return d.u8(0x20) < 10 and d.u8(0x21) < 10 and 4 <= num(0x23) <= 3000 and num(0x25) < num(0x27) <= 2600 and num(0x27) >= 240


def _identify_70(d, addr):
    """0x70 to 0x77. None for all we don't know, above all multiplexers (one register, they say back any byte) and port expanders."""
    was = d.xfer(read=1)
    a, b = d.get(0x0F, 4), d.get(0x0A, 4)
    if a == a[:1] * 4 and b == b[:1] * 4 and (a[0] & 7, b[0] & 7) == (7, 2):       # kinds with 4 channels show other things in the upper bits
        d.xfer(was)                                              # its channels as they were
        return None
    if addr >= 0x76:
        try:
            who = d.u8(0xD0)
        except OSError:
            who = None
        if who in (0x55, 0x56, 0x57, 0x58, 0x60, 0x61):          # 0x55: BMP180
            return {0x55: None, 0x61: "bme680"}.get(who, "bmx280")
        try:
            if d.u8(0x00) in (0x50, 0x60) and d.u8(0x00) in (0x50, 0x60):
                return "bmp388"
        except OSError:
            pass
    r = bytes(d.u8(i) for i in range(16))
    if r[:8] == r[8:] and (addr < 0x74 or len(set(r)) > 1):      # few registers that repeat: a port expander (PCA9538, PCA9539), a PCT2075, or all empty
        d.xfer(was)
        return None
    if r[5] == 0xE0 or addr >= 0x76 and r[13] == 0x10:           # a PCA9685 answers at 0x70, too. 0x10: DPS310, the question below would start it
        return None
    if is_srf(d):                                                # only reads, so before the question to the gas boards
        return "srf"
    if addr == 0x74 and r[0] != 0xFF and (r[5] == 0xE8 or any(r[:2]) and 0 < r[2] << 8 | r[3] <= 4100):      # maybe a SEN0590: the question would write into its address
        return None
    if addr >= 0x74:
        for cmd in (0x88, 0x86):
            try:
                return "gas_" + GASES[_gas_ask(d, cmd)[4]][0]
            except (OSError, KeyError):
                _put_back(d, r, bytes([0xFF, 1, cmd]))
        return None
    key, (x, y, z) = _o2_key(d.get(0x0A, 2)), d.get(0x03, 3)
    if r[15] in (1, 0xFF) and x > 1 and y <= 9 and z <= 9 and (key == 0 or 50 <= key <= 1000):
        return "sen0322"                                         # x: about 120 in fresh air. The ozone board has its mode there: 0 or 1
    return "sen0321" if addr == 0x73 and r[15] != 1 and d.u16(0x09) <= 10000 else None      # a guess: it has no name inside. 0x73 is what the maker's examples use


def _put_back(d, was, sent):
    """A lamp driver keeps what it is sent as a picture: give it its own picture again."""
    if _tell(lambda: d.get(0x00, len(sent))) == sent:
        _tell(lambda: d.put(0x00, *was[:9]))


def _is_sen0501(d):
    """A port expander (PCF8574) may sit here, and any byte written to it switches its outputs. It gives the same one or two bytes for ever, so look first without writing."""
    for _ in range(3):                                           # three times: an input of the expander may change while we look
        if len(set(d.xfer(read=6))) < 3:
            return False
    return d.get(0x02, 2) == b"\x33\x43" and d.get(0x00, 2) in (b"\x01\xF4", b"\x01\xF5")


def _is_lps22(d):
    who = d.u8(0x0F)                                             # a BH1750 in bright light may say the same, but then to every question
    return who in (0xB1, 0xB3) and d.u8(0x12) != who


def _is_hdc(d):
    time.sleep(0.025)                                            # an earlier question may have made it measure
    return (d.u16(0xFF), d.u16(0xFE)) in ((0x1050, 0x5449), (0x1000, 0x5449), (0x8305, 0x5959))


def _is_sht2x(d):
    time.sleep(0.02)                                             # the earlier questions may have reset it
    s = Sht2x.__new__(Sht2x)                                     # ask, but start no thread
    s.d = d
    return -40 < s.ask()["temperature"] < 85


def is_urm(d, addr):
    """0x11: product 1 = URM09. 0x12: product 2 = URM13. Only reads. Ask this before the BMM150, which is woken by a write."""
    r = d.get(0x00, 3)
    kind = {1: "urm09", 2: "urm13"}.get(r[1])
    return kind if r[0] == addr and r[2] not in (0, 0xFF) else None


def is_srf(d, light=False):
    """0x70-0x77. First without a register number: a bus switch (TCA9548) repeats its setting, and writing the 0 would change it.
    light: the SRF08 has a light sensor where the others say 0x80, so it can't be known for certain."""
    r = d.xfer(read=4)
    if len(set(r)) == 1 and r[0]:
        return False
    return 0 < d.u8(0x00) < 0x40 and (light or d.u8(0x01) == 0x80)       # one by one: a MaxBotix has no registers, and 384 cm in two bytes looks just the same


def is_matrix(d):
    """0x30-0x33. A question without effect for this sensor: "all distances, please". It would write into another chip. So only when a bare read
    gives the FF that means "I have nothing to say": clocks and lamp drivers, which live there too, show their registers."""
    if set(d.xfer(read=8)) != {0xFF}:
        return False
    m = MatrixLidar.__new__(MatrixLidar)
    m.d = d
    return len(m.ask(2)) in (32, 128)


def _somebody_at(bus, addr):
    """Does a chip answer there? Reading one byte changes nothing."""
    try:
        d = _open_i2c(bus, addr)
    except OSError:
        return False
    try:
        return len(d.xfer(read=1)) == 1
    except OSError:
        return False
    finally:
        d.close()


def _memory_at(bus, addr):
    """Somebody answers there who is no sensor that we know."""
    if not _somebody_at(bus, addr):
        return False
    d = _open_i2c(bus, addr)
    try:
        return not _tell(lambda: identify(d, addr))
    finally:
        d.close()


I2C_ADDRS = [0x01, 0x02, 0x03, *range(0x0A, 0x16), 0x18, 0x19, 0x1C, 0x1D, 0x1E, 0x20, 0x22, 0x23, *range(0x28, 0x2D), *range(0x30, 0x34), 0x36, 0x38,
             0x39, 0x3C, 0x3D, *range(0x40, 0x50), *range(0x52, 0x5E), 0x62, *range(0x64, 0x6C), *range(0x70, 0x78)]


def _buses():
    """The numbers of the buses where sensors can be."""
    if os.uname().machine.startswith(("x86", "i686")) and I2cOpen is I2c:
        return                           # never poke around on a PC's internal buses
    for path in sorted(glob.glob("/sys/class/i2c-adapter/i2c-*"), key=lambda p: int(p.rsplit("-", 1)[1])):
        bus = int(path.rsplit("-", 1)[1])
        if re.search(r"hdmi|ddc|aux|edid", _read(path + "/name"), re.I):
            continue
        yield bus


def scan_i2c():
    return [x for bus in _buses() for x in scan_bus(bus)]


# ---- a multiplexer (TCA9548A) has eight sockets for sensors with equal addresses
def _is_mux(d):
    """It has one register and no name: it keeps the byte it was sent. The others that may sit at 0x70 to 0x77 take a single byte below 16 as the number of a register and change nothing."""
    with _one_socket(d):
        was = d.xfer(read=1)
        for v in (1, 2, 8):
            d.xfer(bytes([v]))
            got = d.xfer(read=1)[0]
            if got != v:
                if got & 7 == v & 7 and v != 8 or v == 8 and got & 7 == 0:         # a kind with four sockets, which works in another way: as it was
                    d.xfer(was)
                return False
        d.xfer(b"\0")                                            # all sockets off
        return d.xfer(read=1) == b"\0"


_mux_lock = threading.RLock()


@contextlib.contextmanager
def _one_socket(mux):
    """Never two at the same time, also when the app looks for sensors while a program runs."""
    with _mux_lock:
        fd = getattr(mux, "fd", None)
        if fd is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fd is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)


class MuxI2c(I2c):
    """A device behind a multiplexer. The bus number says where: 1401 = bus 1, multiplexer 0x70, socket 3 (thousands: address - 0x6F, hundreds: socket + 1)."""

    def __init__(self, bus, addr):
        self.addr, self.where, self.socket = addr, f"{bus}:0x{addr:02x}", bytes([1 << bus // 100 % 10 - 1])
        self.mux = I2cOpen(bus % 100, 0x6F + bus // 1000)
        try:
            self.d = I2cOpen(bus % 100, addr)
        except OSError:
            self.mux.close()
            raise

    def xfer(self, write=b"", read=0):
        with _one_socket(self.mux):
            self.d.addr = self.addr                              # a motion sensor with a compass inside changes it
            self.mux.xfer(self.socket)                           # it opens after the stop, so this can't be one transfer with the rest
            try:
                return self.d.xfer(write, read)
            finally:
                self.mux.xfer(b"\0")                             # or an equal sensor in another socket would hear the next question, too

    def close(self):
        self.mux.close(), self.d.close()


def _open_i2c(bus, addr):
    return (MuxI2c if bus >= 100 else I2cOpen)(bus, addr)


def _mux_at(bus, addr):
    try:
        d = _open_i2c(bus, addr)
    except OSError:
        return False
    try:
        return _is_mux(d)
    except OSError:
        return False
    finally:
        d.close()


def scan_bus(bus):
    """Everything on this bus, also in the sockets of a multiplexer."""
    linux = {a for a in range(0x70, 0x78) if os.path.exists(f"/sys/bus/i2c/devices/{bus}-{a:04x}/driver")}      # Linux drives these: their sockets are buses of their own
    muxes = [a for a in range(0x70, 0x78) if a not in linux and _mux_at(bus, a)]          # first: the other questions would open sockets
    found, taken = _scan(bus, linux | set(muxes), bool(muxes))
    for addr in muxes:
        for socket in range(8):
            here = (addr - 0x6F) * 1000 + (socket + 1) * 100 + bus
            skip = taken | {a for a in range(0x70, 0x78) if a not in taken and _mux_at(here, a)}     # what answers outside would answer here, too; a second multiplexer is left alone
            found += [{**x, "label": f"{x['label']} (socket {socket})"} for x in _scan(here, skip)[0]]
    return found


def _alone(d):
    """While this device is asked, no program may have a socket of the multiplexer open: a sensor in there would answer, too."""
    ask = d.xfer

    def xfer(write=b"", read=0):
        with _one_socket(d):
            return ask(write, read)
    d.xfer = xfer
    return d


def _scan(bus, skip, muxed=False):
    """([what is known], the addresses where something answers)"""
    found, taken = [], set(skip)
    for addr in I2C_ADDRS:
        if addr in skip:
            continue
        try:
            d = _alone(_open_i2c(bus, addr)) if muxed else _open_i2c(bus, addr)
        except OSError:
            break
        try:
            if addr not in (0x20, 0x22, 0x58, 0x59, 0x62, *range(0x40, 0x46), *range(0x70, 0x78)):       # these say no to an empty question, or identify() asks it itself
                d.xfer(read=1)
                taken.add(addr)
            memory = 0x30 <= addr <= 0x33 and _memory_at(bus, 0x50 + (addr & 7))         # some memory chips at 0x50 take orders here, too
            kind = None if memory and addr == 0x32 else identify(d, addr)
            if not kind and 0x30 <= addr <= 0x33 and not memory and is_matrix(d):
                kind = "matrix"
        except OSError:
            kind = "bno08x" if addr in (0x4A, 0x4B) and _tell(lambda: _is_bno08x(d)) else None           # silent while it has nothing to say
        finally:
            d.close()
        if kind:
            taken.add(addr)
            found.append({"bus": bus, "addr": addr, "kind": kind, "label": DRIVERS[kind].label})
    if any(x["kind"] == "lsm9ds1" for x in found):               # its compass answers at an address of its own, like a LIS3MDL
        found = [x for x in found if x["kind"] != "lis3mdl"]
    return found, taken


_devices, _dev_lock = {}, threading.RLock()


def device(kind, bus, addr):
    """On I2C, or at a serial port: then bus is its path and addr the speed."""
    key = (kind, bus, addr)
    if key in _devices:                                          # without the lock: another sensor may be starting, and some need almost 2 s
        return _devices[key]
    with _dev_lock:
        if key not in _devices:
            try:
                d = PLUGS[kind](bus, addr) if isinstance(bus, str) else _open_i2c(bus, addr)
                try:
                    _devices[key] = DRIVERS[kind](d)
                except BaseException:                            # the brake tries again and again: don't leave the bus open each time
                    d.close()
                    raise
            except OSError as e:
                raise BlockError(f"The {DRIVERS[kind].label} doesn't answer ({e.strerror}). Check its wires.") from None
        return _devices[key]


def _device_of(source):
    """The device behind "i2c:1:0x68:mpu" or "plug:husky:9600:/dev/...\""""
    if source.startswith("plug:"):
        _tag, kind, baud, path = source.split(":", 3)
        return device(kind, path, int(baud))
    _tag, bus, addr, kind = source.split(":")[:4]
    return device(kind, int(bus), int(addr, 16))


_named = {}                          # "own:s1" -> "i2c:1:0x74:sen0590"


def _named_source(source):
    """Where the sensor is that the user picked by its name. Every other source stays as it is."""
    kind = _own_sensor(source)["kind"] if source.startswith("own:") else ""
    if kind not in NAMED:
        return source
    if source in _named:
        return _named[source]
    with _dev_lock:
        if source not in _named:
            _named[source] = _find_named(kind)
        return _named[source]


def _find_named(kind):
    """Asks for a clear answer first, then takes a chip that nobody knows. Also in the sockets of a multiplexer."""
    places = []
    for bus in _buses():
        muxes = [a for a in range(0x70, 0x78) if _mux_at(bus, a)]
        outside = {a for a in NAMED[kind] if _somebody_at(bus, a)} if muxes else set()
        places += [(bus, a, bool(muxes)) for a in NAMED[kind] if a not in muxes]
        places += [((m - 0x6F) * 1000 + n * 100 + bus, a, False) for m in muxes for n in range(1, 9) for a in NAMED[kind] if a not in muxes and a not in outside]      # what answers outside would answer here, too
    for sure in (True, False) if kind == "matrix" else (False,):
        for bus, addr, muxed in places:
            if not _somebody_at(bus, addr):
                continue
            d = _alone(_open_i2c(bus, addr)) if muxed else _open_i2c(bus, addr)
            try:
                if _fits(d, addr, kind, sure):
                    return f"i2c:{bus}:0x{addr:02x}:{kind}"
            except OSError:
                pass
            finally:
                d.close()
    raise BlockError(f"The {DRIVERS[kind].label} doesn't answer. Check its wires.")


def _fits(d, addr, kind, sure):
    who = identify(d, addr)                                      # never something that says it is another chip
    if kind == "srf08":                                          # its light sensor may make it look like an SRF02 or, at 0x73, like the ozone sensor
        return who in (None, "srf", "sen0321") and is_srf(d, True)
    if kind == "matrix":
        return who is None and (is_matrix(d) if sure else set(d.xfer(read=8)) == {0xFF})
    return who in (None, kind)


# --------------------------------------------------------------------------
# ROS 2 (optional)
# --------------------------------------------------------------------------
class Ros:
    """Topics. Uses ROS 2 when installed; otherwise blocks in the same program can still share topics."""

    TYPES = {"number": "std_msgs/msg/Float32", "text": "std_msgs/msg/String", "yes/no": "std_msgs/msg/Bool"}

    def __init__(self):
        self.node = None
        self.tried = False
        self.lock = threading.RLock()
        self.latest, self.subs, self.pubs = {}, {}, {}
        self.stamped = None
        self.topic = "/cmd_vel"              # the profile of the robot can name another one
        self.heard, self.looked, self.alone = False, 0.0, None       # does a driver listen there?

    def start(self):
        with self.lock:
            if self.tried:
                return self.node
            self.tried = True
            try:
                import rclpy
                from rclpy.executors import SingleThreadedExecutor
                try:
                    from rclpy.signals import SignalHandlerOptions
                    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)     # we stop the wheels first
                except ImportError:
                    rclpy.init(args=[])
                self.node = rclpy.create_node("blocks_program")
                ex = SingleThreadedExecutor()
                ex.add_node(self.node)
                threading.Thread(target=self._spin, args=(ex,), daemon=True).start()
                time.sleep(0.6)          # let it discover the other nodes
            except Exception:                                    # noqa: BLE001
                self.node = None
            return self.node

    def _spin(self, ex):
        while not stopping.is_set():
            try:
                ex.spin_once(timeout_sec=0.1)
            except Exception:                                    # noqa: BLE001
                return

    def topics(self):
        if not self.start():
            return {}
        return {n: t[0] for n, t in self.node.get_topic_names_and_types() if t}

    def subscribe(self, topic):
        with self.lock:
            if topic in self.subs or not self.start():
                return
            typ = self.topics().get(topic)
            if not typ:
                return
            from rclpy.qos import qos_profile_sensor_data
            from rosidl_runtime_py.utilities import get_message
            self.subs[topic] = self.node.create_subscription(
                get_message(typ), topic, lambda m: self.latest.__setitem__(topic, (time.monotonic(), m)), qos_profile_sensor_data)

    def message(self, topic, wait_s=2.0, max_age=3.0):
        self.subscribe(topic)
        end = time.monotonic() + (wait_s if topic not in self.latest else 0)
        while topic not in self.latest and time.monotonic() < end and not stopping.is_set():
            if topic not in self.subs:
                self.subscribe(topic)
                if not self.node:
                    break
            time.sleep(0.02)
        t, m = self.latest.get(topic, (0, None))
        return m if m is not None and time.monotonic() - t < max_age else None

    def publish(self, topic, typ, value):
        typ = self.TYPES.get(typ, typ)
        if not self.start():
            self.latest[topic] = (time.monotonic(), value)
            return
        from rosidl_runtime_py.utilities import get_message
        cls = get_message(typ)
        with self.lock:
            if topic not in self.pubs:
                self.pubs[topic] = self.node.create_publisher(cls, topic, 10)
                time.sleep(0.3)
        m = cls()
        if hasattr(m, "data"):
            kind = type(m.data)
            m.data = text(value) if kind is str else bool(num(value)) if kind is bool else kind(num(value))
        self.pubs[topic].publish(m)

    def wait_for_driver(self, seconds):
        """A program that starts with the robot can be quicker than the robot's driver: wait here, before anything is timed."""
        end_, told = time.monotonic() + seconds, False
        while not self.node.get_subscriptions_info_by_topic(self.topic) and time.monotonic() < end_:
            if not told:
                told = True
                note(f"Waiting for the robot's driver on {self.topic}.")
            wait(0.5)

    def drive_topics(self):
        """The topics on which somebody waits for drive commands."""
        return [name for name, types in sorted(self.node.get_topic_names_and_types())
                if any(t.endswith(("/Twist", "/TwistStamped")) for t in types) and self.node.get_subscriptions_info_by_topic(name)]

    def twist(self, lin, ang):
        if not self.start():
            return
        from geometry_msgs.msg import Twist, TwistStamped
        with self.lock:
            now = time.monotonic()
            if self.stamped is None or now - self.looked > 0.5:
                listeners, self.looked = self.node.get_subscriptions_info_by_topic(self.topic), now
                self.heard = bool(listeners)
                if listeners and self.stamped is None:           # newer robots want the version with a time stamp
                    self.stamped = any(x.topic_type.endswith("/TwistStamped") for x in listeners)
            if self.heard or not (lin or ang):
                self.alone = None
            elif self.alone is None:
                self.alone = now
            elif now - self.alone > 4:                           # a driver that starts later must not make the robot jump off
                raise BlockError(f"Nothing listens for drive commands on {self.topic}. Start the robot's driver first (Tools, Packages).")
            if self.stamped is None:
                return                                           # nobody listens yet: Robot.loop calls again in 50 ms
            kind = TwistStamped if self.stamped else Twist
            key = f"{self.topic} {kind.__name__}"
            if key not in self.pubs:
                self.pubs[key] = self.node.create_publisher(kind, self.topic, 10)
        m = kind()
        t = m
        if self.stamped:
            m.header.stamp = self.node.get_clock().now().to_msg()
            t = m.twist
        t.linear.x, t.angular.z = float(lin), float(ang)
        self.pubs[key].publish(m)


ros = Ros()


def _field(msg, path):
    for part in [p for p in str(path or "").split(".") if p]:
        msg = msg[int(part)] if part.isdigit() else getattr(msg, part)
    if isinstance(msg, float) and not math.isfinite(msg):
        return None
    return msg


def topic_value(topic, field="data"):
    m = ros.message(topic)
    if m is None:
        x = None
    elif isinstance(m, (int, float, str, bool)):
        x = m
    else:
        try:
            x = _field(m, field)
        except (AttributeError, IndexError):
            raise BlockError(f"Messages on {topic} have no value called “{field}”.") from None
    show_live(f"{topic} {field}" if field != "data" else topic, x, "")
    return x


def topic_send(topic, typ, value):
    topic = "/" + re.sub(r"[^\w/]+", "_", text(topic)).strip("/")
    ros.publish(topic, typ, value)
    show_live(topic, value, "sent")


def topic_fields(typ):
    """Flat list of the simple values inside a message type: [("linear.x", "number"), ...]"""
    from rosidl_runtime_py.utilities import get_message
    out = []

    def walk(cls, prefix, depth):
        for name, t in cls.get_fields_and_field_types().items():
            if len(out) > 60 or name in ("stamp", "header") or "covariance" in name:
                continue
            m = re.fullmatch(r"([\w/]+)\[(\d+)\]", t) or re.fullmatch(r"sequence<([\w/]+)(?:, *\d+)?>", t)
            base, idx = (m[1], ".0") if m else (t, "")
            if "/" in base:
                if depth < 3:
                    pkg, short = base.split("/")[0], base.split("/")[-1]
                    walk(get_message(f"{pkg}/msg/{short}"), f"{prefix}{name}{idx}.", depth + 1)
            else:
                kind = "yes/no" if base == "boolean" else "text" if base.startswith(("string", "wstring")) else "number"
                out.append([f"{prefix}{name}{idx}", kind])
    walk(get_message(typ), "", 0)
    return out


# --------------------------------------------------------------------------
# Serial devices: Arduino-style "name:value" lines, GPS, laser scanners
# --------------------------------------------------------------------------
@contextlib.contextmanager
def _tty():
    """termios has an error of its own when a device is pulled out: make it the usual one."""
    try:
        yield
    except termios.error as e:
        raise OSError(*e.args) from None


@_tty()
def _flush(fd):
    termios.tcflush(fd, termios.TCIOFLUSH)


def open_serial(path, baud=115200):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        with _tty():
            a = termios.tcgetattr(fd)
            a[0] = a[1] = a[3] = 0
            a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            a[4] = a[5] = termios.B9600
            a[6][termios.VMIN], a[6][termios.VTIME] = 0, 0
            termios.tcsetattr(fd, termios.TCSANOW, a)
        set_baud(fd, baud)
        _flush(fd)
    except BaseException:
        os.close(fd)
        raise
    return fd


@_tty()
def set_baud(fd, baud):
    """Also speeds that termios has no name for, like the 256000 of a radar (Linux: struct termios2, BOTHER)."""
    speed = getattr(termios, f"B{baud}", None)
    if speed is not None:
        a = termios.tcgetattr(fd)
        a[4] = a[5] = speed
        return termios.tcsetattr(fd, termios.TCSANOW, a)
    try:
        a = bytearray(fcntl.ioctl(fd, 0x802C542A, bytes(44)))
        struct.pack_into("=I", a, 8, struct.unpack_from("=I", a, 8)[0] & ~0x100F100F | 0x1000)
        struct.pack_into("=II", a, 36, baud, baud)
        fcntl.ioctl(fd, 0x402C542B, bytes(a))
        real = struct.unpack_from("=I", fcntl.ioctl(fd, 0x802C542A, bytes(44)), 40)[0]       # what the adapter really does
    except OSError:
        real = 0
    if abs(real - baud) > baud * 0.03:
        raise BlockError(f"This port can't run at {baud} baud.")


def parse_line(line):
    """'temp: 21.5, hum=40' -> {"temp": 21.5, "hum": 40.0}; a bare number is called "value"."""
    out = {}
    for m in re.finditer(r"([A-Za-z_]\w*)\s*[:=]\s*(-?\d+(?:\.\d+)?)", line):
        out[m[1]] = float(m[2])
    if not out and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", line):
        out["value"] = float(line)
    return out


def parse_nmea(line):
    if not line.startswith("$") or "*" not in line:
        return {}
    body, _, chk = line[1:].partition("*")
    c = 0
    for ch in body:
        c ^= ord(ch)
    if f"{c:02X}" != chk.strip()[:2].upper():
        return {}
    f = body.split(",")

    def deg(x, hemi):
        head = len(x.split(".")[0]) - 2
        d = int(x[:head]) + float(x[head:]) / 60
        return -d if hemi in "SW" else d
    try:
        if f[0][2:] == "GGA" and f[2]:
            return {"latitude": deg(f[2], f[3]), "longitude": deg(f[4], f[5]), "satellites": int(f[7] or 0), "altitude": float(f[9] or 0)}
        if f[0][2:] == "RMC":
            return {"latitude": deg(f[3], f[4]), "longitude": deg(f[5], f[6]), "gps_speed": float(f[7] or 0) * 1.852} if f[2] == "A" else {"nofix": 1}
        if f[0][2:] in ("GGA", "GSV", "GSA", "GLL", "VTG"):
            return {"nofix": 1}
    except (ValueError, IndexError):
        pass
    return {}


class SerialLines:
    """Keeps the newest values a serial device reports."""

    def __init__(self, path, baud=115200):
        self.path, self.values, self.last_line, self.buf = path, {}, "", b""
        try:
            self.fd = open_serial(path, baud)
        except OSError as e:
            raise BlockError(f"Can't open {os.path.basename(path)}: {e.strerror}. Is it plugged in, or used by another program?") from None
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while not stopping.is_set():
            try:
                data = _hear(self.fd)
            except OSError:
                return
            if data is None:
                return
            self.feed(data)

    def feed(self, data):
        self.buf = (self.buf + data)[-8192:]
        while b"\n" in self.buf:
            raw, self.buf = self.buf.split(b"\n", 1)
            line = raw.decode(errors="replace").strip()
            if line:
                self.last_line = line
                now = time.monotonic()
                for k, x in {**parse_line(line), **parse_nmea(line)}.items():
                    self.values[k] = (x, now)

    def get(self, name, wait_s=2.5):
        end = time.monotonic() + wait_s
        while name not in self.values and time.monotonic() < end and not stopping.is_set():
            time.sleep(0.02)
        x, t = self.values.get(name, (None, 0))
        return x if time.monotonic() - t < 5 else None

    def send(self, line):
        os.write(self.fd, (line + "\n").encode())


_serial = {}


def serial_port(path):
    if path in _serial:
        return _serial[path]
    with _dev_lock:
        if path in ("auto", "", None):
            path = next((s["path"] for s in inventory()["serial"] if s["kind"] in ("values", "serial")), None)
            if not path:
                raise BlockError("No Arduino or other USB device that sends values was found. Plug it into the robot's USB port.")
        if path not in _serial:
            info = next((s for s in inventory()["serial"] if s["path"] == path), {})
            model, baud = info.get("model"), info.get("baud") or 115200
            _serial[path] = AirSerial(path, 9600, info.get("measures")) if info.get("kind") == "air" else SerialLines(path, baud) if info.get("kind") != "tof" else \
                AskedSerial(path, baud, model) if model in ASKED else FfSerial(path, baud) if model else TfSerial(path, baud)
        return _serial[path]


def serial_value(path, name):
    x = _fake.get(name, 50) if SIM else serial_port(path).get(text(name))
    show_live(text(name), x, "")
    return x


def serial_send(path, x):
    if SIM:
        emit("log", text=f"to USB device: {text(x)}", level="msg")
    else:
        serial_port(path).send(text(x))


class TfSerial(SerialLines):
    """TF-Luna or TFmini on a USB adapter."""

    def feed(self, data):
        got, self.buf = tf_frames((self.buf + data)[-512:])
        got = [x for x in got if x is not False]                 # dazzled: as if it said nothing
        if got:
            self.values["distance"] = got[-1], time.monotonic()

    PATIENCE = 0.5

    def get(self, name, wait_s=2.5):
        x = super().get(name, wait_s)
        return x if time.monotonic() - self.values.get(name, (None, 0))[1] < self.PATIENCE else None


def ff_frames(buf):
    """A02YYUW, A01NYUB: FF, mm (2 bytes), sum -> [cm or False], rest. What the sensor says when nothing is there is not documented: False."""
    out, i = [], 0
    while i + 4 <= len(buf):
        mm = buf[i + 1] << 8 | buf[i + 2]
        if buf[i] == 0xFF and (sum(buf[i:i + 3]) & 255) == buf[i + 3] and (mm <= 7600 or mm >= 0xFFFD):
            out.append(mm / 10 if 30 <= mm <= 7600 else False)
            i += 4
        else:
            i += 1
    return out, buf[i:]


class FfSerial(TfSerial):
    """Waterproof ultrasonic sensors"""
    PATIENCE = 1.0

    def feed(self, data):
        got, self.buf = ff_frames((self.buf + data)[-512:])
        got = [x for x in got if x is not False]
        if got:
            self.values["distance"] = got[-1], time.monotonic()


def _crc16(data):
    c = 0xFFFF
    for x in data:
        c ^= x
        for _ in range(8):
            c = c >> 1 ^ 0xA001 if c & 1 else c >> 1
    return c.to_bytes(2, "little")


def _modbus(slave, reg):
    q = bytes([slave, 3, reg >> 8, reg & 255, 0, 1])
    return q + _crc16(q)


def _word(r):
    """A Modbus answer with one number, or None"""
    return r[3] << 8 | r[4] if len(r) == 7 and r[1:3] == b"\x03\x02" and _crc16(r[:5]) == r[5:] else None


def _us100(a):
    mm = int.from_bytes(a[0], "big")
    return mm / 10 if len(a[0]) == 2 and 20 <= mm <= 4600 else False


def _urm37(a):
    r = a[0]
    cm = int.from_bytes(r[1:3], "big")
    return float(cm) if len(r) == 4 and r[0] == 0x22 and sum(r[:3]) & 255 == r[3] and 0 < cm <= 800 else False      # FFFF: it could not measure


def _urm07(a):
    r = a[0]
    cm = int.from_bytes(r[5:7], "big")
    return float(cm) if len(r) == 8 and r[:2] == b"\x55\xAA" and r[4] == 2 and sum(r[:7]) & 255 == r[7] and 0 < cm <= 800 else False


def _sen0492(a):
    st, mm, again = (_word(r) for r in a)
    if None in (st, mm) or st != again:
        return False
    return {0: mm / 10 if 0 < mm <= 4100 else False, 2: None, 3: 0.0, 4: None}.get(st, False)     # 2, 4: nothing there. 3: too close. Others: it failed


# Distance sensors on a serial port that wait for a question. kind -> (name, baud, questions, length of each answer, answers -> cm, None: nothing in range, False: no measurement)
ASKED = {"urm37": ("URM37 ultrasonic sensor", 9600, (b"\x22\0\0\x22",), 4, _urm37), "us100": ("US-100 ultrasonic sensor", 9600, (b"\x55",), 2, _us100),
         "urm07": ("URM07 ultrasonic sensor", 19200, (b"\x55\xAA\x11\0\x02\x12",), 8, _urm07),
         "sen0492": ("SEN0492 laser distance sensor", 115200, (_modbus(0x50, 0x35), _modbus(0x50, 0x34), _modbus(0x50, 0x35)), 7, _sen0492)}


def ask_serial(fd, kind, seconds=0.2):
    _label, _baud, questions, n, decode = ASKED[kind]
    answers = []
    for q in questions:
        _flush(fd)
        os.write(fd, q)
        r, until = b"", time.monotonic() + seconds
        while len(r) < n and (left := until - time.monotonic()) > 0:
            data = _hear(fd, left)
            if data is None:
                raise OSError(5, "unplugged")
            r += data
        answers.append(r)
        if len(r) != n:
            break
    return decode(answers) if len(answers) == len(questions) else False


class AskedSerial(TfSerial):
    PATIENCE = 0.8

    def __init__(self, path, baud, kind):
        self.kind = kind
        super().__init__(path, baud)

    def loop(self):
        try:
            while not stopping.wait(0.06):
                x = ask_serial(self.fd, self.kind)
                if x is not False:
                    self.values["distance"] = x, time.monotonic()
        except OSError:                                          # unplugged
            pass


# ---- dust sensors talk by themselves. CO2 sensors and DFRobot's gas boards wait for a question, both for the same one
CO2_ASK = b"\xFF\x01\x86\0\0\0\0\0\x79"                          # never 0x78, 0x87 or 0x88 on a cable: an MH-Z19 would reset or spoil its calibration


def pms_frames(buf):
    """Frames of a Plantower PMSx003 or SEN0177 -> ([PM2.5 in ug/m3, ...], the rest)."""
    out = []
    while (i := buf.find(b"BM")) >= 0 and len(buf) >= i + 4:
        buf = buf[i:]
        n = buf[2] << 8 | buf[3]
        if n not in (20, 28, 36):
            buf = buf[2:]
            continue
        if len(buf) < n + 4:
            break
        for size in {n + 4, 32}:                                 # the papers of the SEN0177 say 20, and 32 bytes
            if len(buf) >= size and sum(buf[:size - 2]) == buf[size - 2] << 8 | buf[size - 1]:
                f = struct.unpack(">6H", buf[4:16])
                out.append(f[4] if f[1] / 2 <= f[4] <= f[1] else f[1])       # out in the air; the SEN0177 has something else there
                buf = buf[size:]
                break
        else:
            if n == 20 and len(buf) < 32:
                break
            buf = buf[2:]
    return out, buf[-64:]


def air_answer(r, known=None):
    """9 bytes from an MH-Z19 or a gas board: {quantity: value}, or None.
    known: what was found when we looked, so that a strong leak is not taken for CO2, nor a low CO2 value for a gas."""
    if len(r) < 9 or r[0] != 0xFF:
        return None
    raw, co2 = r[2] << 8 | r[3], r[1] == 0x86 and -sum(r[1:8]) & 255 == r[8]
    if _gas_sum(r) == r[8] and r[4] in GASES and r[5] <= 2 and known != "co2" and (known or not co2 or raw < 380):       # even the air outside has more CO2 than that
        return gas_values(r)
    return {"co2": raw} if co2 and raw and known in (None, "co2") else None


def air_frames(buf, known=None):
    out, i = [], 0
    while i + 9 <= len(buf):
        v = air_answer(buf[i:i + 9], known)
        if v:
            out.append(v)
        i += 9 if v else 1
    return out, buf[i:]


class AirSerial(SerialLines):
    """Dust, CO2 and gas sensors on a USB adapter. known: the quantity that was found there."""

    def __init__(self, path, baud=9600, known=None):
        self.known = known
        super().__init__(path, baud)
        if known != "dust":                                      # that one talks by itself
            threading.Thread(target=self.asking, daemon=True).start()

    def asking(self):
        while True:
            try:
                os.write(self.fd, CO2_ASK)
            except BlockingIOError:
                pass
            except OSError:
                return
            if stopping.wait(1):
                return

    def feed(self, data):
        buf = self.buf + data
        dust, rest = pms_frames(buf) if self.known in (None, "dust") else ([], b"")
        got, rest2 = air_frames(buf, self.known) if not dust and self.known != "dust" else ([], b"")
        self.buf = (rest2 if got else rest if dust else buf)[-128:]
        for v in [{"dust": x} for x in dust] + got:
            self.values.update({k: (x, time.monotonic()) for k, x in v.items()})


def _air_by_its_words(buf, baud):
    if baud == 9600:
        if pms_frames(buf)[0]:
            return {"kind": "air", "baud": 9600, "measures": "dust"}
        got = air_frames(buf)[0]
        if len(got) >= 2:
            return {"kind": "air", "baud": 9600, "measures": next(iter(got[-1]))}
    return None


def _ask_air(fd):
    """Asks a silent port whether it is a CO2 sensor or a gas board."""
    set_baud(fd, 9600)
    for _ in range(2):
        _flush(fd)
        os.write(fd, CO2_ASK)
        buf, until = b"", time.monotonic() + 0.3
        while (left := until - time.monotonic()) > 0:
            buf += _hear(fd, left) or b""
        got = air_frames(buf)[0]
        if got:
            return {"kind": "air", "baud": 9600, "measures": next(iter(got[-1]))}
    return None


# ---- other laser scanners: they send by themselves, so listening is enough to know them
def _crc_table():
    for c in range(256):
        for _ in range(8):
            c = (c << 1 ^ (0x4D if c & 0x80 else 0)) & 0xFF
        yield c


_CRC = bytes(_crc_table())


def _crc8_4d(data):
    c = 0
    for b in data:
        c = _CRC[c ^ b]
    return c


def _ld_frames(buf):
    out, i = [], 0
    while (i := buf.find(b"\x54\x2C", i)) >= 0 and i + 47 <= len(buf):
        ok = _crc8_4d(buf[i:i + 46]) == buf[i + 46]
        if ok:
            out.append(buf[i:i + 47])
        i += 47 if ok else 1
    return out, (buf[i:] if i >= 0 else buf[-1:])


def ld_rate(frames):
    """Points per second, which tells the models apart: 4500 LD06/LD19, 5000 STL-19P, 4000 LD14P, 2300 LD08/LD14."""
    r = sorted(v * 1100 / ((b - a) % 36000 or 1) for v, a, b in (struct.unpack_from("<2H36xH", f, 2) for f in frames))
    return r[len(r) // 2] if r else 0


def parse_ld(buf, tri=False):
    """LDROBOT -> [(degrees counter-clockwise from the front, cm, 0 = no echo)], rest. tri: LD08, LD14 and LD14P, whose laser sits beside the lens."""
    frames, rest = _ld_frames(buf)
    raw, out = [], []
    for f in frames:
        a, b = struct.unpack_from("<H", f, 4)[0], struct.unpack_from("<H", f, 42)[0]
        step = (b - a) % 36000 / 11
        raw += [(-(a + step * k) / 100, *struct.unpack_from("<HB", f, 6 + 3 * k)) for k in range(12)]
    for i, (deg, d, q) in enumerate(raw):
        if not d:
            pass
        elif tri:
            x, y = d + 5.9, d * 0.11923 - 20.14
            deg, d = deg + math.degrees(math.atan(y / x)), math.hypot(x, y)
        elif d < 5000 and (q < 15 or q < 220 and 0 < i < len(raw) - 1 and all(abs(raw[j][1] - d) > 0.03 * d for j in (i - 1, i + 1))):
            d = 0                                                # a weak or lonely echo from near is noise
        out.append((deg % 360, d / 10))
    return out, rest


def _yd_packets(buf):
    """YDLIDAR -> [(first angle, step, size of a sample, samples)], rest. The models differ in that size: the checksum tells it."""
    out, i = [], 0
    while (i := buf.find(b"\xAA\x55", i)) >= 0 and i + 10 <= len(buf):
        n, a, b, cs = buf[i + 3], *struct.unpack_from("<3H", buf, i + 4)
        if not 0 < n <= 80 or not a & 1 or not b & 1:
            i += 1
            continue
        head, size, maybe = 0x55AA ^ (n << 8 | buf[i + 2]) ^ a ^ b, 0, 0
        for w in (2, 3, 4):
            end = i + 10 + n * w
            if end > len(buf):
                return out, buf[i:]                              # not all here yet
            c = head
            for k in range(i + 10, end, w):
                c ^= buf[k] if w == 3 else buf[k] | buf[k + 1] << 8 if w == 4 else 0
                c ^= buf[k + w - 2] | buf[k + w - 1] << 8
            if c == cs:                                          # equal samples can fit a wrong size, too: the next packet must follow
                maybe = maybe or w
                if buf[end:end + 1] in (b"", b"\xAA"):
                    size = w
                    break
        size = size or maybe
        if size and n > 1:                                       # a single sample only marks the zero line
            a, b = (a >> 1) / 64, (b >> 1) / 64
            out.append((a, (b - a) % 360 / (n - 1), size, buf[i + 10:i + 10 + n * size]))
        i += 10 + n * size if size else 1
    return out, (buf[i:] if i >= 0 else buf[-1:])


def parse_ydlidar(buf, tri=True):
    """tri: X2, X3, X4, G2, whose laser sits beside the lens. Not the Tmini and the COIN-D4."""
    out = []
    packets, rest = _yd_packets(buf)
    for a, step, size, data in packets:
        for k in range(len(data) // size):
            p = k * size + size - 2
            mm = (data[p] | data[p + 1] << 8) >> 2               # the lowest 2 bits are flags
            out.append((-(a + step * k + (math.degrees(math.atan(21.8 * (155.3 - mm) / (155.3 * mm))) if tri and mm else 0)) % 360, mm / 10))
    return out, rest


def parse_lds01(buf):
    """HLS-LFCD2, the LDS-01 of a TurtleBot3."""
    out, i = [], 0
    while (i := buf.find(b"\xFA", i)) >= 0 and i + 42 <= len(buf):
        f = buf[i:i + 42]
        if not 0xA0 <= f[1] <= 0xDB or not f[40] == f[41] == 0xFF - (sum(f[:40]) & 0xFF):
            i += 1
            continue
        for k in range(6):
            out.append((359 - (f[1] - 0xA0) * 6 - k, (f[6 + 6 * k] | f[7 + 6 * k] << 8) / 10))
        i += 42
    return out, (buf[i:] if i >= 0 else b"")


# kind -> (name, parser, commands that start it, command that stops it)
SCANNERS = {"ld": ("LDROBOT laser scanner", parse_ld, (), None), "ld08": ("LD08/LD14 laser scanner", lambda b: parse_ld(b, True), (), None),
            "lds01": ("LDS-01 laser scanner", parse_lds01, (), None),
            "ydlidar": ("YDLIDAR laser scanner", parse_ydlidar, (b"\xA5\x00", b"\xA5\x65", b"\xA5\x60"), b"\xA5\x65"),
            "tmini": ("YDLIDAR Tmini laser scanner", lambda b: parse_ydlidar(b, False), (b"\xA5\x00", b"\xA5\x65", b"\xA5\x60"), b"\xA5\x65"),
            "coin": ("COIN-D4 laser scanner", lambda b: parse_ydlidar(b, False), (b"\xAA\x55\xF0\x0F",), b"\xAA\x55\xF5\x0A")}


class Scanner:
    """What every laser scanner keeps: points {degrees: (cm, when)}, stamp (when it spoke last), since (when it began to, after a silence)."""

    def __init__(self):
        self.points, self.buf, self.stamp, self.since = {}, b"", 0, 0

    def spoke(self):
        now = time.monotonic()
        if now - self.stamp > 0.8:
            self.since = now
        self.stamp = now

    def scan(self):
        """The last whole turn. It stays until the scanner counts as silent: points that fade away first would look like a free way."""
        last = self.stamp
        return {a: d for a, (d, t) in list(self.points.items()) if last - t < 0.8} if time.monotonic() - last < 1 else {}

    def answered(self):
        """When it last knew what is all around. The first part of a turn after a silence is no answer yet."""
        return self.stamp if self.stamp - self.since > 0.2 else min(self.stamp, self.since - 2)


class UsbLidar(Scanner):
    """Every scanner but the RPLIDAR. The same from outside: points, stamp, scan()."""

    def __init__(self, path, kind, baud):
        self.fd = open_serial(path, baud)
        _name, self.parse, self.go, self.halt = SCANNERS[kind]
        super().__init__()
        threading.Thread(target=self.loop, daemon=True).start()

    def begin(self, dtr):
        """Turns the motor on. Those without a command turn by themselves."""
        if self.go:
            fcntl.ioctl(self.fd, 0x5416 if dtr else 0x5417, struct.pack("I", 2))
            for cmd in self.go:
                os.write(self.fd, cmd)
                time.sleep(0.03)

    def loop(self):
        dtr, tried = True, time.monotonic()
        try:
            self.begin(dtr)
            while not stopping.is_set():
                data = _hear(self.fd)
                if data is None:
                    return
                self.feed(data)
                if self.go and time.monotonic() - max(self.stamp, tried) > 4:     # X4 Pro, G2 and Tmini want DTR the other way
                    dtr, tried = not dtr, time.monotonic()
                    self.begin(dtr)
            if self.halt:
                os.write(self.fd, self.halt)
                fcntl.ioctl(self.fd, 0x5417 if dtr else 0x5416, struct.pack("I", 2))
        except OSError:                                          # unplugged
            pass

    def feed(self, data):
        got, self.buf = self.parse(self.buf + data)
        now = time.monotonic()
        for deg, cm in got:
            if cm:
                self.points[int(deg) % 360] = (cm, now)
        if got:                                                  # also when nothing is in reach: it works
            self.spoke()

# ---- mmWave radars that find people
def parse_ld24xx(buf):
    """HLK-LD2410, LD2412 and LD2420: frames F4 F3 F2 F1, length, data, F8 F7 F6 F5 -> (values, rest)"""
    values = {}
    while True:
        i = buf.find(b"\xF4\xF3\xF2\xF1")
        if i < 0:
            return values, buf[-3:]
        buf = buf[i:]
        if len(buf) < 6:
            return values, buf
        size = 6 + int.from_bytes(buf[4:6], "little") + 4
        if size > 80:                                            # not a real beginning
            buf = buf[1:]
        elif len(buf) < size:
            return values, buf
        elif buf[size - 4:size] == b"\xF8\xF7\xF6\xF5":
            values = _ld24xx(buf[6:size - 4]) or values
            buf = buf[size:]
        else:
            buf = buf[1:]


def _ld24xx(d):
    if len(d) >= 11 and d[0] in (1, 2) and d[1] == 0xAA and d[-2] == 0x55:
        state, moving, _e, still = struct.unpack_from("<BHBH", d, 2)
        if state > 3:                                            # 4 to 6: busy finding its own settings
            return {}
        short = len(d) == 11 or len(d) >= 40                     # LD2412: it does not send the distance on its own
        far = 0 if short else struct.unpack_from("<H", d, 9)[0]
        return {"kind": "ld2412" if short else "ld2410", "here": state > 0, "distance": (far or (moving if state & 1 else still) or None) if state else None}
    if len(d) == 35 and d[0] < 2:
        cm = struct.unpack_from("<H", d, 1)[0]
        return {"kind": "ld2420", "here": bool(d[0]), "distance": cm if d[0] and cm else None}
    return {}


def parse_ld2450(buf):
    """HLK-LD2450 and RD-03D: up to three people with their place"""
    values = {}
    while True:
        i = buf.find(b"\xAA\xFF\x03\x00")
        if i < 0:
            return values, buf[-3:]
        buf = buf[i:]
        if len(buf) < 30:
            return values, buf
        if buf[28:30] != b"\x55\xCC":
            buf = buf[1:]
            continue
        people = []
        for k in range(4, 28, 8):
            x, y, speed = (a & 0x7FFF if a & 0x8000 else -a for a in struct.unpack_from("<3H", buf, k))      # the top bit says plus
            if x or y:                                           # x: right of the sensor, speed: going away
                people.append((math.hypot(x, y) / 10, math.degrees(math.atan2(-x, y)), float(-speed)))
        values = {"kind": "ld2450", "here": bool(people), "people": people}
        buf = buf[30:]


def parse_radar_text(buf):
    """DFRobot SEN0395 and C4001, and the LD2420 in its text mode"""
    values, lines = {}, buf.split(b"\n")
    for raw in lines[:-1]:
        s = raw.decode(errors="replace").strip()
        s = s[max(0, s.find("$")):]
        f = [a.strip() for a in s.split("*")[0].split(",")]
        try:
            if f[0] in ("$JYBSS", "$DFHPD") and f[1] in ("0", "1"):
                values.update(kind="sen0395" if f[0] == "$JYBSS" else "c4001", here=f[1] == "1")
            elif f[0] == "$DFDMD":
                n = int(f[1])
                values.update(kind="c4001", here=n > 0, distance=float(f[3]) * 100 if n else None, speed=None)
                if n:
                    values["speed"] = -float(f[4]) * 100         # positive comes closer
            elif s in ("ON", "OFF"):
                values.update(kind="ld2420text", here=s == "ON", **({"distance": None} if s == "OFF" else {}))
            elif re.fullmatch(r"Range \d+", s) and values.get("here", True):
                values.update(kind="ld2420text", distance=float(s[6:]) or None)
        except (ValueError, IndexError):
            pass
    return values, lines[-1][-200:]


def r60(control, command, data=b"\x0F"):
    """A question for a radar of the 53 59 family. Commands from 0x80 only ask."""
    f = bytes([0x53, 0x59, control, command, len(data) >> 8, len(data) & 255]) + data
    return f + bytes([sum(f) & 255, 0x54, 0x43])


R60_ASK = [r60(0x80, 0x81), r60(0x80, 0x84), r60(0x81, 0x82), r60(0x85, 0x82)]       # here, distance, breath, heart


def parse_r60(buf):
    """DFRobot C1001, Seeed MR24HPC1 and MR60BHA1: 53 59, control, command, length, data, sum, 54 43 -> (values, rest)"""
    v = {}
    while (i := buf.find(b"\x53\x59")) >= 0:
        buf = buf[i:]
        if len(buf) < 9:
            return v, buf
        n = buf[4] << 8 | buf[5]
        if n > 64 or n == 0:
            buf = buf[2:]
        elif len(buf) < n + 9:
            return v, buf
        elif sum(buf[:n + 6]) & 255 != buf[n + 6] or buf[n + 7:n + 9] != b"\x54\x43":
            buf = buf[2:]
        else:
            what, d, buf = (buf[2], buf[3] & 0x7F), buf[6:n + 6], buf[n + 9:]
            v["kind"] = "r60"
            if what == (0x80, 1) and d[0] < 2:
                v["here"] = d[0] == 1
                if not d[0]:
                    v.update(distance=None, breath=None, heart=None)
            elif what == (0x80, 4) and n == 2:
                v["distance"] = float(d[0] << 8 | d[1]) or None
            elif what in ((0x81, 2), (0x85, 2)):
                v["breath" if what[0] == 0x81 else "heart"] = d[0] if 0 < d[0] < 255 else None
    return v, buf[-1:]


def parse_mr60(buf):
    """Seeed MR60BHA2: 01, id, length, type (2 bytes each, big end first), check, data, check -> (values, rest)"""
    def check(b):
        x = 0xFF
        for c in b:
            x ^= c
        return x
    v = {}
    while (i := buf.find(b"\x01")) >= 0:
        buf = buf[i:]
        if len(buf) < 8:
            return v, buf
        n, typ = struct.unpack(">2H", buf[3:7])
        if n > 512 or check(buf[:7]) != buf[7]:
            buf = buf[1:]
        elif len(buf) < n + 9:
            return v, buf
        elif check(buf[8:n + 8]) != buf[n + 8]:
            buf = buf[1:]
        else:
            d, buf = buf[8:n + 8], buf[n + 9:]
            if typ in (0x0A14, 0x0A15) and n >= 4:
                x = struct.unpack("<f", d[:4])[0]
                v.update({"kind": "mr60", "breath" if typ == 0x0A14 else "heart": x if 0 < x < 250 else None})
            elif typ == 0x0A16 and n >= 8:
                seen, x = struct.unpack("<If", d[:8])
                v.update(kind="mr60", distance=x if seen and 0 < x < 1000 else None)
            elif typ == 0x0F09 and n:
                v.update(kind="mr60", here=any(d[:2]))
            elif typ == 0x0A04 and n >= 4:
                v.update(kind="mr60", moving=d[0] > 0)           # sees no one who sits still: only for firmware without 0F09
    return v, b""


def parse_ld2451(buf):
    """HLK-LD2451, a radar for cars: F4 F3 F2 F1, length, (how many, alarm, 5 bytes each), F8 F7 F6 F5 -> (values, rest)"""
    v = {}
    while (i := buf.find(b"\xF4\xF3\xF2\xF1")) >= 0:
        buf = buf[i:]
        if len(buf) < 10:
            return v, buf
        n = buf[4] | buf[5] << 8
        d = buf[6:n + 6]
        if n > 52:
            buf = buf[1:]
        elif len(buf) < n + 10:
            return v, buf
        elif buf[n + 6:n + 10] != b"\xF8\xF7\xF6\xF5" or n and (n < 2 or n != 2 + 5 * d[0]):
            buf = buf[1:]
        else:
            got = [(d[k + 1] * 100.0, float(0x80 - d[k]), round(d[k + 3] / 0.036 * (1 if d[k + 2] == 1 else -1), 1)) for k in range(2, n, 5)]
            v, buf = {"kind": "ld2451", "here": bool(got), "people": got}, buf[n + 10:]
    return v, buf[-3:]


def parse_ld2460(buf):
    """HLK-LD2460: F4 F3 F2 F1 04, length of the whole frame, x and y in 0.1 m for each person, F8 F7 F6 F5 -> (values, rest)"""
    v = {}
    while (i := buf.find(b"\xF4\xF3\xF2\xF1\x04")) >= 0:
        buf = buf[i:]
        if len(buf) < 11:
            return v, buf
        n = buf[5] | buf[6] << 8
        if n > 31 or (n - 11) % 4 or n < 11:
            buf = buf[1:]
        elif len(buf) < n:
            return v, buf
        elif buf[n - 4:n] != b"\xF8\xF7\xF6\xF5":
            buf = buf[1:]
        else:
            xy = struct.iter_unpack("<2h", buf[7:n - 4])
            got = [(math.hypot(x, y) * 10, math.degrees(math.atan2(-x, y)), None) for x, y in xy]
            v, buf = {"kind": "ld2460", "here": bool(got), "people": got}, buf[n:]
    return v, buf[-4:]


# kind -> (name, parser, what it knows about people besides that they are there)
RADARS = {"ld2410": ("LD2410 radar", parse_ld24xx, ("person_dist",)), "ld2412": ("LD2412 radar", parse_ld24xx, ("person_dist",)), "ld2420": ("LD2420 radar", parse_ld24xx, ("person_dist",)),
          "ld2450": ("LD2450 radar", parse_ld2450, ("person_dist", "person_dir", "person_speed")), "sen0395": ("SEN0395 radar", parse_radar_text, ()),
          "c4001": ("C4001 radar", parse_radar_text, ("person_dist", "person_speed")), "ld2420text": ("LD2420 radar", parse_radar_text, ("person_dist",)),
          "r60": ("C1001/MR24HPC1 radar", parse_r60, ("person_dist", "breath", "heart")), "mr60": ("MR60BHA2 radar", parse_mr60, ("person_dist", "breath", "heart")),
          "ld2451": ("LD2451 car radar", parse_ld2451, ("person_dist", "person_dir", "person_speed")), "ld2460": ("LD2460 radar", parse_ld2460, ("person_dist", "person_dir"))}


class Radar:
    """Keeps what a radar said last."""

    def __init__(self, path, kind, baud):
        self.parse = RADARS[kind][1]
        self.values, self.times, self.stamp, self.buf, self.began = {}, {}, 0, b"", time.monotonic()
        try:
            self.fd = open_serial(path, baud)
            if kind in ("sen0395", "c4001"):
                os.write(self.fd, b"sensorStart\r\n")            # harmless when it runs already
        except OSError as e:
            raise BlockError(f"Can't open the radar: {e.strerror}. Is it plugged in, or used by another program?") from None
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while not stopping.is_set():
            try:
                data = _hear(self.fd)
            except OSError:
                return
            if data is None:
                return
            self.feed(data)

    def feed(self, data):
        new, self.buf = self.parse(self.buf + data)
        if new:
            self.times.update(dict.fromkeys(new, time.monotonic()))
            self.values, self.stamp = {**self.values, **new}, time.monotonic()

    def heard(self, *names):
        """What it said, as soon as one of these is known. Silence is no answer."""
        while not any(n in self.values for n in names) and time.monotonic() - self.began < 5 and not stopping.wait(0.02):
            pass
        if stopping.is_set():
            raise StopProgram
        if not self.stamp or time.monotonic() - self.stamp > 5:
            raise BlockError("The radar sends nothing. Check its cable and power.")
        return self.values

    def value(self, q):
        """Breathing and heart rate. None: nobody is there, or it can't tell now."""
        v = self.heard(q)
        return v.get(q) if v.get("here", True) and time.monotonic() - self.times.get(q, -1e9) < 10 else None

    def people(self):
        """[(cm or None, degrees or None, speed or None)]"""
        v = self.heard("here", "moving")                         # "nobody" is only an answer once it has said so
        if "people" in v:
            return [(d, -a if _radar_side[0] else a, s) for d, a, s in v["people"]]
        return [(v.get("distance"), None, v.get("speed"))] if v.get("here", v.get("moving")) else []


class AskedRadar(Radar):
    """The C1001 answers questions: one after the other, five in a second."""

    def loop(self):
        k = 0
        try:
            while not stopping.is_set():
                os.write(self.fd, R60_ASK[k % len(R60_ASK)])
                k += 1
                until = time.monotonic() + 0.2
                while (left := until - time.monotonic()) > 0:
                    data = _hear(self.fd, left)
                    if data is None:
                        return
                    self.feed(data)
        except OSError:                                          # unplugged
            pass


_radars = {}
_radar_side = [False]                # is it mounted upside down?


def _radar_of(source):
    if source.startswith("i2c:"):                                # it has people(), too
        return _device_of(source)
    if source in _radars:
        return _radars[source]
    with _dev_lock:
        if source not in _radars:
            _tag, kind, baud, path = source.split(":", 3)
            _radars[source] = (AskedRadar if kind == "r60" else Radar)(path, kind, int(baud))
        return _radars[source]


def swap_radar():
    _radar_side[0] = True


def _hear(fd, seconds=0.2):
    """What comes in: b"" when nothing does. None: unplugged (then a port is "ready" for ever and has nothing to say)."""
    for _ in range(20):
        if not select.select([fd], [], [], seconds)[0]:
            return b""
        data = os.read(fd, 4096)
        if data:
            return data
        time.sleep(0.005)
    return None


def _listen(fd, baud, seconds):
    set_baud(fd, baud)
    _flush(fd)
    buf, until = b"", time.monotonic() + seconds
    while (left := until - time.monotonic()) > 0:
        buf += _hear(fd, left) or b""
    return buf


def _yd_model(fd):
    """The model number of a YDLIDAR, or None."""
    os.write(fd, b"\xA5\x90")
    buf, until = b"", time.monotonic() + 0.25
    while (left := until - time.monotonic()) > 0:
        buf += _hear(fd, left) or b""
        i = buf.find(b"\xA5\x5A\x14\x00\x00\x00\x04")
        if i >= 0 and len(buf) >= i + 27:
            return buf[i + 7]
    return None


def _yd_kind(model):
    return "tmini" if model in (23, 131, 140, 150, 151, 152) else "ydlidar"


def _which(fd, known):
    """Asks a scanner of the YDLIDAR family for its model."""
    if known.pop("ask", None):
        os.write(fd, b"\xA5\x65")                               # be quiet for a moment
        _listen(fd, known["baud"], 0.1)
        model = _yd_model(fd)
        known["model"] = "coin" if model is None and known["baud"] != 128000 else _yd_kind(model)
    return known


def who_waits(fd):
    """For sniff_serial(), only when the port is quiet: which of these sensors is it? Two good answers."""
    for kind, (_label, baud, _q, _n, _decode) in ASKED.items():
        set_baud(fd, baud)
        if all(ask_serial(fd, kind, 0.25) is not False for _ in range(2)):
            return {"kind": "tof", "model": kind, "baud": baud}
    set_baud(fd, 115200)                                         # a C1001 radar
    _flush(fd)
    os.write(fd, r60(0x80, 0x81))
    buf, until = b"", time.monotonic() + 0.4
    while (left := until - time.monotonic()) > 0:
        buf += _hear(fd, left) or b""
    if "here" in parse_r60(buf)[0]:                              # not only a frame: a port that repeats what it hears sends our question back
        return {"kind": "radar", "model": "r60", "baud": 115200}
    return None


def _known_by_its_words(buf, baud):
    """A laser scanner, radar, distance or dust sensor that talks by itself in this buffer, or None. Only with a good checksum or a clear pattern, and several times."""
    frames = _ld_frames(buf)[0]
    if len(frames) >= 3:
        return {"kind": "lidar", "model": "ld" if ld_rate(frames) > 4250 else "ld08", "baud": baud}
    if len(parse_lds01(buf)[0]) >= 12:
        return {"kind": "lidar", "model": "lds01", "baud": baud}
    sizes = sorted(p[2] for p in _yd_packets(buf)[0])
    if len(sizes) >= 3:                                          # 3 bytes: G2, Tmini or COIN-D4, sniff_serial() asks
        return {"kind": "lidar", "model": "ydlidar", "baud": baud, **({"ask": True} if sizes[len(sizes) // 2] > 2 else {})}
    for parse in (parse_ld24xx, parse_ld2450):
        v = parse(buf)[0]
        if v:
            return {"kind": "radar", "model": v["kind"], "baud": baud}
    if baud == 115200:
        for parse in (parse_r60, parse_ld2451, parse_ld2460, parse_mr60):
            v = parse(buf)[0]
            if len(v) > (2 if parse is parse_mr60 else 0):       # its frames begin with a common byte: two different ones have to fit
                return {"kind": "radar", "model": v["kind"], "baud": baud}
    if baud == 9600 and voice_frames(buf)[0]:
        return {"kind": "smart", "model": "voice", "baud": baud}
    if baud == 115200 and len(tf_frames(buf)[0]) >= 5:
        return {"kind": "tof", "baud": baud}
    ff = ff_frames(buf)[0] if baud == 9600 else []
    if sum(x is not False for x in ff) >= 3 and len(ff) * 4 >= len(buf) * 0.9 - 8:       # and next to nothing else
        return {"kind": "tof", "model": "a02", "baud": baud}
    if baud in (115200, 9600):
        v, lines = parse_radar_text(buf)[0], [x.strip() for x in buf.split(b"\n")[1:-1]]
        if v and (v["kind"] != "ld2420text" or len(lines) >= 5 and all(re.fullmatch(rb"ON|OFF|Range \d+", x) for x in lines) and any(x[:1] == b"R" for x in lines)):      # an Arduino may say ON, too
            return {"kind": "radar", "model": v["kind"], "baud": baud}
    return _air_by_its_words(buf, baud)


class RpLidar(Scanner):
    """Slamtec laser scanner, standard scan mode."""

    def __init__(self, path, baud=115200):
        self.fd = open_serial(path, baud)
        fcntl.ioctl(self.fd, 0x5417, struct.pack("I", 2))        # DTR low: motor on (A1)
        super().__init__()
        os.write(self.fd, b"\xA5\x25")
        time.sleep(0.1)
        _flush(self.fd)
        os.write(self.fd, b"\xA5\xF0\x02\x94\x02\xC1")           # motor speed (A2/A3)
        os.write(self.fd, b"\xA5\x20")
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        head = True
        try:
            while not stopping.is_set():
                data = _hear(self.fd)
                if data is None:
                    return
                self.buf += data
                if head:
                    i = self.buf.find(b"\xA5\x5A\x05\x00\x00\x40\x81")
                    if i < 0:
                        continue
                    self.buf, head = self.buf[i + 7:], False
                self.buf = self.parse(self.buf)
            os.write(self.fd, b"\xA5\x25")
        except OSError:                                          # unplugged
            pass

    def parse(self, buf):
        i = 0
        while i + 5 <= len(buf):
            a, b, c, d, e = buf[i:i + 5]
            if (a & 1) == (a >> 1 & 1) or not b & 1:              # lost sync: move one byte
                i += 1
                continue
            angle, dist = ((b >> 1) | (c << 7)) / 64, (d | e << 8) / 40     # degrees clockwise, cm
            if dist > 0:
                self.points[int(-angle) % 360] = (dist, time.monotonic())
            self.spoke()
            i += 5
        return buf[i:]

_lidar, _lidar_ready = {}, set()


def lidar_scan(source="auto"):
    """{degrees (0 front, 90 left): distance in cm}"""
    scan = _read_lidar(source)
    if _lidar_turned[0] and not SIM:                             # in practice it is mounted straight
        scan = {(a + _lidar_turned[0]) % 360: d for a, d in scan.items()}
    _view["laser"] = scan                                        # for the picture in the app
    return scan


_lidar_turned = [0]                  # degrees: how far to the left the front of the scanner looks


def turn_lidar(degrees):
    _lidar_turned[0] = int(num(degrees))


def _read_lidar(source):
    if SIM:
        return {a: min(world.ray(a), world.visitor_ray(a)) for a in range(0, 360, 3)}
    if source == "auto":
        source = next((s["id"] for s in inventory()["lidars"]), None)
        if not source:
            raise BlockError("No laser scanner (LiDAR) was found. Plug it into the robot's USB port.")
    if source.startswith("topic:"):
        m = ros.message(source[6:], max_age=1.0)
        if m is None:
            return {}
        return {int(math.degrees(m.angle_min + i * m.angle_increment)) % 360: r * 100
                for i, r in enumerate(m.ranges) if math.isfinite(r) and m.range_min <= r <= m.range_max}
    if source not in _lidar:
        with _dev_lock:
            if source not in _lidar:
                tag, baud, path = source.split(":", 2)
                _lidar[source] = RpLidar(path, int(baud)) if tag == "rplidar" else UsbLidar(path, tag, int(baud))
    laser = _lidar[source]
    if source not in _lidar_ready:
        end = time.monotonic() + 7                               # some only turn after UsbLidar tried the other motor signal, at 4 s
        while not laser.stamp and time.monotonic() < end and not stopping.wait(0.02):
            pass
        if laser.stamp:                                          # the first picture has to be a whole turn
            stopping.wait(0.25)
            _lidar_ready.add(source)
    return laser.scan()


LIDAR_DIRS = {"front": (0, 25), "left": (90, 30), "right": (270, 30), "back": (180, 30), "any side": (0, 180)}


def _lidar_near(direction, source="auto"):
    mid, half = LIDAR_DIRS[direction]
    return min((d for a, d in lidar_scan(source).items() if abs((a - mid + 180) % 360 - 180) <= half), default=None)


def lidar(direction, source="auto"):
    d = _lidar_near(direction, source)
    show_live(f"laser {direction}", d, "cm")
    return d


def lidar_freest():
    """Direction with the most space, in degrees (positive = left)."""
    s = lidar_scan()
    if not s:
        return 0
    best = max(range(-150, 151, 10), key=lambda a: min([d for b, d in s.items() if abs((b - a + 180) % 360 - 180) <= 15] or [300]) - abs(a) * 0.05)
    show_live("freest direction", best, "°")
    return best


# --------------------------------------------------------------------------
# "sense": one function for every kind of measurement, whatever sensor provides it
# --------------------------------------------------------------------------
QUANTITIES = {
    "distance": ("distance", "cm"), "temperature": ("temperature", "°C"), "humidity": ("humidity", "%"),
    "pressure": ("air pressure", "hPa"), "light": ("light", "lux"), "color": ("colour", ""),
    "tilt_fb": ("tilt forward/back", "°"), "tilt_lr": ("tilt left/right", "°"), "turn_rate": ("turning speed", "°/s"),
    "shake": ("shaking", "%"), "gforce": ("g-force", "g"), "grav_x": ("gravity on X", "g"), "grav_y": ("gravity on Y", "g"), "grav_z": ("gravity on Z", "g"),
    "magnet": ("magnetic field", "µT"), "mag_x": ("magnetic field on X", "µT"), "mag_y": ("magnetic field on Y", "µT"), "mag_z": ("magnetic field on Z", "µT"),
    "people": ("number of people", ""), "person_dist": ("distance of a person", "cm"), "person_dir": ("direction of a person", "°"), "person_speed": ("speed of a person", "cm/s"), "breath": ("breathing rate", "/min"), "heart": ("heart rate", "bpm"),
    "co2": ("CO2", "ppm"), "tvoc": ("bad air", "ppb"), "dust": ("dust", "µg/m³"), "voc_index": ("bad air index", ""), "o2": ("oxygen", "%"), "co": ("carbon monoxide", "ppm"), "o3": ("ozone", "ppb"), "no2": ("nitrogen dioxide", "ppm"), "nh3": ("ammonia", "ppm"),
    "h2s": ("hydrogen sulfide", "ppm"), "h2": ("hydrogen", "ppm"), "so2": ("sulfur dioxide", "ppm"), "cl2": ("chlorine", "ppm"), "hcl": ("hydrogen chloride", "ppm"), "hf": ("hydrogen fluoride", "ppm"), "ph3": ("phosphine", "ppm"),
    "hottest": ("hottest spot", "°C"), "moisture": ("soil moisture", "%"), "level": ("sensor level", "%"), "sound": ("loudness", "dB"), "gas": ("gas level", "%"), "uv": ("UV index", ""),
    "wind": ("wind speed", "m/s"), "angle": ("sensor angle", "°"), "ph": ("pH", ""), "tds": ("dissolved solids", "ppm"), "turbidity": ("cloudiness of water", "NTU"), "ec": ("conductivity", "mS/cm"),
    "water_o2": ("oxygen in water", "mg/L"), "orp": ("redox potential", "mV"), "water_press": ("water pressure", "kPa"), "heading": ("compass direction", "°"), "voltage": ("voltage", "V"), "current": ("current", "mA"),
    "voltage2": ("voltage of channel 2", "V"), "current2": ("current of channel 2", "mA"), "voltage3": ("voltage of channel 3", "V"), "current3": ("current of channel 3", "mA"),
    "latitude": ("latitude", ""), "longitude": ("longitude", ""), "gps_speed": ("GPS speed", "km/h"), "satellites": ("satellites", ""),
    "altitude": ("altitude", "m"), "battery": ("battery", "%"), "spo2": ("oxygen in blood", "%"), "weight": ("weight", "g"), "rain": ("rain", "mm"), "rain_hour": ("rain in the last hour", "mm"),
    "cpu_temp": ("computer temperature", "°C"), "cpu_load": ("computer load", "%"), "memory": ("memory used", "%"), "wifi": ("Wi-Fi signal", "%"),
}
PERSON = ("person_dist", "person_dir", "person_speed", "people")     # the first three in the order of _people()
# ROS message type -> what it measures
def _field_of(m):
    return {"mag_" + k: getattr(m.magnetic_field, k) * 1e6 for k in "xyz"}


TOPIC_SENSE = {
    "sensor_msgs/msg/Range": {"distance": lambda m: m.range * 100 if math.isfinite(m.range) else None},
    "sensor_msgs/msg/Temperature": {"temperature": lambda m: m.temperature},
    "sensor_msgs/msg/RelativeHumidity": {"humidity": lambda m: m.relative_humidity * 100},
    "sensor_msgs/msg/FluidPressure": {"pressure": lambda m: m.fluid_pressure / 100},
    "sensor_msgs/msg/Illuminance": {"light": lambda m: m.illuminance},
    "sensor_msgs/msg/BatteryState": {"voltage": lambda m: m.voltage, "battery": lambda m: m.percentage * 100},
    "sensor_msgs/msg/NavSatFix": {"latitude": lambda m: m.latitude, "longitude": lambda m: m.longitude, "altitude": lambda m: m.altitude},
    "sensor_msgs/msg/MagneticField": {k: (lambda m, k=k: _magnetic(_field_of(m), "")[k])
                                      for k in MAGNETIC},
    "sensor_msgs/msg/Imu": {k: (lambda m, k=k: _motion(m.linear_acceleration.x / 9.80665, m.linear_acceleration.y / 9.80665,
                                                       m.linear_acceleration.z / 9.80665, math.degrees(m.angular_velocity.z))[k])
                            for k in ("tilt_fb", "tilt_lr", "turn_rate", "shake", *GRAVITY)},
}
# names used by Arduino sketches -> what they measure
SERIAL_NAMES = {"distance": r"dist|sonar|ultra|range|^cm$", "temperature": r"temp|^t$|celsius", "humidity": r"hum|^h$|^rh$",
                "pressure": r"press|hpa|baro", "light": r"light|lux|ldr|bright", "voltage": r"volt|^v$|vbat", "current": r"amp|current|^ma$",
                "tilt_fb": r"pitch", "tilt_lr": r"roll", "heading": r"head|yaw|compass", "battery": r"^bat"}
_cache = {}


def _board_value(q):
    if WINDOWS:                                                  # /proc and /sys are Linux: pretend, like all of the practice robot
        return _sim_value(q)
    if q == "cpu_temp":
        temps = [num(_read(p)) / 1000 for p in glob.glob("/sys/class/thermal/thermal_zone*/temp")]
        return max(temps) if temps else None
    if q == "cpu_load":
        return min(100.0, os.getloadavg()[0] / (os.cpu_count() or 1) * 100)
    if q == "memory":
        m = dict(re.findall(r"^(\w+):\s+(\d+)", _read("/proc/meminfo"), re.M))
        return 100 - 100 * num(m.get("MemAvailable", 0)) / max(1, num(m.get("MemTotal", 1)))
    m = re.search(r"^\s*\w+: \d+\s+(\d+)", _read("/proc/net/wireless"), re.M)
    return min(100.0, num(m[1]) / 70 * 100) if m else None


SIM_USUAL = {"moisture": 60, "level": 50, "sound": 45, "gas": 5, "uv": 3, "wind": 2, "angle": 90, "ph": 7, "tds": 250, "turbidity": 100, "ec": 1.4, "water_o2": 8, "orp": 250, "water_press": 200,
             "voc_index": 100, "o2": 20.9, "co": 0, "o3": 20, "no2": 0, "nh3": 0, "h2s": 0, "h2": 0, "so2": 0, "cl2": 0, "hcl": 0, "hf": 0, "ph3": 0,
             "voltage2": 5, "current2": 200, "voltage3": 3.3, "current3": 100, "breath": 15, "heart": 70,
             "spo2": 98, "rain": 2.5, "rain_hour": 0.5}


def _sim_value(q):
    if q == "weight":
        return num(_fake.get(q, 100)) - _memory.get("empty scale", 0)
    if q in _fake:
        return _fake[q]
    t = time.monotonic() - START
    if q in SIM_USUAL:
        return SIM_USUAL[q]
    if q == "distance":
        return round(world.front(), 1)
    if q == "heading":
        return round((90 - math.degrees(world.th)) % 360, 1)
    if q == "turn_rate":
        return round(math.degrees(robot.now[1]), 1)
    if q == "color":
        return "red"
    if q in GRAVITY:
        v = _gravity()
        return round(math.hypot(*v) if q == "gforce" else v[GRAVITY.index(q) - 1], 3)
    if q in MAGNETIC:                                            # the field of the earth in Greece, and a magnet when one is pretended
        h = math.radians(_sim_value("heading"))
        v = 25 * math.cos(h) + (150 if _fake.get("a magnet") else 0), 25 * math.sin(h), -38
        return round(math.hypot(*v) if q == "magnet" else v[MAGNETIC.index(q) - 2], 1)
    base, swing = {"temperature": (24, 3), "humidity": (45, 5), "pressure": (1013, 2), "light": (300, 150), "voltage": (11.8, 0.3),
                   "current": (450, 80), "latitude": (40.2370, 0), "longitude": (23.2840, 0), "gps_speed": (0, 0), "satellites": (9, 0),
                   "altitude": (12, 1), "battery": (80, 2), "co2": (650, 150), "tvoc": (120, 60), "dust": (8, 4), "hottest": (31, 3), "cpu_temp": (45, 3), "cpu_load": (20, 10), "memory": (40, 2), "wifi": (75, 10)}.get(q, (0, 1))
    return round(base + swing * math.sin(t / 4), 2 if q != "latitude" and q != "longitude" else 6)


IIO = {"temperature": ("in_temp_input", 0.001), "humidity": ("in_humidityrelative_input", 0.001), "pressure": ("in_pressure_input", 10), "light": ("in_illuminance_input", 1)}      # files of the kernel, and what makes them our units


def _read_source(q, source):
    source = _named_source(source)
    kind, _, rest = source.partition(":")
    if kind in ("i2c", "plug"):
        d = _device_of(source)
        with d.lock:
            t, vals = _cache.get(source, (0, None))
            if time.monotonic() - t > 0.04:
                try:
                    vals = d.read() if d.awake else {"gforce": 0}
                    if vals.get("gforce") == 0:                  # its power dipped: it sleeps, and shows zero everywhere
                        d.wake()
                        vals = {}
                except OSError:                                  # a loose wire: no reading this time
                    vals = {}
                if "mag_x" in vals:
                    vals = _magnetic(vals, source)
                _cache[source] = (time.monotonic(), vals)
        return vals.get(q)
    if kind == "topic":
        typ = _cache.get(rest) or ros.topics().get(rest)
        if typ:
            _cache[rest] = typ
        m = ros.message(rest)
        if m is None or typ not in TOPIC_SENSE:
            return None
        return _magnetic(_field_of(m), source)[q] if typ.endswith("/MagneticField") else TOPIC_SENSE[typ][q](m)       # with what calibrating found
    if kind == "serial":
        path, _, name = rest.rpartition("#")
        return serial_port(path).get(name)
    if kind == "w1":
        raw = _read(f"/sys/bus/w1/devices/{rest}/temperature")
        if not raw:                                              # older kernels
            m = re.search(r"YES\s.*t=(-?\d+)", _read(f"/sys/bus/w1/devices/{rest}/w1_slave"), re.S)
            raw = m[1] if m else ""
        return num(raw) / 1000 if raw else None
    if kind == "lidar":
        return lidar("front", source.replace("lidar:", "", 1))
    if kind == "ultra":
        return _ultra_distance(source)
    if kind == "own":
        return _read_own(source)
    if kind == "radar":
        return _radar_of(source).value(q)
    if kind == "kernel":
        raw = _read(rest)                                        # empty when the sensor did not answer this time
        return num(raw) * IIO[q][1] if raw else None
    return None


def _chosen_front():
    p = profile() or {}
    front = p.get("front", "auto")
    return "ultra:{trig}:{echo}".format(**p["ultra"]) if front.startswith("ultra:") and p.get("ultra") else front


def front_source():
    """The sensor that looks ahead, as an id from sources.distance ("lidar:…" for a laser), or None when there is none.
    Everything that drives by distance asks here, so it can never watch one sensor and trust another."""
    inv, chosen = inventory(), _chosen_front()
    lasers, others = [s["id"] for s in inv["lidars"]], [s["id"] for s in inv["sources"].get("distance") or []]
    if chosen == "auto":
        return "lidar:" + lasers[0] if lasers else others[0] if others else None
    if chosen in lasers:
        return "lidar:" + chosen
    if chosen in others:
        return chosen
    raise BlockError("The front distance sensor you chose for this robot isn't connected. Plug it in, or choose another one on the Robot page.")


def sense(q, source="auto"):
    label, unit = QUANTITIES[q]
    if q in PERSON:
        p = _people(source, q)
        x = len(p) if q == "people" else p[0][PERSON.index(q)] if p else None
    elif q in ("cpu_temp", "cpu_load", "memory", "wifi"):
        x = _board_value(q)
    elif SIM:
        x = _sim_value(q)
    else:
        if source == "auto":
            options = inventory()["sources"].get(q)
            if not options:
                raise BlockError(f"No sensor for {label} is connected. Plug one in, or choose Runs on, Practice on the screen to try the program without it.")
            source = front_source() if q == "distance" and _chosen_front() != "auto" else options[0]["id"]
        x = _read_source(q, source)
    if isinstance(x, float) and not math.isfinite(x):            # ROS says "not measured" with NaN
        x = None
    if x is not None and q in ("tilt_fb", "tilt_lr"):
        x = _side_of(x - _level[q == "tilt_lr"])
    if isinstance(x, float):
        x = round(x, 6 if q in ("latitude", "longitude") else 2)
    show_live(label, x, unit)
    return x


# --------------------------------------------------------------------------
# Camera
# --------------------------------------------------------------------------
HUES = {"red": [((0, 110, 70), (9, 255, 255)), ((172, 110, 70), (180, 255, 255))], "orange": [((10, 130, 90), (20, 255, 255))],
        "yellow": [((21, 90, 90), (34, 255, 255))], "green": [((36, 70, 50), (86, 255, 255))], "blue": [((92, 90, 50), (130, 255, 255))],
        "purple": [((131, 60, 50), (165, 255, 255))]}


class Camera:
    def __init__(self, source):
        try:
            import cv2
        except ImportError:
            raise BlockError("Camera blocks need “python3-opencv” on the robot. Press “Install helpers” in the app.") from None
        self.cv2, self.frame, self.stamp, self.prev, self.marks = cv2, None, 0, None, []
        self.cap = cv2.VideoCapture(int(re.sub(r"\D", "", source) or 0))
        self.cap.set(3, 640), self.cap.set(4, 480)
        if not self.cap.isOpened():
            raise BlockError("The camera can't be opened. Is another program using it?")
        threading.Thread(target=self.loop, daemon=True).start()
        end = time.monotonic() + 5
        while self.frame is None and time.monotonic() < end and not stopping.is_set():
            time.sleep(0.03)
        if self.frame is None and not stopping.is_set():
            raise BlockError("The camera sends no picture. Unplug it and plug it in again.")

    def loop(self):
        last = 0
        while not stopping.is_set():
            ok, f = self.cap.read()
            if not ok:
                time.sleep(0.1)
                continue
            self.frame, self.stamp = f, time.monotonic()
            if self.stamp - last > 0.4 and not SERVICE:
                last = self.stamp
                small = self.cv2.resize(f, (320, 240))
                for x, y, w, h in self.marks:
                    self.cv2.rectangle(small, (int(x), int(y)), (int(x + w), int(y + h)), (0, 255, 255), 2)
                ok, jpg = self.cv2.imencode(".jpg", small, [1, 55])
                if ok:
                    emit("camera", jpg=base64.b64encode(jpg.tobytes()).decode())
        self.cap.release()

    def small(self):
        return self.cv2.resize(self.frame, (320, 240))

    def blob(self, color):
        import numpy as np
        cv2 = self.cv2
        hsv = cv2.cvtColor(cv2.GaussianBlur(self.small(), (5, 5), 0), cv2.COLOR_BGR2HSV)
        mask = sum(cv2.inRange(hsv, np.array(a), np.array(b)) for a, b in HUES[color])
        found = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
        best = max(found, key=cv2.contourArea, default=None)
        if best is None or cv2.contourArea(best) < 150:
            self.marks = []
            return None
        x, y, w, h = cv2.boundingRect(best)
        self.marks = [(x, y, w, h)]
        return (x + w / 2 - 160) / 1.6, min(100.0, cv2.contourArea(best) / 768)


_cams = {}


_cam_lock = threading.Lock()         # opening a camera takes seconds: don't hold up the other sensors


def camera(source="auto"):
    if source == "auto":
        source = next((c["id"] for c in inventory()["cameras"]), None)
        if source is None:
            raise BlockError("No camera was found. Plug one into the robot's USB port.")
    with _cam_lock:
        if source not in _cams:
            _cams[source] = Camera(source)
        c = _cams[source]
    if time.monotonic() - c.stamp > 1.5 and not stopping.is_set():
        raise BlockError("The camera stopped sending pictures. Check its cable.")
    return c


def see_color(color, what):
    """what: "seen" (yes/no), "position" (-100 left .. 100 right) or "size" (%)."""
    hit = world.ball(color) if SIM else camera().blob(color)
    show_live(f"sees {color}", bool(hit), "")
    if hit:
        show_live(f"{color} position", hit[0], ""), show_live(f"{color} size", hit[1], "%")
    if what == "seen":
        return bool(hit)
    return round(hit[0 if what == "position" else 1], 1) if hit else None


def see_motion():
    if SIM:
        x = bool(_fake.get("motion", int(time.monotonic() / 4) % 2))
    else:
        c = camera()
        g = c.cv2.GaussianBlur(c.cv2.cvtColor(c.small(), c.cv2.COLOR_BGR2GRAY), (15, 15), 0)
        prev, c.prev = c.prev, g
        x = prev is not None and float((c.cv2.absdiff(prev, g) > 18).mean()) > 0.012
    show_live("camera sees movement", x, "")
    return x


def see_faces():
    if SIM:
        n = int(_fake.get("faces", int(time.monotonic() / 5) % 2))
    else:
        c = camera()
        if not hasattr(c, "face"):
            dirs = [getattr(getattr(c.cv2, "data", None), "haarcascades", ""), "/usr/share/opencv4/haarcascades/", "/usr/share/opencv/haarcascades/"]
            path = next((p for p in (os.path.join(d, "haarcascade_frontalface_default.xml") for d in dirs if d) if os.path.exists(p)), None)
            if not path:
                raise BlockError("Finding faces needs “opencv-data” on the robot. Press “Install helpers” in the app.")
            c.face = c.cv2.CascadeClassifier(path)
        c.marks = list(c.face.detectMultiScale(c.cv2.cvtColor(c.small(), c.cv2.COLOR_BGR2GRAY), 1.2, 5, minSize=(28, 28)))
        n = len(c.marks)
    show_live("faces", n, "")
    return n


def read_qr():
    if SIM:
        x = str(_fake.get("qr", "")) or None
    else:
        c = camera()
        if not hasattr(c, "qr"):
            c.qr = c.cv2.QRCodeDetector()
        x = c.qr.detectAndDecode(c.frame)[0] or None
    show_live("QR code", x or "none", "")
    return x


def camera_brightness():
    x = _fake.get("brightness", 60) if SIM else float(camera().small().mean()) / 2.55
    show_live("camera brightness", x, "%")
    return round(num(x), 1)


def take_photo():
    if SIM:
        return say("📷 photo taken (practice)")
    c = camera()
    path = os.path.join(data_dir(), time.strftime("photo_%Y%m%d_%H%M%S.jpg"))
    c.cv2.imwrite(path, c.frame)
    say(f"photo saved: {path}")


# --------------------------------------------------------------------------
# Game controller (USB/Bluetooth, or the one on the app's screen)
# --------------------------------------------------------------------------
PAD_BUTTONS = {"A": 0, "B": 1, "X": 2, "Y": 3, "LB": 4, "RB": 5, "back": 6, "start": 7}
PAD_AXES = {"left stick ↕": (1, -1), "left stick ↔": (0, 1), "right stick ↕": (4, -1), "right stick ↔": (3, 1)}


PAD_CODES = {"A": 0x130, "B": 0x131, "X": 0x133, "Y": 0x134, "LB": 0x136, "RB": 0x137, "back": 0x13A, "start": 0x13B}


def _pad_layout(f):
    """Event number -> name. Pads number their sticks and buttons differently, so ask the driver."""
    buttons, axes = {i: n for n, i in PAD_BUTTONS.items()}, {i: (n, sign) for n, (i, sign) in PAD_AXES.items()}
    try:
        n_axes, ax, bt = bytearray(1), bytearray(64), bytearray(1024)
        fcntl.ioctl(f, 0x80016A11, n_axes), fcntl.ioctl(f, 0x80406A32, ax), fcntl.ioctl(f, 0x84006A34, bt)
        codes, ax = struct.unpack("512H", bytes(bt)), list(ax[:n_axes[0]])
        if 0 in ax and 1 in ax:
            ps = 0x132 in codes and 0x13C in codes and {2, 3, 4, 5} <= set(ax)   # PlayStation pad, generic driver: 3 and 4 are triggers
            if 0x130 in codes:
                want = dict(zip(PAD_CODES, (0x131, 0x132, 0x130, 0x133, 0x134, 0x135, 0x138, 0x139))) if ps else PAD_CODES
                buttons = {codes.index(c): n for n, c in want.items() if c in codes}
            rx, ry = (3, 4) if 3 in ax and 4 in ax and not ps else (2, 5)
            want = {"left stick ↔": (0, 1), "left stick ↕": (1, -1), "right stick ↔": (rx, 1), "right stick ↕": (ry, -1)}
            axes = {ax.index(c): (n, sign) for n, (c, sign) in want.items() if c in ax}
    except OSError:
        pass
    return buttons, axes


def _pad_loop(path):
    try:
        f = open(path, "rb", buffering=0)
    except OSError:
        return
    try:
        buttons, axes = _pad_layout(f)
        while not stopping.is_set():
            if not select.select([f], [], [], 0.2)[0]:
                continue
            ev = f.read(8)
            if not ev or len(ev) < 8:
                return
            _t, val, typ, n = struct.unpack("IhBB", ev)
            if typ & 1 and n in buttons:
                _pad["buttons"][buttons[n]] = val
            elif typ & 2 and n in axes:
                name, sign = axes[n]
                x = val / 327.67 * sign
                _pad["axes"][name] = 0 if abs(x) < 8 else round(x)
    except OSError:
        pass
    finally:                             # unplugged or out of range: let go of everything
        f.close()
        _pad["axes"].clear()
        _pad["buttons"].clear()


_pad_started = False


def _pad_watch():
    while not stopping.is_set():
        for p in sorted(glob.glob("/dev/input/js*"))[:1]:
            _pad_loop(p)
        stopping.wait(1)


def _pad_start():
    global _pad_started
    if not _pad_started:
        _pad_started = True
        threading.Thread(target=_pad_watch, daemon=True).start()


def pad_axis(name):
    _pad_start()
    x = _pad["axes"].get(name, 0)
    show_live(name, x, "")
    return x


def pad_button(name):
    _pad_start()
    return bool(_pad["buttons"].get(name))


# --------------------------------------------------------------------------
# Driving
# --------------------------------------------------------------------------
class _Cancelled(BaseException):
    """Ends a smart behaviour whose wheels were taken away by "stop driving"."""


_cancel, _goal_lock = [0], threading.RLock()


def _stale():
    mine = getattr(_here, "token", None)
    return mine is not None and mine != _cancel[0]


class Brake:
    """Watches what is in front and holds the robot back in time. It only ever takes forward speed away; it never moves the robot
    and never changes what the program asked for."""

    def __init__(self):
        self.cm, self.ready = 0.0, threading.Event()
        self.seen, self.heard, self.patience = (None, -1e9), -1e9, 1.0      # (distance, when), last living answer, how long to wait for one
        self.held, self.times = (-1e9, "", None), 0                         # last time it held the robot back: (when, why, distance)

    def allows(self, lin):
        """The forward speed that is safe now. Until the sensor answered for the first time that is none."""
        if lin <= 0 or not self.cm:
            return lin
        t, (d, when) = time.monotonic(), self.seen
        if t - self.heard > self.patience:
            why = "blind"
        elif d is not None and d < self.cm + lin * 100 * max(0.35, 0.2 + t - when):      # further ahead when the picture is old
            why = "near"
        else:
            return lin
        self.held, self.times = (t, why, d), self.times + 1
        return 0.0

    def watch(self):
        """Its own thread. It also does the talking, because printing can hang when the connection is gone: Robot.loop must not wait for that."""
        try:
            source = None if SIM else front_source()
        except BlockError as e:
            return report_error(e, str(e))
        except Exception as e:                                   # noqa: BLE001
            return report_error(e, f"I can't look for the front sensor: {e}")
        if not SIM and not source:                               # nothing that could look ahead
            self.cm = 0.0
            return self.ready.set()
        self.patience = 1.0 if SIM else max(1.0, _patience(source))
        on, said, moved, before = False, None, 0.0, time.monotonic()
        while not stopping.is_set():
            try:
                d, heard = _front_now(source), time.monotonic() if SIM else _answered(source)
                if heard > self.heard:
                    self.seen, self.heard = (d, heard), heard
            except Exception:                                    # noqa: BLE001   no answer: allows() counts the time
                pass
            self.ready.set()
            t, (when, why, d) = time.monotonic(), self.held
            if (t - when < 0.3) != on:
                on = not on
                emit("brake", on=on, d=round(d, 1) if on and why == "near" else None, why=why if on else "")
            if on:
                moved = 0.0
                if said != why:
                    said = why
                    note(f"I braked: something is {round(d)} cm in front of me." if why == "near" else
                         "The front sensor doesn't answer, so I don't drive forward. You can switch braking off under My robot.")
            elif robot.now != (0.0, 0.0):
                moved += t - before
                if moved > 0.5:                                  # it got away from there: the next stop is news again
                    said = None
            before = t
            stopping.wait(0.08)


brake = Brake()


def brake_before(cm):
    """Written by the app in front of run() for programs that drive without looking at the distance themselves."""
    brake.cm = max(0.0, float(num(cm)))


class Robot:
    """Wheels. Sends drive commands to a ROS robot and/or switches motor-driver pins directly."""

    def __init__(self):
        self.top_lin, self.top_ang = 0.4, 1.8       # m/s and rad/s at 100 %
        self.goal, self.now = (0.0, 0.0), (0.0, 0.0)
        self.motors, self.used, self.dist = None, False, 0.0
        self.kind, self.told_speed = "", False      # how the profile says it moves; a "top speed" block was used
        self.wires = threading.RLock()              # the motors can't be exchanged while they are being switched
        self.jogging, self.jog, self.direct = False, (0, 1, -1e9, -1e9), None       # wheel test: (motor, direction, pressed, last heard)
        self.at, self.due, self.mark = time.monotonic(), None, None                 # practice: see advance() and timed()

    def loop(self):
        last, sent_stop, n = time.monotonic(), False, 0
        if SIM:
            self.at = last
            tell_world()
        while not stopping.is_set():
            stopping.wait(0.05)
            t = time.monotonic()
            dt, last = min(0.2, t - last), t
            if SIM:
                with _goal_lock:
                    self.advance()
                n += 1
                tell_robot(pose=n % 2 == 0)
                continue
            lin, ang = self.goal
            self.now = lin, ang = (0.0, 0.0) if link_quiet(2) else (brake.allows(lin), ang)     # connection hiccup: stand still
            self.dist += abs(lin) * dt * 100
            with self.wires:
                self.direct = self.jogged() if self.jogging else None
                moving = lin or ang or any(self.direct or ())
                if self.used and (moving or not sent_stop):
                    try:
                        self.output(lin, ang)
                    except Exception as e:                       # noqa: BLE001
                        self.goal = (0.0, 0.0)
                        return report_error(e, str(e) if isinstance(e, BlockError) else f"The motors can't be controlled: {e}")
                    sent_stop = not moving

    def output(self, lin, ang):
        if self.motors:
            fwd, turn = lin / self.top_lin, ang / self.top_ang
            big = max(1.0, abs(fwd) + abs(turn))
            sides, direct = ((fwd - turn) / big, (fwd + turn) / big), None if stopping.is_set() else self.direct
            for (a, b, en), s in zip(self.motors, direct or sides):
                if not en and not stopping.is_set():             # no speed pin: pulse the direction pins instead
                    pins.pulse(a, max(0.0, s) * 0.01, 0.01), pins.pulse(b, max(0.0, -s) * 0.01, 0.01)
                    continue
                pins.write(a, s > 0), pins.write(b, s < 0)
                if en:
                    pins.pulse(en, abs(s) * 0.01, 0.01)
        else:
            ros.twist(lin, ang)

    def ready(self):
        if self.used or SIM:
            return
        begun = time.monotonic()
        if not self.motors and self.kind == "none":
            raise BlockError("You told me this robot has no wheels. Change it on the Robot page.")
        if not self.motors and not ros.start():
            raise BlockError("I don't know how to drive yet: tell me about the wheels on the Robot page, or add the block "
                             "“my robot's motors are on pins …”. A ROS robot needs ROS 2.")
        if SERVICE and not self.motors:
            ros.wait_for_driver(180)
        limits = _here.__dict__.get("limits") or []              # "for 20 seconds" begins when the robot can drive
        limits[:] = [x + time.monotonic() - begun for x in limits]
        with self.wires:
            for m in self.motors or []:                          # a wrong pin is reported before anything moves
                for p in m:
                    if p:
                        pins.write(p, False)
            self.used = True

    def rewire(self, motors):
        """The motors are on these pins from now on. Those that were used until now stop first."""
        with self.wires:
            if self.used and motors != self.motors and not SIM:
                with _goal_lock:
                    self.goal = (0.0, 0.0)
                self.output(0.0, 0.0)
                for p in {p for m in self.motors or [] for p in m if p}:
                    set_pin(p, False)                            # also ends its pulses
                self.used = False
            self.motors = motors

    # The wheel test: one wheel turns slowly while a button on the screen is held -----------------------
    def press(self, motor, way):
        t = time.monotonic()
        m, w, since, last = self.jog
        self.jog = (motor, way, since if (m, w) == (motor, way) and t - last < 0.35 else t, t)

    def jogged(self):
        """(left, right) from -1 to 1. Let go, silence, or 3 s of holding: off."""
        motor, way, since, last = self.jog
        t = time.monotonic()
        s = 0.0 if link_quiet(2) or t - last > 0.35 or t - since > 3 else 0.4 * way
        return (0.0, s) if motor else (s, 0.0)

    def end_jog(self):
        with self.wires:
            self.jogging, self.direct = False, None
            if self.used:
                for a, b, en in self.motors or []:
                    for p in (a, b) if not en else ():
                        set_pin(p, False)                        # also ends its pulses
                self.output(0.0, 0.0)

    # Practice: the pretend robot is moved to where it is now before its speed changes, so every move is exact ----
    def advance(self):
        """Needs _goal_lock."""
        t = time.monotonic()
        dt = min(0.2, max(0.0, (t if self.due is None else min(t, self.due)) - self.at))
        self.at = t
        (lin, ang), wanted = self.goal, self.goal[0]
        lin = brake.allows(lin)
        self.now = (lin, ang)
        if world.k_lin != 1 or world.k_ang != 1:                 # percent of what this pretend robot can really do
            lin, ang = lin / self.top_lin * 0.4 * world.k_lin, ang / self.top_ang * 1.8 * world.k_ang
        self.dist += world.step(lin, ang, dt)
        if world.bumped or self.now[0] != wanted:                # not where it was meant to be: timed() must not put it there
            self.mark = None

    def changing(self, mark=None):
        """Practice, with _goal_lock: something else moves the robot from here on."""
        self.advance()
        self.due, self.mark = None, mark

    def timed(self, seconds):
        """Practice: the move that set() just began ends after exactly this time, however busy the computer is."""
        with _goal_lock:
            mark = _here.mark
            if self.mark is not mark or _here.wheels != _cancel[0]:                 # another stack was quicker
                return None
            self.due = mark[0] + seconds
            return mark

    def arrive(self, mark, seconds):
        """Practice: the time is over. If nothing came between, the robot stands exactly where it should."""
        with _goal_lock:
            self.advance()
            if not mark or self.mark is not mark or getattr(_here, "wheels", None) != _cancel[0] or (world.k_lin, world.k_ang) != (1, 1):
                return
            (lin, ang), (_t, x, y, th, dist) = self.goal, mark
            cm, turn = lin * 100 * seconds, ang * seconds
            if cm and turn:
                return
            x, y, th = x + math.cos(th) * cm, y - math.sin(th) * cm, (th + turn) % (2 * math.pi)
            off = abs((world.th - th + math.pi) % (2 * math.pi) - math.pi)
            if (math.hypot(world.x - x, world.y - y) < max(6.0, abs(lin) * 30) and off < max(math.radians(9), abs(ang) * 0.3)
                    and not world._blocked(x, y)):
                world.x, world.y, world.th, self.dist = x, y, th, dist + abs(cm)
            self.goal = (0.0, 0.0)

    def set(self, lin, ang):
        self.ready()
        with _goal_lock:
            if _stale():
                raise _Cancelled
            if SIM:
                self.changing()
                self.mark = _here.mark = (self.at, world.x, world.y, world.th, self.dist)
            self.goal, _here.wheels = (float(lin), float(ang)), _cancel[0]
        _here.drove = bool(lin or ang)
        if _here.drove and getattr(_here, "since", None) is None:     # first move inside this "for"
            _here.since = _here.wheels - getattr(_here, "own", 0)
        show_live("driving", ("stopped" if not lin and not ang else "forward" if lin > 0 else "backward" if lin < 0
                              else "turning left" if ang > 0 else "turning right"), "")

    def stop(self):
        _here.drove = False
        with _goal_lock:
            if _stale():                                         # another stack took over the wheels
                return
            if SIM:
                self.changing()
            self.goal = (0.0, 0.0)
        if self.used or SIM:
            show_live("driving", "stopped", "")

    def release(self):
        """Stop at the end of a timed move, unless "stop driving" gave the wheels to another stack since."""
        with _goal_lock:
            if getattr(_here, "wheels", None) == _cancel[0]:
                self.stop()
            else:
                _here.drove = False


def tell_world():
    emit("world", w=world.W, h=world.H, r=world.R, id=world.id, name=world.name, start=world.start, boxes=world.boxes, balls=world.balls,
         zones=world.zones)


def tell_robot(pose=True):
    """Practice: where the robot is, and what it hit."""
    while world.hits:
        emit("log", text="Bump! The practice robot hit something.", level="warn")
        emit("bump", **world.hits.pop(0))
    if pose:
        with _goal_lock:
            x, y, th, d = world.x, world.y, world.th, world.front()
        emit("robot", x=round(x, 1), y=round(y, 1), th=round(th, 3), d=round(d, 1), s=round(time.monotonic() - _began[0], 2))


def _place(what):
    """The user moved something in the practice room."""
    with _goal_lock:
        robot.changing()
        world.place(*what)
    tell_world()


robot = Robot()
DIRS = {"forward": (1, 0), "backward": (-1, 0), "left": (0, 1), "right": (0, -1), "forward-left": (1, 0.5), "forward-right": (1, -0.5)}


def drive(direction, speed):
    s, (a, b) = limit(speed, 0, 100) / 100, DIRS[direction]
    robot.set(a * s * robot.top_lin, b * s * robot.top_ang)


def drive_for(direction, speed, seconds):
    drive(direction, speed)
    seconds = max(0.0, num(seconds))
    mark = robot.timed(seconds) if SIM else None
    try:
        wait(seconds)
        if SIM:
            robot.arrive(mark, seconds)
    finally:
        robot.release()


def drive_cm(direction, cm, speed):
    """Counts the time the way takes: exact in practice mode, and on a real robot as good as its measured top speed."""
    s, cm = max(10, limit(speed, 0, 100)), num(cm)
    if cm < 0:                                                   # "forward -5 cm" is 5 cm backward
        direction = "backward" if direction == "forward" else "forward"
    before, held = robot.dist, brake.times
    drive_for(direction, s, abs(cm) / (robot.top_lin * s))
    got = robot.dist - before
    if brake.times != held and got < abs(cm) - 1:
        note(f"I got {round(got)} of {round(abs(cm))} cm.")


def turn_deg(direction, degrees):
    """Turns with the motion sensor if there is one, otherwise by time."""
    degrees = num(degrees)
    if degrees < 0:
        direction, degrees = ("right" if direction == "left" else "left"), -degrees
    if SIM:
        return drive_for(direction, 45, math.radians(degrees) / (robot.top_ang * 0.45))
    source = next((s["id"] for s in inventory()["sources"].get("turn_rate", [])), None)
    drive(direction, 45)
    try:
        if source:
            done, last, end = 0.0, time.monotonic(), time.monotonic() + 3 + degrees / 20
            while done < degrees and time.monotonic() < end:
                wait(0.01)
                rate = _read_source("turn_rate", source)
                t = time.monotonic()                             # no reading: count by time, as without a sensor
                done, last = done + (math.degrees(robot.top_ang * 0.45) if rate is None else abs(num(rate))) * (t - last), t
        else:
            wait(math.radians(degrees) / (robot.top_ang * 0.45))
    finally:
        robot.release()


def stop_driving():
    with _goal_lock:
        if SIM:
            robot.changing()
        _here.own = getattr(_here, "own", 0) + 1
        _cancel[0] += 1                  # also ends smart driving started by another stack
        robot.goal = (0.0, 0.0)
    robot.stop()


def steer(forward, turn):
    robot.set(limit(forward, -100, 100) / 100 * robot.top_lin, -limit(turn, -100, 100) / 100 * robot.top_ang)


def motor_pins(l1, l2, le, r1, r2, re_):
    robot.rewire([tuple(int(num(p)) for p in m) for m in ((l1, l2, le), (r1, r2, re_))])


def top_speed(cm_s):
    robot.top_lin, robot.told_speed = max(0.02, num(cm_s) / 100), True


def wheel_test():
    """For “Set up my robot”: a wheel turns while its button is held ({"jog": [motor, direction]} again and again). Ends 2 minutes after the last press."""
    if not SIM and not robot.motors:
        raise BlockError("The wheel test is for motors on pins. Choose the pins first.")
    robot.ready()
    robot.jog, robot.jogging, begun = (0, 1, -1e9, -1e9), True, time.monotonic()
    try:
        while time.monotonic() - max(begun, robot.jog[3]) < 120:
            on = any(robot.jogged())
            show_live("wheel test", f"motor {robot.jog[0] + 1} on" if on else "off", "")
            wait(0.05)
    finally:
        robot.end_jog()


def doing_for(seconds):
    """for _ in doing_for(5): ...   also ends smart behaviours inside the loop when the time is over.
    "stop driving" in another stack ends the loop too, when this one is driving."""
    limits = _here.__dict__.setdefault("limits", [])
    limits.append(time.monotonic() + num(seconds))
    outer, ended = getattr(_here, "drove", False), False
    others = lambda: _cancel[0] - getattr(_here, "own", 0)       # noqa: E731   "stop driving" used by other stacks
    before, since = others(), getattr(_here, "since", None)
    _here.since = None
    _here.drove = _here.cancelled = False

    def taken():
        moved = _here.since is not None                          # only a stop after the first move in here counts
        return others() != (_here.since if moved else before) and (moved or getattr(_here, "cancelled", False))
    try:
        while time.monotonic() < limits[-1] and not ended:
            yield
            ended = taken()
            if not ended:
                wait(0.02)
                ended = taken()
        if getattr(_here, "drove", False):                       # "for 5 seconds drive forward" ends by stopping
            robot.release()
    finally:
        limits.pop()
        _here.since = _here.since if since is None else since
        _here.cancelled = ended                                  # ends a "for" around this one too
        _here.drove = outer and robot.goal != (0.0, 0.0)         # a "for" around this one still has to stop the wheels


def _behave(step, pause=0.05, at_end=None, wheels=True):
    """Smart behaviours go on until the program stops, the time is over, or "stop driving" is used."""
    mine = _cancel[0]
    if wheels:
        robot.ready()                                            # may wait for the driver: no clock runs yet
        _here.token = mine
    end = min(_here.__dict__.get("limits") or [math.inf])
    try:
        while (not wheels or _cancel[0] == mine) and time.monotonic() < end:
            step()
            wait(pause)
    except _Cancelled:
        pass
    finally:
        try:
            (at_end or robot.stop)()
        finally:
            if wheels:
                _here.token = None
                _here.cancelled = _cancel[0] != mine


def _patience(source):
    """After how many seconds without an answer a distance sensor counts as gone."""
    kind, _, rest = source.partition(":")
    if kind == "serial" and isinstance(port := _serial.get(rest.rpartition("#")[0]), TfSerial):
        return port.PATIENCE
    return {"serial": 1.5, "ultra": 0.5}.get(kind, 1.0)


def _answered(source):
    """When this distance sensor last answered (it was just asked). "Nothing in range" is an answer too."""
    source = _named_source(source)
    kind, _, rest = source.partition(":")
    if kind == "lidar":                                          # "no echo anywhere" is open space
        return ros.latest.get(rest[6:], (-1e9, None))[0] if rest.startswith("topic:") else _lidar[rest].answered()
    if kind == "topic":
        return ros.latest.get(rest, (-1e9, None))[0]
    if kind == "serial":
        path, _, name = rest.rpartition("#")
        return serial_port(path).values.get(name, (None, -1e9))[1]
    if kind == "ultra":                                          # one lost echo says nothing: ask up to three times
        while time.monotonic() - _ultra.get(source, -1e9) > 0.5 and _ultra_missed.get(source, 0) < 3 and not stopping.wait(0.061):
            _ultra_distance(source)
        return _ultra.get(source, -1e9)
    if kind == "own":
        return time.monotonic() if _own_ok.get(source) else -1e9
    if kind in ("i2c", "plug") and _cache.get(source, (0, None))[1] == {}:
        return -1e9
    if kind != "i2c":
        return time.monotonic()
    bus, addr, drv = rest.split(":")[:3]
    d = _devices.get((drv, int(bus), int(addr, 16)))
    return d.when if isinstance(d, Paced) else time.monotonic()  # those measure by themselves: when was that?


def _blind(source=None):
    """The distance sensor stopped answering (not the same as "nothing in range"): never drive on an old picture."""
    if SIM:
        return False
    source = source or front_source()
    if not source:
        return False
    if source.startswith("lidar:"):
        lidar_scan(source[6:])                                   # opens it when needed
    blind = time.monotonic() - _answered(source) > _patience(source)
    if blind:
        robot.stop()
        show_live("smart driving", "no reading from the sensor: waiting", "")
    return blind


def front_distance():
    source = None if SIM else front_source()
    if source and source.startswith("lidar:"):
        return lidar("front", source[6:])
    return sense("distance", source or "auto")


def _front_now(source):
    """The same for the brake: nothing is shown."""
    if SIM:
        x = _sim_value("distance")
    else:
        x = _lidar_near("front", source[6:]) if source.startswith("lidar:") else _read_source("distance", source)
    return None if x is None or isinstance(x, float) and not math.isfinite(x) else num(x)


def _has_lidar():
    return SIM or bool(inventory()["lidars"])


def explore(speed, cm):
    def step():
        d = front_distance()
        if _blind():
            return
        if d is not None and d < num(cm):
            robot.stop()
            show_live("smart driving", "obstacle: turning away", "")
            behind = world.front(back=True) if SIM else lidar("back") if _has_lidar() else None
            if behind is None or behind >= max(12, limit(speed, 0, 100) * robot.top_lin * 0.35 + 3):       # room to back up
                drive_for("backward", speed, 0.35)
            a = lidar_freest() if _has_lidar() else random.choice((-1, 1)) * random.randint(60, 130)
            turn_deg("left" if a >= 0 else "right", max(35, abs(a)))
        else:
            show_live("smart driving", "free: driving", "")
            drive("forward", speed)
    _behave(step)


def follow_color(color, speed):
    turned, last, gave_up = 0.0, None, False                     # degrees turned while looking for it

    def step():
        nonlocal turned, last, gave_up
        hit, t = world.ball(color) if SIM else camera().blob(color), time.monotonic()
        if hit:
            turned, last, gave_up = 0.0, None, False
        if not hit:
            turned, last = turned + (0 if last is None else math.degrees(0.25 * robot.top_ang) * (t - last)), t
            if turned > 400:                                     # stand still and keep looking, in case it comes into view
                robot.stop()
                if not gave_up:
                    gave_up = True
                    note(f"I turned all the way round and can't see anything {color}.")
                show_live("smart driving", f"waiting for something {color}", "")
                return
            show_live("smart driving", f"looking for {color}", "")
            steer(0, 25)
        elif hit[1] > 24:
            show_live("smart driving", f"reached {color}", "")
            robot.stop()
        else:
            show_live("smart driving", f"following {color}", "")
            steer(num(speed) * (1 - min(1, abs(hit[0]) / 90)), hit[0] * 0.45)
    _behave(step)


def keep_distance(cm, speed):
    def step():
        d = front_distance()
        if _blind():
            return
        err = 0 if d is None else d - num(cm)
        steer(0 if abs(err) < 2 else limit(err * 2.5, -num(speed), num(speed)), 0)
    _behave(step)


def follow_wall(side, cm, speed):
    sign = 1 if side == "left" else -1

    def step():
        front, d = lidar("front"), lidar(side)
        if not SIM and _blind("lidar:" + inventory()["lidars"][0]["id"]):       # the sensor that was just used, whatever looks ahead otherwise
            return
        if front is not None and front < num(cm) + 12:
            steer(0, 45 * sign)
        else:
            err = 30 if d is None else d - num(cm)
            steer(speed, limit(-err * 1.6, -45, 45) * sign)
    _behave(step)


def drive_with_controller(speed):
    _behave(lambda: steer(pad_axis("left stick ↕") * num(speed) / 100, pad_axis("left stick ↔") * num(speed) / 100))


def go_to_light_or_heading(degrees, seconds=8):
    """Turn until the compass shows the wanted direction."""
    mine = _cancel[0]
    robot.ready()                                                # may wait for the driver: no clock runs yet
    end, _here.token = time.monotonic() + num(seconds), mine
    try:
        while time.monotonic() < end and not _stale():
            h = sense("heading")
            if h is None:
                robot.stop()                                     # never turn without a reading
            else:
                err = (num(degrees) - num(h) + 180) % 360 - 180
                if abs(err) < 4:
                    break
                steer(0, limit(err * 0.9, -40, 40) or 0)
            wait(0.04)
    except _Cancelled:
        pass
    finally:
        robot.stop()
        _here.cancelled = _stale()
        _here.token = None


def regulate(q, target, pin, action):
    """Thermostat for anything: switches a pin so a measurement stays near the target."""
    band = max(0.3, abs(num(target)) * 0.02)

    last = [time.monotonic()]

    def step():
        x = sense(q)
        if x is None:
            if time.monotonic() - last[0] > 3:                   # never leave a heater on without a sensor
                set_pin(pin, False)
                show_live("thermostat", "no reading: switched off", "")
            return
        last[0] = time.monotonic()
        if x < num(target) - band:
            set_pin(pin, action == "raises")
        elif x > num(target) + band:
            set_pin(pin, action == "lowers")
    _behave(step, 0.2, lambda: set_pin(pin, False), wheels=False)


_every = {}


def now_and_then(key, seconds):
    """True once per period, for use inside a loop that runs fast."""
    t = time.monotonic()
    if t - _every.get(key, -1e9) >= num(seconds):
        _every[key] = t
        return True
    return False


# --------------------------------------------------------------------------
# Detecting: what happens around a sensor. Nothing here drives.
# --------------------------------------------------------------------------
_detect_lock = threading.RLock()
_level = [0.0, 0.0]                  # what counts as level: tilt forward/back, tilt left/right


def _gravity():
    """(x, y, z) in g: +1 on the axis that points up while the sensor stands still. None: no reading."""
    if SIM:
        fb, lr = (math.radians(num(_fake.get(q, 0))) for q in ("tilt_fb", "tilt_lr"))
        x, y, z = -math.sin(fb), math.cos(fb) * math.sin(lr), math.cos(fb) * math.cos(lr)
        what, t = _fake.get("gesture"), time.monotonic()
        since = t - _pretend.setdefault(what, t)
        for k in [k for k in _pretend if k != what]:
            del _pretend[k]
        if what == "dropped":
            return x * 0.03, y * 0.03, z * 0.03
        if what == "turned over":
            return x, -y, -z
        if what == "tapped" and since < 0.02:
            z += 1.5
        if what == "shaken":
            x += 1.6 * math.sin(since * 2 * math.pi * 4)
        if what == "moved":
            x += 0.25 * math.sin(since * 2 * math.pi)
        z += num(_fake.get("shake", 0)) / 100
        return x, y, z
    source = _source("grav_x")
    kind, _, rest = source.partition(":")
    if kind == "i2c":
        bus, addr, drv = rest.split(":")[:3]
        d = device(drv, int(bus), int(addr, 16))
        with d.lock:
            try:
                if not d.awake:
                    v = {}
                elif hasattr(d, "motion"):                       # without asking its compass, too
                    v = dict(zip(("grav_x", "grav_y", "grav_z"), d.motion()[0]))
                else:
                    v = d.read()
                if not any(v.get(q) for q in ("grav_x", "grav_y", "grav_z")):       # its power dipped: it sleeps, and that is not falling
                    d.wake()
                    return None
            except OSError:                                      # a loose wire: no reading this time
                return None
    elif kind == "topic":
        m = ros.message(rest)
        v = {q: fn(m) for q, fn in TOPIC_SENSE["sensor_msgs/msg/Imu"].items()} if m is not None else {}
    else:
        v = {q: _read_source(q, source) for q in ("grav_x", "grav_y", "grav_z")}
    v = [v.get(q) for q in ("grav_x", "grav_y", "grav_z")]
    return None if None in v else tuple(v)


_pretend = {}                        # practice: what the sensor is pretended to go through, and since when


def _source(q):
    options = inventory()["sources"].get(q)
    if not options:
        raise BlockError(f"No {'motion sensor' if q == 'grav_x' else f'sensor for {QUANTITIES[q][0]}'} is connected. Plug one in, or choose Runs on, Practice on the screen to try the program without it.")
    return options[0]["id"]


SIDES_UP = {(2, 1): "top", (2, -1): "bottom", (0, 1): "front", (0, -1): "back", (1, 1): "left", (1, -1): "right"}


OTHER_SIDE = {"top": "bottom", "bottom": "top", "front": "back", "back": "front", "left": "right", "right": "left"}


def _side(v):
    axis = max(range(3), key=lambda i: abs(v[i]))
    return SIDES_UP[axis, 1 if v[axis] > 0 else -1] if abs(v[axis]) > 0.8 else None


class Motion:
    """Finds taps, shaking, drops and turning over in the readings of a motion sensor. feed() wants about 200 a second; 100 is the least."""
    FALL_G, FALL_S = 0.4, 0.1                    # nothing holds it for 0.1 s: a drop of 5 cm
    TAP_G, TAP_S = 0.5, 0.04                     # a knock is over within 40 ms
    SHAKE_G, SHAKE_N, SHAKE_S = 0.5, 4, 0.8      # 4 changes of direction in 0.8 s

    def __init__(self):
        self.events, self.past = {}, collections.deque(maxlen=400)       # what happened and when; (time, (x, y, z)) of the last second
        self.t = self.low = self.hit = self.quiet = None
        self.turns, self.dirs = [], [None] * 3
        self.loud, self.calm_before = -9, False
        self.side, self.side_since, self.was_up = None, 0.0, {}          # the side that is up, since when, and when each was up last

    def feed(self, t, a):
        if self.t is not None and t - self.t > 0.5:              # it was silent for a while: begin afresh
            self.past.clear()
            self.turns, self.t = [], None
            self.low = self.hit = self.quiet = self.side = None
        self.past.append((t, a))
        while t - self.past[0][0] > 1.0:
            self.past.popleft()
        if self.t is None:
            self.t, self.slow, self.fast, self.next_tap = t, a, a, t + 0.3
        dt, self.t = t - self.t, t
        self.slow, self.fast = ([o + (n - o) * dt / (tau + dt) for o, n in zip(old, a)] for old, tau in ((self.slow, 0.1), (self.fast, 0.015)))
        # a fall: nothing holds it
        self.low = (t if self.low is None else self.low) if math.hypot(*a) < self.FALL_G else None
        if self.low is not None and t - self.low >= self.FALL_S:
            self.events["dropped"] = t
        # shaking: strong pushes to and fro along one direction
        for i, (f, slow) in enumerate(zip(self.fast, self.slow)):
            if abs(f - slow) > self.SHAKE_G and self.dirs[i] != (f > slow):
                self.dirs[i] = f > slow
                self.turns.append((t, i))
        self.turns = [x for x in self.turns if t - x[0] < self.SHAKE_S]
        if any(sum(x[1] == i for x in self.turns) >= self.SHAKE_N for i in range(3)):
            self.events["shaken"] = t
            self.next_tap, self.hit = t + 0.5, None
        # a tap: a short knock out of the calm, then quiet. Motors hum all the time
        push = math.dist(a, self.slow)
        if push > self.TAP_G:
            self.quiet = None
            if self.hit is None:
                self.hit, self.calm_before = t, t - self.loud > 0.15
        elif self.hit is not None:
            self.quiet = self.quiet or t
            if self.quiet - self.hit > self.TAP_S:
                self.hit, self.next_tap = None, t + 0.15
            elif t - self.quiet >= 0.05:
                if self.calm_before and t >= self.next_tap and self.low is None and t - self.events.get("dropped", -9) > 1:
                    self.events["tapped"] = t
                    self.next_tap = t + 0.15
                self.hit = None
        if push > self.TAP_G / 2:
            self.loud = t
        # which side is up
        side = _side(self.fast) if math.hypot(*self.fast) < 1.2 else None
        if side and side != self.side:
            self.side, self.side_since = side, t
        elif side and t - self.side_since > 0.2:
            if t - self.was_up.pop(OTHER_SIDE[side], -9) < 3:    # also when it lay on another side in between
                self.events["turned over"] = t
            self.was_up[side] = t

    def lives(self, seconds=0.0):
        """Are there readings now, and for this long?"""
        with _detect_lock:
            return bool(self.past) and time.monotonic() - self.t < 0.5 and self.t - self.past[0][0] >= seconds

    def calm(self, seconds):
        """How much the readings of this time differ, in g."""
        p = [a for t, a in self.past if t >= self.t - seconds]
        return max(max(x) - min(x) for x in zip(*p)) if len(p) > 1 else 0.0

    def loop(self):
        heard, patience = time.monotonic(), 5 if SIM or not _source("grav_x").startswith("topic:") else 20
        while not stopping.is_set():
            try:
                v = _gravity()
                if not v and time.monotonic() - heard > patience:
                    raise BlockError("The motion sensor gives no reading. Check its wires.")
            except BlockError as e:
                return report_error(e, str(e))
            if v:
                heard = time.monotonic()
                with _detect_lock:
                    self.feed(heard, v)
            stopping.wait(0.004)


_motion_now = []


def _movement():
    with _detect_lock:
        if not _motion_now:
            if not SIM:
                _source("grav_x")                                # says so when there is none
            _motion_now.append(Motion())
            threading.Thread(target=_motion_now[0].loop, daemon=True).start()
        return _motion_now[0]


def motion(what):
    """True for a moment after it was shaken, tapped, dropped or turned over, and while it is moved."""
    m = _movement()
    with _detect_lock:
        if what == "moved":
            return m.lives() and m.calm(0.4) > 0.12
        return time.monotonic() - m.events.get(what, -9) < (0.5 if what == "shaken" else 0.2)


def motion_state(state):
    m = _movement()
    until = time.monotonic() + 1
    needs = 0.4 if state == "still" else 0.0                     # one reading alone never moves
    while not m.lives(needs) and time.monotonic() < until and not stopping.wait(0.01):
        pass
    with _detect_lock:
        if not m.lives(needs):
            return False
        v = m.past[-1][1]
        if state == "still":
            return m.calm(0.5) < 0.08
        if state == "falling":
            return math.hypot(*v) < Motion.FALL_G
        if state == "shaken":
            return time.monotonic() - m.events.get("shaken", -9) < 0.5
        if state == "upside down":
            return v[2] < -0.7
        return all(abs(_side_of(x - zero)) < 4 for x, zero in zip(_tilts(v), _level))


def _tilts(v):
    m = _motion(*v)
    return m["tilt_fb"], m["tilt_lr"]


def side_up():
    """The side that is up, or the last one while it stands on an edge."""
    v = _gravity()
    side = _side(v) if v else None
    side = _memory["side up"] = side or _memory.get("side up") or "top"
    show_live("side that is up", side, "")
    return side


def set_level():
    old, _level[:] = list(_level), [0.0, 0.0]
    try:
        for i, q in enumerate(("tilt_fb", "tilt_lr")):
            got = [x for x in (sense(q) for _ in range(5) if not stopping.wait(0.03)) if x is not None]
            if not got:
                raise BlockError("The motion sensor gives no reading. Check its wires.")
            old[i] = _side_of(got[0] + sum(_side_of(x - got[0]) for x in got) / len(got))        # 179 and -179 are neighbours
    finally:
        _level[:] = old


# ---------- people, seen by a mmWave radar ----------
_people_seen = {}                    # radar -> (when somebody was seen last, all of them then)


def _people(source="auto", q="people"):
    """[(distance in cm, direction in degrees or None, speed in cm/s or None: positive comes closer)], the nearest first."""
    if SIM:
        got = world.people()
        n = _fake.get("people")
        if n is not None:
            got = (got + [(150.0 + 60 * i, 25.0 * (-1) ** i * i, 0.0) for i in range(3)])[:int(limit(n, 0, 3))]
        near = _fake.get("person_dist")
        if near is not None and got:
            got[0] = (num(near), *got[0][1:])
    else:
        if source == "auto":                                     # not every radar knows everything
            options = inventory()["sources"].get(q) or inventory()["sources"].get("people")
            source = options[0]["id"] if options else _source("people")
        got = _radar_of(source).people() if source.startswith("radar:") or source.endswith(":c4001i2c") else _counted(source)
    got = sorted(got, key=lambda p: math.inf if p[0] is None else p[0])
    now = time.monotonic()
    if got:
        _people_seen[source] = now, got
    elif now - _people_seen.get(source, (-9, []))[0] < 1.0:      # radars lose somebody for a moment
        got = _people_seen[source][1]
    _view["people"] = [[round(x) if x is not None else None for x in p] for p in got]
    return got


def _counted(source):
    """The same from a sensor that only counts them."""
    until = time.monotonic() + 3
    while (n := _read_source("people", source)) is None:
        if time.monotonic() > until:
            raise BlockError("The sensor that counts people gives no reading. Check its cable and power.")
        wait(0.05)
    return [(None, None, None)] * int(n)


def person_here():
    here = bool(_people())
    show_live("somebody is here", "yes" if here else "no", "")
    return here


def person(what, n):
    n, got = max(1, int(num(n))), _people(q={"distance": "person_dist", "direction": "person_dir", "speed": "person_speed"}[what])
    x = got[n - 1][("distance", "direction", "speed").index(what)] if len(got) >= n else None
    x = x if x is None else round(x, 1)
    show_live(f"{what} of person {n}", x, {"distance": "cm", "direction": "°", "speed": "cm/s"}[what])
    return x


# ---------- compass and magnets ----------
_iron = {}                           # source -> (x, y, z): what the metal around the sensor adds, found by calibrating
_magnet = {"calm": None, "near": False, "busy": False}
POINTS = ("north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest")


def _iron_file():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "compass.json")


def _iron_of(source):
    if not _iron:
        _iron[""] = (0, 0, 0)
        try:
            with open(_iron_file(), encoding="utf-8") as f:
                _iron.update({str(k): tuple(_finite(v, 3)) for k, v in json.load(f).items()})
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return _iron.get(source, (0, 0, 0))


def _magnetic(vals, source):
    """Adds field strength and compass direction (clockwise from north, also when the sensor is tilted and knows it) to the three axes."""
    v = [a - b for a, b in zip((vals["mag_x"], vals["mag_y"], vals["mag_z"]), _iron_of(source))]
    out = {**vals, "mag_x": v[0], "mag_y": v[1], "mag_z": v[2], "magnet": math.sqrt(sum(x * x for x in v))}
    if "heading" not in vals:
        up = [vals.get(q, z) for q, z in (("grav_x", 0), ("grav_y", 0), ("grav_z", 1))]
        g = math.hypot(*up)
        if not 0.8 < g < 1.2:                                    # it is being moved, or gravity is not known: as if it lay flat
            up, g = [0, 0, 1], 1
        east = g * (v[1] * up[2] - v[2] * up[1])
        north = g * g * v[0] - up[0] * sum(a * b for a, b in zip(v, up))
        out["heading"] = math.degrees(math.atan2(east, north)) % 360
    return out


def magnet_near():
    """The field of the earth stays about the same. A magnet changes it a lot."""
    x = sense("magnet")
    if _magnet["busy"]:                                          # it is being calibrated: learn nothing from that
        return _magnet["near"]
    if x is None:
        source = "" if SIM else _source("magnet")
        if source.startswith("i2c:") and _read_source("too_strong", source):
            _magnet["near"] = True
        show_live("a magnet is near", "yes" if _magnet["near"] else "no", "")
        return _magnet["near"]
    if _magnet["calm"] is None:
        _magnet["calm"] = math.hypot(25, 38) if SIM else x       # practice may begin with the magnet there
    far = abs(x - _magnet["calm"])
    _magnet["near"] = far > (40 if _magnet["near"] else 60)      # µT; two limits, so it does not flutter
    if far < 25:
        _magnet["calm"] += (x - _magnet["calm"]) * 0.02
    show_live("a magnet is near", "yes" if _magnet["near"] else "no", "")
    return _magnet["near"]


def compass_point():
    h = sense("heading")
    name = None if h is None else POINTS[int(h / 45 + 0.5) % 8]
    show_live("compass point", name, "")
    return name


def calibrate_compass(seconds):
    seconds = limit(seconds, 5, 120)
    if SIM:
        note("The compass in practice is always right. On a robot, turn the sensor slowly in every direction now.", "msg")
        return wait(seconds)
    source = _source("magnet")
    note(f"Turn the sensor slowly in every direction for {seconds:.0f} seconds.", "msg")
    _iron_of(source)
    before, seen, turned, until = _iron.get(source), [], [], time.monotonic() + seconds
    _iron[source] = (0, 0, 0)
    good, _magnet["busy"] = False, True
    try:
        while time.monotonic() < until:
            wait(0.05)
            v = [_read_source(q, source) for q in ("mag_x", "mag_y", "mag_z")]
            if None not in v:
                seen.append(v)
        axes = [[sorted(v[i - 1:i + 2])[1] for i in range(1, len(v) - 1)] or [0] for v in zip(*seen)]        # the middle of three: one wild reading does no harm
        turned = [max(v) - min(v) > 30 for v in axes]            # the earth gives 25 to 65 µT: from one side to the other much more
        good = sum(turned) >= 2
    finally:
        if good:
            _iron[source] = tuple(round((min(v) + max(v)) / 2, 2) if t else 0 for v, t in zip(axes, turned))
        elif before:
            _iron[source] = before
        _cache.pop(source, None)                                 # that reading was made with the old values
        _magnet.update(busy=False)
        if good:
            _magnet.update(calm=None, near=False)
    if not good:
        return note("The sensor was not turned enough, so the compass stays as it was. Turn it all the way round, in every direction.")
    try:
        with open(_iron_file() + ".tmp", "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in _iron.items() if k}, f)
        os.replace(_iron_file() + ".tmp", _iron_file())
    except OSError as e:
        return note(f"The compass is calibrated for this run, but I could not save it: {e.strerror}.")
    note("The compass is calibrated.", "msg")


# ---------- sensors that think: gestures, spoken words, HUSKYLENS, cards, touch, lightning, a scale ----------
SMART = {"gesture": "gesture sensor", "voice": "voice recognition sensor", "husky": "HUSKYLENS camera", "card": "card reader", "touchpad": "touch sensor with pads", "lightning": "lightning sensor", "knob": "turning knob with lamps"}
_smart_silent = {}                   # source -> since when it does not answer


def _smart(need, q):
    """[what each sensor of this kind says about q]. One that stopped answering is not "nothing happens"."""
    options, out = inventory()["extras"].get(need), []
    if not options:
        raise BlockError(f"No {SMART[need]} is connected. Plug one in, or choose Runs on, Practice on the screen to try the program without it.")
    for s in options:
        x = _read_source(q, s["id"])
        if _cache[s["id"]][1] != {}:
            _smart_silent.pop(s["id"], None)
            out += [] if x is None else [x]
        elif time.monotonic() - _smart_silent.setdefault(s["id"], time.monotonic()) > 5:
            raise BlockError(f"The {s['label']} doesn't answer. Check its cable and power.")
    return out


def _happened(need, q):
    """(what happens now, what happened last), from Busy.told()"""
    if SIM:
        return _fake.get(q), _faked.get(q, _fake.get(q))
    got = _smart(need, q)
    return next((x[0] for x in got if x[0] is not None), None), max(got, key=lambda x: x[1])[2] if got else None


def gesture_made(name):
    now, last = _happened("gesture", "hand")
    show_live("last gesture", last, "")
    return now is not None and now == name


def last_gesture():
    _now, last = _happened("gesture", "hand")
    show_live("last gesture", last, "")
    return last


def heard(words):
    now, last = _happened("voice", "heard")
    show_live("last spoken command", last, "")
    return now is not None and _message_key(now) == _message_key(words)


def last_heard():
    _now, last = _happened("voice", "heard")
    show_live("last spoken command", last, "")
    return last


def _huskys():
    options = inventory()["extras"].get("husky")
    if not options:
        _smart("husky", "things")                                # says so
    return [_device_of(s["id"]) for s in options]


def husky_look(what):
    """Choose what the camera looks for. It is told again when it lost its power."""
    if SIM:
        return note(f"HUSKYLENS looks for {what}.", "msg")
    for d in _huskys():
        d.choose(what)
        until = time.monotonic() + 8
        while not d.ok:
            if time.monotonic() > until:
                raise BlockError(f"The {d.label} doesn't answer. Check its cable and power.")
            wait(0.02)


def husky_learn(n):
    n = int(limit(n, 1, 1000))
    if SIM:
        return note(f"HUSKYLENS learns what it sees as number {n}.", "msg")
    for d in _huskys():
        try:
            d.learn(n)
        except OSError as e:
            raise BlockError(f"HUSKYLENS could not learn this ({e.strerror}). Hold it in front of the camera and try again.") from None


def _husky_things():
    if SIM:
        seen = sorted(int(k[6:]) for k, x in _fake.items() if x and re.fullmatch(r"husky \d+", k))
        t = {w: num(_fake.get("husky " + w, usual)) for w, usual in (("x", 30), ("y", 0), ("size", 10), ("turn", 0))}
        return [{**t, "id": n} for n in seen or [1] * int(num(_fake.get("husky count", 1)))]
    return next(iter(_smart("husky", "things")), [])


def husky_sees(n):
    n = int(num(n))
    x = bool(_fake.get(f"husky {n}")) if SIM else any(t["id"] == n for t in _husky_things())
    show_live(f"HUSKYLENS sees number {n}", "yes" if x else "no", "")
    return x


def husky_count():
    n = len(_husky_things())
    show_live("things HUSKYLENS sees", n, "")
    return n


def husky_where(what):
    """Of the biggest thing, learned ones first. None when it sees nothing."""
    t = _husky_things()
    x = t[0].get(what) if t else None
    x = round(x, 1) if isinstance(x, float) else x
    show_live("HUSKYLENS: " + {"x": "left/right position", "y": "height", "turn": "direction", "id": "number"}.get(what, what), x, {"size": "%", "turn": "°"}.get(what, ""))
    return x


def card_shown():
    now, last = _happened("card", "card")
    show_live("number of the card", last, "")
    return now is not None


def card_number():
    """Of the card that is there, or that was there last."""
    _now, last = _happened("card", "card")
    show_live("number of the card", last, "")
    return last


def pad_touched(n):
    n = int(num(n))
    x = bool(_fake.get(f"pad {n}")) if SIM else 0 <= n < 12 and any(p >> n & 1 for p in _smart("touchpad", "pads"))
    show_live(f"touch pad {n}", "yes" if x else "no", "")
    return x


def lightning():
    now, _last = _happened("lightning", "lightning")
    show_live("lightning", "yes" if now else "no", "")
    return bool(now)


def storm_distance():
    """How far away the last flash was, for 15 minutes. None: no storm, or too far to tell."""
    x = num(_fake.get("storm", 12)) if SIM else next(iter(_smart("lightning", "storm")), None)
    show_live("distance of the storm", x, "km")
    return x


def knob_pressed():
    now, _last = _happened("knob", "pressed")
    show_live("the knob is pressed", "yes" if now else "no", "")
    return bool(now)


def _on_scale(do):
    try:
        do(_device_of(_source("weight")))
    except OSError as e:
        raise BlockError(f"The scale gives no reading ({e.strerror}). Check its wires.") from None
    _cache.pop(_source("weight"), None)


def empty_scale():
    """What lies on it now counts as nothing, in all programs."""
    if SIM:
        _memory["empty scale"] = num(_fake.get("weight", 100))
    else:
        _on_scale(lambda d: d.empty())


def calibrate_scale(grams):
    grams = num(grams)
    if grams <= 0:
        raise BlockError("Put something on the scale whose weight you know, and write how many grams it has.")
    if SIM:
        return note("The scale in practice is always right.", "msg")
    _on_scale(lambda d: d.calibrate(grams))
    note("The scale is calibrated.", "msg")


# ---------- the laser scanner as a sensor of its own ----------
_view = {}                           # what the app draws: {"laser": [cm or 0 every 3 degrees], "people": [[cm, degrees, cm/s]], "new": [cm, degrees]}
_room_lock = threading.RLock()
_room = {"known": None, "last": None, "at": 0.0, "hits": 0}
STEP = 3                             # degrees: how fine the picture is


def _side_of(a):
    """-180..180, positive is left"""
    return (a + 180) % 360 - 180


def _coarse(scan):
    """The nearest reading of every STEP degrees; None where there is none."""
    out = [None] * (360 // STEP)
    for a, d in scan.items():
        i = int(a // STEP) % len(out)
        if out[i] is None or d < out[i]:
            out[i] = d
    return out


_laser_asked = []                    # when it was asked first


def _laser():
    """lidar_scan() for a sensor that watches: a scanner that stopped must not look like an empty room."""
    scan = lidar_scan()
    if not _laser_asked:
        _laser_asked.append(time.monotonic())
    source = None if scan or SIM else next((x["id"] for x in inventory()["lidars"]), None)
    if source and time.monotonic() - max(_answered("lidar:" + source), _laser_asked[0]) > (20 if source.startswith("topic:") else 5):
        raise BlockError("The laser scanner sends nothing. Check its cable and power.")
    return scan


def lidar_at(angle):
    a0 = num(angle)
    x = min((d for a, d in _laser().items() if abs(_side_of(a - a0)) <= 4), default=None)
    show_live(f"laser at {a0:g}°", x, "cm")
    return x


def lidar_nearest(what):
    a, d = min(_laser().items(), key=lambda p: p[1], default=(None, None))
    x = round(d, 1) if d is not None and what == "distance" else None if a is None else round(_side_of(a))
    show_live(f"{what} of the nearest thing", x, "cm" if what == "distance" else "°")
    return x


def _groups(points):
    """Neighbouring readings at about the same distance are one thing. points: [(degrees, cm)] -> [[(degrees, cm)]]"""
    out = []
    for a, d in sorted(points):
        if out and a - out[-1][-1][0] <= 2.5 * STEP and abs(d - out[-1][-1][1]) < max(20, 0.15 * d):
            out[-1].append((a, d))
        else:
            out.append([(a, d)])
    if len(out) > 1 and out[0][0][0] + 360 - out[-1][-1][0] <= 2.5 * STEP and abs(out[0][0][1] - out[-1][-1][1]) < max(20, 0.15 * out[0][0][1]):
        out[0] = [(a - 360, d) for a, d in out.pop()] + out[0]   # it lies across the zero line
    return out


def lidar_things(cm):
    cm = num(cm)
    x = len(_groups([(i * STEP, d) for i, d in enumerate(_coarse(_laser())) if d is not None and d <= cm]))
    show_live(f"things within {cm:g} cm", x, "")
    return x


def lidar_zone(a, b, cm):
    lo, hi, cm = *sorted((num(a), num(b))), num(cm)
    inside = [d for x, d in _laser().items() if d < cm and any(lo <= x + turn <= hi for turn in (-360, 0, 360))]
    seen = len(inside) >= 2                                      # one reading alone is often dust or noise
    show_live(f"laser {lo:g}° to {hi:g}°", "something" if seen else "nothing", "")
    return seen


def learn_room():
    """The nearest thing in every direction, over two seconds."""
    if SIM:
        world.visitor()                                          # so that somebody comes by later
    known, scans, until = [None] * (360 // STEP), 0, time.monotonic() + (0.5 if SIM else 2)
    while time.monotonic() < until:
        now = _coarse(_laser())
        scans += any(d is not None for d in now)
        known = [min((x for x in p if x is not None), default=None) for p in zip(known, now)]
        wait(0.1)
    if not scans:
        raise BlockError("The laser scanner sees nothing at all. Does it turn?")
    _room.update(known=known, last=None, at=0.0, hits=0)


def _new_in_room():
    """(cm, degrees) of something that was not there when the room was learned, or None."""
    with _room_lock:
        if _room["known"] is None:
            learn_room()
        now, t = _coarse(_laser()), time.monotonic()
        if t - _room["at"] < 0.1:                                # asked by several blocks: one look is enough
            return _room["last"]
        known, n = _room["known"], len(now)
        fresh = []
        for i, d in enumerate(now):
            was = [known[(i + k) % n] for k in (-1, 0, 1)]       # edges move by a step from turn to turn
            if d is not None and d < 800 and all(w is None or d < w - max(12, 0.05 * w) for w in was):
                fresh.append((i * STEP, d))
        things = [g for g in _groups(fresh) if len(g) >= 2 or g[0][1] > 250]      # far away even a person is only one step wide
        best = min(things, key=lambda g: min(d for _a, d in g), default=None)
        _room["hits"] = _room["hits"] + 1 if best else 0
        found = (min(d for _a, d in best), _side_of(sum(a for a, _d in best) / len(best))) if best and _room["hits"] >= 2 else None
        _room.update(last=found, at=t)
        _view["new"] = [round(x) for x in found] if found else None
        return found


def room_changed():
    new = _new_in_room() is not None
    show_live("something new", "yes" if new else "no", "")
    return new


def new_thing(what):
    found = _new_in_room()
    x = None if found is None else round(found[0 if what == "distance" else 1], 1)
    show_live(f"{what} of the new thing", x, "cm" if what == "distance" else "°")
    return x


# ---------- numbers over time ----------
def passes(key, cm):
    """How often something came closer than this. Counts by itself from the first call, also while the program does something else."""
    with _detect_lock:
        if key not in _memory:
            _memory[key] = {"n": 0, "cm": num(cm)}
            threading.Thread(target=_count_passes, args=(_memory[key],), daemon=True).start()
        c = _memory[key]
        c["cm"] = num(cm)
    show_live(f"passed closer than {c['cm']:g} cm", c["n"], "")
    return c["n"]


def _front_silent():
    """Did the front sensor fail to answer just now? Then its None says nothing about what is there."""
    if SIM:
        return False
    source = front_source() or ""
    if source.startswith("ultra:"):
        return _ultra_missed.get(source, 0) > 0
    return bool(source) and time.monotonic() - _answered(source) > _patience(source)


def _count_passes(c):
    near, gone, seen = None, None, time.monotonic()              # gone: since when there is nothing at all, seen: the look before
    while not stopping.is_set():
        try:
            d = front_distance()
            if d is None and near is not False and _front_silent():
                t = time.monotonic()                             # the clock stands still meanwhile
                gone, seen = gone and gone + t - seen, t
                stopping.wait(0.02)
                continue
        except StopProgram:
            return
        except BlockError as e:
            return report_error(e, str(e))
        if d is None and near:                                   # one lost echo is nobody leaving
            gone = gone or time.monotonic()
            now = time.monotonic() - gone < 0.25
        else:
            gone, now = None, d is not None and d < c["cm"] * (1.15 if near else 1)      # a little farther to count as gone
        if now and near is False:
            c["n"] += 1
        near, seen = now, time.monotonic()
        stopping.wait(0.02)


def _slope(key, x, seconds=2.0):
    """(per second, how sure: many times the jitter, mean, seconds) of the last readings, or None while there are too few."""
    q, now = _memory.setdefault(key, collections.deque(maxlen=400)), time.monotonic()
    if x is not None:
        q.append((now, num(x)))
    while len(q) > 5 and now - q[0][0] > seconds:                # at least five, also in a slow loop
        q.popleft()
    span = q[-1][0] - q[0][0] if q else 0
    if len(q) < 4 or span < seconds * 0.3 or now - q[-1][0] > max(seconds, 2 * span / (len(q) - 1)):
        return None
    n, mt, mx = len(q), sum(t for t, _x in q) / len(q), sum(x for _t, x in q) / len(q)
    tt = sum((t - mt) ** 2 for t, _x in q)
    k = sum((t - mt) * (x - mx) for t, x in q) / tt
    rest = sum((x - mx - k * (t - mt)) ** 2 for t, x in q) / (n - 2)
    return k, abs(k) / math.sqrt(rest / tt) if rest > 1e-12 else math.inf, mx, span


def trend(key, x, what):
    s = _slope(key, x, 3.0)
    way = "steady"
    if s and s[1] > 4 and abs(s[0]) * max(3, s[3]) > 0.005 * abs(s[2]) and abs(s[0]) > 1e-6:
        way = "rising" if s[0] > 0 else "falling"
    return bool(s) and way == what


def rate(key, x):
    s = _slope(key, x)
    return None if s is None else round(s[0], 3)


def extreme(key, which, x):
    old = _memory.get(key)
    if x is not None:
        old = _memory[key] = num(x) if old is None else (max if which == "highest" else min)(old, num(x))
    return old


def height_since_start():
    p = sense("pressure")
    if p is None or p <= 0:
        return None
    p0 = _memory.setdefault("pressure at the start", p)
    x = round(44330 * (1 - (p / p0) ** 0.190295), 1)
    show_live("height since the start", x, "m")
    return x


def lasting(key, now, seconds):
    """Has this been true without a break for so long?"""
    t = time.monotonic()
    if not now:
        _memory.pop(key, None)
        return False
    m = _memory.get(key)                                         # [true since, last asked]
    if not m or t - m[1] > max(1, num(seconds)) or m[0] < getattr(_asked, "since", 0):       # nobody looked for longer than that: it may have been different
        m = _memory[key] = [t, t]
    m[1] = t
    return t - m[0] >= num(seconds)


def unusual(key, x):
    """Learns by itself what is normal for this value. True while it is far away from that. What stays for half a minute becomes the new normal."""
    if x is None:
        return False
    x, t = num(x), time.monotonic()
    m = _memory.setdefault(key, {"seen": collections.deque(maxlen=600), "at": -9.0, "start": t, "since": None, "now": False})
    if t - m["at"] < 0.1:                                        # asked by a fast loop: ten looks a second are enough
        return m["now"]
    m["at"] = t
    odd = False
    if len(m["seen"]) >= 20 and t - m["start"] > 4:
        seen = sorted(m["seen"])
        mid = seen[len(seen) // 2]
        jitter = sorted(abs(v - mid) for v in seen)[int(len(seen) * 0.8)]        # four of five readings are closer than this
        odd = abs(x - mid) > max(4 * jitter, 0.03 * abs(mid), 1e-6)
    m["since"] = (m["since"] or t) if odd else None
    if odd and t - m["since"] > 30:
        m["seen"].clear()
        m["since"], odd = None, False
    if not odd:
        m["seen"].append(x)
    m["now"] = odd
    return odd


# ---------- teaching by showing: the robot remembers what its sensors say in a situation, and recognizes it again ----------
_states = {}                         # name -> {what is measured: [usual value, how much it varies]}
_silent = {}
_feeling = {"last": collections.deque(maxlen=6), "on": False, "problem": "", "seen": False}
FEEL = {"distance": 2, "temperature": 0.3, "humidity": 1.5, "light": 8, "tilt_fb": 2, "tilt_lr": 2, "grav_x": 0.04, "grav_y": 0.04, "grav_z": 0.04, "moving": 0.03, "mag_x": 2, "mag_y": 2, "mag_z": 2,
        "co2": 30, "tvoc": 20, "dust": 3, "hottest": 0.5, "people": 0.3, "person_dist": 15, "voc_index": 25, "o2": 0.3, "co": 3, "o3": 20, "breath": 2, "heart": 5, "weight": 3}      # what is measured -> the least difference that means something


def _states_file():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "learned.json")


def _known_states():
    if not _states and not SIM:
        try:
            with open(_states_file(), encoding="utf-8") as f:
                for name, d in json.load(f).items():
                    _states[str(name)] = {str(k): _finite(v, 2) for k, v in d.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return _states


def _keep_states():
    if SIM:
        return
    try:
        with open(_states_file() + ".tmp", "w", encoding="utf-8") as f:
            json.dump(_states, f, ensure_ascii=False)
        os.replace(_states_file() + ".tmp", _states_file())
    except OSError as e:
        note(f"It has learned this for now, but I could not save it: {e.strerror}.")


def _feel_now():
    """Everything that is measured at this moment: {name: number}. A distance with nothing in range counts as far away."""
    out, far, people, now = {}, {"distance": 400.0, "person_dist": 800.0}, None, time.monotonic()

    def ask(key, fn):
        if now < _silent.get(key, 0):
            raise BlockError("silent")
        try:
            return fn()
        except BlockError:
            _silent[key] = time.monotonic() + 60
            raise
    have = [] if SIM else inventory()["sources"]
    for q in FEEL:
        if q == "moving" or not SIM and not have.get(q):
            continue
        try:
            if q in ("people", "person_dist"):
                people = ask("people", _people) if people is None else people
                x = len(people) if q == "people" else (people or [(None,)])[0][0]
            else:
                x = _sim_value(q) if SIM else ask(have[q][0]["id"], lambda: _read_source(q, have[q][0]["id"]))
                if q == "distance" and x is None and not SIM and time.monotonic() - _answered(have[q][0]["id"]) > _patience(have[q][0]["id"]):
                    continue
        except BlockError:
            continue
        x = far.get(q) if x is None else min(num(x), far.get(q, math.inf))
        if x is not None:
            out[q] = float(x)
    if not SIM:
        for q, l in have.items():                                # what an Arduino or a picked sensor measures counts, too
            if q not in FEEL and q not in ("latitude", "longitude", "altitude", "gps_speed", "satellites", "heading", "turn_rate", "shake", "gforce", "magnet", "person_dir", "person_speed", "color", "pressure"):
                try:
                    x = ask(l[0]["id"], lambda: _read_source(q, l[0]["id"]))       # noqa: B023
                except BlockError:
                    continue
                if isinstance(x, (int, float)):
                    out[q] = float(x)
    if SIM or have.get("grav_x"):
        m = _movement()
        with _detect_lock:
            if m.lives():
                out["moving"] = m.calm(0.5)
    if not SIM and inventory()["lidars"]:
        scan, laser = lidar_scan(), "lidar:" + inventory()["lidars"][0]["id"]
        for i in range(12) if scan or time.monotonic() - _answered(laser) < _patience(laser) else ():      # the room as twelve pieces of a cake
            out[f"laser {i * 30}"] = min([d for a, d in scan.items() if a // 30 == i] + [400.0])
    return out


def _feel():
    """The middle of the last readings. A thread of its own looks about ten times a second."""
    with _detect_lock:
        if not _feeling["on"]:
            _feeling["on"] = True
            threading.Thread(target=_feel_loop, daemon=True).start()
    def fresh():
        return [x for t, x in list(_feeling["last"]) if time.monotonic() - t < 3]
    until = time.monotonic() + 15                                # a laser scanner needs up to 7 s to start
    while not fresh() and not _feeling["problem"] and time.monotonic() < until and not stopping.wait(0.02):
        pass
    if stopping.is_set():
        raise StopProgram
    last = fresh()
    if _feeling["seen"] and not any(last):
        return {}
    if not last or not any(last):
        raise BlockError(_feeling["problem"] or "I have no sensor to learn from. Connect one, then press Look again on the Robot page.")
    out = {}
    for k in last[-1]:
        v = sorted(x[k] for x in last if k in x)
        out[k] = v[len(v) // 2]
    return out


def _feel_loop():
    while not stopping.is_set():
        try:
            x = _feel_now()
            _feeling["last"].append((time.monotonic(), x))
            _feeling["seen"] = _feeling["seen"] or bool(x)
            _feeling["problem"] = ""
        except StopProgram:
            return
        except BlockError as e:
            _feeling["problem"] = str(e)
        stopping.wait(0.08)


def _least(k, usual=0.0):
    return 12.0 if k.startswith("laser ") else FEEL.get(k) or max(0.02 * abs(usual), 0.5)


def learn_state(name, seconds):
    """Watches the sensors for a while and remembers it under this name. Learning the same name again replaces it."""
    name, seconds = text(name).strip()[:40] or "this", limit(seconds, 1, 60)
    _known_states()
    note(f"Learning “{name}” for {seconds:g} seconds. Show it to me now.", "msg")
    got, until = collections.defaultdict(list), time.monotonic() + seconds
    _feel()
    _feeling["last"].clear()                                     # nothing from before
    while time.monotonic() < until:
        for k, x in _feel().items():
            got[k].append(x)
        wait(0.1)
    if not got:
        raise BlockError("My sensors give no reading. Check their wires.")
    new = {}
    for k, v in got.items():
        mean = sum(v) / len(v)
        new[k] = [round(mean, 4), round(math.sqrt(sum((x - mean) ** 2 for x in v) / len(v)), 4)]
    twin = min(((_unlike(new, {k: m[0] for k, m in d.items()}, [new, d]), n) for n, d in _states.items() if n != name), default=(99, ""))
    _states[name] = new
    _keep_states()
    if twin[0] < 1.5:
        return note(f"I have learned “{name}”, but it looks the same as “{twin[1]}” to me. My sensors don't notice the difference.")
    note(f"I have learned “{name}”.", "msg")


def _weights(states):
    """How well each thing that is measured tells the learned situations apart."""
    out = {}
    for k in set.intersection(*(set(d) for d in states)):
        means = [d[k][0] for d in states]
        spread = max(means) - min(means)
        noise = max(_least(k, means[0]), max(d[k][1] for d in states))
        out[k] = min((spread / noise) ** 2, 100.0) if len(states) > 1 else 1.0
    return out if any(out.values()) else dict.fromkeys(out, 1.0)


def _unlike(state, now, states):
    """How far this moment is from a learned one: 1 is the usual jitter."""
    w, total, far = _weights(states), 0.0, 0.0
    if sum(x for k, x in w.items() if k not in now) > 0.3 * sum(w.values()):
        return math.inf
    for k, weight in w.items():
        if k in now and k in state and weight:
            mean, varies = state[k]
            total += weight
            far += weight * ((now[k] - mean) / max(_least(k, mean), varies)) ** 2
    return math.sqrt(far / total) if total else math.inf


def state_now():
    """The name of the learned situation that this looks like, or "nothing I know"."""
    states, name = _known_states(), "nothing I know"
    if not states:
        raise BlockError("I have not learned anything yet. Use the block “learn this as …” first.")
    now = _feel()
    near = sorted((_unlike(d, now, list(states.values())), n) for n, d in states.items())
    if near[0][0] < (4 if len(near) == 1 else max(4, 0.5 * near[1][0])) and (len(near) == 1 or near[0][0] < 0.7 * near[1][0]):
        name = near[0][1]
    show_live("looks like", name, "")
    return name


def looks_like(name):
    return state_now() == text(name).strip()[:40]


def forget_states():
    _states.clear()
    if not SIM:
        try:
            os.remove(_states_file())
        except OSError:
            pass
    note("I have forgotten everything I learned.", "msg")


def stop_program():
    end("block")
    raise StopProgram


def display_text(line, x, source="auto"):
    line = int(limit(line, 1, 4)) - 1
    if SIM:
        return show_live(f"display line {line + 1}", text(x), "")
    if source == "auto":
        source = next((d["id"] for d in inventory()["displays"]), None)
        if not source:
            raise BlockError("No small display (SSD1306) was found on the I2C pins.")
    _t, bus, addr = source.split(":")
    device("ssd1306", int(bus), int(addr, 16)).show(line, text(x))


# --------------------------------------------------------------------------
# "My robot": what the user told the app about it (robot.json next to this file)
# --------------------------------------------------------------------------
_profile = {}                        # after the first look: {"robot": the profile or None, "problem": a sentence or ""}


def check_profile(d):
    """The profile when every part of it makes sense, otherwise ValueError: never drive from a half-valid one."""
    if not isinstance(d, dict) or not isinstance(d.get("drive"), dict):
        raise ValueError("no drive")
    taken = set()

    def pin(n, none_ok=False):
        if none_ok and n in (0, None) and not isinstance(n, bool):
            return 0
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 40 or n in taken:
            raise ValueError(f"pin {n}")
        taken.add(n)
        return n

    def number(x, lo, hi):
        x = _finite((x,), 1)[0]
        if not lo <= x <= hi:
            raise ValueError(f"number {x}")
        return x
    drive_, kind = dict(d["drive"]), d["drive"].get("kind")
    if kind not in ("pins", "ros", "none"):
        raise ValueError("kind")
    if kind == "pins":
        for side in ("left", "right"):
            a, b, en = drive_[side]
            drive_[side] = [pin(a), pin(b), pin(en, True)]
    drive_["topic"] = drive_.get("topic") or "/cmd_vel"
    if not isinstance(drive_["topic"], str) or not re.fullmatch(r"/?[A-Za-z_~][\w/]*", drive_["topic"]):
        raise ValueError("topic")
    drive_["top_cm_s"], drive_["top_deg_s"] = number(drive_.get("top_cm_s", 40), 2, 1000), number(drive_.get("top_deg_s", 103), 2, 3600)
    ultra, front = d.get("ultra") or None, d.get("front") or "auto"
    if ultra is not None:
        ultra = {"trig": pin(ultra["trig"]), "echo": pin(ultra["echo"])}
    if not isinstance(front, str):
        raise ValueError("front")
    for p in d.get("parts") or []:
        pin(p["pin"])
    own, seen = [], set()
    for x in d.get("sensors") or []:
        x = {"id": str(x["id"]), "kind": x["kind"], "name": str(x["name"]), "supply": number(x.get("supply", 3.3), 1, 24), "divide": number(x.get("divide", 1), 1, 20),
             "cal": {str(k): number(v, -30, 30) for k, v in (x.get("cal") or {}).items()}, "flip": bool(x.get("flip")), "at": str(x.get("at") or ""), "pin": x.get("pin") or 0}
        if x["id"] in seen or not (x["kind"] in PICKED or x["kind"] in SWITCHES or x["kind"] in NAMED):
            raise ValueError("sensor")
        seen.add(x["id"])
        if x["kind"] in SWITCHES:
            pin(x["pin"])
        own.append(x)
    d = {**d, "sensors": own}
    return {**d, "drive": drive_, "ultra": ultra, "front": front}


def profile():
    """The robot's profile, or None. Practice has its own robot, unless --robot names a file."""
    if not _profile:
        _profile.update(robot=None, problem="")
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "robot.json")
        try:
            d = _file_arg("--robot")
            if d is None and "--robot" not in sys.argv and not SIM and os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
            if d is not None:
                _profile["robot"] = check_profile(d)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            _profile["problem"] = "The settings of this robot are damaged, so I don't use them. Please check them on the Robot page."
    return _profile["robot"]


def use_profile():
    """The motor and speed blocks of a program win over the profile."""
    p = profile()
    if _profile["problem"]:
        note(_profile["problem"])
    if not p:
        return
    d = p["drive"]
    robot.kind, robot.top_ang, ros.topic = d["kind"], math.radians(d["top_deg_s"]), d["topic"]
    if not robot.told_speed:
        robot.top_lin = d["top_cm_s"] / 100
    if d["kind"] == "pins" and robot.motors is None:
        robot.motors = [tuple(d["left"]), tuple(d["right"])]


def merge_profile(inv):
    """The ultrasonic sensor can't be found by looking: the profile knows about it."""
    p, sources = profile(), inv.setdefault("sources", {})
    distance = [s for s in sources.get("distance") or [] if not str(s["id"]).startswith("ultra:")]
    if p and p["ultra"]:
        distance.insert(0, {"id": "ultra:{trig}:{echo}".format(**p["ultra"]), "label": "ultrasonic sensor"})
    sources["distance"] = distance
    for q in list(sources):
        sources[q] = [s for s in sources[q] if not str(s["id"]).startswith("own:")]
    inv["switches"] = []
    for x in (p or {}).get("sensors") or []:
        entry = {"id": "own:" + x["id"], "label": x["name"]}
        if x["kind"] in SWITCHES:
            inv["switches"].append({**entry, "kind": x["kind"], "pin": x["pin"]})
        else:
            for q in DRIVERS[x["kind"]].quantities if x["kind"] in NAMED else (PICKED[x["kind"]][0],):
                sources.setdefault(q, []).insert(0, entry)       # chosen by the user: before what was found
    for q in [q for q, l in sources.items() if not l]:
        del sources[q]
    inv["robot"] = p
    return inv


# --------------------------------------------------------------------------
# What is connected?
# --------------------------------------------------------------------------
_inventory = None


def _faces():
    """Ports where the last look found the gesture and face sensor. Its question begins with an "r", so it is only asked for when somebody adds a sensor, or there."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "inventory.json"), encoding="utf-8") as f:
            return {x["path"] for x in json.load(f)["serial"] if x.get("model") == "facegesture"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def sniff_serial(path, seconds=4.5, board=False, face=False):
    """Listen to a USB serial device and work out what it is."""
    try:
        fd = open_serial(path, 115200)
    except (OSError, BlockError):
        return {"kind": "busy"}
    try:
        for baud in (115200, 460800):                            # an RPLIDAR answers to "who are you?". An Arduino is still starting now and does not notice
            set_baud(fd, baud)
            _flush(fd)
            os.write(fd, b"\xA5\x50")
            time.sleep(0.12)
            if b"\xA5\x5A\x14" in (_hear(fd, 0.1) or b""):
                return {"kind": "lidar", "model": "rplidar", "baud": baud}
        quiet = True
        for baud, pause in ((230400, 0.5), (256000, 0.5), (128000, 0.4)):        # those that talk by themselves
            try:
                buf = _listen(fd, baud, pause)
            except BlockError:                                   # this adapter is too slow for it
                continue
            known, quiet = _known_by_its_words(buf, baud), quiet and not buf
            if known:
                return _which(fd, known)
        good = None
        for baud in (115200, 9600):
            set_baud(fd, baud)
            _flush(fd)
            buf, end = b"", time.monotonic() + seconds
            while time.monotonic() < end:
                buf += _hear(fd, 0.1) or b""
                known = _known_by_its_words(buf, baud) if len(buf) < 6000 else None
                if known:
                    return _which(fd, known)
            quiet = quiet and not buf
            if buf and sum(32 <= c < 127 or c in (9, 10, 13) for c in buf) / len(buf) >= 0.8:
                good = good or baud
            names, gps = {}, False
            for raw in buf.split(b"\n")[1:-1]:
                line = raw.decode(errors="replace").strip()
                if line.startswith("$") and parse_nmea(line):
                    gps = True
                names.update(parse_line(line) if not line.startswith("$") else {})
            if gps:
                return {"kind": "gps", "baud": baud}
            if names:
                return {"kind": "values", "baud": baud, "names": sorted(names)[:40]}
        quiet = quiet and not board
        if quiet and (known := who_waits(fd)):
            return known
        for baud in (128000, 230400, 115200) if quiet else ():   # a YDLIDAR X4 or G2 waits until it is asked. Never disturb a device that talks
            try:
                set_baud(fd, baud)
            except BlockError:
                continue
            model = _yd_model(fd)
            if model is not None:
                return {"kind": "lidar", "model": _yd_kind(model), "baud": baud}
        if quiet and (air := _ask_air(fd)):
            return air
        smart = identify_plug(fd, face) if quiet else None
        if smart:
            return {"kind": "smart", "model": smart[0], "baud": smart[1]}
        for baud in (115200, 9600) if quiet else ():             # an Arduino that waits for commands: end the line, so that the question is not stuck to the next one
            set_baud(fd, baud)
            os.write(fd, b"\n")
            time.sleep(0.02)
        return {"kind": "serial", "baud": good or 115200, "names": []}
    except OSError:
        return {"kind": "busy"}
    finally:
        os.close(fd)


# Never the first choice when there is another one. These see only 10 cm, nothing that is near, or say "nothing there" when something is too near; and the thermometers only help to measure
LAST = {"distance": ("vl6180x", "urm13", "srf"), "temperature": ("urm09", "urm13")}


def inventory(hint=None, with_topics=False):
    """Everything block programs can use, grouped by what it measures or does."""
    global _inventory
    if _inventory is not None and hint is None:                  # without the lock: see device()
        return _inventory
    with _dev_lock:
        if _inventory is not None and hint is None:
            return _inventory
        if hint is None and "--inv" in sys.argv:                 # the app already looked: start right away
            try:
                with open(sys.argv[sys.argv.index("--inv") + 1]) as f:
                    _inventory = merge_profile(json.load(f))
                return _inventory
            except (OSError, ValueError, IndexError, TypeError, KeyError, AttributeError):
                pass
        inv = {"model": _read("/proc/device-tree/model"), "arch": os.uname().machine, "sources": {}, "pins": [], "i2c": [], "servos": [],
               "displays": [], "analog": [], "switches": [], "extras": {}, "cameras": [], "lidars": [], "pads": [], "serial": [], "topics": [], "drive_topics": [], "ros": False,
               "missing": []}

        def add(q, sid, label):
            inv["sources"].setdefault(q, []).append({"id": sid, "label": label})

        chips = scan_i2c()
        for d in chips:
            sid, name = f"i2c:{d['bus']}:0x{d['addr']:02x}:{d['kind']}", d["label"]
            inv["i2c"].append({**d, "hex": f"0x{d['addr']:02x}"})
            have = DRIVERS[d["kind"]].quantities
            if d["kind"] == "lis331":                            # four chips with one name: only the driver finds out which one
                try:
                    chip = device("lis331", d["bus"], d["addr"])
                    name, have = chip.label, chip.quantities
                except BlockError:
                    pass
            for q in have:
                add(q, sid, name)
            base = f"i2c:{d['bus']}:0x{d['addr']:02x}"
            if d["kind"] == "pca9685":
                inv["servos"] += [{"id": f"{base}:{c}", "label": f"servo board channel {c}"} for c in range(16)]
            if d["kind"] in ADCS:
                same, socket = [x for x in chips if x["kind"] == d["kind"]], re.search(r"socket \d", d["label"])          # two modules: which input is meant?
                where = [f"0x{d['addr']:02x}"] * (len({x["addr"] for x in same}) > 1) + ([socket[0]] if socket else []) or [f"bus {d['bus']}"]
                tail = f" ({', '.join(where)})" if len(same) > 1 else ""
                inv["analog"] += [{"id": f"{base}:{c}" + (":" + d["kind"] if d["kind"] != "ads1115" else ""), "label": f"{ADCS[d['kind']]}{c}{tail}"} for c in range(4)]
            if d["kind"] == "ssd1306":
                inv["displays"].append({"id": base, "label": name})
            for what in EXTRAS.get(d["kind"], ()):               # things that are no measurement: gestures, spoken words, cards ...
                inv["extras"].setdefault(what, []).append({"id": sid, "label": name})
        for p in sorted(glob.glob("/sys/bus/w1/devices/28-*")):
            add("temperature", "w1:" + os.path.basename(p), "DS18B20 thermometer")
        for d in sorted(glob.glob("/sys/bus/iio/devices/iio:device*")):          # the kernel reads some sensors itself, like a DHT22
            for q, (file, _k) in IIO.items():
                if os.path.exists(f"{d}/{file}"):
                    add(q, f"kernel:{d}/{file}", _read(d + "/name").split("@")[0] or "sensor")
        n2 = "ODROID-N2" in inv["model"].upper()
        for p in sorted(glob.glob("/sys/bus/iio/devices/iio:device*/in_voltage*_raw")):
            m = re.search(r"device(\d+)/in_voltage(\d+)_raw", p)
            pin = {"2": "pin 40", "3": "pin 37"}.get(m[2]) if n2 else f"input {m[2]}"
            if pin:
                inv["analog"].append({"id": f"iio:{m[1]}:{m[2]}", "label": f"analog {pin}"})
        inv["pins"] = [{"n": n, "used": i["used"], "note": SPECIAL_PINS.get(n, "") if n2 else ""} for n, i in sorted(find_pins().items())]
        for c in sorted(glob.glob("/sys/class/video4linux/video*"), key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)))):
            if _read(c + "/index") == "0" and not re.search(r"decoder|encoder|vdec|ge2d|amlvideo|ionvideo", _read(c + "/name"), re.I):
                inv["cameras"].append({"id": "/dev/" + os.path.basename(c), "label": _read(c + "/name").split(":")[0] or "camera"})
        for j in sorted(glob.glob("/sys/class/input/js*")):
            inv["pads"].append({"id": "/dev/input/" + os.path.basename(j), "label": _read(j + "/device/name") or "controller"})
        ports = (hint or {}).get("serial")
        if ports is None:
            ports = [{"path": p} for p in sorted(glob.glob("/dev/serial/by-id/*") or glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))]
        faces = _faces()
        for port in ports:
            info = {"path": port["path"], "label": port.get("label") or re.sub(r"^usb-|-if\d+.*$", "", os.path.basename(port["path"])).replace("_", " ")}
            info.update({"kind": "microros", "names": []} if port.get("skip") else
                        sniff_serial(port["path"], **{k: True for k in ("board", "face") if port.get(k) or k == "face" and port["path"] in faces}))
            inv["serial"].append(info)
            if info["kind"] == "lidar":
                model = info.get("model", "rplidar")
                inv["lidars"].append({"id": f"{model}:{info['baud']}:{port['path']}", "label": SCANNERS[model][0] if model in SCANNERS else "laser scanner (USB)"})
            if info["kind"] == "radar":
                name, _parse, more = RADARS[info["model"]]
                for q in ("people", *more):
                    add(q, f"radar:{info['model']}:{info['baud']}:{port['path']}", name)
            if info["kind"] == "smart":
                sid, cls = f"plug:{info['model']}:{info['baud']}:{port['path']}", DRIVERS[info["model"]]
                for q in cls.quantities:
                    add(q, sid, cls.label)
                for what in EXTRAS.get(info["model"], ()):
                    inv["extras"].setdefault(what, []).append({"id": sid, "label": cls.label})
            if info["kind"] == "tof":
                model = info.get("model")
                add("distance", f"serial:{port['path']}#distance", ASKED[model][0] if model in ASKED else "A02YYUW/A01NYUB ultrasonic sensor" if model else "TF-Luna/TFmini distance sensor")
            if info["kind"] == "air":
                q = info["measures"]
                add(q, f"serial:{port['path']}#{q}", {"dust": "dust sensor", "co2": "CO2 sensor"}.get(q, "DFRobot gas sensor"))
            if info["kind"] == "gps":
                for q in ("latitude", "longitude", "gps_speed", "satellites", "altitude"):
                    add(q, f"serial:{port['path']}#{q}", "GPS receiver")
            for name in info.get("names", []):
                for q, pat in SERIAL_NAMES.items():
                    if re.search(pat, name, re.I):
                        add(q, f"serial:{port['path']}#{name}", f"{info['label']} “{name}”")
                        break
        try:
            import importlib.util as iu
            inv["ros"] = iu.find_spec("rclpy") is not None
            inv["missing"] = [pkg for mod, pkg in (("cv2", "python3-opencv"), ("PIL", "python3-pil")) if iu.find_spec(mod) is None]
        except (ImportError, ValueError):
            pass
        inv["missing"] += [pkg for exe, pkg in (("espeak-ng", "espeak-ng"), ("aplay", "alsa-utils")) if not shutil.which(exe)]
        if inv["ros"] and not SIM:
            for name, typ in sorted(ros.topics().items()):
                if name in ("/rosout", "/parameter_events"):
                    continue
                entry = {"name": name, "type": typ, "fields": []}
                if with_topics:
                    try:
                        entry["fields"] = topic_fields(typ)
                    except Exception:                            # noqa: BLE001
                        pass
                inv["topics"].append(entry)
                for q in TOPIC_SENSE.get(typ, {}):
                    add(q, "topic:" + name, name)
                if typ == "sensor_msgs/msg/LaserScan":
                    inv["lidars"].append({"id": "topic:" + name, "label": f"laser scanner ({name})"})
            if with_topics and ros.node:                         # where a driver waits for drive commands
                inv["drive_topics"] = ros.drive_topics()
        for sc in inv["lidars"]:
            add("distance", "lidar:" + sc["id"], sc["label"] + ", front")
        for q, kinds in LAST.items():
            if q in inv["sources"]:
                inv["sources"][q].sort(key=lambda x: x["id"].startswith("i2c:") and x["id"].split(":")[3] in kinds)       # noqa: B023
        inv["sources"].get("temperature", []).sort(key=lambda x: ":gas_" in x["id"])      # the thermometer on a gas board is a rough one: never the first choice
        inv["sources"].get("gforce", []).sort(key=lambda s: s not in inv["sources"].get("grav_x", []))      # one for hard knocks can't feel gravity well: never the first choice
        _inventory = merge_profile(inv)
        return _inventory


# --------------------------------------------------------------------------
# Running
# --------------------------------------------------------------------------
_heard = [0.0]                       # when the app last sent anything (it sends a sign of life every second)


def link_quiet(seconds):
    """Has the app gone silent? Wi-Fi can vanish without closing the connection."""
    return not SERVICE and not SIM and _heard[0] > 0 and time.monotonic() - _heard[0] > seconds


def _watch_link():
    while not stopping.wait(0.25):
        if link_quiet(5):
            end("link")
    time.sleep(4)                    # printing may hang on the dead connection: never stay behind
    os._exit(0)


def _command(m):
    if "button" in m:
        _buttons[m["button"]] = bool(m.get("on"))
    if "slider" in m:
        _sliders[m["slider"]] = num(m.get("value"))
    if "axis" in m:
        _pad["axes"][m["axis"]] = num(m.get("value"))
    if "pad" in m:
        _pad["buttons"][m["pad"]] = bool(m.get("on"))
    if "fake" in m:
        if m.get("value") is None:
            _fake.pop(m["fake"], None)
        else:
            _fake[m["fake"]] = _faked[m["fake"]] = m["value"]
    if "jog" in m:
        motor, way = m["jog"]
        if motor in (0, 1) and way in (1, -1):
            robot.press(int(motor), int(way))
    if "place" in m and SIM:
        _place(m["place"])


def _commands():
    """Buttons, sliders and Stop come from the app on stdin. If the app goes away, stop safely."""
    try:
        for line in sys.stdin:
            _heard[0] = time.monotonic()
            try:
                m = json.loads(line)
                if isinstance(m, dict):
                    if "stop" in m:
                        return end("stop")
                    _command(m)
            except (ValueError, TypeError, KeyError, IndexError, OverflowError):      # nonsense must not make us deaf for Stop
                continue
    finally:
        end("closed")


def _picture():
    """What the laser scanner and the radar see, for the app."""
    out = dict(_view)
    if "laser" in out:
        out["laser"] = [round(d) if d is not None and d < 5000 else 0 for d in _coarse(out["laser"])]
    return out


def _telemetry():
    last, drawn, at_ = None, None, 0.0
    while not stopping.is_set():
        stopping.wait(0.12)
        if _view and time.monotonic() - at_ > 0.22:
            now = _picture()
            if now != drawn:
                drawn, at_ = now, time.monotonic()
                emit("scan", **now)
        now = sorted(set(_active.values()))
        if now != last:
            last = now
            emit("active", blocks=now)
        if _changed_live:
            names = [_changed_live.pop() for _ in range(len(_changed_live))]
            emit("live", values={n: _live[n] for n in names})


ENDINGS = {"done": "Finished: all steps are done", "stop": "Stopped by you", "block": "Stopped by the block “stop the program”",
           "error": "Stopped because of the problem above", "killed": "Stopped from outside: the robot switches off, or another program starts",
           "closed": "The connection was lost. The robot stops its wheels by itself", "link": "The connection was lost. The robot stops its wheels by itself"}


def run():
    import signal
    for sig in filter(None, (signal.SIGTERM, getattr(signal, "SIGHUP", None))):      # always end through the safe stop below
        signal.signal(sig, lambda *_: threading.Thread(target=end, args=("killed",), daemon=True).start())
    _began[0] = time.monotonic()
    use_profile()                                                # before anything can drive
    if not SERVICE:
        if "--inv" in sys.argv:                                  # started by the app: expect its first sign of life soon
            _heard[0] = time.monotonic() + 5
        for job in (_commands, _telemetry, _watch_link):
            threading.Thread(target=job, daemon=True).start()
    drive_thread = threading.Thread(target=robot.loop, daemon=True)
    drive_thread.start()
    emit("started", sim=SIM)
    if brake.cm:                                                 # look first, then drive
        threading.Thread(target=brake.watch, daemon=True).start()
        while not brake.ready.wait(0.05) and not stopping.is_set() and time.monotonic() - _began[0] < 6:
            pass
    for loop in _watchers:
        threading.Thread(target=loop, daemon=True).start()
    for s in _starters:
        s.fire()
    waiting = bool(_watchers) or bool(_messages)
    try:
        while not stopping.is_set():
            stopping.wait(0.1)
            if not waiting and not any(s.busy for s in _starters) and robot.goal == (0.0, 0.0):
                # servos keep pulsing (a servo board even by itself): stay running so that Stop can end them
                if not any(p[0] for p in pins.pwm.values()) and not any(k[0] == "pca9685" for k in list(_devices)):
                    break
    except KeyboardInterrupt:
        end("killed")
    if not stopping.is_set():
        _why.append("done")
    finished = _why[:1] == ["done"]
    time.sleep(0.15 if finished else 0)
    stopping.set()
    robot.stop()
    drive_thread.join(1)
    if robot.used:                                               # always leave the wheels standing still
        try:
            robot.output(0.0, 0.0)
            time.sleep(0.1)
        except Exception:                                        # noqa: BLE001
            pass
    if not finished:
        time.sleep(0.03)                                         # let running pulses end
        pins.all_off()
        for (kind, _bus, _addr), dev in list(_devices.items()):
            if kind == "pca9685":
                try:
                    dev.d.put(0xFD, 0x10)                        # all servos off
                except OSError:
                    pass
    _save_rows(True)
    last = threading.Timer(3, os._exit, (0,))                    # the messages below may hang on a dead connection
    last.daemon = True
    last.start()
    if robot.used and not robot.motors and ros.node and ros.stamped is None:     # nobody ever listened, so it never moved
        robot.dist = 0.0
        if _why[:1] in (["done"], ["stop"], ["block"]):
            finished, _why[:] = False, ["error"]
            report_error(BlockError(), f"Nothing listened for drive commands on {ros.topic}, so the robot did not move. "
                                       "Start the robot's driver first (Tools, Packages).")
    names, _changed = list(_changed_live), _changed_live.clear()
    if names:
        emit("live", values={n: _live[n] for n in names})
    if SIM:
        tell_robot()
    reason, seconds, cm = (_why or ["stop"])[0], round(time.monotonic() - _began[0], 1), round(robot.dist)
    emit("stopped", finished=finished, reason=reason, seconds=seconds, cm=cm)
    _log_file(f"{ENDINGS[reason]} ({seconds:.0f} s{f', {cm} cm driven' if cm else ''}).")
    os._exit(0)


if __name__ == "__main__":
    if "--probe" in sys.argv:
        i = sys.argv.index("--probe") + 1
        print("\x1e" + json.dumps(inventory(json.loads(sys.argv[i]) if len(sys.argv) > i else {}, with_topics=True), ensure_ascii=False), flush=True)
        os._exit(0)
    print(__doc__)

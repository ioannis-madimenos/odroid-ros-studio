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
    python3 blocks_runtime.py --probe [json]    print what is connected, as JSON
"""
from __future__ import annotations

import base64
import collections
import csv
import ctypes
import fcntl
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
import termios
import threading
import time
import wave

SIM = "--sim" in sys.argv
SERVICE = "--service" in sys.argv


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
            stopping.set()


class StopProgram(BaseException):
    """Raised inside block code when the program is asked to stop."""


class BlockError(Exception):
    """A problem explained in plain words."""


stopping = threading.Event()
_here = threading.local()        # block currently executed by this thread
_active = {}                     # thread id -> block id (for highlighting)
_live = {}                       # values shown in the app: label -> (value, unit)
_changed_live = set()
START = time.monotonic()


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


def wait_until(condition):
    while not condition():
        wait(0.03)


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
    if not isinstance(exc, BlockError):
        import traceback
        sys.stderr.write(traceback.format_exc())
        sys.stderr.flush()
    stopping.set()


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


def when_true(condition):
    """Fires each time the condition changes from false to true."""
    def deco(fn):
        s = _Stack(fn)

        def loop():
            before = False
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


def when_message(name):
    def deco(fn):
        _messages[name].append(_Stack(fn))
        return fn
    return deco


def send_message(name):
    emit("log", text=f"message: {name}", level="msg")
    for s in _messages[text(name)]:
        s.fire()


# --------------------------------------------------------------------------
# Showing things
# --------------------------------------------------------------------------
def say(x):
    emit("log", text=text(x), level="say")
    if SERVICE:
        print(text(x), flush=True)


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
        raise BlockError("The board can't speak yet: the program “espeak-ng” is missing. Press “Install helpers” in the app.")
    subprocess.run([exe, text(x)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False)


def beep(freq, seconds):
    freq, seconds = limit(freq, 30, 12000), limit(seconds, 0.02, 10)
    if SIM:
        emit("beep", freq=freq, seconds=seconds)
        return wait(seconds)
    if not shutil.which("aplay"):
        raise BlockError("The board has no sound player (aplay). Press “Install helpers” in the app, or use a buzzer block.")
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


def save_data(name, x):
    safe = re.sub(r"[^\w-]+", "_", text(name)) or "data"
    path = os.path.join(data_dir(), safe + ".csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "value"])
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), text(x)])


# controls on the app's screen -------------------------------------------------
_buttons, _sliders = {}, {}
_pad = {"axes": {}, "buttons": {}}
_fake = {}


def screen_button(name):
    return bool(_buttons.get(name))


def screen_slider(name):
    return _sliders.get(name, 50)


# --------------------------------------------------------------------------
# Practice world: a robot in a 4 x 3 m room
# --------------------------------------------------------------------------
class SimWorld:
    W, H, R = 400.0, 300.0, 11.0
    BOXES = [(130, 45, 42, 38), (270, 150, 40, 70), (90, 200, 60, 35)]     # x, y, w, h (cm)
    BALLS = {"red": (345, 60), "green": (40, 270), "blue": (215, 255), "yellow": (200, 30), "orange": (330, 265)}

    def __init__(self):
        self.x, self.y, self.th = 60.0, 135.0, 0.0
        self.bumped = False

    def _blocked(self, x, y):
        r = self.R
        if not (r <= x <= self.W - r and r <= y <= self.H - r):
            return True
        return any(bx - r < x < bx + w + r and by - r < y < by + h + r for bx, by, w, h in self.BOXES)

    def step(self, lin, ang, dt):
        self.th = (self.th + ang * dt) % (2 * math.pi)
        d = lin * 100 * dt
        nx, ny = self.x + math.cos(self.th) * d, self.y - math.sin(self.th) * d
        hit = d != 0 and self._blocked(nx, ny)
        if hit and not self.bumped:
            emit("log", text="Bump! The practice robot hit something.", level="warn")
        self.bumped = hit
        if not hit:
            self.x, self.y = nx, ny

    def ray(self, deg):
        """Distance in cm from the robot's edge in a direction (0 = front, 90 = left)."""
        a = self.th + math.radians(deg)
        dx, dy = math.cos(a), -math.sin(a)
        best = 1e9
        for edge, p, d in ((0, self.x, dx), (self.W, self.x, dx), (0, self.y, dy), (self.H, self.y, dy)):
            if d and (edge - p) / d > 0:
                best = min(best, (edge - p) / d)
        for bx, by, w, h in self.BOXES:
            t0, t1 = -1e9, 1e9
            for p, d, lo, hi in ((self.x, dx, bx, bx + w), (self.y, dy, by, by + h)):
                if abs(d) < 1e-9:
                    if not lo <= p <= hi:
                        t0 = 1e9
                else:
                    a0, a1 = sorted(((lo - p) / d, (hi - p) / d))
                    t0, t1 = max(t0, a0), min(t1, a1)
            if 0 < t0 <= t1:
                best = min(best, t0)
        return max(0.0, best - self.R)

    def ball(self, color):
        """(position -100..100, size %) of a coloured ball in the practice camera, or None."""
        if color not in self.BALLS:
            return None
        bx, by = self.BALLS[color]
        dist = math.hypot(bx - self.x, by - self.y)
        ang = math.degrees(math.atan2(-(by - self.y), bx - self.x) - self.th)
        ang = (ang + 180) % 360 - 180
        if abs(ang) > 32 or self.ray(ang) + self.R < dist - 8:
            return None
        return -ang / 32 * 100, min(100.0, 900 / max(dist, 9))


world = SimWorld() if SIM else None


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
                _o, flags, name, _c = struct.unpack("II32s32s", bytes(li))
                names[i] = (name.split(b"\0")[0].decode(), bool(flags & 1))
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
                raise BlockError("I can't reach the board's pins. Open Devices and fix “Access to USB devices and sensors”, then reconnect.")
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
    """A push button between the pin and ground (the board's internal resistor pulls the pin up)."""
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


def ultrasonic(trig, echo):
    """HC-SR04 style sensor. Uses the kernel's edge timestamps, so it is accurate even in Python."""
    if SIM:
        d = _sim_value("distance")
    else:
        with pins.lock:
            pins.write(trig, False)
            pin, where = pins._where(echo)
            if pin in pins.open:
                os.close(pins.open.pop(pin)[1])
            chip = os.open(where["chip"], os.O_RDWR | os.O_CLOEXEC)
            req = bytearray(struct.pack("III32si", where["line"], 1, 3, b"echo", 0))
            try:
                fcntl.ioctl(chip, _LINEEVENT, req)
            finally:
                os.close(chip)
            fd = struct.unpack_from("i", req, 44)[0]
            try:
                time.sleep(0.002)
                tp = int(num(trig))
                pins._raw(tp, 1)
                end = time.perf_counter() + 0.00001
                while time.perf_counter() < end:
                    pass
                pins._raw(tp, 0)
                rise = d = None
                until = time.monotonic() + 0.06
                while time.monotonic() < until and d is None:
                    if select.select([fd], [], [], 0.05)[0]:
                        raw = os.read(fd, 16)
                        stamp, kind = struct.unpack_from("QI", raw)
                        if kind == 1:
                            rise = stamp
                        elif rise:
                            d = (stamp - rise) / 1e9 * 34300 / 2
            finally:
                os.close(fd)
            if d is not None and not 1.5 < d < 450:
                d = None
        time.sleep(0.02)
    show_live("distance", d, "cm")
    return d


def analog(source):
    """0-100 % from an analog input (the board's own ADC pins or an ADS1115 module)."""
    if source == "auto" and not SIM:
        source = next((a["id"] for a in inventory()["analog"]), "")
    if SIM:
        x = _fake.get("analog", 50 + 50 * math.sin(time.monotonic() / 3))
    elif str(source).startswith("i2c:"):
        _t, bus, addr, ch = source.split(":")
        x = device("ads1115", int(bus), int(addr, 16)).percent(int(ch))
    else:
        m = re.fullmatch(r"iio:(\d+):(\d+)", str(source))
        found = m and _read(f"/sys/bus/iio/devices/iio:device{m[1]}/in_voltage{m[2]}_raw")
        if not found:
            raise BlockError("No analog input found. The N2 has two (pins 37 and 40, up to 1.8 V), or add an ADS1115 module.")
        x = num(found) / 4095 * 100
    show_live("analog", x, "%")
    return round(x, 1)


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
        self.addr = addr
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
        self.d = dev
        self.start()

    def start(self):
        pass


class Mpu(Sensor):
    label, quantities = "MPU motion sensor", ("tilt_fb", "tilt_lr", "turn_rate", "shake")

    def start(self):
        self.d.put(0x6B, 0)
        time.sleep(0.05)

    def read(self):
        raw = struct.unpack(">7h", self.d.get(0x3B, 14))
        ax, ay, az = (x / 16384 for x in raw[:3])
        return _motion(ax, ay, az, raw[6] / 131)


def _motion(ax, ay, az, gz=0.0):
    g = math.sqrt(ax * ax + ay * ay + az * az)
    return {"tilt_fb": math.degrees(math.atan2(-ax, math.hypot(ay, az))), "tilt_lr": math.degrees(math.atan2(ay, az)),
            "turn_rate": gz, "shake": abs(g - 1) * 100}


class Adxl345(Sensor):
    label, quantities = "ADXL345 tilt sensor", ("tilt_fb", "tilt_lr", "shake")

    def start(self):
        self.d.put(0x2D, 8)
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
        mm = self.d.u16(0x14 + 10)
        return {"distance": mm / 10 if 20 < mm < 2000 else None}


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


class Hmc5883(Sensor):
    label, quantities = "HMC5883L compass", ("heading",)

    def start(self):
        self.d.put(0x00, 0x70), self.d.put(0x02, 0x00)
        time.sleep(0.07)

    def read(self):
        x, _z, y = struct.unpack(">3h", self.d.get(0x03, 6))
        return {"heading": math.degrees(math.atan2(y, x)) % 360}


class Qmc5883(Hmc5883):
    label = "QMC5883L compass"

    def start(self):
        self.d.put(0x0B, 1), self.d.put(0x09, 0x1D)
        time.sleep(0.05)

    def read(self):
        x, y = struct.unpack("<2h", self.d.get(0x00, 4))
        return {"heading": math.degrees(math.atan2(y, x)) % 360}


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
            raise BlockError("Writing on the display needs “python3-pil” on the board. Press “Install helpers” in the app.") from None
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


DRIVERS = {"mpu": Mpu, "adxl345": Adxl345, "bno055": Bno055, "bmx280": Bmx280, "vl53l0x": Vl53l0x, "tcs34725": Tcs34725,
           "ina219": Ina219, "ads1115": Ads1115, "lm75": Lm75, "bh1750": Bh1750, "sht3x": Sht3x, "aht20": Aht20, "hmc5883": Hmc5883,
           "qmc5883": Qmc5883, "mlx90614": Mlx90614, "ds3231": Ds3231, "pca9685": Pca9685, "ssd1306": Ssd1306}


def crc8(data):
    c = 0xFF
    for x in data:
        c ^= x
        for _ in range(8):
            c = ((c << 1) ^ 0x31 if c & 0x80 else c << 1) & 0xFF
    return c


def identify(d, addr):
    """Which chip is it? Several sensors share an address, so ask the chip itself."""
    def is_(fn):
        try:
            return fn()
        except OSError:
            return False
    if addr in (0x68, 0x69):
        if is_(lambda: d.u8(0x75) in (0x68, 0x70, 0x71, 0x73, 0x98)):
            return "mpu"
        return "ds3231" if addr == 0x68 and is_(lambda: d.u8(0x12) & 0x3F == 0 and d.u8(0x0F) & 0x70 == 0) else None
    if addr in (0x76, 0x77):
        return "bmx280" if is_(lambda: d.u8(0xD0) in (0x56, 0x57, 0x58, 0x60)) else None
    if addr in (0x28, 0x29) and is_(lambda: d.u8(0x00) == 0xA0):
        return "bno055"
    if addr == 0x29:
        if is_(lambda: d.u8(0xC0) == 0xEE):
            return "vl53l0x"
        return "tcs34725" if is_(lambda: d.u8(0x92) in (0x44, 0x4D, 0x10)) else None
    if 0x48 <= addr <= 0x4B:
        return "ads1115" if is_(lambda: d.u16(2) == 0x8000 and d.u16(3) == 0x7FFF) else "lm75"
    if 0x40 <= addr <= 0x45:
        def sht():
            d.xfer(b"\xF3\x2D")
            r = d.xfer(read=3)
            return crc8(r[:2]) == r[2]
        if is_(lambda: d.u16(0) in (0x399F, 0x019F)):
            return "ina219"
        if addr >= 0x44 and is_(sht):
            return "sht3x"
        return "pca9685" if is_(lambda: d.u8(0x05) == 0xE0 and 3 <= d.u8(0xFE) <= 0xFE) else None
    return {0x23: "bh1750", 0x5C: "bh1750", 0x38: "aht20", 0x1E: "hmc5883", 0x0D: "qmc5883", 0x3C: "ssd1306", 0x3D: "ssd1306",
            0x53: "adxl345", 0x5A: "mlx90614"}.get(addr)


I2C_ADDRS = [0x0D, 0x1E, 0x23, 0x28, 0x29, 0x38, 0x3C, 0x3D, *range(0x40, 0x4C), 0x53, 0x5A, 0x5C, 0x68, 0x69, 0x76, 0x77]


def scan_i2c():
    found = []
    if os.uname().machine.startswith(("x86", "i686")) and I2cOpen is I2c:
        return found                     # never poke around on a PC's internal buses
    for path in sorted(glob.glob("/sys/class/i2c-adapter/i2c-*"), key=lambda p: int(p.rsplit("-", 1)[1])):
        bus = int(path.rsplit("-", 1)[1])
        if re.search(r"hdmi|ddc|aux|edid", _read(path + "/name"), re.I):
            continue
        found += scan_bus(bus)
    return found


def scan_bus(bus):
    found = []
    for addr in I2C_ADDRS:
        try:
            d = I2cOpen(bus, addr)
        except OSError:
            break
        try:
            d.xfer(read=1)
            kind = identify(d, addr)
            if kind:
                found.append({"bus": bus, "addr": addr, "kind": kind, "label": DRIVERS[kind].label})
        except OSError:
            pass
        finally:
            d.close()
    return found


_devices, _dev_lock = {}, threading.RLock()


def device(kind, bus, addr):
    with _dev_lock:
        key = (kind, bus, addr)
        if key not in _devices:
            try:
                _devices[key] = DRIVERS[kind](I2cOpen(bus, addr))
            except OSError as e:
                raise BlockError(f"The {DRIVERS[kind].label} doesn't answer ({e.strerror}). Check its wires.") from None
        return _devices[key]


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

    def twist(self, lin, ang):
        if not self.start():
            return
        from geometry_msgs.msg import Twist, TwistStamped
        with self.lock:
            if self.stamped is None:                             # newer robots want the version with a time stamp
                listeners = self.node.get_subscriptions_info_by_topic("/cmd_vel")
                if listeners:
                    self.stamped = any(x.topic_type.endswith("/TwistStamped") for x in listeners)
                else:
                    return                                       # nobody listens yet: Robot.loop calls again in 50 ms
            kind = TwistStamped if self.stamped else Twist
            key = "/cmd_vel " + kind.__name__
            if key not in self.pubs:
                self.pubs[key] = self.node.create_publisher(kind, "/cmd_vel", 10)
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
def open_serial(path, baud=115200):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
    speed = getattr(termios, f"B{baud}", None)
    if speed is None:
        os.close(fd)
        raise BlockError(f"This port can't run at {baud} baud.")
    a = termios.tcgetattr(fd)
    a[0] = a[1] = a[3] = 0
    a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    a[4] = a[5] = speed
    a[6][termios.VMIN], a[6][termios.VTIME] = 0, 0
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIOFLUSH)
    return fd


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
            if select.select([self.fd], [], [], 0.2)[0]:
                try:
                    self.feed(os.read(self.fd, 4096))
                except OSError:
                    return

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
    with _dev_lock:
        if path in ("auto", "", None):
            path = next((s["path"] for s in inventory()["serial"] if s["kind"] in ("values", "serial")), None)
            if not path:
                raise BlockError("No Arduino or other USB device that sends values was found. Plug it into the board's USB port.")
        if path not in _serial:
            baud = next((s.get("baud") for s in inventory()["serial"] if s["path"] == path), None)
            _serial[path] = SerialLines(path, baud or 115200)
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


class RpLidar:
    """Slamtec laser scanner, standard scan mode."""

    def __init__(self, path, baud=115200):
        self.fd = open_serial(path, baud)
        fcntl.ioctl(self.fd, 0x5417, struct.pack("I", 2))        # DTR low: motor on (A1)
        self.points, self.buf, self.stamp = {}, b"", 0
        os.write(self.fd, b"\xA5\x25")
        time.sleep(0.1)
        termios.tcflush(self.fd, termios.TCIFLUSH)
        os.write(self.fd, b"\xA5\xF0\x02\x94\x02\xC1")           # motor speed (A2/A3)
        os.write(self.fd, b"\xA5\x20")
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        head = True
        while not stopping.is_set():
            if select.select([self.fd], [], [], 0.2)[0]:
                self.buf += os.read(self.fd, 4096)
                if head:
                    i = self.buf.find(b"\xA5\x5A\x05\x00\x00\x40\x81")
                    if i < 0:
                        continue
                    self.buf, head = self.buf[i + 7:], False
                self.buf = self.parse(self.buf)
        os.write(self.fd, b"\xA5\x25")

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
            self.stamp = time.monotonic()
            i += 5
        return buf[i:]

    def scan(self):
        now = time.monotonic()
        return {a: d for a, (d, t) in list(self.points.items()) if now - t < 0.8}


_lidar = {}


def lidar_scan(source="auto"):
    """{degrees (0 front, 90 left): distance in cm}"""
    if SIM:
        return {a: world.ray(a) for a in range(0, 360, 5)}
    if source == "auto":
        source = next((s["id"] for s in inventory()["lidars"]), None)
        if not source:
            raise BlockError("No laser scanner (LiDAR) was found. Plug it into the board's USB port.")
    if source.startswith("topic:"):
        m = ros.message(source[6:], max_age=1.0)
        if m is None:
            return {}
        return {int(math.degrees(m.angle_min + i * m.angle_increment)) % 360: r * 100
                for i, r in enumerate(m.ranges) if math.isfinite(r) and m.range_min <= r <= m.range_max}
    with _dev_lock:
        if source not in _lidar:
            _tag, baud, path = source.split(":", 2)
            _lidar[source] = RpLidar(path, int(baud))
    end = time.monotonic() + 4
    while not _lidar[source].points and time.monotonic() < end and not stopping.is_set():
        time.sleep(0.05)
    return _lidar[source].scan()


LIDAR_DIRS = {"front": (0, 25), "left": (90, 30), "right": (270, 30), "back": (180, 30), "any side": (0, 180)}


def lidar(direction, source="auto"):
    mid, half = LIDAR_DIRS[direction]
    near = [d for a, d in lidar_scan(source).items() if abs((a - mid + 180) % 360 - 180) <= half]
    d = min(near) if near else None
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
    "shake": ("shaking", "%"), "heading": ("compass direction", "°"), "voltage": ("voltage", "V"), "current": ("current", "mA"),
    "latitude": ("latitude", ""), "longitude": ("longitude", ""), "gps_speed": ("GPS speed", "km/h"), "satellites": ("satellites", ""),
    "altitude": ("altitude", "m"), "battery": ("battery", "%"),
    "cpu_temp": ("board temperature", "°C"), "cpu_load": ("board load", "%"), "memory": ("memory used", "%"), "wifi": ("Wi-Fi signal", "%"),
}
# ROS message type -> what it measures
TOPIC_SENSE = {
    "sensor_msgs/msg/Range": {"distance": lambda m: m.range * 100 if math.isfinite(m.range) else None},
    "sensor_msgs/msg/Temperature": {"temperature": lambda m: m.temperature},
    "sensor_msgs/msg/RelativeHumidity": {"humidity": lambda m: m.relative_humidity * 100},
    "sensor_msgs/msg/FluidPressure": {"pressure": lambda m: m.fluid_pressure / 100},
    "sensor_msgs/msg/Illuminance": {"light": lambda m: m.illuminance},
    "sensor_msgs/msg/BatteryState": {"voltage": lambda m: m.voltage, "battery": lambda m: m.percentage * 100},
    "sensor_msgs/msg/NavSatFix": {"latitude": lambda m: m.latitude, "longitude": lambda m: m.longitude, "altitude": lambda m: m.altitude},
    "sensor_msgs/msg/MagneticField": {"heading": lambda m: math.degrees(math.atan2(m.magnetic_field.y, m.magnetic_field.x)) % 360},
    "sensor_msgs/msg/Imu": {k: (lambda m, k=k: _motion(m.linear_acceleration.x / 9.80665, m.linear_acceleration.y / 9.80665,
                                                       m.linear_acceleration.z / 9.80665, math.degrees(m.angular_velocity.z))[k])
                            for k in ("tilt_fb", "tilt_lr", "turn_rate", "shake")},
}
# names used by Arduino sketches -> what they measure
SERIAL_NAMES = {"distance": r"dist|sonar|ultra|range|^cm$", "temperature": r"temp|^t$|celsius", "humidity": r"hum|^h$|^rh$",
                "pressure": r"press|hpa|baro", "light": r"light|lux|ldr|bright", "voltage": r"volt|^v$|vbat", "current": r"amp|current|^ma$",
                "tilt_fb": r"pitch", "tilt_lr": r"roll", "heading": r"head|yaw|compass", "battery": r"^bat"}
_cache = {}


def _board_value(q):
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


def _sim_value(q):
    if q in _fake:
        return _fake[q]
    t = time.monotonic() - START
    if q == "distance":
        return round(world.ray(0), 1)
    if q == "heading":
        return round((90 - math.degrees(world.th)) % 360, 1)
    if q == "turn_rate":
        return round(math.degrees(robot.now[1]), 1)
    if q == "color":
        return "red"
    base, swing = {"temperature": (24, 3), "humidity": (45, 5), "pressure": (1013, 2), "light": (300, 150), "voltage": (11.8, 0.3),
                   "current": (450, 80), "latitude": (40.2370, 0), "longitude": (23.2840, 0), "gps_speed": (0, 0), "satellites": (9, 0),
                   "altitude": (12, 1), "battery": (80, 2)}.get(q, (0, 1))
    return round(base + swing * math.sin(t / 4), 2 if q != "latitude" and q != "longitude" else 6)


def _read_source(q, source):
    kind, _, rest = source.partition(":")
    if kind == "i2c":
        bus, addr, drv = rest.split(":")[:3]
        d = device(drv, int(bus), int(addr, 16))
        with _dev_lock:
            t, vals = _cache.get(source, (0, None))
            if time.monotonic() - t > 0.04:
                try:
                    vals = d.read()
                except OSError:                                  # a loose wire: no reading this time
                    vals = {}
                _cache[source] = (time.monotonic(), vals)
        return vals.get(q)
    if kind == "topic":
        typ = _cache.get(rest) or ros.topics().get(rest)
        if typ:
            _cache[rest] = typ
        m = ros.message(rest)
        return TOPIC_SENSE[typ][q](m) if m is not None and typ in TOPIC_SENSE else None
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
    return None


def sense(q, source="auto"):
    label, unit = QUANTITIES[q]
    if q in ("cpu_temp", "cpu_load", "memory", "wifi"):
        x = _board_value(q)
    elif SIM:
        x = _sim_value(q)
    else:
        if source == "auto":
            options = inventory()["sources"].get(q)
            if not options:
                raise BlockError(f"No sensor for {label} is connected. Plug one in, or switch to Practice to try the program without it.")
            source = options[0]["id"]
        x = _read_source(q, source)
    if isinstance(x, float) and not math.isfinite(x):            # ROS says "not measured" with NaN
        x = None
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
            raise BlockError("Camera blocks need “python3-opencv” on the board. Press “Install helpers” in the app.") from None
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
            raise BlockError("No camera was found. Plug one into the board's USB port.")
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
                raise BlockError("Finding faces needs “opencv-data” on the board. Press “Install helpers” in the app.")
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


class Robot:
    """Wheels. Sends /cmd_vel for ROS robots and/or switches motor-driver pins directly."""

    def __init__(self):
        self.top_lin, self.top_ang = 0.4, 1.8       # m/s and rad/s at 100 %
        self.goal, self.now = (0.0, 0.0), (0.0, 0.0)
        self.motors, self.used, self.dist = None, False, 0.0

    def loop(self):
        last, sent_stop, n = time.monotonic(), False, 0
        if SIM:
            emit("world", w=world.W, h=world.H, r=world.R, boxes=world.BOXES, balls=world.BALLS)
        while not stopping.is_set():
            stopping.wait(0.05)
            t = time.monotonic()
            dt, last = min(0.2, t - last), t
            self.now = (0.0, 0.0) if link_quiet(2) else self.goal          # connection hiccup: stand still
            lin, ang = self.now
            self.dist += abs(lin) * dt * 100
            if SIM:
                world.step(lin, ang, dt)
                n += 1
                if n % 2 == 0:
                    emit("robot", x=round(world.x, 1), y=round(world.y, 1), th=round(world.th, 3), d=round(world.ray(0), 1))
            elif self.used and (lin or ang or not sent_stop):
                try:
                    self.output(lin, ang)
                except Exception as e:                           # noqa: BLE001
                    self.goal = (0.0, 0.0)
                    return report_error(e, str(e) if isinstance(e, BlockError) else f"The motors can't be controlled: {e}")
                sent_stop = not (lin or ang)

    def output(self, lin, ang):
        if self.motors:
            fwd, turn = lin / self.top_lin, ang / self.top_ang
            big = max(1.0, abs(fwd) + abs(turn))
            for (a, b, en), s in zip(self.motors, ((fwd - turn) / big, (fwd + turn) / big)):
                pins.write(a, s > 0), pins.write(b, s < 0)
                if en:
                    pins.pulse(en, abs(s) * 0.01, 0.01)
        else:
            ros.twist(lin, ang)

    def ready(self):
        if self.used or SIM:
            return
        if not self.motors and not ros.start():
            raise BlockError("I don't know how to drive yet: add the block “my robot's motors are on pins …”, or install ROS 2 for a ROS robot.")
        for m in self.motors or []:                              # a wrong pin is reported before anything moves
            for p in m:
                if p:
                    pins.write(p, False)
        self.used = True

    def set(self, lin, ang):
        self.ready()
        with _goal_lock:
            if _stale():
                raise _Cancelled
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


robot = Robot()
DIRS = {"forward": (1, 0), "backward": (-1, 0), "left": (0, 1), "right": (0, -1), "forward-left": (1, 0.5), "forward-right": (1, -0.5)}


def drive(direction, speed):
    s, (a, b) = limit(speed, 0, 100) / 100, DIRS[direction]
    robot.set(a * s * robot.top_lin, b * s * robot.top_ang)


def drive_for(direction, speed, seconds):
    drive(direction, speed)
    try:
        wait(seconds)
    finally:
        robot.release()


def drive_cm(direction, cm, speed):
    """Uses the time a wheel turn takes; exact in practice mode, close enough on a real robot."""
    s, cm = max(10, limit(speed, 0, 100)), num(cm)
    if cm < 0:                                                   # "forward -5 cm" is 5 cm backward
        direction = "backward" if direction == "forward" else "forward"
    drive_for(direction, s, abs(cm) / (robot.top_lin * s))


def turn_deg(direction, degrees):
    """Turns with the motion sensor if there is one, otherwise by time."""
    degrees = num(degrees)
    if degrees < 0:
        direction, degrees = ("right" if direction == "left" else "left"), -degrees
    source = None if SIM else next((s["id"] for s in inventory()["sources"].get("turn_rate", [])), None)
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
        _here.own = getattr(_here, "own", 0) + 1
        _cancel[0] += 1                  # also ends smart driving started by another stack
        robot.goal = (0.0, 0.0)
    robot.stop()


def steer(forward, turn):
    robot.set(limit(forward, -100, 100) / 100 * robot.top_lin, -limit(turn, -100, 100) / 100 * robot.top_ang)


def motor_pins(l1, l2, le, r1, r2, re_):
    robot.motors = [tuple(int(num(p)) for p in m) for m in ((l1, l2, le), (r1, r2, re_))]


def top_speed(cm_s):
    robot.top_lin = max(0.02, num(cm_s) / 100)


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
    mine, end = _cancel[0], min(_here.__dict__.get("limits") or [math.inf])
    if wheels:
        _here.token = mine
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


def _blind():
    """The distance sensor stopped answering (not the same as "nothing in range"): never drive on an old picture."""
    if SIM:
        return False
    inv = inventory()
    if inv["lidars"]:
        src = inv["lidars"][0]["id"]
        lidar_scan()                                             # opens it when needed
        stamp = ros.latest.get(src[6:], (0, None))[0] if src.startswith("topic:") else _lidar[src].stamp
        blind = time.monotonic() - stamp > 1                     # no message; "no echo anywhere" is open space
    else:
        src = (inv["sources"].get("distance") or [{"id": ""}])[0]["id"]
        kind, _, rest = src.partition(":")
        now = time.monotonic()
        if kind == "i2c":
            blind = _cache.get(src, (0, None))[1] == {}
        elif kind == "topic":
            blind = now - ros.latest.get(rest, (0, None))[0] > 1
        elif kind == "serial":
            path, _, name = rest.rpartition("#")
            blind = now - serial_port(path).values.get(name, (None, 0))[1] > 1.5
        else:
            blind = False
    if blind:
        robot.stop()
        show_live("smart driving", "no reading from the sensor: waiting", "")
    return blind


def front_distance():
    if SIM:
        return sense("distance")
    inv = inventory()
    if inv["lidars"]:
        return lidar("front")
    return sense("distance")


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
            drive_for("backward", speed, 0.35)
            a = lidar_freest() if _has_lidar() else random.choice((-1, 1)) * random.randint(60, 130)
            turn_deg("left" if a >= 0 else "right", max(35, abs(a)))
        else:
            show_live("smart driving", "free: driving", "")
            drive("forward", speed)
    _behave(step)


def follow_color(color, speed):
    def step():
        hit = world.ball(color) if SIM else camera().blob(color)
        if not hit:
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
        if _blind():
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
    end = time.monotonic() + num(seconds)
    _here.token = _cancel[0]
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


def stop_program():
    stopping.set()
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
# What is connected?
# --------------------------------------------------------------------------
_inventory = None


def sniff_serial(path, seconds=4.5):
    """Listen to a USB serial device and work out what it is."""
    try:
        fd = open_serial(path, 115200)
    except (OSError, BlockError):
        return {"kind": "busy"}
    try:
        for baud in (115200, 460800):                            # laser scanners answer to "who are you?"
            a = termios.tcgetattr(fd)
            a[4] = a[5] = getattr(termios, f"B{baud}")
            termios.tcsetattr(fd, termios.TCSANOW, a)
            termios.tcflush(fd, termios.TCIOFLUSH)
            os.write(fd, b"\xA5\x50")
            time.sleep(0.12)
            if select.select([fd], [], [], 0.1)[0] and b"\xA5\x5A\x14" in os.read(fd, 256):
                return {"kind": "lidar", "baud": baud}
        good = None
        for baud in (115200, 9600):
            a = termios.tcgetattr(fd)
            a[4] = a[5] = getattr(termios, f"B{baud}")
            termios.tcsetattr(fd, termios.TCSANOW, a)
            termios.tcflush(fd, termios.TCIFLUSH)
            buf, end = b"", time.monotonic() + seconds
            while time.monotonic() < end:
                if select.select([fd], [], [], 0.1)[0]:
                    buf += os.read(fd, 4096)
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
        return {"kind": "serial", "baud": good or 115200, "names": []}
    except OSError:
        return {"kind": "busy"}
    finally:
        os.close(fd)


def inventory(hint=None, with_topics=False):
    """Everything block programs can use, grouped by what it measures or does."""
    global _inventory
    with _dev_lock:
        if _inventory is not None and hint is None:
            return _inventory
        if hint is None and "--inv" in sys.argv:                 # the app already looked: start right away
            try:
                with open(sys.argv[sys.argv.index("--inv") + 1]) as f:
                    _inventory = json.load(f)
                return _inventory
            except (OSError, ValueError, IndexError):
                pass
        inv = {"model": _read("/proc/device-tree/model"), "arch": os.uname().machine, "sources": {}, "pins": [], "i2c": [], "servos": [],
               "displays": [], "analog": [], "cameras": [], "lidars": [], "pads": [], "serial": [], "topics": [], "ros": False, "missing": []}

        def add(q, sid, label):
            inv["sources"].setdefault(q, []).append({"id": sid, "label": label})

        for d in scan_i2c():
            sid, name = f"i2c:{d['bus']}:0x{d['addr']:02x}:{d['kind']}", d["label"]
            inv["i2c"].append({**d, "hex": f"0x{d['addr']:02x}"})
            for q in DRIVERS[d["kind"]].quantities:
                add(q, sid, name)
            base = f"i2c:{d['bus']}:0x{d['addr']:02x}"
            if d["kind"] == "pca9685":
                inv["servos"] += [{"id": f"{base}:{c}", "label": f"servo board channel {c}"} for c in range(16)]
            if d["kind"] == "ads1115":
                inv["analog"] += [{"id": f"{base}:{c}", "label": f"ADS1115 input A{c}"} for c in range(4)]
            if d["kind"] == "ssd1306":
                inv["displays"].append({"id": base, "label": name})
        for p in sorted(glob.glob("/sys/bus/w1/devices/28-*")):
            add("temperature", "w1:" + os.path.basename(p), "DS18B20 thermometer")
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
        for port in ports:
            info = {"path": port["path"], "label": port.get("label") or re.sub(r"^usb-|-if\d+.*$", "", os.path.basename(port["path"])).replace("_", " ")}
            info.update({"kind": "microros", "names": []} if port.get("skip") else sniff_serial(port["path"]))
            inv["serial"].append(info)
            if info["kind"] == "lidar":
                inv["lidars"].append({"id": f"rplidar:{info['baud']}:{port['path']}", "label": "laser scanner (USB)"})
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
        for sc in inv["lidars"]:
            add("distance", "lidar:" + sc["id"], sc["label"] + ", front")
        _inventory = inv
        return inv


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
            stopping.set()
    time.sleep(4)                    # printing may hang on the dead connection: never stay behind
    os._exit(0)


def _commands():
    """Buttons, sliders and Stop come from the app on stdin. If the app goes away, stop safely."""
    for line in sys.stdin:
        _heard[0] = time.monotonic()
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if "stop" in m:
            break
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
                _fake[m["fake"]] = m["value"]
    stopping.set()


def _telemetry():
    last = None
    while not stopping.is_set():
        stopping.wait(0.12)
        now = sorted(set(_active.values()))
        if now != last:
            last = now
            emit("active", blocks=now)
        if _changed_live:
            names = [_changed_live.pop() for _ in range(len(_changed_live))]
            emit("live", values={n: _live[n] for n in names})


def run():
    import signal
    for sig in (signal.SIGTERM, signal.SIGHUP):                  # always end through the safe stop below
        signal.signal(sig, lambda *_: threading.Thread(target=stopping.set, daemon=True).start())
    if not SERVICE:
        if "--inv" in sys.argv:                                  # started by the app: expect its first sign of life soon
            _heard[0] = time.monotonic() + 5
        for job in (_commands, _telemetry, _watch_link):
            threading.Thread(target=job, daemon=True).start()
    drive_thread = threading.Thread(target=robot.loop, daemon=True)
    drive_thread.start()
    emit("started", sim=SIM)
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
        pass
    finished = not stopping.is_set()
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
    last = threading.Timer(3, os._exit, (0,))                    # the messages below may hang on a dead connection
    last.daemon = True
    last.start()
    names, _changed = list(_changed_live), _changed_live.clear()
    if names:
        emit("live", values={n: _live[n] for n in names})
    emit("stopped", finished=finished)
    os._exit(0)


if __name__ == "__main__":
    if "--probe" in sys.argv:
        i = sys.argv.index("--probe") + 1
        print("\x1e" + json.dumps(inventory(json.loads(sys.argv[i]) if len(sys.argv) > i else {}, with_topics=True), ensure_ascii=False), flush=True)
        os._exit(0)
    print(__doc__)

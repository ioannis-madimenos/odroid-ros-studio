"""Block programs: saving, running (practice or on the robot) and finding out what is connected.

`setup(app, srv)` gets the server module, so this file can use its SSH connection and helpers.
"""
from __future__ import annotations

import asyncio
import calendar
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

from aiohttp import web

import computer
from computer import from_file_name, move, to_file_name

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / "blocks_runtime.py"
MARK = "\x1e"
SAFE_PROGRAM = re.compile(r"^[^/\\\0.][^/\\\0]{0,59}$")
PACKAGES = {"python3-opencv", "python3-pil", "espeak-ng", "alsa-utils", "opencv-data", "python3-numpy"}
N2_PINS = {3, 5, 7, 8, 10, 11, 12, 13, 15, 16, 18, 19, 21, 22, 23, 24, 26, 27, 28, 29, 31, 32, 33, 35, 36}   # as N2_LINES in the runtime
BALLS = ("red", "green", "blue", "yellow", "orange", "purple")
TOPIC = re.compile(r"/?[A-Za-z_][A-Za-z0-9_/]{0,99}")
BOARD_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class Refused(ValueError):
    """Something in a request is not usable; the text is meant for the user."""


# --------------------------------------------------------------------------
# Checking what comes from the page, a file or the robot
# --------------------------------------------------------------------------
def _number(x, what, lo=-math.inf, hi=math.inf):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not lo <= x <= hi or not abs(x) < 1e9:
        raise Refused(f"{what} is not a usable number.")
    return x


def _numbers(x, n, what, lo=-math.inf, hi=math.inf):
    if not isinstance(x, (list, tuple)) or len(x) != n:
        raise Refused(f"{what} is not complete.")
    return [_number(v, what, lo, hi) for v in x]


def _name(x, what, empty=""):
    x = str(x if x is not None else "").strip() or empty
    if not x or len(x) > 24 or not x.isprintable() or re.search(r"[\"'`\\“”„]", x):
        raise Refused(f"{what} needs a name of at most 24 characters, without quotes.")
    return x


def clean_world(d) -> dict:
    """The practice room of a program, checked: see WORLDS in static/worlds.js for the format."""
    if not isinstance(d, dict):
        raise Refused("The practice room is damaged.")
    text = lambda x, n=40: "".join(c for c in str(x or "") if c.isprintable())[:n]  # noqa: E731
    w, h = (_number(d.get(k), "The size of the practice room", 100, 1000) for k in ("w", "h"))
    out = {"v": 1, "id": text(d.get("id")), "name": text(d.get("name")), "w": w, "h": h}
    for key, most in (("boxes", 80), ("zones", 12)):
        if not isinstance(d.get(key) or [], list) or len(d.get(key) or []) > most:
            raise Refused(f"The practice room has too many {key} (at most {most}).")
    x, y, deg = _numbers(d.get("start"), 3, "The start of the practice robot")
    out["start"] = [min(max(x, 0), w), min(max(y, 0), h), deg]
    out["boxes"] = []
    for b in d.get("boxes") or []:
        b = _numbers(b, 4, "A box in the practice room", -1000, 2000)
        if min(b[2:]) <= 0:
            raise Refused("A box in the practice room has no size.")
        out["boxes"].append(b)
    balls = d.get("balls") or {}
    if not isinstance(balls, dict) or not set(balls) <= set(BALLS):
        raise Refused("The practice room has a ball with a colour I don't know.")
    out["balls"] = {}
    for color, at in balls.items():
        x, y = _numbers(at, 2, f"The {color} ball")
        out["balls"][color] = [min(max(x, 0), w), min(max(y, 0), h)]
    out["zones"] = []
    for z in d.get("zones") or []:
        if not isinstance(z, dict):
            raise Refused("An area in the practice room is damaged.")
        x, y, zw, zh = _numbers([z.get(k) for k in "xywh"], 4, "An area in the practice room", -1000, 2000)
        color = str(z.get("color") or "")
        out["zones"].append({"id": text(z.get("id")), "name": text(z.get("name")), "x": x, "y": y, "w": zw, "h": zh,
                             "color": color if re.fullmatch(r"#[0-9a-fA-F]{3,8}|[a-z]{1,20}", color) else ""})
    fakes = d.get("fakes") or {}
    if not isinstance(fakes, dict) or len(fakes) > 60:
        raise Refused("The pretend sensors are damaged.")
    if fakes:
        out["fakes"] = {}
        for k, v in fakes.items():
            if v is not None:
                out["fakes"][text(k, 60)] = v if isinstance(v, bool) else text(v, 200) if isinstance(v, str) else _number(v, f"The pretend value of {text(k, 60)}")
    if d.get("real") is not None:            # imitates a robot that drives faster or slower than it thinks
        real = d["real"] if isinstance(d["real"], dict) else {}
        out["real"] = {k: _number(real.get(k, 1), "The speed of the practice robot", 0.1, 10) for k in ("lin", "ang")}
    return out


# the sensors a user picks from a list: the same names as in blocks_runtime.py (tests/test_api.py compares them)
PICKED = set((
    "amps20 amps30 amps5 amps50 bright clamp10 clamp20 clamp5 co2_hot co2_ir ec ec10 flame force gas grey ir_temp knob knob10 lm35 lux ma420 mic orp "
    "orp_pro other ph ph_5v pt100 rain sharp150 sharp30 sharp80 slider soil soil_long soil_prongs sonar_analog sound stick tds turbidity uv vane volt25 "
    "water_o2 water_press wind "
).split())
SWITCHES = set((
    "bumper button button_gnd conductor dirty_water edge flame_do gas_alarm hall line liquid microwave obstacle obstacle_pnp other_pin pir radar_out reed "
    "shake_arrow sound_do sw420 tilt touch vibration "
).split())
NAMED = {"matrix", "srf08", "maxsonar", "sen0590"}          # four wires, and they can't say who they are


def clean_robot(d, pins=None) -> dict:
    """The profile of the user's robot (robot.json), checked. pins: the numbers this board has (else those of the ODROID-N2)."""
    if not isinstance(d, dict) or not isinstance(d.get("drive"), dict):
        raise Refused("Tell me first how the robot moves.")
    pins, taken = set(pins or N2_PINS), {}

    def pin(n, what):
        if isinstance(n, bool) or not isinstance(n, int):
            raise Refused(f"Choose a pin number for {what}.")
        if n not in pins or not 1 <= n <= 40:
            raise Refused(f"Pin {n} can't be used for {what}: this robot can't switch it (it may be power, ground or analog).")
        if n in taken:
            raise Refused(f"Pin {n} is used twice: for {taken[n]} and for {what}.")
        taken[n] = what
        return n

    def clamp(x, what, lo, hi):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 < x < 1e9:
            raise Refused(f"{what} must be a number above 0.")
        return min(max(x, lo), hi)

    given = d["drive"]
    kind = given.get("kind")
    if kind not in ("pins", "ros", "none"):
        raise Refused("Tell me first how the robot moves.")
    drive = {"kind": kind}
    if kind == "pins":
        for side in ("left", "right"):
            p = given.get(side)
            if not isinstance(p, list) or len(p) != 3:
                raise Refused(f"The {side} motor needs its pins.")
            what = f"the {side} motor"
            speed = p[2] if p[2] is not None else 0          # 0: the driver has no speed pin
            drive[side] = [pin(p[0], what), pin(p[1], what), 0 if speed == 0 and not isinstance(speed, bool) else pin(speed, what)]
    drive["topic"] = str(given.get("topic") or "/cmd_vel").strip()
    if not TOPIC.fullmatch(drive["topic"]):
        raise Refused("The name of the drive topic is not usable. The usual one is /cmd_vel.")
    drive["top_cm_s"] = clamp(given.get("top_cm_s", 40), "The top speed", 3, 300)
    drive["top_deg_s"] = clamp(given.get("top_deg_s", 103), "The turning speed", 10, 1500)
    drive["measured"] = given.get("measured") is True

    ultra = d.get("ultra") or None
    if ultra is not None:
        if not isinstance(ultra, dict):
            raise Refused("The ultrasonic sensor needs its two pins.")
        ultra = {"trig": pin(ultra.get("trig"), "the ultrasonic sensor"), "echo": pin(ultra.get("echo"), "the ultrasonic sensor")}
    front = str(d.get("front") or "auto").strip()
    if front.startswith("ultra:"):           # the same sensor, maybe on other pins now
        front = f"ultra:{ultra['trig']}:{ultra['echo']}" if ultra else "auto"
    if len(front) > 300 or not front.isprintable() or re.search(r"[\"'\\]", front):
        raise Refused("Choose the front sensor from the list.")

    parts, names = [], set()
    if not isinstance(d.get("parts") or [], list):
        raise Refused("The list of parts is damaged.")
    for p in d.get("parts") or []:
        if not isinstance(p, dict):
            raise Refused("The list of parts is damaged.")
        name = _name(p.get("name"), "Every part")
        if name.lower() in names:
            raise Refused(f"Two parts are called {name}. Give each its own name.")
        names.add(name.lower())
        parts.append({"name": name, "pin": pin(p.get("pin"), name)})
    sensors, ids = [], set()
    if not isinstance(d.get("sensors") or [], list):
        raise Refused("The list of sensors is damaged.")
    for x in d.get("sensors") or []:
        if not isinstance(x, dict) or not re.fullmatch(r"[a-z]\w{0,7}", str(x.get("id"))) or x["id"] in ids or str(x.get("kind")) not in PICKED | SWITCHES | NAMED:
            raise Refused("The list of sensors is damaged.")
        ids.add(x["id"])
        name = _name(x.get("name"), "Every sensor")
        if name.lower() in names:
            raise Refused(f"Two things are called {name}. Give each its own name.")
        names.add(name.lower())
        s = {"id": x["id"], "kind": x["kind"], "name": name}
        if x["kind"] in SWITCHES:
            s["pin"] = pin(x.get("pin"), name)
            if x.get("flip"):
                s["flip"] = True
        elif x["kind"] in NAMED:                             # the robot finds it on the I2C wires
            if any(y["kind"] == x["kind"] for y in sensors):
                raise Refused(f"{name} is in the list twice.")
        else:
            if not re.fullmatch(r"i2c:\d+:0x[0-9a-f]{2}:[0-3](?::dfr0566)?|iio:\d+:\d+", str(x.get("at"))):
                raise Refused(f"Choose the analog input of {name}.")
            if any(y.get("at") == x["at"] for y in sensors):
                raise Refused(f"The analog input of {name} is used twice.")
            s.update(at=x["at"], supply=clamp(x.get("supply", 3.3), "The supply", 1, 24), divide=clamp(x.get("divide", 1), "The divider", 1, 20))
            cal = x.get("cal") or {}
            if not isinstance(cal, dict) or len(cal) > 6 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) <= 30 or not re.fullmatch(r"\w{1,12}", str(k)) for k, v in cal.items()):
                raise Refused(f"The calibration of {name} is damaged.")
            if cal:
                s["cal"] = {k: round(v, 4) for k, v in cal.items()}
        sensors.append(s)
    brake = d.get("brake_cm", 15)
    if brake != 0 or isinstance(brake, bool):                # 0 switches it off; a strange value must never do that
        brake = clamp(brake, "The distance for braking", 5, 100)
    return {"v": 1, "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "name": _name(d.get("name"), "The robot", "My robot"),
            "drive": drive, "front": front, "ultra": ultra, "parts": parts, "sensors": sensors, "brake_cm": brake}


def code_hash(code: str) -> str:
    """Tells the page whether the program on the robot is still the one in the editor (codeHash() in app.js)."""
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Saved programs, their earlier versions and the bin
# --------------------------------------------------------------------------
TABLE = r"[\w-]{1,80}"
STAMP = r"\d{8}T\d{12}"                      # YYYYmmddTHHMMSSffffff (UTC)
REASONS = ("words", "fix", "restore", "mission")
DAY = 86400


def make_stamp(t: float) -> str:
    whole = math.floor(t)
    return time.strftime("%Y%m%dT%H%M%S", time.gmtime(whole)) + f"{int((t - whole) * 1e6):06d}"


def stamp_time(stamp: str) -> float:
    try:
        return calendar.timegm(time.strptime(stamp[:15], "%Y%m%dT%H%M%S")) + int(stamp[15:]) / 1e6
    except ValueError:                       # looks like a date but isn't one
        return 0.0


def versions_to_keep(stamps, now: float) -> set:
    """Everything of the last 24 hours, then the newest of each day for 30 days, never more than 60."""
    keep, days = [], set()
    for s in sorted(stamps, reverse=True):
        age = now - stamp_time(s)
        day = time.strftime("%Y%m%d", time.localtime(stamp_time(s)))
        if age < DAY:
            keep.append(s)
        elif age < 30 * DAY and day not in days:
            days.add(day)
            keep.append(s)
    return set(keep[:60])


def count_blocks(program) -> int:
    """Blocks in a program, without the grey ones that only hold a default value."""
    n, todo = 0, list((program.get("blocks") or {}).get("blocks") or []) if isinstance(program.get("blocks") or {}, dict) else []
    while todo:
        b = todo.pop()
        if isinstance(b, dict):
            n += 1
            inputs = b.get("inputs")
            for link in [b.get("next"), *(inputs.values() if isinstance(inputs, dict) else ())]:
                if isinstance(link, dict) and link.get("block"):
                    todo.append(link["block"])
    return n


def read_program(path: Path) -> dict:
    """Raises ValueError when the file is damaged."""
    d = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(d, dict):
        raise ValueError("not a program")
    return d


def write_file(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    move(tmp, path)


class Library:
    """programs/<name>.json, programs/history/<name>/<stamp>[.<reason>].json and programs/deleted/<name>~<stamp>.json.
    A deleted program takes its history along (folder deleted/<name>~<stamp>).
    On Windows <name> is written with %XX for what file names can't have there: see to_file_name()."""

    def __init__(self, folder: Path):
        self.folder, self.bin = folder, folder / "deleted"

    @staticmethod
    def clean(name) -> str:
        name = str(name or "").strip()
        if not SAFE_PROGRAM.fullmatch(name):
            raise Refused("Please use a simple name (no slashes, not starting with a dot).")
        return name

    def path(self, name) -> Path:
        return self.folder / f"{to_file_name(self.clean(name))}.json"

    @staticmethod
    def same(a: Path, b: Path) -> bool:
        """One file under two names: Windows makes no difference between "Dance" and "dance"."""
        return a.exists() and b.exists() and a.samefile(b)

    def history(self, name) -> Path:
        return self.folder / "history" / self.path(name).stem

    def versions(self, name) -> dict:
        """{id: file}, newest first."""
        files = sorted(self.history(name).glob("*.json"), reverse=True)
        return {f.name[:21]: f for f in files if re.fullmatch(STAMP + r"(\.[a-z]+)?\.json", f.name)}

    def version(self, name, vid) -> Path:
        if not re.fullmatch(STAMP, str(vid or "")):
            raise Refused("That version doesn't exist any more.")
        f = self.versions(name).get(vid)
        if not f:
            raise Refused("That version doesn't exist any more.")
        return f

    def last_good(self, name):
        for vid, f in self.versions(name).items():
            try:
                read_program(f)
                return vid
            except (OSError, ValueError):
                pass
        return None

    def snapshot(self, name, new: dict, reason=""):
        """Keep the file on disk before it is overwritten, if it is worth it. Trouble here never blocks saving."""
        try:
            p, now, reason = self.path(name), time.time(), reason if reason in REASONS else ""
            if not p.exists():
                return
            old = p.read_bytes()
            try:
                program = read_program(p)
                if program == new:
                    return
                shrunk = count_blocks(new) * 2 < count_blocks(program)
            except ValueError:
                shrunk = True                # damaged: maybe something can still be read from it by hand
            have = self.versions(name)
            newest = stamp_time(next(iter(have))) if have else 0
            if not (reason or shrunk or abs(now - newest) > 300):
                return
            while make_stamp(now) in have:
                now += 1e-5
            stamp = make_stamp(now)
            write_file(self.history(name) / (stamp + (f".{reason}" if reason else "") + ".json"), old)
            keep = versions_to_keep([stamp, *have], now) | {stamp}
            for vid, f in have.items():
                if vid not in keep:
                    f.unlink(missing_ok=True)
        except Exception as exc:             # noqa: BLE001
            print(f"Could not keep the earlier version of {name!r}: {exc}", file=sys.stderr, flush=True)

    def save(self, name, data: dict, reason=""):
        try:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:           # half an emoji in a text field must not make a program unsavable
            raw = json.dumps(data).encode()
        self.snapshot(name, data, reason)
        write_file(self.path(name), raw)

    @staticmethod
    def _move_folder(src: Path, dst: Path):
        """Also into a folder that exists: versions left there by a program of the same name stay."""
        try:
            if not src.is_dir():
                return
            if Library.same(src, dst):       # only capitals change
                src.rename(dst)
                return
            dst.mkdir(parents=True, exist_ok=True)
            for f in list(src.iterdir()):
                move(f, dst / f.name)
            src.rmdir()
        except OSError as exc:
            print(f"Could not move the earlier versions {src}: {exc}", file=sys.stderr, flush=True)

    def rename(self, name, to):
        move(self.path(name), self.path(to))
        self._move_folder(self.history(name), self.history(to))

    def delete(self, name):
        p, now = self.path(name), time.time()
        self.bin.mkdir(parents=True, exist_ok=True)
        short = to_file_name(os.fsencode(self.clean(name))[:220].decode("utf-8", "ignore"))      # file names have at most 255 bytes
        while (self.bin / f"{short}~{make_stamp(now)}.json").exists():
            now += 1e-5
        target = self.bin / f"{short}~{make_stamp(now)}.json"
        move(p, target)
        self._move_folder(self.history(name), self.bin / target.stem)

    def _binned(self, file):
        """(program name, time or None) of a file in the bin; before 3.1 files had no time in their name."""
        m = re.fullmatch(rf"(.+?)(?:~({STAMP}))?\.json", str(file or ""))
        name = from_file_name(m[1]) if m else ""
        return (name, m[2] and stamp_time(m[2])) if SAFE_PROGRAM.fullmatch(name) else (None, None)

    def deleted(self) -> list:
        out = []
        for f in self.bin.glob("*.json"):
            name, when = self._binned(f.name)
            if name and f.is_file():
                out.append({"file": f.name, "name": name, "time": when or f.stat().st_mtime})
        return sorted(out, key=lambda x: -x["time"])

    def undelete(self, file) -> str:
        name = self._binned(file)[0]
        if not name or file not in {f.name for f in self.bin.glob("*.json")}:
            raise Refused("That program is not in the bin any more.")
        free, i = name, 2
        while self.path(free).exists():
            free, i = f"{name[:55].rstrip()} {i}", i + 1
        move(self.bin / file, self.path(free))
        self._move_folder(self.bin / file[:-5], self.history(free))
        return free


class Runner:
    """The one block program that is running, here (practice) or on the robot."""

    def __init__(self, srv):
        self.srv = srv
        self.proc = self.mode = self.task = None
        self.name, self.stops = "", 0
        self.coming = None        # {"name", "mode"} of the program that is asked for and does not run yet
        self.lock = asyncio.Lock()

    @property
    def running(self):
        return self.proc is not None

    @property
    def starting(self):
        return self.coming["name"] if self.coming else ""

    async def event(self, **data):
        await self.srv.studio.broadcast({"type": "blk", **data})

    async def start_practice(self, name, code, world=None):
        d = self.srv.CONFIG_DIR / "practice"
        d.mkdir(parents=True, exist_ok=True)
        (d / "program.py").write_text(code, encoding="utf-8")
        args = ["--sim"]
        if world:
            (d / "world.json").write_text(json.dumps(world, ensure_ascii=False), encoding="utf-8")
            args += ["--world", "world.json"]
        env = {**os.environ, "PYTHONPATH": str(HERE), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        if computer.WINDOWS:                 # the Python of the app, not mixed with one that is installed there
            env["PYTHONNOUSERSITE"] = "1"
            env.pop("PYTHONHOME", None)
        self.proc = await asyncio.create_subprocess_exec(
            sys.executable, "-u", str(d / "program.py"), *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env, cwd=str(d), limit=4 * 1024 * 1024, **computer.QUIET)
        self.begin(name, "practice")

    async def start_robot(self, name, code):
        srv, asked = self.srv, self.stops
        conn = srv.studio.require()
        base = await deploy_runtime(srv)
        await srv.sftp_write_text(f"{base}/program.py", code)
        # an auto-started program, or one left over from a lost connection, would fight over the same motors:
        # end it (it stops its wheels first) and wait until it is gone
        await srv.run_remote("pkill -f '[p]rogram[.]py --inv inventory[.]json'; pkill -f '[o]droid_blocks/autostart[.](py|sh)'; "
                             "for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do pgrep -f '[p]rogram[.]py --inv inventory[.]json|"
                             "[o]droid_blocks/autostart[.]py' >/dev/null || break; sleep 0.25; done", 15)
        if self.stops != asked:           # Stop was pressed meanwhile
            return
        # it waits for the first line, so Stop also counts while this is on its way; not for ever, because the connection may be gone.
        # The login files of the robot get no input (7 is ours), or a question in them would swallow that line and the Stop
        cmd = "cd ~/.odroid_blocks && read -r -t 60 _ <&7 && exec python3 -u program.py --inv inventory.json <&7 7<&-"
        proc = await conn.create_process(srv.in_bash(f"exec 7<&0; exec {srv.wrap_command(cmd)} </dev/null"), encoding="utf-8", errors="replace")
        if self.stops != asked:
            return proc.close()
        proc.stdin.write("go\n")
        self.proc = proc
        self.begin(name, "robot")

    def begin(self, name, mode):
        self.name, self.mode = name, mode
        self.task = asyncio.create_task(self.pump(self.proc))
        self.beat = asyncio.create_task(self.sign_of_life(self.proc))

    async def sign_of_life(self, proc):
        """The program on the robot stops its wheels when this goes quiet (Wi-Fi lost, laptop asleep)."""
        while self.proc is proc:
            await self.send({"ping": 1})
            await asyncio.sleep(1)

    async def pump(self, proc):
        text = lambda x: x.decode("utf-8", "replace") if isinstance(x, bytes) else x  # noqa: E731
        errors = []

        async def read_err():
            async for line in proc.stderr:
                errors.append(text(line).rstrip("\r\n"))
                del errors[:-60]

        await self.event(t="run", mode=self.mode, name=self.name)
        err_task = asyncio.create_task(read_err())
        try:
            async for line in proc.stdout:
                line = text(line).rstrip("\r\n")
                if line.startswith(MARK):
                    try:
                        await self.event(**json.loads(line[1:]))
                    except ValueError:
                        pass
                elif line:
                    await self.event(t="log", text=line, level="print")
            await asyncio.wait_for(asyncio.gather(err_task, proc.wait()), 5)
        except Exception:
            err_task.cancel()
        code = getattr(proc, "returncode", None)
        if self.proc is not proc:         # stop() gave up on it and has already told the page
            return
        self.proc = None
        await self.event(t="ended", code=code, stderr="\n".join(errors[-25:]) if code not in (0, None) or errors else "")

    async def send(self, message: dict):
        if not self.proc:
            return
        data = json.dumps(message) + "\n"
        try:
            self.proc.stdin.write(data.encode() if self.mode == "practice" else data)
        except (OSError, ConnectionError, RuntimeError):
            pass

    async def stop(self):
        """Ask nicely (the program stops its wheels first), then insist."""
        proc = self.proc
        if not proc:
            return
        await self.send({"stop": 1})
        for _ in range(35):
            if self.proc is not proc:
                return
            await asyncio.sleep(0.1)
        try:
            proc.kill() if self.mode == "practice" else proc.close()
        except Exception:
            pass
        for _ in range(20):
            if self.proc is not proc:
                return
            await asyncio.sleep(0.1)
        self.proc = None
        await self.event(t="ended", code=None, stderr="")


AUTO = "'[o]droid_blocks/autostart[.](py|sh)'"        # finds the program that started with the robot, for pgrep and pkill
AUTO_NAME = (f"{{ pgrep -f {AUTO} >/dev/null && {{ n=$(head -n 1 ~/.odroid_blocks/autostart.now 2>/dev/null || head -n 1 ~/.odroid_blocks/autostart.name 2>/dev/null); "
             'echo "${n:-A program}"; } || echo; }')             # its name while it runs, else an empty line


async def put_text(srv, path, text):
    """Write a file on the robot in one go: a lost connection never leaves half a file behind."""
    await srv.sftp_write_text(path + ".tmp", text)
    await srv.studio.sftp.posix_rename(path + ".tmp", path)


async def deploy_runtime(srv) -> str:
    """Copy the runtime to the board (only when it changed)."""
    base = srv.remote_path("~/.odroid_blocks")
    await srv.studio.sftp.makedirs(base, exist_ok=True)
    stamp = f"{srv.VERSION}-{int(RUNTIME.stat().st_mtime)}-{RUNTIME.stat().st_size}"
    try:
        if (await srv.sftp_read_text(f"{base}/version")).strip() == stamp:
            return base
    except Exception:
        pass
    await put_text(srv, f"{base}/blocks_runtime.py", RUNTIME.read_text(encoding="utf-8"))
    await srv.sftp_write_text(f"{base}/version", stamp)
    return base


def setup(app, srv):
    runner = Runner(srv)
    app["runner"] = runner
    AppError, studio = srv.AppError, srv.studio
    folder, robots = srv.CONFIG_DIR / "programs", srv.CONFIG_DIR / "robots"
    library = Library(folder)
    tasks, renaming = set(), asyncio.Lock()
    header = {"board": None, "pins": None}       # which pins the connected board has, from the last look at it

    def ok(fn, *args, status=400):
        """Call a checking function; what it refuses is told to the user."""
        try:
            return fn(*args)
        except Refused as exc:
            raise AppError(str(exc), status)

    async def body(request) -> dict:
        d = await request.json()
        if not isinstance(d, dict):
            raise AppError("I could not read that request.")
        return d

    def existing(name) -> Path:
        p = ok(library.path, name)
        if not p.exists():
            raise AppError("That program doesn't exist any more.", 404)
        return p

    async def programs(request):
        folder.mkdir(parents=True, exist_ok=True)
        items = [{"name": from_file_name(p.stem), "changed": p.stat().st_mtime} for p in folder.glob("*.json")]
        return web.json_response({"caseless": computer.WINDOWS, "programs": sorted(items, key=lambda x: -x["changed"]), "running": runner.running,
                                  "mode": runner.coming["mode"] if runner.coming and not runner.running else runner.mode, "name": runner.name, "starting": runner.starting})

    async def program_get(request):
        name = request.query.get("name")
        p = existing(name)
        try:
            return web.json_response(read_program(p))
        except ValueError:
            raise AppError("This program file is damaged.", 400, last_good=library.last_good(name))

    async def program_save(request):
        d = await body(request)
        p, data = ok(library.path, d.get("name")), d.get("data") or {}
        if not isinstance(data, dict):
            raise AppError("That is not a program.")
        if d.get("new") and p.exists():
            raise AppError("You already have a program with that name.", 409)
        library.save(library.clean(d.get("name")), data, d.get("reason"))
        return web.json_response({"ok": True})

    async def rename_start(old, new):
        """The program that starts with the robot keeps its place under its new name. Only the label changes, not the copy on the robot."""
        q = srv.shlex.quote
        try:
            async with renaming:             # one after the other, or A to B to C could end as B
                await srv.run_remote(f"cd ~/.odroid_blocks 2>/dev/null && for f in autostart.name autostart.now; do [ \"$(head -n 1 $f 2>/dev/null)\" = {q(old)} ] && "
                                     f"printf '%s\\n' {q(new)} > $f.tmp && mv $f.tmp $f; done", 5)
        except Exception as exc:             # noqa: BLE001  the program has its new name anyway
            print(f"Could not tell the robot the new name of {old!r}: {exc}", file=sys.stderr, flush=True)

    async def program_op(request):
        d = await body(request)
        op, name = d.get("op"), d.get("name")
        if op == "undelete":
            return web.json_response({"ok": True, "name": ok(library.undelete, d.get("file"), status=404)})
        if op == "restore":
            f = ok(library.version, name, d.get("id"), status=404)
            try:
                program = read_program(f)
            except ValueError:
                raise AppError("That earlier version is damaged too.")
            library.save(name, program, "restore")
            return web.json_response({"ok": True, "name": name})
        if op == "delete":
            existing(name)
            library.delete(library.clean(name))
        elif op == "rename":
            source, target = existing(name), ok(library.path, d.get("to"))
            if target.exists() and not (str(target) != str(source) and library.same(source, target)):
                raise AppError("You already have a program with that name.", 409)
            old, new = library.clean(name), library.clean(d.get("to"))
            library.rename(old, new)
            if runner.name == old:
                runner.name = new
            if studio.connected:
                task = asyncio.create_task(rename_start(old, new))      # nobody has to wait for the robot
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        else:
            raise AppError("Unknown operation")
        return web.json_response({"ok": True})

    async def history(request):
        out = []
        for vid, f in ok(library.versions, request.query.get("name")).items():
            try:
                blocks = count_blocks(read_program(f))
            except (OSError, ValueError):
                continue
            reason = f.name[22:-5]
            out.append({"id": vid, "time": stamp_time(vid), "blocks": blocks, "reason": reason})
        return web.json_response({"versions": out})

    async def version(request):
        try:
            return web.json_response(read_program(ok(library.version, request.query.get("name"), request.query.get("id"), status=404)))
        except ValueError:
            raise AppError("That earlier version is damaged too.")

    async def bin_(request):
        return web.json_response({"files": library.deleted()})

    async def run(request):
        d = await body(request)
        code, name = str(d.get("code") or ""), str(d.get("name") or "program")
        if not code.strip() or len(code) > 2_000_000:
            raise AppError("There is nothing to run yet.")
        practice = d.get("mode") != "robot"
        world = ok(clean_world, d["world"]) if practice and d.get("world") else None
        asked, coming = runner.stops, {"name": name, "mode": "practice" if practice else "robot"}
        runner.coming = coming
        try:
            if not practice:              # that takes seconds: Stop works in every window meanwhile
                await runner.event(t="starting", **coming)
            async with runner.lock:
                await runner.stop()
                if runner.stops != asked:     # Stop was pressed while this one was waiting
                    return web.json_response({"ok": True})
                if practice:
                    await runner.start_practice(name, code, world)
                else:
                    await runner.start_robot(name, code)
                if runner.stops != asked:     # Stop was pressed while it was starting
                    await runner.stop()
        finally:
            if runner.coming is coming:       # else a newer one is on its way
                runner.coming = None
        return web.json_response({"ok": True})

    async def stop(request):
        """all: the user pressed Stop, so the program that started with the robot ends too. It starts again when the robot is switched on."""
        runner.stops += 1
        runner.coming = None
        try:
            everything = (await request.json()).get("all") is True
        except (ValueError, AttributeError):      # Stop works whatever comes with it
            everything = False
        studio.stops += everything        # the jobs of Tools that are just starting
        everything = everything and studio.connected and not (runner.running and runner.mode == "robot")      # starting one on the robot has already ended it
        if not runner.running:            # the page missed the end: tell it again
            await runner.event(t="ended", code=None, stderr="")
        ends = [runner.stop()]
        if everything:
            ends.append(srv.run_remote(f"pkill -f {AUTO}; for i in $(seq 20); do pgrep -f {AUTO} >/dev/null || exit 0; sleep 0.25; done; exit 1", 15))
        res = (await asyncio.gather(*ends))[-1]
        if everything and res.exit_status != 0:
            raise AppError("The program that started with the robot does not stop. Switch the robot off.", 502)
        return web.json_response({"ok": True})

    async def send(request):
        await runner.send(await body(request))
        return web.json_response({"ok": True})

    async def inventory(request):
        """What is connected to the robot, grouped by what it measures. Chips are asked who they are."""
        studio.require()
        base = await deploy_runtime(srv)
        hw = studio.hw or await srv.scan_hardware()
        in_use = {j.spec.get("dev") for j in studio.jobs.values() if j.status == "running"}
        ports = []
        for dev in hw["devices"]:
            if dev["kind"] == "serial" and dev.get("access"):
                ports.append({"path": dev["path"], "label": dev["info"]["label"] if not dev["guessed"] else dev["chip"],
                              "skip": bool(dev["remembered"].get("microros") or dev.get("busy") or {dev["path"], dev["dev"]} & in_use
                                           or (runner.running and runner.mode == "robot")),
                              # somebody's own program may listen there: a question for a sensor could be an order for it ("r": turn right)
                              "board": dev["info"]["group"] in ("mcu", "arduino") and (not dev["guessed"] or len(dev.get("maybe") or []) == 1)
                              or "arduino" in str(dev.get("product") or "").lower(),
                              "face": request.query.get("ask") == "1"})
        hint = json.dumps({"serial": ports})
        res = await srv.run_remote(srv.wrap_command(
            f"cd ~/.odroid_blocks && python3 blocks_runtime.py --probe {srv.shlex.quote(hint)}"), 90)
        line = next((x for x in (res.stdout or "").split("\n") if x.startswith(MARK)), "")
        if not line:
            raise AppError("Could not look at the robot's devices: " + (res.stderr or "").strip()[-300:], 502)
        inv = json.loads(line[1:])
        await srv.sftp_write_text(f"{base}/inventory.json", json.dumps(inv))
        inv["boards"] = [{"key": x["key"], "label": x["info"]["label"], "group": x["info"]["group"], "microros": x["remembered"].get("microros")}
                         for x in hw["devices"] if x["kind"] == "serial" and x["info"]["group"] in ("mcu", "arduino")]
        header.update(board=board_key(), pins={p["n"] for p in inv.get("pins") or [] if isinstance(p, dict) and isinstance(p.get("n"), int)})
        inv.setdefault("robot", None)
        if inv["robot"]:
            keep_copy(inv["robot"])
        inv["robot_copy"] = not inv["robot"] and robot_copy() is not None
        # hashed there: also right for a program that an older version of this app put on the robot
        res = await srv.run_remote("cd ~/.odroid_blocks && { crontab -l 2>/dev/null | grep -c odroid_blocks; echo \"$(head -n 1 autostart.name 2>/dev/null)\"; "
                                   f"{AUTO_NAME}; sha256sum 2>/dev/null < autostart.py; }}", 10)
        count, auto, now, digest = ((res.stdout or "").split("\n") + ["", "", "", ""])[:4]
        inv["autostart_running"] = now.strip()
        inv["autostart"] = auto.strip() if count.strip() not in ("", "0") else ""
        inv["autostart_hash"] = digest.split()[0] if inv["autostart"] and digest.split() else ""
        return web.json_response(inv)

    def copy_file():
        bid = str((studio.board or {}).get("id") or "")
        return robots / f"{bid}.json" if BOARD_ID.fullmatch(bid) else None

    def robot_copy():
        """The profile of the connected robot as saved on this computer (None: there is none, or it is damaged)."""
        try:
            return clean_robot(json.loads(copy_file().read_text(encoding="utf-8")), board_pins()) if copy_file() else None
        except (OSError, ValueError):
            return None

    def keep_copy(robot):
        """The robot owns the truth; the copy helps after its memory card was written again."""
        try:
            clean_robot(robot, board_pins())
            if copy_file():
                write_file(copy_file(), json.dumps(robot, ensure_ascii=False).encode("utf-8"))
        except (OSError, ValueError) as exc:
            print(f"Could not keep a copy of the robot's settings: {exc}", file=sys.stderr, flush=True)

    def board_pins():
        return header["pins"] if header["board"] == board_key() else None

    def board_key():
        return (studio.board or {}).get("id") or (studio.board or {}).get("host")

    async def robot_save(request):
        """Remember how the robot is built: on the robot itself, with a copy on this computer."""
        studio.require()
        d = await body(request)
        if d.get("source") == "computer":
            d = robot_copy()
            if not d:
                raise AppError("There are no saved settings for this robot on this computer.", 404)
        robot = ok(clean_robot, d, board_pins())
        async with runner.lock:              # not while a program is being started
            if runner.running and runner.mode == "robot":
                raise AppError("Stop the program first.", 409)
            base = await deploy_runtime(srv)
            await put_text(srv, f"{base}/robot.json", json.dumps(robot, ensure_ascii=False))
        keep_copy(robot)
        return web.json_response(robot)

    async def autostart(request):
        """Start a program by itself whenever the robot is switched on (cron, no administrator rights needed)."""
        studio.require()
        d = await body(request)
        if not d.get("on"):
            await srv.run_remote("crontab -l 2>/dev/null | grep -v odroid_blocks | crontab -; pkill -f '[o]droid_blocks/autostart[.](py|sh)'; "
                                 "rm -f ~/.odroid_blocks/autostart.name", 15)
            return web.json_response({"ok": True, "name": "", "hash": ""})
        name, code = ok(library.clean, d.get("name")), str(d.get("code") or "")
        if not code.strip():
            raise AppError("There is nothing to run yet.")
        if (await srv.run_remote("command -v crontab", 10)).exit_status != 0:
            raise AppError("The robot has no “cron”, which starts programs by themselves. Install it in Tools, Terminal: sudo apt install cron")
        base = await deploy_runtime(srv)
        await put_text(srv, f"{base}/autostart.py", code)
        await put_text(srv, f"{base}/autostart.name", name)
        start = srv.wrap_command('cd "$HOME" && exec python3 -u "$HOME/.odroid_blocks/autostart.py" --service '
                                 '--inv "$HOME/.odroid_blocks/inventory.json"')
        await put_text(srv, f"{base}/autostart.sh", f"#!/bin/bash\ncp ~/.odroid_blocks/autostart.name ~/.odroid_blocks/autostart.now\nsleep 12\n{start} > \"$HOME/.odroid_blocks/autostart.log\" 2>&1\n")
        res = await srv.run_remote("(crontab -l 2>/dev/null | grep -v odroid_blocks; echo '@reboot bash $HOME/.odroid_blocks/autostart.sh') | crontab -", 15)
        if res.exit_status != 0:
            raise AppError("Could not set it up: " + (res.stderr or "").strip()[-200:])
        return web.json_response({"ok": True, "name": name, "hash": code_hash(code)})

    async def autostart_log(request):
        """What the program that starts with the robot said: the last 200 lines."""
        studio.require()
        res = await srv.run_remote("cd ~/.odroid_blocks 2>/dev/null && stat -c %Y autostart.log 2>/dev/null && tail -c 200000 autostart.log", 15)
        when, _, raw = (res.stdout or "").partition("\n")
        lines, told = [], None
        for line in raw.split("\n"):
            if line.startswith(MARK):        # messages for the app: only what the program said is interesting here
                try:
                    m = json.loads(line[1:])
                    told = str(m["text"] if m["t"] == "log" else m["message"] if m["t"] == "error" else "")
                except (ValueError, KeyError, TypeError):
                    continue
                if told:
                    lines.append(told)
            elif line.strip() and line != told:              # what it says is there twice: as a message and as text
                lines.append(line)
            if not line.startswith(MARK):
                told = None
        return web.json_response({"text": "\n".join(lines[-200:]), "time": int(when) if when.isdigit() else None})

    async def saved_data(request):
        """The tables that programs have saved in blocks_data: the list, or the newest part of one."""
        name, robot, most = request.query.get("name") or "", request.query.get("where") == "robot", 3_000_000
        if name and not re.fullmatch(TABLE, name):
            raise AppError("There is no table with that name.", 404)
        if robot:
            studio.require()
            if not name:
                res = await srv.run_remote("cd ~/blocks_data 2>/dev/null && stat -c '%Y %s %n' -- *.csv 2>/dev/null", 15)
                files = [m.groups() for m in re.finditer(r"^(\d+) (\d+) (.+)\.csv$", res.stdout or "", re.M) if re.fullmatch(TABLE, m[3])]
            else:
                res = await srv.run_remote(f"f=~/blocks_data/{name}.csv; stat -c %s \"$f\" && head -n 1 \"$f\" && tail -c {most} \"$f\"", 40)
                if res.exit_status:
                    raise AppError("There is no table with that name.", 404)
                size, _, rest = (res.stdout or "").partition("\n")
                head, _, text = rest.partition("\n")
        else:
            here = Path.home() / "blocks_data"
            if not name:
                files = [(p.stat().st_mtime, p.stat().st_size, p.stem) for p in here.glob("*.csv") if re.fullmatch(TABLE, p.stem)]
            else:
                try:
                    with open(here / (name + ".csv"), "rb") as f:
                        head = f.readline().decode("utf-8-sig", "replace").strip()
                        size = f.seek(0, 2)
                        f.seek(max(0, size - most))
                        text = f.read().decode("utf-8-sig", "replace")
                except FileNotFoundError:
                    raise AppError("There is no table with that name.", 404) from None
        if not name:
            return web.json_response({"files": sorted(({"name": n, "time": int(float(t)), "size": int(s)} for t, s, n in files), key=lambda x: -x["time"])[:300]})
        cut = int(size) > most
        if cut:                                          # the first line may be half a line
            text = head + "\n" + text.partition("\n")[2]
        return web.json_response({"text": text, "cut": cut, "path": f"blocks_data/{name}.csv"})

    async def on_shutdown(_app):          # before aiohttp waits for open connections
        runner.stops += 1
        await runner.stop()
        for ws in list(studio.clients):   # otherwise quitting hangs for up to a minute while the page is open
            await ws.close()

    app.on_shutdown.append(on_shutdown)
    app.add_routes([
        web.get("/api/blocks/programs", programs), web.get("/api/blocks/program", program_get),
        web.post("/api/blocks/program", program_save), web.post("/api/blocks/op", program_op),
        web.post("/api/blocks/run", run), web.post("/api/blocks/stop", stop), web.post("/api/blocks/send", send),
        web.get("/api/blocks/inventory", inventory), web.post("/api/blocks/autostart", autostart),
        web.get("/api/blocks/history", history), web.get("/api/blocks/version", version), web.get("/api/blocks/bin", bin_),
        web.post("/api/blocks/robot", robot_save), web.get("/api/blocks/autostart_log", autostart_log), web.get("/api/blocks/data", saved_data),
    ])


def install_packages_command(packages) -> str:
    names = [p for p in packages if p in PACKAGES]
    if "python3-opencv" in names:
        names += ["opencv-data"]
    if not names:
        raise ValueError("Nothing to install")
    return ("command -v apt-get >/dev/null || { echo 'This works on Ubuntu and Debian only.'; exit 1; }; "
            "sudo apt-get update; sudo apt-get install -y " + " ".join(names))



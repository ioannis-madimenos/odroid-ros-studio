"""Tests for the server and blocks_api.py: saved programs, the robot's settings, running, the start screen.

No robot and no network needed: the "robot" is a folder, and crontab, pkill and pgrep are harmless stand-ins.
"""
import asyncio
import contextlib
import errno
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    import aiohttp
    import asyncssh
except ImportError as exc:
    raise unittest.SkipTest(f"{exc.name} is not installed")
from aiohttp import web  # noqa: E402

import blocks_api as api  # noqa: E402
import blocks_runtime as rt  # noqa: E402
import server  # noqa: E402

LIVING = {"v": 1, "id": "living", "name": "Living room", "w": 400, "h": 300, "start": [60, 135, 0], "boxes": [[130, 45, 42, 38]],
          "balls": {"red": [345, 60]}, "zones": [{"id": "star", "name": "Star", "x": 10, "y": 10, "w": 40, "h": 40, "color": "#ffcc00"}],
          "fakes": {"light": 300, "pin 16": 1, "qr": "hello"}}
ROBOT = {"v": 1, "name": "Robbie", "drive": {"kind": "pins", "left": [29, 31, 32], "right": [35, 36, 26], "topic": "/cmd_vel", "top_cm_s": 40,
                                             "top_deg_s": 103, "measured": False},
         "front": "auto", "ultra": {"trig": 13, "echo": 15}, "parts": [{"name": "lamp", "pin": 11}], "brake_cm": 15}


def program(n, tag=""):
    """A program with n blocks in one stack."""
    node = None
    for i in range(n):
        node = {"type": "wait", "id": f"{tag}{i}", "inputs": {"S": {"shadow": {"type": "math_number"}}}, **({"next": {"block": node}} if node else {})}
    return {"blocks": {"languageVersion": 0, "blocks": [node] if node else []}}


class FakeRobot:
    """Looks like server.studio with a connection; the robot's home is a folder."""

    def __init__(self, home: Path):
        self.home, self.board, self.jobs, self.clients, self.scan_cancel, self.conn = home, {"id": "abc123", "host": "robot"}, {}, set(), None, None
        self.hw, self.connected, self.lock, self.events, self.commands = {"devices": []}, True, asyncio.Lock(), [], []
        self.inv = {"sources": {}, "pins": [{"n": n} for n in sorted(api.N2_PINS)]}
        self.info, self.hw_sig, self.sftp = {"home": str(home)}, None, self

    def require(self):
        if not self.connected:
            raise server.AppError("Not connected to a board.", 409)
        return self.conn

    async def broadcast(self, message):
        self.events.append(message)

    async def disconnect(self):
        self.connected = False

    async def makedirs(self, path, exist_ok=False):
        os.makedirs(path, exist_ok=exist_ok)

    async def posix_rename(self, a, b):
        os.replace(a, b)

    async def run(self, command, timeout=40):
        self.commands.append(command)
        if "--probe" in command:                 # never look at the devices of the computer that runs the tests
            f = self.home / ".odroid_blocks" / "robot.json"
            inv = {**self.inv, **({"robot": json.loads(f.read_text())} if f.exists() else {})}
            return subprocess.CompletedProcess(command, 0, api.MARK + json.dumps(inv) + "\n", "")
        r = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=20,
                           env={"HOME": str(self.home), "PATH": f"{self.home}/bin:/usr/bin:/bin"})
        r.exit_status = r.returncode
        return r


class Api(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        home = self.tmp / "robot"
        (home / "bin").mkdir(parents=True)
        for name, text in (("crontab", 'if [ "$1" = -l ]; then cat "$HOME/cron" 2>/dev/null; else cat > "$HOME/cron"; fi'), ("pkill", "exit 1"), ("pgrep", "exit 1")):
            (home / "bin" / name).write_text(f"#!/bin/sh\n{text}\n")
            (home / "bin" / name).chmod(0o755)
        self.robot = FakeRobot(home)
        self.config = self.tmp / "config"

        async def read(path):
            return Path(path).read_text(encoding="utf-8")

        async def write(path, text):
            Path(path).write_text(text, encoding="utf-8")

        async def nothing(_app):
            pass
        for name, value in {"CONFIG_DIR": self.config, "CONFIG_FILE": self.config / "config.json", "KNOWN_HOSTS": self.tmp / "ssh" / "known_hosts",
                            "studio": self.robot, "run_remote": self.robot.run, "sftp_read_text": read, "sftp_write_text": write,
                            "wrap_command": lambda c, *_a, **_k: c, "hardware_watch": nothing, "watchdog": nothing}.items():
            p = mock.patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)
        sock = server.bind_socket(0)
        port = sock.getsockname()[1]
        self.app = server.make_app(port, "secret")
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        await web.SockSite(self.runner, sock).start()
        self.http = aiohttp.ClientSession(f"http://127.0.0.1:{port}", headers={"Cookie": "studio_token=secret"})
        self.programs = self.config / "programs"

    async def asyncTearDown(self):
        await self.http.close()
        await self.runner.cleanup()

    async def get(self, path, status=200, **query):
        async with self.http.get(path, params=query) as r:
            self.assertEqual(r.status, status, await r.text())
            return await r.json() if "json" in r.content_type else await r.text()

    async def post(self, path, body, status=200):
        async with self.http.post(path, json=body) as r:
            text = await r.text()
            self.assertEqual(r.status, status, text)
            return json.loads(text)

    async def save(self, name, data, **more):
        return await self.post("/api/blocks/program", {"name": name, "data": data, **more})

    def at(self, t):
        """Pretend it is t."""
        return mock.patch.object(api.time, "time", lambda: t)

    async def versions(self, name):
        return (await self.get("/api/blocks/history", name=name))["versions"]

    # ---------- earlier versions ----------
    async def test_a_version_every_five_minutes(self):
        t = time.time()
        with self.at(t):
            await self.save("A", program(3))
        self.assertEqual(await self.versions("A"), [])
        with self.at(t + 360):
            await self.save("A", program(4))
        v = await self.versions("A")
        self.assertEqual([(x["blocks"], x["reason"]) for x in v], [(3, "")])
        self.assertAlmostEqual(v[0]["time"], t + 360, 2)
        with self.at(t + 420):
            await self.save("A", program(5))
        self.assertEqual(len(await self.versions("A")), 1, "one minute later is too soon")
        with self.at(t + 780):
            await self.save("A", program(5))
        self.assertEqual(len(await self.versions("A")), 1, "nothing changed")
        with self.at(t + 781):
            await self.save("A", program(6))
        self.assertEqual([x["blocks"] for x in await self.versions("A")], [5, 3])
        self.assertEqual(await self.get("/api/blocks/version", name="A", id=v[0]["id"]), program(3))

    async def test_a_version_before_big_changes(self):
        await self.save("A", program(9))
        await self.save("A", program(8))            # the first change always keeps one
        for data, reason, want in ((program(7), "words", "words"), (program(6), "fix", "fix"), (program(5), "nonsense", None), (program(4), "../x", None),
                                   (program(1), None, ""), (program(2), "mission", "mission"), (program(3), ["fix"], None)):
            before = await self.versions("A")
            await self.save("A", data, reason=reason)
            after = await self.versions("A")
            self.assertEqual(len(after) - len(before), 0 if want is None else 1, (reason, after))
            if want is not None:
                self.assertEqual(after[0]["reason"], want)

    async def test_many_versions_are_pruned(self):
        t = time.time()
        for i in range(100):
            with self.at(t + i * 400):               # within 12 hours
                await self.save("A", program(3, f"x{i}-"))
        v = await self.versions("A")
        self.assertEqual(len(v), 60)
        self.assertAlmostEqual(v[0]["time"], t + 99 * 400, 2)

    def test_which_versions_stay(self):
        noon = time.mktime((2025, 6, 15, 12, 0, 0, 0, 0, -1))
        stamps = [api.make_stamp(noon - h * 3600) for h in range(0, 24 * 40, 6)]
        keep = api.versions_to_keep(stamps, noon)
        ages = sorted((noon - api.stamp_time(s)) / 86400 for s in keep)
        self.assertEqual(sum(a < 1 for a in ages), 4)
        self.assertLess(ages[-1], 30)
        self.assertLessEqual(len(keep), 4 + 30)
        old = [time.strftime("%Y%m%d", time.localtime(api.stamp_time(s))) for s in keep if noon - api.stamp_time(s) >= 86400]
        self.assertEqual(len(old), len(set(old)))
        self.assertGreaterEqual(len(old), 29)
        for t in (0.0, 1750000000.123456, 1750000000.999999):
            self.assertAlmostEqual(api.stamp_time(api.make_stamp(t)), t, 5)

    async def test_trouble_with_versions_never_blocks_saving(self):
        await self.save("A", program(2))
        (self.programs / "history").write_text("a file where the folder should be")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            await self.save("A", program(3))
        self.assertIn("earlier version", err.getvalue())
        self.assertEqual(await self.get("/api/blocks/program", name="A"), program(3))

    async def test_restore_keeps_what_was_there(self):
        await self.save("A", program(5))
        await self.save("A", program(6), reason="words")
        vid = (await self.versions("A"))[0]["id"]
        await self.post("/api/blocks/op", {"op": "restore", "name": "A", "id": vid})
        self.assertEqual(await self.get("/api/blocks/program", name="A"), program(5))
        v = await self.versions("A")
        self.assertEqual([(x["blocks"], x["reason"]) for x in v], [(6, "restore"), (5, "words")])
        await self.post("/api/blocks/op", {"op": "restore", "name": "A", "id": "20200101T000000000000"}, 404)

    async def test_rename_keeps_the_history(self):
        await self.save("A", program(5))
        await self.save("A", program(6), reason="fix")
        await self.save("B", program(1))
        await self.post("/api/blocks/op", {"op": "rename", "name": "A", "to": "B"}, 409)
        await self.post("/api/blocks/op", {"op": "rename", "name": "A", "to": "C 2.0"})
        self.assertEqual([x["blocks"] for x in await self.versions("C 2.0")], [5])
        self.assertEqual(await self.versions("A"), [])
        await self.post("/api/blocks/op", {"op": "rename", "name": "gone", "to": "D"}, 404)

    # ---------- the bin ----------
    async def test_two_deleted_programs_with_the_same_name(self):
        for n in (2, 4):
            await self.save("A", program(n + 1))
            await self.save("A", program(n), reason="fix")
            await self.post("/api/blocks/op", {"op": "delete", "name": "A"})
        self.assertEqual(await self.versions("A"), [], "a new program doesn't inherit versions")
        files = (await self.get("/api/blocks/bin"))["files"]
        self.assertEqual([f["name"] for f in files], ["A", "A"])
        self.assertAlmostEqual(files[0]["time"], time.time(), delta=20)
        names = [(await self.post("/api/blocks/op", {"op": "undelete", "file": f["file"]}))["name"] for f in files]
        self.assertEqual(names, ["A", "A 2"])
        self.assertEqual(await self.get("/api/blocks/program", name="A"), program(4))
        self.assertEqual(await self.get("/api/blocks/program", name="A 2"), program(2))
        self.assertEqual([x["blocks"] for x in await self.versions("A 2")], [3], "its history comes back too")
        self.assertEqual((await self.get("/api/blocks/bin"))["files"], [])
        await self.post("/api/blocks/op", {"op": "undelete", "file": files[0]["file"]}, 404)
        self.assertEqual({p["name"] for p in (await self.get("/api/blocks/programs"))["programs"]}, {"A", "A 2"})

    async def test_bin_of_older_versions_and_long_names(self):
        (self.programs / "deleted").mkdir(parents=True)
        (self.programs / "deleted" / "Old one.json").write_text(json.dumps(program(1)))
        self.assertEqual([f["name"] for f in (await self.get("/api/blocks/bin"))["files"]], ["Old one"])
        self.assertEqual((await self.post("/api/blocks/op", {"op": "undelete", "file": "Old one.json"}))["name"], "Old one")
        long = "🤖" * 60
        await self.save(long, program(1))
        await self.save(long, program(2))
        await self.post("/api/blocks/op", {"op": "delete", "name": long})
        await self.save(long[:55], program(1))
        [f] = (await self.get("/api/blocks/bin"))["files"]
        r = await self.post("/api/blocks/op", {"op": "undelete", "file": f["file"]})
        self.assertEqual(await self.get("/api/blocks/program", name=r["name"]), program(2))

    # ---------- damaged files and names ----------
    async def test_damaged_program(self):
        await self.save("A", program(5))
        await self.save("A", program(6), reason="fix")
        await self.save("A", program(7), reason="fix")
        v = await self.versions("A")
        next((self.programs / "history" / "A").glob(v[0]["id"] + "*")).write_text('{"blo')
        for bad in ('{"blocks": {"blocks": [{"ty', "", "[1, 2]", "\udcff"):
            (self.programs / "A.json").write_bytes(bad.encode("utf-8", "surrogateescape"))
            r = await self.get("/api/blocks/program", 400, name="A")
            self.assertEqual(r, {"error": "This program file is damaged.", "last_good": v[1]["id"]})
        self.assertEqual([x["id"] for x in await self.versions("A")], [v[1]["id"]])
        await self.post("/api/blocks/op", {"op": "restore", "name": "A", "id": v[1]["id"]})
        self.assertEqual(await self.get("/api/blocks/program", name="A"), program(5))
        (self.programs / "B.json").write_text("{")
        self.assertIsNone((await self.get("/api/blocks/program", 400, name="B"))["last_good"])

    async def test_names_outside_the_folder_are_refused(self):
        await self.save("A", program(1))
        (self.config / "x.json").write_text("{}")
        for bad in ("../x", "..", ".x", "a/b", "a\\b", "", "x" * 61, "a\0b"):
            await self.get("/api/blocks/program", 400, name=bad)
            await self.get("/api/blocks/history", 400, name=bad)
            await self.post("/api/blocks/program", {"name": bad, "data": program(1)}, 400)
            for op in ("delete", "rename"):
                await self.post("/api/blocks/op", {"op": op, "name": bad, "to": "Z"}, 400)
            await self.post("/api/blocks/op", {"op": "rename", "name": "A", "to": bad}, 400)
            await self.post("/api/blocks/op", {"op": "restore", "name": "A", "id": bad}, 404)
            await self.get("/api/blocks/version", 404, name="A", id=bad)
            for file in (bad, bad + ".json", "../../x.json", "A~../../x.json"):
                await self.post("/api/blocks/op", {"op": "undelete", "file": file}, 404)
        self.assertTrue((self.config / "x.json").exists())

    async def test_requests_that_are_not_json(self):
        for body in ("{", "", "[]", '"x"'):
            for path in ("/api/blocks/program", "/api/blocks/run", "/api/blocks/robot", "/api/blocks/op", "/api/blocks/send"):
                async with self.http.post(path, data=body) as r:
                    self.assertEqual(r.status, 400, (path, body))
                    self.assertIn("could not read", (await r.json())["error"])
        async with self.http.post("/api/ui", data="{") as r:
            self.assertEqual(r.status, 400)

    async def test_text_that_is_not_real_text(self):
        data = {"blocks": {"blocks": [{"type": "say", "fields": {"X": "\ud83e"}}]}}      # half an emoji
        await self.save("A", data)
        self.assertEqual(await self.get("/api/blocks/program", name="A"), data)

    # ---------- the practice room ----------
    def test_clean_world(self):
        w = api.clean_world({**LIVING, "extra": 1})
        self.assertEqual(w, LIVING)
        self.assertEqual(api.clean_world({**LIVING, "real": {"lin": 1.4}})["real"], {"lin": 1.4, "ang": 1})
        self.assertEqual(api.clean_world({**LIVING, "fakes": {"light": None, "motion": True}})["fakes"], {"motion": True})
        nan, inf = float("nan"), float("inf")
        for bad in ([], "x", {}, {"w": 50}, {"w": 1001}, {"h": nan}, {"h": True}, {"w": "400"}, {"start": [1, 2]}, {"start": [1, 2, inf]}, {"start": None},
                    {"boxes": [[1, 2, 3]]}, {"boxes": [[1, 2, 3, nan]]}, {"boxes": [[1, 2, 0, 5]]}, {"boxes": [[1, 2, 3, 4]] * 81}, {"boxes": {"a": 1}},
                    {"boxes": [[10 ** 400, 2, 3, 4]]}, {"balls": {"pink": [1, 2]}}, {"balls": {"red": [1]}}, {"balls": [1]}, {"zones": [LIVING["zones"][0]] * 13},
                    {"zones": [5]}, {"zones": [{"x": 1}]}, {"fakes": {"light": inf}}, {"fakes": {"light": [1]}}, {"fakes": 5}, {"real": {"lin": 0}}):
            with self.assertRaises(api.Refused, msg=bad):
                api.clean_world({**LIVING, **bad} if isinstance(bad, dict) and bad else bad)
        self.assertEqual(api.clean_world({**LIVING, "zones": [{**LIVING["zones"][0], "color": "url(x)"}]})["zones"][0]["color"], "")

    @unittest.skipUnless(shutil.which("node") and (ROOT / "static" / "worlds.js").exists(), "needs node and worlds.js")
    def test_every_room_of_the_app_is_accepted(self):
        out = subprocess.run(["node", "-e", 'console.log(JSON.stringify(require("./static/worlds.js").WORLDS))'], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        for name, w in json.loads(out.stdout).items():
            clean = api.clean_world(w)
            for key in ("w", "h", "start", "boxes", "balls"):
                self.assertEqual(clean[key], w[key], name)

    async def practice(self, status=200, **body):
        """Run a program that prints its arguments and its world."""
        code = "import json, sys\nprint(json.dumps([sys.argv[1:], json.load(open(sys.argv[3])) if len(sys.argv) > 3 else None]))"
        self.robot.events.clear()
        r = await self.post("/api/blocks/run", {"name": "A", "mode": "practice", "code": code, **body}, status)
        for _ in range(200):
            if status != 200 or any(e.get("t") == "ended" for e in self.robot.events):
                break
            await asyncio.sleep(0.05)
        return r if status != 200 else json.loads(next(e["text"] for e in self.robot.events if e.get("t") == "log"))

    async def test_the_world_reaches_the_program(self):
        self.assertEqual(await self.practice(world=LIVING), [["--sim", "--world", "world.json"], LIVING])
        self.assertEqual(await self.practice(), [["--sim"], None])
        r = await self.practice(400, world={**LIVING, "w": 5})
        self.assertIn("practice room", r["error"])

    # ---------- my robot ----------
    def test_clean_robot(self):
        r = api.clean_robot({**ROBOT, "junk": 1})
        self.assertEqual({k: v for k, v in r.items() if k != "updated"}, ROBOT)
        self.assertRegex(r["updated"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        drive = lambda **k: {"drive": {**ROBOT["drive"], **k}}  # noqa: E731
        for bad in (drive(left=[2, 31, 32]), drive(left=[29, 29, 32]), drive(left=[13, 31, 32]), drive(left=["29", 31, 32]), drive(left=[29.0, 31, 32]),
                    drive(left=[0, 31, 32]), drive(left=[29, 31]), drive(left=None), drive(left=[True, 31, 32]), drive(left=[29, 31, False]), drive(kind="fly"),
                    drive(top_cm_s=0), drive(top_cm_s=-5), drive(top_cm_s="40"), drive(top_cm_s=float("nan")), drive(top_deg_s=0), drive(topic="/a b"),
                    drive(topic="/x'; rm"), {"drive": None}, {"ultra": {"trig": 13}}, {"ultra": {"trig": 11, "echo": 15}}, {"ultra": 5},
                    {"parts": [{"name": "lamp", "pin": 29}]}, {"parts": [{"name": "", "pin": 11}]}, {"parts": [{"name": 'a"b', "pin": 11}]},
                    {"parts": [{"name": "x" * 25, "pin": 11}]}, {"parts": [{"name": "Lamp", "pin": 11}, {"name": "lamp", "pin": 12}]}, {"parts": 5}, {"parts": [5]},
                    {"name": "it's"}, {"name": "a\nb"}, {"front": 'x"y'}, {"brake_cm": -1}, {"brake_cm": False}, {"brake_cm": None}, {"brake_cm": float("nan")}):
            with self.assertRaises(api.Refused, msg=bad):
                api.clean_robot({**ROBOT, **bad})
        for bad in (None, [], "x", {}):
            with self.assertRaises(api.Refused):
                api.clean_robot(bad)
        r = api.clean_robot({**ROBOT, **drive(left=[29, 31, 0], right=[35, 36, 0], top_cm_s=9999, top_deg_s=1), "brake_cm": 0})
        self.assertEqual((r["drive"]["left"], r["drive"]["right"], r["drive"]["top_cm_s"], r["drive"]["top_deg_s"], r["brake_cm"]), ([29, 31, 0], [35, 36, 0], 300, 10, 0))
        r = api.clean_robot({"drive": {"kind": "ros", "left": [1, 2, 3]}})
        self.assertNotIn("left", r["drive"])
        self.assertEqual((r["name"], r["brake_cm"], r["front"], r["parts"], r["ultra"], r["drive"]["topic"]), ("My robot", 15, "auto", [], None, "/cmd_vel"))
        self.assertEqual(api.clean_robot({**ROBOT, "front": "ultra:16:18"})["front"], "ultra:13:15", "the same sensor on new pins")
        self.assertEqual(api.clean_robot({**ROBOT, "front": "ultra:16:18", "ultra": None})["front"], "auto")
        self.assertEqual(api.clean_robot({**ROBOT, "front": "topic:/front_sonar"})["front"], "topic:/front_sonar")
        with self.assertRaises(api.Refused):
            api.clean_robot(ROBOT, pins={4, 17})
        self.assertEqual(api.clean_robot({"drive": {"kind": "none"}, "parts": [{"name": "lamp", "pin": 17}]}, pins={4, 17})["parts"][0]["pin"], 17)
        self.assertEqual(api.N2_PINS, {n for n in rt.N2_LINES if n <= 40})

    async def test_robot_settings_are_kept_twice(self):
        inv = await self.get("/api/blocks/inventory")
        self.assertEqual((inv["robot"], inv["robot_copy"]), (None, False))
        await self.post("/api/blocks/robot", {"source": "computer"}, 404)
        r = await self.post("/api/blocks/robot", ROBOT)
        on_robot = self.robot.home / ".odroid_blocks" / "robot.json"
        copy = self.config / "robots" / "abc123.json"
        self.assertEqual(json.loads(on_robot.read_text()), r)
        self.assertEqual(json.loads(copy.read_text()), r)
        inv = await self.get("/api/blocks/inventory")
        self.assertEqual((inv["robot"], inv["robot_copy"]), (r, False))
        on_robot.unlink()                            # a new memory card
        inv = await self.get("/api/blocks/inventory")
        self.assertEqual((inv["robot"], inv["robot_copy"]), (None, True))
        back = await self.post("/api/blocks/robot", {"source": "computer"})
        self.assertEqual(back["drive"], ROBOT["drive"])
        self.assertEqual(json.loads(on_robot.read_text()), back)
        on_robot.write_text(json.dumps({**r, "name": "Changed elsewhere"}))
        await self.get("/api/blocks/inventory")
        self.assertEqual(json.loads(copy.read_text())["name"], "Changed elsewhere", "the robot owns the truth")
        self.robot.board = {"id": "../../evil", "host": "x"}
        await self.post("/api/blocks/robot", ROBOT)
        self.assertEqual([p.name for p in self.tmp.rglob("*evil*")], [])

    async def test_robot_settings_refused(self):
        r = await self.post("/api/blocks/robot", {**ROBOT, "parts": [{"name": "lamp", "pin": 29}]}, 400)
        self.assertEqual(r["error"], "Pin 29 is used twice: for the left motor and for lamp.")
        self.assertFalse((self.robot.home / ".odroid_blocks").exists())
        runner = self.app["runner"]
        with mock.patch.object(runner, "proc", object()), mock.patch.object(runner, "mode", "robot"):
            r = await self.post("/api/blocks/robot", ROBOT, 409)
            self.assertEqual(r["error"], "Stop the program first.")
        self.robot.connected = False
        await self.post("/api/blocks/robot", ROBOT, 409)

    # ---------- starting with the robot ----------
    async def test_autostart_tells_which_version_is_on_the_robot(self):
        inv = await self.get("/api/blocks/inventory")
        self.assertEqual((inv["autostart"], inv["autostart_hash"]), ("", ""))
        code = 'say("γειά")\nrun()\n'
        r = await self.post("/api/blocks/autostart", {"on": True, "name": "A", "code": code})
        inv = await self.get("/api/blocks/inventory")
        self.assertEqual((inv["autostart"], inv["autostart_hash"]), ("A", r["hash"]))
        self.assertIn("autostart.sh", (self.robot.home / "cron").read_text())
        if shutil.which("node"):
            js = re.search(r"async function codeHash.*", (ROOT / "static" / "app.js").read_text(encoding="utf-8"))[0]
            out = subprocess.run(["node", "-e", f"globalThis.crypto ??= require('crypto').webcrypto; {js}\ncodeHash({json.dumps(code)}).then((x) => console.log(x))"],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(out.stdout.strip(), r["hash"], "the page computes the same: " + out.stderr)
        await self.post("/api/blocks/autostart", {"on": True, "name": "A", "code": " "}, 400)
        await self.post("/api/blocks/autostart", {"on": False})
        inv = await self.get("/api/blocks/inventory")
        self.assertEqual((inv["autostart"], inv["autostart_hash"]), ("", ""))

    async def test_what_the_autostart_program_said(self):
        self.assertEqual(await self.get("/api/blocks/autostart_log"), {"text": "", "time": None})
        f = self.robot.home / ".odroid_blocks" / "autostart.log"
        f.parent.mkdir(exist_ok=True)
        m = lambda **k: api.MARK + json.dumps(k)  # noqa: E731
        f.write_text("\n".join([m(t="started"), m(t="log", text="hi", level="say"), "hi", "hi", m(t="error", message="No camera"), m(t="live", values={}),
                                api.MARK + "{broken", "Traceback", ""]))
        r = await self.get("/api/blocks/autostart_log")
        self.assertEqual(r["text"].split("\n"), ["hi", "hi", "No camera", "Traceback"])
        self.assertAlmostEqual(r["time"], time.time(), delta=20)
        f.write_text("\n".join(f"line {i}" for i in range(1000)))
        self.assertEqual((await self.get("/api/blocks/autostart_log"))["text"].split("\n"), [f"line {i}" for i in range(800, 1000)])

    # ---------- the server around it ----------
    async def test_page_settings(self):
        r = await self.post("/api/ui", {"missions": {"star": 2}, "seen": {"wheels": {"abc": True}}, "evil": 1, "fontSize": 14})
        self.assertEqual(r, {"missions": {"star": 2}, "seen": {"wheels": {"abc": True}}, "fontSize": 14})
        r = await self.post("/api/ui", {"missions": "x", "seen": {"a": "b" * 30000}})
        self.assertEqual((r["missions"], r["seen"]), ({"star": 2}, {"wheels": {"abc": True}}))
        self.assertEqual((await self.get("/api/config"))["ui"], r)

    async def test_no_file_of_the_page_is_served_stale(self):
        html = await self.get("/")
        used = re.findall(r'(?:src|href)="/static/([^/"]+\.(?:js|css)[^"]*)"', html)
        self.assertGreater(len(used), 5)
        for name in used:
            if (ROOT / "static" / name.split("?")[0]).exists():
                self.assertRegex(name, r"\?v=\d+$")

    async def connect(self, exc, status, first=True, **more):
        fail = mock.AsyncMock(side_effect=exc)
        with mock.patch.object(asyncssh, "connect", fail if first else mock.AsyncMock(side_effect=asyncssh.HostKeyNotVerifiable("new"))), \
                mock.patch.object(asyncssh, "get_server_host_key", fail):
            return (await self.post("/api/connect", {"host": "odroid.local", "user": "odroid", **more}, status))["error"]

    async def test_connection_errors_in_plain_words(self):
        name = "I can't find a device called odroid.local on this network. (Name or service not known)"
        off = "Something answers at this address, but the login service (SSH) is off or still starting. Wait a minute and try again. ("
        silent = "Nothing answers at this address. Is the board on and on the same network? ("
        both = lambda n: OSError(f"Multiple exceptions: [Errno {n}] Connect call failed ('::1', 22, 0, 0), [Errno {n}] Connect call failed ('127.0.0.1', 22)")  # noqa: E731
        for exc, want, status in ((socket.gaierror(socket.EAI_NONAME, "Name or service not known"), name, 502),
                                  (ConnectionRefusedError(errno.ECONNREFUSED, "Connect call failed"), off + "Connect call failed)", 502), (both(errno.ECONNREFUSED), off, 502),
                                  (asyncssh.ConnectionLost("Connection lost"), off, 502), (ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"), off, 502),
                                  (asyncio.TimeoutError(), silent, 504), (OSError(errno.EHOSTUNREACH, "No route to host"), silent + "No route to host)", 504),
                                  (OSError(errno.ENETUNREACH, "Network is unreachable"), silent, 504), (both(errno.EHOSTUNREACH), silent, 504),
                                  (OSError(errno.EPERM, "Operation not permitted"), "I can't reach odroid.local. (Operation not permitted)", 502)):
            for how in ({}, {"trust": True}, {"first": False}):          # while connecting, while trusting, while asking who it is
                said = await self.connect(exc, status, **how)
                self.assertTrue(said.startswith(want), (exc, how, said))

    async def test_the_identity_of_the_board_is_still_checked(self):
        key = mock.Mock(algorithm=b"ssh-ed25519", get_fingerprint=lambda: "SHA256:abc")
        with mock.patch.object(asyncssh, "connect", mock.AsyncMock(side_effect=asyncssh.HostKeyNotVerifiable("new"))) as connect, \
                mock.patch.object(asyncssh, "get_server_host_key", mock.AsyncMock(return_value=key)):
            r = await self.post("/api/connect", {"host": "odroid.local", "user": "odroid"}, 409)
        self.assertEqual((r["need_trust"], r["fingerprint"], r["algorithm"]), (True, "SHA256:abc", "ssh-ed25519"))
        self.assertEqual(connect.call_args.kwargs["known_hosts"], str(server.KNOWN_HOSTS))
        self.assertEqual(server.KNOWN_HOSTS.read_text(), "", "nothing is trusted without asking")


if __name__ == "__main__":
    unittest.main()

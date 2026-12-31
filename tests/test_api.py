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
import shlex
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
import computer  # noqa: E402
import server  # noqa: E402

BASH = os.name != "nt" and shutil.which("bash")
needs_bash = unittest.skipUnless(BASH, "the pretend robot needs bash")
WATCHDOG, RUN_REMOTE, WRAP = server.watchdog, server.run_remote, server.wrap_command      # the tests replace them
LIVING = {"v": 1, "id": "living", "name": "Living room", "w": 400, "h": 300, "start": [60, 135, 0], "boxes": [[130, 45, 42, 38]],
          "balls": {"red": [345, 60]}, "zones": [{"id": "star", "name": "Star", "x": 10, "y": 10, "w": 40, "h": 40, "color": "#ffcc00"}],
          "fakes": {"light": 300, "pin 16": 1, "qr": "hello"}}
ROBOT = {"v": 1, "name": "Robbie", "drive": {"kind": "pins", "left": [29, 31, 32], "right": [35, 36, 26], "topic": "/cmd_vel", "top_cm_s": 40,
                                             "top_deg_s": 103, "measured": False},
         "front": "auto", "ultra": {"trig": 13, "echo": 15}, "parts": [{"name": "lamp", "pin": 11}], "sensors": [], "brake_cm": 15}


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
        self.info, self.hw_sig, self.cpu_prev, self.sftp = {"home": str(home)}, None, None, self
        self.stops, self.next_job, self.seen = 0, 1, True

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
        if not BASH:                             # on Windows its commands simply succeed
            return mock.Mock(stdout="", stderr="", returncode=0, exit_status=0)
        r = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=20,
                           env={"HOME": str(self.home), "PATH": f"{self.home}/bin:/usr/bin:/bin"})
        r.exit_status = r.returncode
        return r


class FakeProcess:
    """A program on the robot: it runs until Ctrl-C (a job) or until it is closed."""

    def __init__(self, encoding):
        self.stdin, self.stdout, self.stderr, self.returncode, self.written = self, asyncio.StreamReader(), asyncio.StreamReader(), None, []
        self.encoding, self.closed, self.over = encoding, False, asyncio.Event()

    def write(self, data):
        self.written.append(data)
        if data == b"\x03" or (isinstance(data, str) and '"stop"' in data):
            self.close()

    def close(self):
        self.closed = True
        if not self.over.is_set():
            self.over.set()
            self.stdout.feed_eof()
            self.stderr.feed_eof()

    async def wait(self, check=False):
        await self.over.wait()


class SlowLink:
    """A connection on which a new process needs a moment: until go is set."""

    def __init__(self):
        self.go, self.asked, self.started = asyncio.Event(), 0, []

    async def create_process(self, _command, encoding=None, **_more):
        self.asked += 1
        await self.go.wait()
        self.started.append(FakeProcess(encoding))
        return self.started[-1]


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

    async def test_names_that_windows_refuses(self):
        names = ["Mission 1: Wake up", "What?", 'a<b>|"*', "C: drive", "A:b", "con", "Aux.json", "LPT1 ", "dots..", "100%25 sure", "Γειά σου"]
        for windows in {os.name == "nt", True}:
            with mock.patch.object(api, "to_file_name", lambda n, w=windows: computer.to_file_name(n, w)), \
                    mock.patch.object(api, "from_file_name", lambda n, w=windows: computer.from_file_name(n, w)):
                for n, name in enumerate(names):
                    await self.save(name, program(1))
                    await self.save(name, program(n + 2), reason="fix")
                names = [n.strip() for n in names]
                self.assertEqual({p["name"] for p in (await self.get("/api/blocks/programs"))["programs"]}, set(names))
                for f in self.programs.rglob("*") if windows else ():
                    self.assertNotRegex(f.name, r'[<>:"|?*]|[. ]$')
                for n, name in enumerate(names):
                    self.assertEqual(await self.get("/api/blocks/program", name=name), program(n + 2))
                    self.assertEqual([v["blocks"] for v in await self.versions(name)], [1])
                    await self.post("/api/blocks/op", {"op": "rename", "name": name, "to": name + "?"})
                    await self.post("/api/blocks/op", {"op": "delete", "name": name + "?"})
                files = (await self.get("/api/blocks/bin"))["files"]
                self.assertEqual({f["name"] for f in files}, {n + "?" for n in names})
                for f in files:
                    self.assertEqual((await self.post("/api/blocks/op", {"op": "undelete", "file": f["file"]}))["name"], f["name"])
                    self.assertEqual([v["blocks"] for v in await self.versions(f["name"])], [1])
            shutil.rmtree(self.programs)

    @unittest.skipUnless(os.name == "nt", "only Windows makes no difference between capitals and small letters")
    async def test_only_capitals_change(self):
        await self.save("dance", program(1))
        await self.save("dance", program(2), reason="fix")
        await self.save("Other", program(1))
        await self.post("/api/blocks/op", {"op": "rename", "name": "dance", "to": "OTHER"}, 409)
        await self.post("/api/blocks/op", {"op": "rename", "name": "dance", "to": "dance"}, 409)
        await self.post("/api/blocks/op", {"op": "rename", "name": "dance", "to": "Dance"})
        r = await self.get("/api/blocks/programs")
        self.assertEqual((sorted(p["name"] for p in r["programs"]), r["caseless"]), (["Dance", "Other"], True))
        self.assertEqual([v["blocks"] for v in await self.versions("Dance")], [1])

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

    async def test_what_a_practice_program_prints(self):
        await self.post("/api/blocks/run", {"name": "p", "mode": "practice", "code": "print('a ✓')\nprint()\nprint('b')"})
        await self.until(lambda: any(e.get("t") == "ended" for e in self.robot.events))
        self.assertEqual([e["text"] for e in self.robot.events if e.get("t") == "log"], ["a ✓", "b"])

    async def test_the_world_reaches_the_program(self):
        self.assertEqual(await self.practice(world=LIVING), [["--sim", "--world", "world.json"], LIVING])
        self.assertEqual(await self.practice(), [["--sim"], None])
        r = await self.practice(400, world={**LIVING, "w": 5})
        self.assertIn("practice room", r["error"])

    # ---------- my robot ----------
    def test_sensors_that_were_picked(self):
        import blocks_runtime as rt
        self.assertEqual((api.PICKED, api.SWITCHES), (set(rt.PICKED), set(rt.SWITCHES)), "both files know the same sensors")
        soil, pir = {"id": "s1", "kind": "soil", "name": "Plant", "at": "i2c:1:0x48:0", "supply": 3.3, "divide": 1, "cal": {"dry": 2.5, "wet": 1.2}}, {"id": "s2", "kind": "pir", "name": "Door", "pin": 22}
        self.assertEqual(api.clean_robot({**ROBOT, "sensors": [{**soil, "x": 1}, pir]})["sensors"], [soil, pir])
        for bad in ([5], 5, [{**soil, "kind": "bomb"}], [{**soil, "id": "a b"}], [soil, soil], [soil, {**soil, "id": "s2", "name": "B"}], [{**soil, "at": "/etc/passwd"}], [{**soil, "cal": {"dry": "x"}}], [{**soil, "cal": {"dry": float("nan")}}],
                    [{**soil, "name": "Lamp"}], [{**pir, "pin": 11}], [{**pir, "pin": 29}], [{**pir, "pin": "22"}], [{**soil, "supply": -1}]):
            with self.assertRaises(api.Refused, msg=bad):
                api.clean_robot({**ROBOT, "sensors": bad})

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
    @needs_bash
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

    @needs_bash
    async def test_a_new_name_reaches_the_robot(self):
        for n in ("A", "B"):
            await self.save(n, program(1))
        code, base = "run()\n", self.robot.home / ".odroid_blocks"
        r = await self.post("/api/blocks/autostart", {"on": True, "name": "A", "code": code})
        self.app["runner"].name = "A"

        async def rename(name, to, expect):
            await self.post("/api/blocks/op", {"op": "rename", "name": name, "to": to})
            await asyncio.sleep(0.1)
            inv = await self.get("/api/blocks/inventory")
            self.assertEqual((inv["autostart"], inv["autostart_hash"]), (expect, r["hash"]))
        await rename("B", "C", "A")                  # another program
        await rename("A", "it's $(touch x) γ", "it's $(touch x) γ")
        self.assertEqual((await self.get("/api/blocks/programs"))["name"], "it's $(touch x) γ", "the running program too")
        self.assertEqual((base / "autostart.py").read_text(), code)
        self.assertFalse((base / "x").exists())
        with mock.patch.object(server, "run_remote", side_effect=OSError("link lost")), mock.patch("sys.stderr"):
            await self.post("/api/blocks/op", {"op": "rename", "name": "C", "to": "D"})
            await asyncio.sleep(0.1)
        self.robot.connected = False
        await self.post("/api/blocks/op", {"op": "rename", "name": "D", "to": "E"})
        self.assertTrue((self.programs / "E.json").exists())

    @needs_bash
    async def test_only_the_users_stop_ends_the_program_that_started_with_the_robot(self):
        home, on = self.robot.home, self.robot.home / "on"
        for name, text in (("pgrep", 'case "$*" in *autostart*) test -e "$HOME/on";; *) exit 1;; esac'), ("sleep", "exit 0"),
                           ("pkill", 'case "$*" in *autostart*) test -e "$HOME/stuck" || rm "$HOME/on";; esac')):
            (home / "bin" / name).write_text(f"#!/bin/sh\n{text}\n")
            (home / "bin" / name).chmod(0o755)
        running = lambda: self.get("/api/blocks/inventory")  # noqa: E731
        await self.post("/api/blocks/autostart", {"on": True, "name": "A", "code": "run()"})
        cron = (home / "cron").read_text()
        self.assertEqual((await running())["autostart_running"], "")
        on.touch()
        self.assertEqual((await running())["autostart_running"], "A")
        self.assertEqual((await self.get("/api/board/stats"))["autostart_running"], "A")
        (home / "bin" / "sort").write_text("#!/bin/sh\ncat >/dev/null\n")             # a robot that does not tell the speed of its processor
        (home / "bin" / "sort").chmod(0o755)
        stats = await self.get("/api/board/stats")
        self.assertEqual((stats["autostart_running"], stats["freq"]), ("A", 0))
        (home / "bin" / "sort").unlink()
        (home / ".odroid_blocks" / "autostart.now").write_text("Older\n")          # the choice was changed while it runs
        inv = await running()
        self.assertEqual((inv["autostart"], inv["autostart_running"], len(inv["autostart_hash"])), ("A", "Older", 64))
        await self.post("/api/blocks/stop", {})
        self.assertTrue(on.exists(), "the app itself never ends it")
        async with self.http.post("/api/blocks/stop") as r:
            self.assertEqual(r.status, 200, "Stop works without any words")
        await self.post("/api/blocks/stop", {"all": True})
        self.assertFalse(on.exists())
        self.assertEqual((await self.get("/api/board/stats"))["autostart_running"], "")
        self.assertEqual((home / "cron").read_text(), cron, "it starts again with the robot")
        on.touch()
        (home / "stuck").touch()
        self.assertIn("Switch the robot off", (await self.post("/api/blocks/stop", {"all": True}, 502))["error"])
        self.robot.connected = False
        await self.post("/api/blocks/stop", {"all": True})

    async def test_stop_also_ends_the_runs_that_wait(self):
        code = "import sys\nfor line in sys.stdin:\n    if 'stop' in line:\n        break\n"
        runs = [asyncio.create_task(self.post("/api/blocks/run", {"name": "A", "mode": "practice", "code": code})) for _ in range(6)]
        started = lambda: sum(e.get("t") == "run" for e in self.robot.events)  # noqa: E731
        while not started():
            await asyncio.sleep(0.005)
        await self.post("/api/blocks/stop", {})
        n = started()
        await asyncio.gather(*runs)
        self.assertLessEqual(started(), n + 1, "at most the one that was already starting")
        self.assertFalse((await self.get("/api/blocks/programs"))["running"])

    async def until(self, what):
        for _ in range(400):
            if what():
                return
            await asyncio.sleep(0.01)
        self.fail("waited too long")

    async def test_stop_while_a_program_is_on_its_way_to_the_robot(self):
        link = self.robot.conn = SlowLink()
        run, real, gate = {"name": "A", "mode": "robot", "code": "run()"}, self.robot.run, asyncio.Event()
        state = lambda: self.get("/api/blocks/programs")  # noqa: E731

        async def slow(command, timeout=40):
            if "[p]rogram[.]py" in command:
                await gate.wait()
            return await real(command, timeout)
        with mock.patch.object(server, "run_remote", slow):
            start = asyncio.create_task(self.post("/api/blocks/run", run))
            await self.until(lambda: self.app["runner"].starting)
            r = await state()
            self.assertEqual((r["starting"], r["mode"], r["running"]), ("A", "robot", False), "a page that is loaded now can offer Stop")
            await self.post("/api/blocks/stop", {})
            self.assertEqual((await state())["starting"], "")
            gate.set()
            await start
            self.assertEqual(link.asked, 0, "stopped before the program was started")
        start = asyncio.create_task(self.post("/api/blocks/run", run))
        await self.until(lambda: link.asked)
        await self.post("/api/blocks/stop", {})
        link.go.set()
        await start
        self.assertEqual((link.started[0].written, link.started[0].closed), ([], True), "stopped at the last moment: it was never told to go")
        self.assertFalse(any(e.get("t") == "run" for e in self.robot.events))
        await self.post("/api/blocks/run", run)
        self.assertEqual(link.started[1].written[0], "go\n")
        self.assertEqual([(await state())[k] for k in ("running", "starting")], [True, ""])
        await self.post("/api/blocks/stop", {})
        self.assertFalse((await state())["running"])

    async def test_stop_also_counts_for_jobs_that_are_starting(self):
        link = self.robot.conn = SlowLink()
        link.go.set()
        job = {"kind": "custom", "command": "sleep 99"}
        running = lambda: [j.id for j in self.robot.jobs.values() if j.status == "running"]  # noqa: E731
        await self.post("/api/jobs", job)
        with mock.patch.object(FakeProcess, "write", lambda *_a: None):         # it needs a while to end
            again = asyncio.create_task(self.post("/api/jobs/1/restart", {}))
            await asyncio.sleep(0.1)
            await self.post("/api/jobs/stop_all", {})
        link.started[0].close()
        await again
        self.assertEqual((running(), link.asked), ([], 1), "Restart, then Stop: it does not start again")
        for path, body in (("/api/jobs/stop_all", {}), ("/api/blocks/stop", {"all": True})):       # Tools, and the other screens
            link.go.clear()
            n = link.asked
            start = asyncio.create_task(self.post("/api/jobs", job))
            await self.until(lambda: link.asked > n)
            await self.post(path, body)
            link.go.set()
            await start
            await self.until(lambda: not running())
        await self.post("/api/jobs", job)
        self.assertEqual(len(running()), 1, "the next one runs")
        await self.post("/api/jobs/stop_all", {})
        await self.until(lambda: not running())

    async def test_a_job_starts_again_once_and_its_own_stop_counts(self):
        link = self.robot.conn = SlowLink()
        link.go.set()
        running = lambda: [j.id for j in self.robot.jobs.values() if j.status == "running"]  # noqa: E731
        await self.post("/api/jobs", {"kind": "custom", "command": "sleep 99"})
        with mock.patch.object(FakeProcess, "write", lambda *_a: None):         # it needs a while to end
            first = asyncio.create_task(self.post("/api/jobs/1/restart", {}))
            await asyncio.sleep(0.1)
            second = asyncio.create_task(self.post("/api/jobs/1/restart", {}))
            await asyncio.sleep(0.1)
        link.started[0].close()
        await asyncio.gather(first, second)
        self.assertEqual((running(), link.asked), ([2], 2), "two clicks on Restart: one new copy")
        with mock.patch.object(FakeProcess, "write", lambda *_a: None):
            again = asyncio.create_task(self.post("/api/jobs/2/restart", {}))
            await asyncio.sleep(0.1)
            await self.post("/api/jobs/2/stop", {})
        link.started[1].close()
        await again
        self.assertEqual((running(), link.asked), ([], 2), "Restart, then its own Stop")
        link.go.clear()
        again = asyncio.create_task(self.post("/api/jobs/2/restart", {}))
        await self.until(lambda: link.asked == 3)
        await self.post("/api/jobs/2/stop", {})
        link.go.set()
        await again
        await self.until(lambda: not running())
        await self.post("/api/jobs/2/restart", {})
        self.assertEqual(len(running()), 1, "a Stop from before does not count")

    async def test_the_commands_fit_every_login_shell(self):
        said = []

        async def run(command, check=False):
            said.append(command)
        self.robot.conn = mock.Mock(run=run)
        loop = "for i in $(seq 2); do echo \"it's $i\"; done; exit 3"
        await RUN_REMOTE(loop)
        for shell in filter(shutil.which, ("sh", "bash", "zsh", "fish") if BASH else ()):      # "bash" of Windows is WSL
            r = subprocess.run([shell, "-c", said[0]], capture_output=True, text=True, timeout=20, env={"HOME": str(self.tmp), "PATH": os.environ["PATH"]})
            self.assertEqual((r.stdout, r.returncode), ("it's 1\nit's 2\n", 3), (shell, r.stderr))
        self.assertEqual(shlex.split(said[0]), ["bash", "-c", loop])

    @needs_bash
    async def test_the_login_files_of_the_robot_never_get_what_is_meant_for_the_program(self):
        link, home = SlowLink(), self.robot.home
        link.go.set()
        self.robot.conn, said, create = link, [], link.create_process

        async def note(command, **more):
            said.append(command)
            return await create(command, **more)
        link.create_process = note
        with mock.patch.object(server, "wrap_command", WRAP):
            await self.post("/api/blocks/run", {"name": "A", "mode": "robot", "code": "import sys\nprint('got', sys.stdin.read().split())"})
        await self.post("/api/blocks/stop", {})
        (home / ".bash_profile").write_text("read -t 5 which\nread -t 5 robot\n")
        (home / ".odroid_blocks" / "inventory.json").write_text("{}")
        env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
        r = subprocess.run(["sh", "-c", said[0]], input="go\nping\nstop\n", capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(r.stdout, "got ['ping', 'stop']\n", r.stderr)
        self.assertIn(" -t 60 ", said[0])
        with subprocess.Popen(["sh", "-c", said[0].replace(" -t 60 ", " -t 1 ")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as p:
            try:
                self.assertNotEqual(await asyncio.to_thread(p.wait, 15), 0, "without the first line it ends by itself")
                self.assertEqual(p.stdout.read(), b"")
            finally:
                p.kill()

    async def test_a_program_that_waits_for_its_turn_is_told_to_every_window(self):
        link, runner = SlowLink(), self.app["runner"]
        self.robot.conn = link
        run = lambda name: asyncio.create_task(self.post("/api/blocks/run", {"name": name, "mode": "robot", "code": "run()"}))  # noqa: E731
        first = run("A")
        await self.until(lambda: link.asked)
        self.assertEqual([e for e in self.robot.events if e.get("t") == "starting"], [{"type": "blk", "t": "starting", "name": "A", "mode": "robot"}])
        await self.post("/api/blocks/stop", {})
        second = run("B")
        await self.until(lambda: runner.starting == "B")
        r = await self.get("/api/blocks/programs")
        self.assertEqual((r["starting"], r["mode"], r["running"]), ("B", "robot", False), "A is not over yet")
        link.go.set()
        await asyncio.gather(first, second)
        r = await self.get("/api/blocks/programs")
        self.assertEqual((r["starting"], r["name"], r["running"]), ("", "B", True))
        await self.post("/api/blocks/stop", {})

    async def test_a_second_window_does_not_end_the_connection_of_the_first(self):
        class Conn:
            def __init__(self):
                self.closed = False

            def is_closed(self):
                return self.closed

            def close(self):
                self.closed = True

            async def wait_closed(self):
                pass

            async def start_sftp_client(self):
                return mock.Mock()

            async def run(self, _command, check=False):
                return mock.Mock(stdout="/home/odroid\n\n\nUbuntu\naarch64\nrobbie\n")
        made, studio, told, robbie = [], server.Studio(), [], {"host": "10.9.9.1", "user": "odroid"}

        async def login(host, port, password=None, **_more):
            if not password:
                raise asyncssh.PermissionDenied("no")
            made.append(Conn())
            return made[-1]

        async def broadcast(message):
            told.append(message["connected"])
        studio.broadcast = broadcast
        with mock.patch.object(server, "studio", studio), mock.patch.object(asyncssh, "connect", login):
            st = await self.post("/api/connect", {**robbie, "password": "ok"})
            for more in ({"id": st["board"]["id"]}, robbie, {**robbie, "password": "ok"}):
                self.assertEqual(await self.post("/api/connect", more), st, "already connected to it")
            self.assertEqual((len(made), made[0].closed, told), (1, False, [True]))
            await self.post("/api/connect", {"host": "10.9.9.2", "user": "odroid"}, 401)
            self.assertEqual((made[0].closed, told), (True, [True, False]), "another robot: everybody hears at once that the first one is gone")
            await self.post("/api/connect", {**robbie, "password": "ok"})
            made[1].closed = True
            await self.post("/api/connect", {**robbie, "password": "ok"})
            self.assertEqual(len(made), 3, "a connection that is gone is made again")

    async def test_a_robot_that_drops_off_right_after_a_slow_connect_is_noticed(self):
        conn, studio, told, naps = mock.Mock(), server.Studio(), [], []
        conn.is_closed.return_value = False
        conn.start_sftp_client = mock.AsyncMock()
        conn.run = mock.AsyncMock(return_value=mock.Mock(stdout="/home/odroid\n\n\nUbuntu\naarch64\nrobbie\n"))

        async def broadcast(message):
            told.append((message["connected"], message.get("lost", {}).get("host")))

        async def nap(_s):
            naps.append(1)
            if len(naps) == 1:             # the look of the watchdog falls into the time of connecting
                await studio.lock.acquire()
            elif len(naps) == 2:
                studio.lock.release()
                await self.post("/api/connect", {"host": "10.9.9.1", "user": "odroid", "password": "ok"})
                conn.is_closed.return_value = True
            elif len(naps) == 4:
                raise asyncio.CancelledError
        studio.broadcast = broadcast
        with mock.patch.object(server, "studio", studio), mock.patch.object(asyncssh, "connect", mock.AsyncMock(return_value=conn)), \
                mock.patch.object(server.asyncio, "sleep", nap), contextlib.suppress(asyncio.CancelledError):
            await WATCHDOG(None)
        self.assertEqual(told, [(True, None), (False, "10.9.9.1")], "told once")

    async def test_the_watchdog_waits_while_somebody_connects(self):
        self.robot.conn, naps = None, []

        async def nap(_s):
            naps.append(1)
            if len(naps) == 2:             # another window ends the connection to make a new one
                self.robot.connected = False
                await self.robot.lock.acquire()
            elif len(naps) == 3:
                self.robot.connected = True
                self.robot.lock.release()
            elif len(naps) == 5:
                raise asyncio.CancelledError
        with mock.patch.object(server.asyncio, "sleep", nap), contextlib.suppress(asyncio.CancelledError):
            await WATCHDOG(None)
        self.assertEqual(self.robot.events, [])

    async def test_only_a_lost_connection_is_called_lost(self):
        for conn, lost in ((object(), True), (None, False)):
            self.robot.connected, self.robot.conn = True, conn
            self.robot.events.clear()
            naps = iter((None, None))

            async def nap(_s):
                if next(naps, 1):
                    raise asyncio.CancelledError
                if self.naps:
                    self.robot.connected = False
                self.naps += 1
            self.naps = 0
            with mock.patch.object(server.asyncio, "sleep", nap), contextlib.suppress(asyncio.CancelledError):
                await WATCHDOG(None)
            self.assertEqual(["lost" in e for e in self.robot.events], [lost])

    @needs_bash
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

    @staticmethod
    def windows_error(number):
        if os.name == "nt":
            return OSError(None, "what Windows says", None, number)
        e = OSError(errno.EINVAL, "what Windows says")
        e.winerror = number
        return e

    async def test_connection_errors_in_plain_words(self):
        name = "I can't find a device called odroid.local on this network. (Name or service not known)"
        off = "Something answers at this address, but the login service (SSH) is off or still starting. Wait a minute and try again. ("
        silent = "Nothing answers at this address. Is the robot on and on the same network? ("
        both = lambda n: OSError(f"Multiple exceptions: [Errno {n}] Connect call failed ('::1', 22, 0, 0), [Errno {n}] Connect call failed ('127.0.0.1', 22)")  # noqa: E731
        for exc, want, status in ((socket.gaierror(socket.EAI_NONAME, "Name or service not known"), name, 502),
                                  (ConnectionRefusedError(errno.ECONNREFUSED, "Connect call failed"), off + "Connect call failed)", 502), (both(errno.ECONNREFUSED), off, 502),
                                  (asyncssh.ConnectionLost("Connection lost"), off, 502), (ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"), off, 502),
                                  (asyncio.TimeoutError(), silent, 504), (OSError(errno.EHOSTUNREACH, "No route to host"), silent + "No route to host)", 504),
                                  (OSError(errno.ENETUNREACH, "Network is unreachable"), silent, 504), (both(errno.EHOSTUNREACH), silent, 504),
                                  (self.windows_error(1225), off, 502), (self.windows_error(121), silent, 504), (self.windows_error(1231), silent, 504), (self.windows_error(1232), silent, 504),
                                  (OSError("Multiple exceptions: [WinError 1232] The network location cannot be reached, [WinError 1232] ..."), silent, 504),
                                  (OSError(errno.EPERM, "Operation not permitted"), "I can't reach odroid.local. (Operation not permitted)", 502)):
            for how in ({}, {"trust": True}, {"first": False}):          # while connecting, while trusting, while asking who it is
                said = await self.connect(exc, status, **how)
                self.assertTrue(said.startswith(want), (exc, how, said))

    async def test_lists_of_known_devices_from_windows_programs(self):
        key = lambda: asyncssh.generate_private_key("ssh-ed25519").export_public_key("openssh").decode().strip()  # noqa: E731
        server.KNOWN_HOSTS.parent.mkdir(parents=True)
        lines = f"10.0.0.5 {key()}\r\n10.0.0.6 {key()}"
        for raw in (lines.encode(), b"\xef\xbb\xbf" + lines.encode(), lines.encode("utf-16")):
            server.KNOWN_HOSTS.write_bytes(raw)
            self.assertEqual([bool(server.trusted_keys_for(h, 22)) for h in ("10.0.0.5", "10.0.0.6", "10.0.0.7")], [True, True, False])
            self.assertEqual(server.KNOWN_HOSTS.read_bytes(), lines.encode() + b"\n")
            self.assertEqual(computer.forget_known_host(server.KNOWN_HOSTS, "10.0.0.5"), 1)
            self.assertEqual([bool(server.trusted_keys_for(h, 22)) for h in ("10.0.0.5", "10.0.0.6")], [False, True])
        server.KNOWN_HOSTS.write_text("damaged\n")
        r = await self.post("/api/connect", {"host": "10.0.0.5", "user": "odroid"}, 400)
        self.assertIn("known", r["error"])

    async def test_the_identity_of_the_board_is_still_checked(self):
        key = mock.Mock(algorithm=b"ssh-ed25519", get_fingerprint=lambda: "SHA256:abc")
        with mock.patch.object(asyncssh, "connect", mock.AsyncMock(side_effect=asyncssh.HostKeyNotVerifiable("new"))) as connect, \
                mock.patch.object(asyncssh, "get_server_host_key", mock.AsyncMock(return_value=key)):
            r = await self.post("/api/connect", {"host": "odroid.local", "user": "odroid"}, 409)
        self.assertEqual((r["need_trust"], r["fingerprint"], r["algorithm"]), (True, "SHA256:abc", "ssh-ed25519"))
        self.assertIsInstance(connect.call_args.kwargs["known_hosts"], type(asyncssh.import_known_hosts("")), "None or () would trust everybody")
        self.assertEqual(server.KNOWN_HOSTS.read_text(), "", "nothing is trusted without asking")


if __name__ == "__main__":
    unittest.main()

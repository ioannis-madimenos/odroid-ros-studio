"""Block programs: saving, running (practice or on the robot) and finding out what is connected.

`setup(app, srv)` gets the server module, so this file can use its SSH connection and helpers.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

from aiohttp import web

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / "blocks_runtime.py"
MARK = "\x1e"
SAFE_PROGRAM = re.compile(r"^[^/\\\0.][^/\\\0]{0,59}$")
PACKAGES = {"python3-opencv", "python3-pil", "espeak-ng", "alsa-utils", "opencv-data", "python3-numpy"}


class Runner:
    """The one block program that is running, here (practice) or on the robot."""

    def __init__(self, srv):
        self.srv = srv
        self.proc = self.mode = self.task = None
        self.name, self.stops = "", 0
        self.lock = asyncio.Lock()

    @property
    def running(self):
        return self.proc is not None

    async def event(self, **data):
        await self.srv.studio.broadcast({"type": "blk", **data})

    async def start_practice(self, name, code):
        d = self.srv.CONFIG_DIR / "practice"
        d.mkdir(parents=True, exist_ok=True)
        (d / "program.py").write_text(code, encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(HERE), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        self.proc = await asyncio.create_subprocess_exec(
            sys.executable, "-u", str(d / "program.py"), "--sim", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env, cwd=str(d), limit=4 * 1024 * 1024)
        self.begin(name, "practice")

    async def start_robot(self, name, code):
        srv = self.srv
        conn = srv.studio.require()
        base = await deploy_runtime(srv)
        await srv.sftp_write_text(f"{base}/program.py", code)
        # an auto-started program, or one left over from a lost connection, would fight over the same motors:
        # end it (it stops its wheels first) and wait until it is gone
        await srv.run_remote("pkill -f '[p]rogram[.]py --inv inventory[.]json'; pkill -f '[o]droid_blocks/autostart[.](py|sh)'; "
                             "for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do pgrep -f '[p]rogram[.]py --inv inventory[.]json|"
                             "[o]droid_blocks/autostart[.]py' >/dev/null || break; sleep 0.25; done", 15)
        cmd = "cd ~/.odroid_blocks && exec python3 -u program.py --inv inventory.json"
        self.proc = await conn.create_process(srv.wrap_command(cmd), encoding="utf-8", errors="replace")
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
                errors.append(text(line).rstrip("\n"))
                del errors[:-60]

        await self.event(t="run", mode=self.mode, name=self.name)
        err_task = asyncio.create_task(read_err())
        try:
            async for line in proc.stdout:
                line = text(line).rstrip("\n")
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
    await srv.sftp_write_text(f"{base}/blocks_runtime.py", RUNTIME.read_text(encoding="utf-8"))
    await srv.sftp_write_text(f"{base}/version", stamp)
    return base


def setup(app, srv):
    runner = Runner(srv)
    app["runner"] = runner
    AppError, studio = srv.AppError, srv.studio
    folder = srv.CONFIG_DIR / "programs"

    def path_of(name) -> Path:
        name = str(name or "").strip()
        if not SAFE_PROGRAM.match(name):
            raise AppError("Please use a simple name (no slashes, not starting with a dot).")
        return folder / f"{name}.json"

    async def programs(request):
        folder.mkdir(parents=True, exist_ok=True)
        items = [{"name": p.stem, "changed": p.stat().st_mtime} for p in folder.glob("*.json")]
        return web.json_response({"programs": sorted(items, key=lambda x: -x["changed"]), "running": runner.running,
                                  "mode": runner.mode, "name": runner.name})

    async def program_get(request):
        p = path_of(request.query.get("name"))
        if not p.exists():
            raise AppError("That program doesn't exist any more.", 404)
        return web.json_response(json.loads(p.read_text(encoding="utf-8")))

    async def program_save(request):
        d = await request.json()
        p = path_of(d.get("name"))
        if d.get("new") and p.exists():
            raise AppError("You already have a program with that name.", 409)
        folder.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d.get("data") or {}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        return web.json_response({"ok": True})

    async def program_op(request):
        d = await request.json()
        p = path_of(d.get("name"))
        if d.get("op") == "delete":
            bin_ = folder / "deleted"                 # recoverable: keep the last copy
            bin_.mkdir(parents=True, exist_ok=True)
            p.replace(bin_ / p.name)
        elif d.get("op") == "rename":
            to = path_of(d.get("to"))
            if to.exists():
                raise AppError("You already have a program with that name.", 409)
            p.rename(to)
        else:
            raise AppError("Unknown operation")
        return web.json_response({"ok": True})

    async def run(request):
        d = await request.json()
        code, name = str(d.get("code") or ""), str(d.get("name") or "program")
        if not code.strip() or len(code) > 2_000_000:
            raise AppError("There is nothing to run yet.")
        asked = runner.stops
        async with runner.lock:
            await runner.stop()
            if d.get("mode") == "robot":
                await runner.start_robot(name, code)
            else:
                await runner.start_practice(name, code)
            if runner.stops != asked:     # Stop was pressed while it was starting
                await runner.stop()
        return web.json_response({"ok": True})

    async def stop(request):
        runner.stops += 1
        if not runner.running:            # the page missed the end: tell it again
            await runner.event(t="ended", code=None, stderr="")
        await runner.stop()
        return web.json_response({"ok": True})

    async def send(request):
        await runner.send(await request.json())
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
                                           or (runner.running and runner.mode == "robot"))})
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
        res = await srv.run_remote("crontab -l 2>/dev/null | grep -c odroid_blocks; cat ~/.odroid_blocks/autostart.name 2>/dev/null", 10)
        lines = (res.stdout or "").split("\n")
        inv["autostart"] = lines[1].strip() if lines[0].strip() not in ("", "0") and len(lines) > 1 else ""
        return web.json_response(inv)

    async def autostart(request):
        """Start a program by itself whenever the robot is switched on (cron, no administrator rights needed)."""
        studio.require()
        d = await request.json()
        if not d.get("on"):
            await srv.run_remote("crontab -l 2>/dev/null | grep -v odroid_blocks | crontab -; pkill -f '[o]droid_blocks/autostart[.](py|sh)'; "
                                 "rm -f ~/.odroid_blocks/autostart.name", 15)
            return web.json_response({"ok": True, "name": ""})
        path_of(d.get("name"))
        if (await srv.run_remote("command -v crontab", 10)).exit_status != 0:
            raise AppError("The robot has no “cron”, which starts programs by themselves. Install it in Advanced → Terminal: sudo apt install cron")
        base = await deploy_runtime(srv)
        await srv.sftp_write_text(f"{base}/autostart.py", str(d.get("code") or ""))
        await srv.sftp_write_text(f"{base}/autostart.name", d["name"])
        start = srv.wrap_command('cd "$HOME" && exec python3 -u "$HOME/.odroid_blocks/autostart.py" --service '
                                 '--inv "$HOME/.odroid_blocks/inventory.json"')
        await srv.sftp_write_text(f"{base}/autostart.sh", f"#!/bin/bash\nsleep 12\n{start} > \"$HOME/.odroid_blocks/autostart.log\" 2>&1\n")
        res = await srv.run_remote("(crontab -l 2>/dev/null | grep -v odroid_blocks; echo '@reboot bash $HOME/.odroid_blocks/autostart.sh') | crontab -", 15)
        if res.exit_status != 0:
            raise AppError("Could not set it up: " + (res.stderr or "").strip()[-200:])
        return web.json_response({"ok": True, "name": d["name"]})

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
    ])


def install_packages_command(packages) -> str:
    names = [p for p in packages if p in PACKAGES]
    if "python3-opencv" in names:
        names += ["opencv-data"]
    if not names:
        raise ValueError("Nothing to install")
    return ("command -v apt-get >/dev/null || { echo 'This works on Ubuntu/Debian boards only.'; exit 1; }; "
            "sudo apt-get update; sudo apt-get install -y " + " ".join(names))



#!/usr/bin/env python3
"""End-to-end smoke test of an installed ODROID ROS Studio (used by CI on Ubuntu and Windows).

Starts the installed backend, connects over SSH to this machine (needs a running sshd that
accepts ~/.ssh/id_ed25519; on Windows a Linux in WSL), then exercises files, jobs, examples and board stats.
Exit code 0 = everything worked.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

APP = os.environ.get("STUDIO_DIR", "/usr/lib/odroid-ros-studio")
PORT, TOKEN = 8799, "smoketest"
SSH_PORT = int(os.environ.get("SSH_PORT", "22"))
BASE = f"http://127.0.0.1:{PORT}"
HEADERS = {"Cookie": f"studio_token={TOKEN}", "Host": f"127.0.0.1:{PORT}", "Content-Type": "application/json"}


def call(method, path, body=None, ok=True):
    req = urllib.request.Request(BASE + path, method=method, headers=HEADERS,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        if ok:
            raise SystemExit(f"FAIL {method} {path}: {e.code} {raw[:300]!r}")
    try:
        return json.loads(raw)
    except ValueError:
        return raw.decode()


def step(name):
    print(f"--> {name}", flush=True)


def main():
    env = dict(os.environ, STUDIO_TOKEN=TOKEN)
    srv = subprocess.Popen([sys.executable, f"{APP}/server.py", "--port", str(PORT), "--no-browser"], env=env)
    try:
        for _ in range(50):
            try:
                html = call("GET", "/")
                break
            except (urllib.error.URLError, ConnectionError, SystemExit):
                time.sleep(0.2)
        else:
            raise SystemExit("FAIL backend did not start")
        step("page served")
        assert "ODROID ROS Studio" in html and "app.js?v=" in html, "index page"

        step("connect over SSH (first time: trust the host key)")
        user = os.environ.get("SSH_USER") or os.environ.get("USER") or subprocess.check_output(["id", "-un"], text=True).strip()
        r = call("POST", "/api/connect", {"host": "127.0.0.1", "port": SSH_PORT, "user": user, "name": "CI"}, ok=False)
        if r.get("need_trust"):
            r = call("POST", "/api/connect", {"host": "127.0.0.1", "port": SSH_PORT, "user": user, "name": "CI", "trust": True})
        assert r.get("connected"), r
        print("    connected:", r["info"].get("os"), r["info"].get("arch"))

        step("files: list, write, read")
        ws = call("GET", "/api/fs/list?path=~/ros2_ws", ok=False)
        if "entries" not in ws:
            call("POST", "/api/fs/op", {"op": "mkdir", "path": "~/ros2_ws/src"})
        path = r["info"]["home"] + "/ros2_ws/src/smoke.txt"
        call("POST", "/api/fs/write", {"path": path, "content": "hello ✓"})
        assert call("GET", "/api/fs/read?path=" + urllib.request.quote(path))["content"] == "hello ✓"

        step("run a job and read its output")
        job = call("POST", "/api/jobs", {"kind": "custom", "command": "echo smoke-$((40+2))"})
        for _ in range(50):
            out = call("GET", f"/api/jobs/{job['id']}/output")
            if out["job"]["status"] == "exited":
                break
            time.sleep(0.2)
        import base64
        text = base64.b64decode(out["data"]).decode()
        assert "smoke-42" in text and out["job"]["code"] == 0, (text, out["job"])

        step("create an example project and find it")
        ex = call("POST", "/api/ws/example", {"id": "hello_ros"})
        pk = call("GET", "/api/ws/packages")
        assert any(p["name"] == "hello_ros" and p["launch"] for p in pk["packages"]), pk

        step("board setup check")
        chk = call("GET", "/api/board/check")
        ids = {c["id"] for c in chk["checks"]}
        assert {"ros", "groups", "time", "ws"} <= ids, chk
        print("    " + ", ".join(f"{c['id']}={c['status']}" for c in chk["checks"]))

        step("hardware scan")
        hw = call("GET", "/api/hardware")
        assert "devices" in hw and "i2c" in hw and hw["info"]["arch"], hw
        print(f"    {len(hw['devices'])} devices, {len(hw['usb'])} other USB, arch {hw['info']['arch']}")

        step("micro-ROS project generation")
        pr = call("POST", "/api/microros/project", {"dev": "/dev/ttyUSB0", "type": "esp32", "name": "ci_node"})
        assert pr["project"].endswith("/microros/ci_node"), pr

        step("block programs: practice, then on the board over SSH")
        code = ("from blocks_runtime import *\nv = Vars()\n@when_started\ndef a():\n    at('x'); save_data('ci', 42); drive_cm('forward', 5, 90) if SIM else None\n"
                "    say('ok')\nrun()\n")
        csv = os.path.expanduser("~/blocks_data/ci.csv")
        on_board = r["info"]["home"] + "/blocks_data/ci.csv"
        for mode in ("practice", "robot"):
            if os.path.exists(csv):
                os.remove(csv)
            call("POST", "/api/fs/op", {"op": "delete", "path": on_board}, ok=False)
            call("POST", "/api/blocks/run", {"name": "ci", "mode": mode, "code": code})
            for _ in range(60):
                time.sleep(0.2)
                if not call("GET", "/api/blocks/programs")["running"]:
                    break
            text = open(csv, encoding="utf-8").read() if mode == "practice" else call("GET", "/api/fs/read?path=" + on_board)["content"]
            assert "42" in text, (mode, text)
        inv = call("GET", "/api/blocks/inventory")
        assert "sources" in inv and "pins" in inv, inv

        step("board stats")
        st = call("GET", "/api/board/stats")
        assert st["mem_total"] > 0 and st["cpus"] >= 1, st

        call("POST", "/api/disconnect", {})
        print("ALL GOOD", ex["package"])
    finally:
        srv.terminate()
        srv.wait(10)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""ODROID ROS Studio: a local web IDE that works on an ODROID (or any Linux board) over SSH.

The browser talks to this server on 127.0.0.1; this server holds the SSH connection.
Features: terminal, file tree + code editor (SFTP), colcon build/run/launch jobs,
and a ROS 2 inspector (nodes, topics, services, topic echo/hz).

Security model: the server only listens on localhost, requires a random token (cookie),
checks Host/Origin headers (DNS-rebinding / cross-site protection), and verifies SSH
host keys against ~/.ssh/known_hosts (asking you before trusting a new one).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hmac
import json
import os
import re
import secrets
import shlex
import shutil
import stat as st
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _ensure_dependencies():
    """Run from any Python: if aiohttp/asyncssh are missing, build ./.venv and restart inside it."""
    try:
        import aiohttp  # noqa: F401
        import asyncssh  # noqa: F401
        return
    except ModuleNotFoundError:
        pass
    venv = HERE / ".venv"
    py = venv / "bin" / "python"
    if not py.exists():
        print("First run: creating a private Python environment in .venv ...", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", str(venv)])
    print("Installing dependencies (aiohttp, asyncssh) ...", flush=True)
    subprocess.check_call([str(py), "-m", "pip", "install", "--quiet", "-r", str(HERE / "requirements.txt")])
    if Path(sys.prefix).resolve() != venv.resolve():
        os.execv(str(py), [str(py), str(HERE / "server.py"), *sys.argv[1:]])


_ensure_dependencies()

import asyncssh  # noqa: E402
from aiohttp import WSMsgType, web  # noqa: E402

STATIC = HERE / "static"
KNOWN_HOSTS = Path.home() / ".ssh" / "known_hosts"
MAX_EDIT_BYTES = 2 * 1024 * 1024
JOB_BUFFER_BYTES = 256 * 1024

SAFE_HOST = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._:-]*$")
SAFE_USER = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+-]*$")          # packages, executables
SAFE_ROS_NAME = re.compile(r"^[A-Za-z0-9_/~{}.:-]+$")               # topics, nodes
SAFE_FILE = re.compile(r"^[A-Za-z0-9_./+-]+$")                      # launch files


class AppError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------
class Job:
    def __init__(self, jid, title, command):
        self.id, self.title, self.command = jid, title, command
        self.proc = None
        self.status = "starting"
        self.code = None
        self.started = time.time()
        self.buffer = bytearray()

    def summary(self):
        return {"id": self.id, "title": self.title, "status": self.status,
                "code": self.code, "started": self.started}


class Studio:
    def __init__(self):
        self.conn = None
        self.sftp = None
        self.info = {}
        self.jobs = {}
        self.next_job = 1
        self.clients = set()  # event websockets
        self.lock = asyncio.Lock()

    @property
    def connected(self):
        return self.conn is not None and not self.conn.is_closed()

    def require(self):
        if not self.connected:
            raise AppError("Not connected to a board.", 409)
        return self.conn

    async def broadcast(self, message: dict):
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def disconnect(self):
        for job in list(self.jobs.values()):
            if job.proc and job.status == "running":
                try:
                    job.proc.kill()
                except Exception:
                    pass
        if self.sftp:
            self.sftp.exit()
        if self.conn:
            self.conn.close()
            try:
                await asyncio.wait_for(self.conn.wait_closed(), 5)
            except Exception:
                pass
        self.conn = self.sftp = None
        self.info = {}


studio = Studio()


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def shpath(path: str) -> str:
    """Quote a path for the remote shell but keep ~ working."""
    if path in ("", "~"):
        return '"$HOME"'
    if path.startswith("~/"):
        return '"$HOME"/' + shlex.quote(path[2:])
    return shlex.quote(path)


def known_hosts_pattern(host: str, port: int) -> str:
    return host if port == 22 else f"[{host}]:{port}"


def trusted_keys_for(host: str, port: int) -> int:
    try:
        known = asyncssh.read_known_hosts(str(KNOWN_HOSTS))
        return len(known.match(host, host, port)[0])
    except (OSError, asyncssh.Error, ValueError):
        return 0


def build_command(spec: dict) -> tuple:
    """Turn a job request into (title, shell command). All user values are validated/quoted."""
    kind = spec.get("kind", "custom")
    ws = spec.get("ws") or "~/ros2_ws"
    setup = spec.get("ros_setup") or ""

    def name(key, regex=SAFE_NAME):
        value = str(spec.get(key, "")).strip()
        if not value or not regex.match(value):
            raise AppError(f"Invalid {key.replace('_', ' ')}: {value!r}")
        return value

    extra = str(spec.get("args", "")).strip()  # free-form arguments, the user's own shell line
    workdir = True
    if kind == "build":
        pk = str(spec.get("packages", "")).split()
        for p in pk:
            if not SAFE_NAME.match(p):
                raise AppError(f"Invalid package name: {p!r}")
        workers = max(1, min(int(spec.get("workers", 2) or 2), 8))
        cmd = f"colcon build --symlink-install --parallel-workers {workers}"
        if pk:
            cmd += " --packages-select " + " ".join(map(shlex.quote, pk))
        if spec.get("cmake_args"):
            cmd += " --cmake-args " + str(spec["cmake_args"])
        title = "build" + (f" ({' '.join(pk)})" if pk else "")
    elif kind == "test":
        cmd = "colcon test --parallel-workers 2; colcon test-result --verbose"
        title = "test"
    elif kind == "run":
        pkg, exe = name("package"), name("executable")
        cmd = f"ros2 run {shlex.quote(pkg)} {shlex.quote(exe)} {extra}".strip()
        title = f"run {pkg}/{exe}"
    elif kind == "launch":
        pkg, f = name("package"), name("file", SAFE_FILE)
        cmd = f"ros2 launch {shlex.quote(pkg)} {shlex.quote(f)} {extra}".strip()
        title = f"launch {pkg} {f}"
    elif kind == "pkg_create":
        pkg = name("package")
        btype = spec.get("build_type", "ament_python")
        if btype not in ("ament_python", "ament_cmake"):
            raise AppError("Invalid build type")
        cmd = f"mkdir -p src && cd src && ros2 pkg create --build-type {btype} {shlex.quote(pkg)}"
        deps = str(spec.get("dependencies", "")).split()
        for d in deps:
            if not SAFE_NAME.match(d):
                raise AppError(f"Invalid dependency: {d!r}")
        if deps:
            cmd += " --dependencies " + " ".join(map(shlex.quote, deps))
        node = str(spec.get("node_name", "")).strip()
        if node:
            if not SAFE_NAME.match(node):
                raise AppError("Invalid node name")
            cmd += f" --node-name {shlex.quote(node)}"
        title = f"new package {pkg}"
    elif kind in ("echo", "hz", "topic_info"):
        topic = name("topic", SAFE_ROS_NAME)
        cmd = {"echo": "ros2 topic echo", "hz": "ros2 topic hz",
               "topic_info": "ros2 topic info -v"}[kind] + " " + shlex.quote(topic)
        title = f"{kind.replace('topic_', '')} {topic}"
        workdir = False
    elif kind == "node_info":
        node = name("node", SAFE_ROS_NAME)
        cmd, title, workdir = f"ros2 node info {shlex.quote(node)}", f"node {node}", False
    elif kind == "custom":
        cmd = str(spec.get("command", "")).strip()
        if not cmd:
            raise AppError("Empty command")
        title = cmd[:40]
    else:
        raise AppError(f"Unknown job kind: {kind}")
    return title, wrap_command(cmd, setup, ws, workdir)


def wrap_command(cmd: str, setup: str, ws: str, use_ws: bool = True) -> str:
    parts = []
    if setup:
        parts.append(f"source {shpath(setup)}")
    if use_ws and ws:
        parts.append(f"mkdir -p {shpath(ws)}/src && cd {shpath(ws)}")
        parts.append("[ -f install/setup.bash ] && source install/setup.bash")
    parts.append(cmd)
    return "bash -lc " + shlex.quote("; ".join(parts))


# --------------------------------------------------------------------------
# Auth / security middleware
# --------------------------------------------------------------------------
@web.middleware
async def security(request: web.Request, handler):
    app = request.app
    allowed_hosts = {f"127.0.0.1:{app['port']}", f"localhost:{app['port']}"}
    if request.headers.get("Host", "") not in allowed_hosts:
        return web.Response(status=403, text="Bad Host header")
    origin = request.headers.get("Origin")
    if origin and origin not in {f"http://{h}" for h in allowed_hosts}:
        return web.Response(status=403, text="Bad Origin")

    token = app["token"]
    qs_token = request.query.get("token")
    if request.path == "/" and qs_token and hmac.compare_digest(qs_token, token):
        resp = web.HTTPFound("/")
        resp.set_cookie("studio_token", token, httponly=True, samesite="Strict", path="/")
        raise resp
    cookie = request.cookies.get("studio_token", "")
    # Static assets (libraries, page shell) hold nothing private; web workers can't send cookies.
    if not request.path.startswith("/static/") and not hmac.compare_digest(cookie, token):
        return web.Response(status=401, text="Open the URL printed in the terminal (it contains the access token).")
    try:
        return await handler(request)
    except AppError as exc:
        return web.json_response({"error": str(exc), **exc.extra}, status=exc.status)
    except asyncssh.SFTPError as exc:
        return web.json_response({"error": f"SFTP: {exc.reason}"}, status=400)
    except (asyncssh.Error, OSError, asyncio.TimeoutError) as exc:
        return web.json_response({"error": f"{type(exc).__name__}: {exc}"}, status=502)


# --------------------------------------------------------------------------
# Connection
# --------------------------------------------------------------------------
async def api_status(request):
    return web.json_response({
        "connected": studio.connected,
        **({k: studio.info.get(k) for k in ("host", "port", "user", "home", "ros_distros")}
           if studio.connected else {}),
        "jobs": [j.summary() for j in studio.jobs.values()],
    })


async def api_connect(request):
    d = await request.json()
    host, user = str(d.get("host", "")).strip(), str(d.get("user", "")).strip()
    try:
        port = int(d.get("port") or 22)
    except ValueError:
        raise AppError("Port must be a number")
    password = d.get("password") or None
    if not SAFE_HOST.match(host):
        raise AppError("Enter a valid host name or IP address.")
    if not SAFE_USER.match(user):
        raise AppError("Enter a valid user name.")

    KNOWN_HOSTS.parent.mkdir(mode=0o700, exist_ok=True)
    KNOWN_HOSTS.touch(mode=0o600, exist_ok=True)

    async with studio.lock:
        await studio.disconnect()
        if d.get("trust"):
            key = await asyncio.wait_for(asyncssh.get_server_host_key(host, port), 12)
            if key is None:
                raise AppError("Could not read the host key from the board.", 502)
            line = f"{known_hosts_pattern(host, port)} {key.export_public_key('openssh').decode().strip()}\n"
            with open(KNOWN_HOSTS, "a") as fh:
                fh.write(line)
        try:
            conn = await asyncssh.connect(
                host, port, username=user, password=password, known_hosts=str(KNOWN_HOSTS),
                login_timeout=15, keepalive_interval=15, keepalive_count_max=3)
        except asyncssh.HostKeyNotVerifiable:
            if trusted_keys_for(host, port):
                raise AppError(
                    "The host key CHANGED since you last connected (re-flashed board, or someone "
                    "is intercepting the connection).", 409, host_key_changed=True)
            key = await asyncio.wait_for(asyncssh.get_server_host_key(host, port), 12)
            if key is None:
                raise AppError("Could not read the host key from the board.", 502)
            raise AppError("New host: please verify its fingerprint.", 409, need_trust=True,
                           fingerprint=key.get_fingerprint(), algorithm=key.algorithm.decode())
        except asyncssh.PermissionDenied:
            raise AppError("Authentication failed. Check the user and password"
                           + ("." if password else ", or enter a password."), 401,
                           need_password=not password)
        except (asyncio.TimeoutError, TimeoutError):
            raise AppError("Connection timed out. Is the board on and reachable?", 504)
        except OSError as exc:
            raise AppError(f"Cannot reach {host}:{port}: {exc.strerror or exc}", 502)

        studio.conn = conn
        studio.sftp = await conn.start_sftp_client()
        home = (await conn.run("echo $HOME", check=False)).stdout.strip()
        distros = (await conn.run("ls /opt/ros 2>/dev/null", check=False)).stdout.split()
        studio.info = {"host": host, "port": port, "user": user, "home": home, "ros_distros": distros}
    return web.json_response({"ok": True, **studio.info})


async def api_disconnect(request):
    async with studio.lock:
        await studio.disconnect()
    return web.json_response({"ok": True})


async def api_forget_host(request):
    d = await request.json()
    host, port = str(d.get("host", "")).strip(), int(d.get("port") or 22)
    if not SAFE_HOST.match(host):
        raise AppError("Invalid host")
    if not shutil.which("ssh-keygen"):
        raise AppError("ssh-keygen not found; remove the line from ~/.ssh/known_hosts yourself.")
    res = subprocess.run(["ssh-keygen", "-R", known_hosts_pattern(host, port), "-f", str(KNOWN_HOSTS)],
                         capture_output=True, text=True)
    return web.json_response({"ok": res.returncode == 0, "output": (res.stdout + res.stderr).strip()})


# --------------------------------------------------------------------------
# Files (SFTP)
# --------------------------------------------------------------------------
def remote_path(raw: str) -> str:
    raw = str(raw or "")
    if "\0" in raw:
        raise AppError("Invalid path")
    home = studio.info.get("home") or "/"
    if raw in ("", "~"):
        return home
    if raw.startswith("~/"):
        return home.rstrip("/") + "/" + raw[2:]
    if not raw.startswith("/"):
        raise AppError("Path must be absolute")
    return raw


async def api_fs_list(request):
    studio.require()
    path = remote_path(request.query.get("path"))
    entries = []
    for e in await studio.sftp.readdir(path):
        if e.filename in (".", ".."):
            continue
        perms = e.attrs.permissions or 0
        is_dir, is_link = st.S_ISDIR(perms), st.S_ISLNK(perms)
        if is_link:
            try:
                is_dir = st.S_ISDIR((await studio.sftp.stat(path.rstrip("/") + "/" + e.filename)).permissions or 0)
            except (asyncssh.SFTPError, OSError):
                pass
        entries.append({"name": e.filename, "dir": is_dir, "link": is_link,
                        "size": e.attrs.size or 0, "mtime": e.attrs.mtime or 0})
    entries.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return web.json_response({"path": path, "entries": entries})


async def api_fs_read(request):
    studio.require()
    path = remote_path(request.query.get("path"))
    attrs = await studio.sftp.stat(path)
    if st.S_ISDIR(attrs.permissions or 0):
        raise AppError("That is a directory.")
    if (attrs.size or 0) > MAX_EDIT_BYTES:
        raise AppError(f"File is larger than {MAX_EDIT_BYTES // 1024 // 1024} MB; open it in the terminal.", 413)
    async with studio.sftp.open(path, "rb") as fh:
        data = await fh.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise AppError("Binary file (not UTF-8); not opened in the editor.", 415)
    return web.json_response({"path": path, "content": text, "mtime": attrs.mtime or 0,
                              "executable": bool((attrs.permissions or 0) & 0o111)})


async def api_fs_write(request):
    studio.require()
    d = await request.json()
    path = remote_path(d.get("path"))
    expected = d.get("expected_mtime")
    if expected is not None and not d.get("force"):
        try:
            current = (await studio.sftp.stat(path)).mtime or 0
            if current != expected:
                raise AppError("The file changed on the board since you opened it.", 409, conflict=True)
        except asyncssh.SFTPNoSuchFile:
            pass
    data = str(d.get("content", "")).encode("utf-8")
    async with studio.sftp.open(path, "wb") as fh:
        await fh.write(data)
    return web.json_response({"ok": True, "mtime": (await studio.sftp.stat(path)).mtime or 0})


async def api_fs_op(request):
    studio.require()
    d = await request.json()
    op = d.get("op")
    path = remote_path(d.get("path"))
    sftp = studio.sftp
    if op == "mkdir":
        await sftp.mkdir(path)
    elif op == "newfile":
        async with sftp.open(path, "x"):
            pass
    elif op == "delete":
        attrs = await sftp.lstat(path)
        if st.S_ISDIR(attrs.permissions or 0):
            if not d.get("recursive"):
                await sftp.rmdir(path)
            else:
                if path.rstrip("/") in ("", studio.info.get("home", "").rstrip("/")):
                    raise AppError("Refusing to delete the root or home directory.")
                await sftp.rmtree(path)
        else:
            await sftp.remove(path)
    elif op == "rename":
        await sftp.posix_rename(path, remote_path(d.get("new_path")))
    else:
        raise AppError("Unknown operation")
    return web.json_response({"ok": True})


# --------------------------------------------------------------------------
# Jobs
# --------------------------------------------------------------------------
async def pump_job(job: Job):
    proc = job.proc
    try:
        while True:
            data = await proc.stdout.read(4096)
            if not data:
                break
            job.buffer += data
            if len(job.buffer) > JOB_BUFFER_BYTES:
                del job.buffer[:len(job.buffer) - JOB_BUFFER_BYTES]
            await studio.broadcast({"type": "out", "job": job.id, "data": base64.b64encode(data).decode()})
    except (asyncssh.Error, OSError):
        pass
    try:
        await proc.wait(check=False)
    except (asyncssh.Error, OSError):
        pass
    job.status = "exited"
    job.code = proc.returncode if proc.returncode is not None else (proc.exit_signal and -1)
    await studio.broadcast({"type": "exit", "job": job.id, "code": job.code})


async def api_job_start(request):
    conn = studio.require()
    spec = await request.json()
    title, command = build_command(spec)
    cols, rows = int(spec.get("cols") or 120), int(spec.get("rows") or 30)
    job = Job(studio.next_job, title, command)
    studio.next_job += 1
    job.proc = await conn.create_process(command, term_type="xterm-256color", term_size=(cols, rows),
                                         request_pty="force", encoding=None)
    job.status = "running"
    studio.jobs[job.id] = job
    asyncio.create_task(pump_job(job))
    await studio.broadcast({"type": "start", "job": job.summary()})
    return web.json_response(job.summary())


def get_job(request) -> Job:
    job = studio.jobs.get(int(request.match_info["jid"]))
    if not job:
        raise AppError("No such job", 404)
    return job


async def escalate_stop(job: Job):
    """Ctrl-C first (reaches the whole foreground process group), then TERM, then KILL."""
    for delay, action in ((6, "terminate"), (4, "kill")):
        await asyncio.sleep(delay)
        if job.status != "running":
            return
        try:
            getattr(job.proc, action)()
        except Exception:
            return


async def api_job_stop(request):
    job = get_job(request)
    if job.status == "running":
        job.proc.stdin.write(b"\x03")
        asyncio.create_task(escalate_stop(job))
    return web.json_response(job.summary())


async def api_job_output(request):
    job = get_job(request)
    return web.json_response({"job": job.summary(), "data": base64.b64encode(bytes(job.buffer)).decode()})


async def api_job_remove(request):
    job = get_job(request)
    if job.status == "running":
        raise AppError("Stop the job first.")
    studio.jobs.pop(job.id, None)
    return web.json_response({"ok": True})


# --------------------------------------------------------------------------
# ROS inspector
# --------------------------------------------------------------------------
async def api_ros_list(request):
    conn = studio.require()
    kind = request.query.get("kind", "")
    cmds = {"nodes": "ros2 node list", "topics": "ros2 topic list -t", "services": "ros2 service list -t"}
    if kind not in cmds:
        raise AppError("Unknown kind")
    command = wrap_command(cmds[kind], request.query.get("ros_setup", ""), request.query.get("ws", ""), True)
    try:
        res = await asyncio.wait_for(conn.run(command, check=False), 40)
    except asyncio.TimeoutError:
        raise AppError("ros2 did not answer in time.", 504)
    if res.exit_status != 0:
        raise AppError((res.stderr or res.stdout or "ros2 failed").strip()[-600:], 502)
    return web.json_response({"items": [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]})


# --------------------------------------------------------------------------
# WebSockets
# --------------------------------------------------------------------------
async def ws_events(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    studio.clients.add(ws)
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            data = json.loads(msg.data)
            job = studio.jobs.get(int(data.get("job", 0)))
            if not job or job.status != "running":
                continue
            if data.get("type") == "stdin":
                job.proc.stdin.write(base64.b64decode(data["data"]))
            elif data.get("type") == "resize":
                job.proc.change_terminal_size(int(data["cols"]), int(data["rows"]))
    finally:
        studio.clients.discard(ws)
    return ws


async def ws_term(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    if not studio.connected:
        await ws.send_str("\r\n\x1b[31mNot connected to a board.\x1b[0m\r\n")
        await ws.close()
        return ws
    cols, rows = int(request.query.get("cols", 100)), int(request.query.get("rows", 28))
    proc = await studio.conn.create_process(term_type="xterm-256color", term_size=(cols, rows), encoding=None)

    async def pump():
        try:
            while True:
                data = await proc.stdout.read(4096)
                if not data:
                    break
                await ws.send_bytes(data)
        except (asyncssh.Error, OSError, ConnectionResetError):
            pass
        if not ws.closed:
            await ws.send_str("\r\n\x1b[33m[session closed]\x1b[0m\r\n")
            await ws.close()

    task = asyncio.create_task(pump())
    try:
        async for msg in ws:
            if msg.type == WSMsgType.BINARY:
                proc.stdin.write(msg.data)
            elif msg.type == WSMsgType.TEXT:
                data = json.loads(msg.data)
                if "resize" in data:
                    proc.change_terminal_size(int(data["resize"][0]), int(data["resize"][1]))
    finally:
        task.cancel()
        proc.close()
    return ws


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------
async def index(request):
    return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


def make_app(port: int, token: str) -> web.Application:
    app = web.Application(middlewares=[security], client_max_size=8 * 1024 * 1024)
    app["port"], app["token"] = port, token
    app.add_routes([
        web.get("/", index),
        web.static("/static", STATIC, follow_symlinks=False),
        web.get("/api/status", api_status),
        web.post("/api/connect", api_connect),
        web.post("/api/disconnect", api_disconnect),
        web.post("/api/forget_host", api_forget_host),
        web.get("/api/fs/list", api_fs_list),
        web.get("/api/fs/read", api_fs_read),
        web.post("/api/fs/write", api_fs_write),
        web.post("/api/fs/op", api_fs_op),
        web.post("/api/jobs", api_job_start),
        web.post("/api/jobs/{jid}/stop", api_job_stop),
        web.get("/api/jobs/{jid}/output", api_job_output),
        web.delete("/api/jobs/{jid}", api_job_remove),
        web.get("/api/ros/list", api_ros_list),
        web.get("/ws/events", ws_events),
        web.get("/ws/term", ws_term),
    ])

    async def on_cleanup(_app):
        await studio.disconnect()
    app.on_cleanup.append(on_cleanup)
    return app


def main():
    ap = argparse.ArgumentParser(description="ODROID ROS Studio (local web IDE over SSH)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    token = os.environ.get("STUDIO_TOKEN") or secrets.token_urlsafe(24)
    url = f"http://127.0.0.1:{args.port}/?token={token}"
    print(f"\n  ODROID ROS Studio\n  Open: {url}\n  (listening on 127.0.0.1 only; Ctrl+C to quit)\n", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    web.run_app(make_app(args.port, token), host="127.0.0.1", port=args.port, print=None)


if __name__ == "__main__":
    main()

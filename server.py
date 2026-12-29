#!/usr/bin/env python3
"""ODROID ROS Studio - backend.

A small local server (127.0.0.1 only) that holds the SSH connection to the board and
serves the web UI. The desktop launcher (studio.py) shows that UI in a native window;
`python3 server.py` opens it in your browser instead.

Features: saved boards, LAN scan for the board, SSH-key setup, terminal, file tree +
editor (SFTP), colcon build/test/run/launch jobs, workspace package discovery,
node templates, ROS 2 inspector (nodes/topics/services, echo/hz/pub/call) and board
health (CPU, temperature, RAM, disk).

Security: listens on localhost only, needs a random token (cookie), checks Host/Origin
headers, and verifies SSH host keys against ~/.ssh/known_hosts (asks before trusting).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import errno
import hmac
import ipaddress
import json
import os
import posixpath
import re
import secrets
import shlex
import shutil
import socket
import stat as st
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import computer
from computer import _cmd, local_networks, neighbours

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
    py = computer.venv_python(venv)
    if not py.exists():
        print("First run: creating a private Python environment in .venv ...", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", str(venv)])
    print("Installing dependencies (aiohttp, asyncssh) ...", flush=True)
    subprocess.check_call([str(py), "-m", "pip", "install", "--quiet", "-r", str(HERE / "requirements.txt")])
    if Path(sys.prefix).resolve() != venv.resolve():
        computer.restart([py, *sys.argv])


if __name__ == "__main__":
    _ensure_dependencies()

import warnings  # noqa: E402
warnings.filterwarnings("ignore", message=".*DSA.*")
warnings.filterwarnings("ignore", module=r"asyncssh")  # old ciphers deprecated by cryptography: harmless noise
import asyncssh  # noqa: E402
from examples import EXAMPLES, PACKAGE_XML, PY_TEMPLATES, SETUP_CFG, SETUP_PY, example_files, launch_file  # noqa: E402
import blocks_api  # noqa: E402
import hardware  # noqa: E402
if os.environ.get("STUDIO_DEBUG"):
    import logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    asyncssh.set_debug_level(1)
from aiohttp import WSMsgType, web  # noqa: E402

sys.setrecursionlimit(6000)   # Python 3.10 reads JSON recursively: a long stack of blocks is nested deeply

APP_NAME = "ODROID ROS Studio"
try:
    VERSION = (HERE / "VERSION").read_text().strip()
except OSError:
    VERSION = "dev"
STATIC = HERE / "static"
KNOWN_HOSTS = Path.home() / ".ssh" / "known_hosts"
CONFIG_DIR = computer.config_dir()
CONFIG_FILE = CONFIG_DIR / "config.json"
MAX_EDIT_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
JOB_BUFFER_BYTES = 512 * 1024

SAFE_HOST = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._:-]*$")
SAFE_USER = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+-]*$")          # packages, executables
SAFE_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")                      # new node / package names
SAFE_ROS_NAME = re.compile(r"^[A-Za-z0-9_/~{}.:-]+$")               # topics, nodes, services
SAFE_TYPE = re.compile(r"^[A-Za-z0-9_]+/(msg|srv|action)/[A-Za-z0-9_]+$")
SAFE_DEV = re.compile(r"^/dev/(tty(USB|ACM)\d+|serial/by-id/[A-Za-z0-9_.:+@-]+|video\d+|input/js\d+)$")
SAFE_FILE = re.compile(r"^[A-Za-z0-9_./+-]+$")                      # launch files

HARDKERNEL_OUIS = ("00:1e:06",)
NAME_HINTS = ("odroid", "armbian")
KNOWN_NAMES = ("odroidn2", "odroidn2.local", "odroid", "odroid.local", "odroid-n2.local")

DEFAULT_BOARD = {"name": "", "host": "", "port": 22, "user": "", "ws": "~/ros2_ws", "ros_setup": "",
                 "workers": 2, "domain_id": "", "colcon_args": "", "key_auth": False}


class AppError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


# --------------------------------------------------------------------------
# Config (saved boards)
# --------------------------------------------------------------------------
def load_config() -> dict:
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))      # Notepad may add the "sig"
        if not isinstance(cfg, dict):
            raise ValueError
    except (OSError, ValueError):
        cfg = {}
    cfg.setdefault("boards", [])
    cfg.setdefault("ui", {})
    return cfg


def save_config(cfg: dict):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2))
    os.chmod(tmp, 0o600)
    computer.move(tmp, CONFIG_FILE)


def clean_board(d: dict, base: dict | None = None) -> dict:
    b = dict(DEFAULT_BOARD)
    if base:
        b.update(base)
    for k in DEFAULT_BOARD:
        if k in d and d[k] is not None:
            b[k] = d[k]
    b["host"], b["user"] = str(b["host"]).strip(), str(b["user"]).strip()
    try:
        b["port"] = int(b["port"] or 22)
        b["workers"] = max(1, min(int(b["workers"] or 2), 8))
    except (TypeError, ValueError):
        raise AppError("Port and build workers must be numbers.")
    dom = str(b["domain_id"]).strip()
    if dom and (not dom.isdigit() or int(dom) > 232):
        raise AppError("ROS_DOMAIN_ID must be a number from 0 to 232.")
    b["domain_id"] = dom
    b["ws"] = str(b["ws"] or "~/ros2_ws").strip()
    b["ros_setup"] = str(b["ros_setup"] or "").strip()
    b["colcon_args"] = str(b["colcon_args"] or "").strip()
    b["name"] = str(b["name"] or "").strip()[:60] or b["host"]
    b["key_auth"] = bool(b["key_auth"])
    bid = d.get("id") or (base or {}).get("id")
    if bid:
        b["id"] = str(bid)
    else:
        b.pop("id", None)
    return b


def upsert_board(board: dict) -> dict:
    cfg = load_config()
    for i, b in enumerate(cfg["boards"]):
        if (board.get("id") and b.get("id") == board["id"]) or (
                not board.get("id") and b["host"] == board["host"] and b["user"] == board["user"]
                and int(b.get("port", 22)) == board["port"]):
            board["id"] = b["id"]
            cfg["boards"][i] = {**b, **board}
            break
    else:
        board["id"] = board.get("id") or secrets.token_hex(4)
        cfg["boards"].append(board)
    cfg["last"] = board["id"]
    save_config(cfg)
    return board


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------
class Job:
    def __init__(self, jid, title, command, spec):
        self.id, self.title, self.command, self.spec = jid, title, command, spec
        self.kind = spec.get("kind", "custom")
        self.proc = None
        self.status = "starting"
        self.code = None
        self.started = time.time()
        self.ended = None
        self.buffer = bytearray()
        self.total = 0  # bytes produced so far (the buffer keeps only the tail)
        self.stops, self.restarting = 0, False      # how often it was stopped by its own button; its Restart is under way

    def summary(self):
        return {"id": self.id, "title": self.title, "kind": self.kind, "status": self.status,
                "code": self.code, "started": self.started, "ended": self.ended, "dev": self.spec.get("dev")}


def conn_alive(conn) -> bool:
    """Is this SSH connection still open? (asyncssh < 2.14 has no is_closed())"""
    if conn is None:
        return False
    is_closed = getattr(conn, "is_closed", None)
    if is_closed is not None:
        return not is_closed()
    transport = getattr(conn, "_transport", None)
    return transport is not None and not transport.is_closing()


class Studio:
    def __init__(self):
        self.conn = None
        self.seen = False         # there was a connection, and nobody has said yet that it is gone
        self.sftp = None
        self.info = {}
        self.board = None
        self.jobs = {}
        self.next_job = 1
        self.stops = 0            # how often the user pressed Stop
        self.clients = set()
        self.lock = asyncio.Lock()
        self.cpu_prev = None
        self.scan_cancel = None
        self.hw = None
        self.hw_sig = None
        self.check = None

    @property
    def connected(self):
        return conn_alive(self.conn)

    def require(self):
        if not self.connected:
            raise AppError("Not connected to a robot.", 409)
        return self.conn

    async def broadcast(self, message: dict):
        for ws in list(self.clients):
            try:
                await ws.send_json(message)
            except Exception:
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
        self.info, self.board, self.cpu_prev = {}, None, None
        self.hw = self.hw_sig = self.check = None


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


def known_hosts():
    """~/.ssh/known_hosts, read as UTF-8 on every computer."""
    raw = was = KNOWN_HOSTS.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):      # PowerShell's "ssh-keyscan ... > known_hosts" writes UTF-16, which ssh can't read either
        raw = raw.decode("utf-16", "replace").encode("utf-8")
    raw = raw.removeprefix(b"\xef\xbb\xbf")        # nor this mark at the start, from old Notepads
    if raw and not raw.endswith(b"\n"):            # else the next robot would end up on the last line
        raw += b"\n"
    if raw != was:
        KNOWN_HOSTS.write_bytes(raw)
    return asyncssh.import_known_hosts(raw.decode("utf-8", "replace"))


def ssh_config() -> dict:
    """Options for asyncssh, which reads ~/.ssh/config like ssh does. On Windows a name in there may be in letters it can't read: go without."""
    if computer.WINDOWS:
        try:
            with open(Path.home() / ".ssh" / "config") as fh:
                fh.read()
        except UnicodeDecodeError:
            return {"config": None}
        except OSError:
            pass
    return {}


def trusted_keys_for(host: str, port: int) -> int:
    try:
        return len(known_hosts().match(host, host, port)[0])
    except (OSError, asyncssh.Error, ValueError):
        return 0


def board_setting(key):
    return (studio.board or DEFAULT_BOARD).get(key) or DEFAULT_BOARD[key]


def wrap_command(cmd: str, use_ws: bool = True, ros: bool = True) -> str:
    """Wrap a command so it runs with ROS (and the workspace overlay) sourced."""
    setup, ws = board_setting("ros_setup"), board_setting("ws")
    parts = []
    dom = str((studio.board or {}).get("domain_id") or "")
    if dom.isdigit():
        parts.append(f"export ROS_DOMAIN_ID={int(dom)}")
    parts.append("export RCUTILS_COLORIZED_OUTPUT=1 PYTHONUNBUFFERED=1")
    if setup and ros:
        parts.append(f"source {shpath(setup)}")
    if use_ws and ws:
        parts.append(f"mkdir -p {shpath(ws)}/src && cd {shpath(ws)}")
        parts.append("{ [ -f install/setup.bash ] && source install/setup.bash; true; }")
    parts.append(cmd)
    return "bash -lc " + shlex.quote("; ".join(parts))


def yaml_arg(text: str) -> str:
    text = str(text or "").strip() or "{}"
    if len(text) > 20000:
        raise AppError("Message too long")
    return shlex.quote(text)


# Official ROS 2 apt install (docs.ros.org), picking the release that matches the board's Ubuntu.
INSTALL_ROS = r"""set -e
. /etc/os-release
CODENAME="${UBUNTU_CODENAME:-$VERSION_CODENAME}"
case "$CODENAME" in
  jammy) D=humble;; noble) D=jazzy;; resolute) D=lyrical;;
  *) echo "Automatic install supports Ubuntu 22.04, 24.04 and 26.04. This robot runs: $PRETTY_NAME"; exit 1;;
esac
echo "Installing ROS 2 $D for $PRETTY_NAME."
echo "This downloads about 300 MB and takes 10-30 minutes on an ODROID N2. Type your password if asked."
echo
sudo apt-get update
sudo apt-get install -y software-properties-common curl
sudo add-apt-repository -y universe
V=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | grep -F '"tag_name"' | awk -F'"' '{print $4}')
curl -L -o /tmp/ros2-apt-source.deb "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${V}/ros2-apt-source_${V}.${CODENAME}_all.deb"
sudo dpkg -i /tmp/ros2-apt-source.deb
sudo apt-get update
sudo apt-get install -y ros-$D-ros-base ros-dev-tools ros-$D-demo-nodes-cpp ros-$D-demo-nodes-py
echo
echo -e "\e[32m✔ ROS 2 $D is installed.\e[0m Click Reconnect (or disconnect and connect again) so the app uses it."
"""


def build_command(spec: dict) -> tuple:
    """Turn a job request into (title, shell command). All user values are validated/quoted."""
    kind = spec.get("kind", "custom")

    def name(key, regex=SAFE_NAME):
        value = str(spec.get(key, "")).strip()
        if not value or not regex.match(value):
            raise AppError(f"Invalid {key.replace('_', ' ')}: {value!r}")
        return value

    extra = str(spec.get("args", "")).strip()  # free-form arguments: the user's own shell line
    workdir = True
    if kind == "build":
        pk = str(spec.get("packages", "")).split()
        for p in pk:
            if not SAFE_NAME.match(p):
                raise AppError(f"Invalid package name: {p!r}")
        workers = board_setting("workers")
        cmd = f"colcon build --symlink-install --parallel-workers {int(workers)}"
        if pk:
            cmd += " --packages-select " + " ".join(map(shlex.quote, pk))
        colcon_args = (studio.board or {}).get("colcon_args") or ""
        if colcon_args:
            cmd += " " + colcon_args
        cmd += " && echo && echo -e '\\e[32m✔ Build finished\\e[0m'"
        title = "Build " + (" ".join(pk) if pk else "workspace")
    elif kind == "test":
        pk = str(spec.get("packages", "")).split()
        for p in pk:
            if not SAFE_NAME.match(p):
                raise AppError(f"Invalid package name: {p!r}")
        sel = (" --packages-select " + " ".join(map(shlex.quote, pk))) if pk else ""
        cmd = f"colcon test --parallel-workers 2{sel}; colcon test-result --verbose"
        title = "Test " + (" ".join(pk) if pk else "workspace")
    elif kind == "clean":
        cmd = "rm -rf build install log && echo 'Removed build/, install/ and log/.'"
        title = "Clean workspace"
    elif kind == "rosdep":
        cmd = ("command -v rosdep >/dev/null || { echo 'rosdep is not installed (sudo apt install python3-rosdep)'; exit 1; }; "
               "[ -d /etc/ros/rosdep/sources.list.d ] || sudo rosdep init; rosdep update && "
               "rosdep install --from-paths src --ignore-src -y -r")
        title = "Install dependencies (rosdep)"
    elif kind == "run":
        pkg, exe = name("package"), name("executable")
        cmd = f"ros2 run {shlex.quote(pkg)} {shlex.quote(exe)} {extra}".strip()
        title = f"{pkg} › {exe}"
    elif kind == "launch":
        pkg, f = name("package"), name("file", SAFE_FILE)
        cmd = f"ros2 launch {shlex.quote(pkg)} {shlex.quote(f)} {extra}".strip()
        title = f"{pkg} › {f}"
    elif kind == "pkg_create":
        pkg = name("package", SAFE_IDENT)
        btype = spec.get("build_type", "ament_python")
        if btype not in ("ament_python", "ament_cmake"):
            raise AppError("Invalid build type")
        cmd = f"cd src && ros2 pkg create --build-type {btype} {shlex.quote(pkg)}"
        deps = str(spec.get("dependencies", "")).split()
        for d in deps:
            if not SAFE_NAME.match(d):
                raise AppError(f"Invalid dependency: {d!r}")
        if deps:
            cmd += " --dependencies " + " ".join(map(shlex.quote, deps))
        node = str(spec.get("node_name", "")).strip()
        if node:
            if not SAFE_IDENT.match(node):
                raise AppError("Node name: use lowercase letters, digits and _")
            cmd += f" --node-name {shlex.quote(node)}"
        lic = str(spec.get("license", "")).strip()
        if lic:
            if not SAFE_NAME.match(lic):
                raise AppError("Invalid license")
            cmd += f" --license {shlex.quote(lic)}"
        title = f"New package {pkg}"
    elif kind in ("echo", "hz", "topic_info", "bw"):
        topic = name("topic", SAFE_ROS_NAME)
        base = {"echo": "ros2 topic echo", "hz": "ros2 topic hz", "bw": "ros2 topic bw",
                "topic_info": "ros2 topic info -v"}[kind]
        cmd = f"{base} {shlex.quote(topic)}"
        title = {"echo": "Echo", "hz": "Rate", "bw": "Bandwidth", "topic_info": "Info"}[kind] + f" {topic}"
        workdir = False
    elif kind == "pub":
        topic, mtype = name("topic", SAFE_ROS_NAME), name("type", SAFE_TYPE)
        rate = spec.get("rate")
        mode = "--once" if not rate else f"-r {float(rate):g}"
        cmd = f"ros2 topic pub {mode} {shlex.quote(topic)} {shlex.quote(mtype)} {yaml_arg(spec.get('data'))}"
        title = f"Publish {topic}"
        workdir = False
    elif kind == "call":
        srv, stype = name("service", SAFE_ROS_NAME), name("type", SAFE_TYPE)
        cmd = f"ros2 service call {shlex.quote(srv)} {shlex.quote(stype)} {yaml_arg(spec.get('data'))}"
        title = f"Call {srv}"
        workdir = False
    elif kind == "node_info":
        node = name("node", SAFE_ROS_NAME)
        cmd, title, workdir = f"ros2 node info {shlex.quote(node)}", f"Node {node}", False
    elif kind == "params":
        node = name("node", SAFE_ROS_NAME)
        cmd, title, workdir = f"ros2 param dump {shlex.quote(node)}", f"Params {node}", False
    elif kind == "install_ros":
        cmd, title, workdir = INSTALL_ROS, "Install ROS 2", False
    elif kind == "doctor":
        cmd, title, workdir = "ros2 doctor --report", "ros2 doctor", False
    elif kind == "fix":
        ids = [i for i in spec.get("ids") or [] if i in hardware.FIXES]
        if not ids:
            raise AppError("Nothing to fix.")
        return "Fix the robot setup", wrap_command(hardware.fix_script(ids, time.time()), False, ros=False)
    elif kind == "blocks_deps":
        try:
            cmd = blocks_api.install_packages_command(spec.get("packages") or [])
        except ValueError as exc:
            raise AppError(str(exc))
        return "Install helpers for blocks", wrap_command(cmd, False, ros=False)
    elif kind == "mcu_flash":
        port, typ = dev_arg(spec), str(spec.get("type", ""))
        if typ not in hardware.DEVICE_TYPES:
            raise AppError("Unknown board type")
        project = remote_path(spec.get("project"))
        if not project.startswith(remote_path("~/microros/")):
            raise AppError("Invalid project folder")
        microros = bool(spec.get("microros", True))
        title = ("Install micro-ROS on " if microros else "Upload serial bridge to ") + hardware.DEVICE_TYPES[typ]["label"]
        return title, wrap_command(hardware.flash_script(project, port, typ, microros), False, ros=False)
    elif kind == "microros_agent_install":
        distro = ros_distro_name()
        return "Install micro-ROS agent", wrap_command(hardware.agent_install_script(distro), False)
    elif kind == "microros_agent":
        port, baud = dev_arg(spec), int(spec.get("baud") or 115200)
        return f"micro-ROS agent {port.rsplit('/', 1)[-1][:28]}", wrap_command(hardware.agent_run_command(port, baud), False)
    elif kind in hardware.SENSOR_KINDS:
        try:
            title, cmd = hardware.sensor_command(kind, {**spec, "dev": dev_arg(spec)}, ros_distro_name())
        except ValueError as exc:
            raise AppError(str(exc))
        return title, wrap_command(cmd, False)
    elif kind == "custom":
        cmd = str(spec.get("command", "")).strip()
        if not cmd:
            raise AppError("Empty command")
        title = cmd[:48]
    else:
        raise AppError(f"Unknown job kind: {kind}")
    return title, wrap_command(cmd, workdir)


def dev_arg(spec: dict) -> str:
    dev = str(spec.get("dev") or "").strip()
    if not SAFE_DEV.match(dev):
        raise AppError(f"Invalid device: {dev!r}")
    return dev


def ros_distro_name() -> str:
    m = re.search(r"/opt/ros/([^/]+)/", board_setting("ros_setup") or "")
    return m.group(1) if m else ((studio.info.get("ros_distros") or ["humble"])[-1])


def in_bash(command: str) -> str:
    """For any login shell of the robot user: fish, for example, would refuse a whole line with a "for" in it."""
    return "bash -c " + shlex.quote(command)


async def run_remote(command: str, timeout: float = 40):
    conn = studio.require()
    try:
        return await asyncio.wait_for(conn.run(in_bash(command), check=False), timeout)
    except asyncio.TimeoutError:
        raise AppError("The robot did not answer in time.", 504)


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
        return web.json_response({"error": f"{exc.reason}"}, status=400)
    except (asyncssh.Error, OSError, asyncio.TimeoutError) as exc:
        return web.json_response({"error": f"{type(exc).__name__}: {exc}"}, status=502)
    except RecursionError:
        return web.json_response({"error": "This stack of blocks is too long. Put a part of it into a block of your own."}, status=400)
    except ValueError as exc:                # request.json() of something that isn't JSON, text where a number belongs
        if not isinstance(exc, (json.JSONDecodeError, UnicodeError)):
            traceback.print_exc()
        return web.json_response({"error": f"I could not read that request. ({exc})"}, status=400)


# --------------------------------------------------------------------------
# Config / boards
# --------------------------------------------------------------------------
async def api_config(request):
    cfg = load_config()
    return web.json_response({"boards": cfg["boards"], "last": cfg.get("last"), "ui": cfg["ui"],
                              "version": VERSION, "local_key": local_public_key() is not None,
                              "hint": os.environ.get("STUDIO_HINT"),
                              "autoscan": not os.environ.get("STUDIO_NO_SCAN")})      # tests don't search the network


async def api_board_save(request):
    d = await request.json()
    cfg = load_config()
    base = next((b for b in cfg["boards"] if b["id"] == d.get("id")), None)
    board = clean_board(d, base)
    if not SAFE_HOST.match(board["host"]) or not SAFE_USER.match(board["user"]):
        raise AppError("Enter a valid host and user.")
    board = upsert_board(board)
    if studio.board and studio.board.get("id") == board["id"]:
        studio.board = board
    return web.json_response(board)


async def api_board_delete(request):
    bid = request.match_info["bid"]
    cfg = load_config()
    cfg["boards"] = [b for b in cfg["boards"] if b.get("id") != bid]
    if cfg.get("last") == bid:
        cfg["last"] = None
    save_config(cfg)
    return web.json_response({"ok": True})


async def api_ui_save(request):
    d = await request.json()
    cfg = load_config()
    cfg["ui"].update({k: v for k, v in d.items() if k in ("fontSize", "autoSave", "wordWrap", "minimap", "sidebar", "bottomHeight", "advanced")
                      or k == "look" and v in ("dark", "light", "auto") or k in ("autoConnect", "moreBlocks") and isinstance(v, bool)
                      or k in ("missions", "seen", "faces") and isinstance(v, dict) and len(json.dumps(v)) < 20000})
    save_config(cfg)
    return web.json_response(cfg["ui"])


# --------------------------------------------------------------------------
# Connection
# --------------------------------------------------------------------------
def status_payload():
    return {
        "connected": studio.connected,
        "info": studio.info if studio.connected else {},
        "board": studio.board if studio.connected else None,
        "jobs": [j.summary() for j in studio.jobs.values()],
    }


async def api_status(request):
    return web.json_response(status_payload())


def connect_error(host: str, exc: BaseException) -> AppError:
    """Why a board can't be reached, in plain words; what the system said stays in brackets."""
    raw = str(getattr(exc, "strerror", None) or exc or type(exc).__name__)
    codes = {exc.errno} if getattr(exc, "errno", None) else {int(n) for n in re.findall(r"\[(?:Errno|WinError) (\d+)\]", raw)}   # several addresses: only text
    codes |= {getattr(exc, "winerror", None)} - {None}       # Windows has numbers of its own: 1225 refused, 121 timeout, 1231 and 1232 unreachable
    if isinstance(exc, socket.gaierror):
        return AppError(f"I can't find a device called {host} on this network. ({raw})", 502)
    if isinstance(exc, (ConnectionError, asyncssh.ConnectionLost)) or codes & {errno.ECONNREFUSED, 1225}:
        return AppError("Something answers at this address, but the login service (SSH) is off or still starting. "
                        f"Wait a minute and try again. ({raw})", 502)
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or codes & {errno.ETIMEDOUT, errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EHOSTDOWN, 121, 1231, 1232}:
        return AppError(f"Nothing answers at this address. Is the robot on and on the same network? ({raw})", 504)
    return AppError(f"I can't reach {host}. ({raw})", 502)


async def board_host_key(host: str, port: int):
    try:
        key = await asyncio.wait_for(asyncssh.get_server_host_key(host, port, **ssh_config()), 12)
    except (OSError, asyncio.TimeoutError, asyncssh.ConnectionLost) as exc:
        raise connect_error(host, exc)
    if key is None:
        raise AppError("Could not read the host key from the robot.", 502)
    return key


async def api_connect(request):
    d = await request.json()
    cfg = load_config()
    base = next((b for b in cfg["boards"] if b["id"] == d.get("id")), None) if d.get("id") else None
    if base is None:  # same host/user/port as a saved board: keep its settings and nickname
        try:
            want = (str(d.get("host", "")).strip(), str(d.get("user", "")).strip(), int(d.get("port") or 22))
        except (TypeError, ValueError):
            want = None
        base = next((b for b in cfg["boards"] if (b["host"], b["user"], int(b.get("port", 22))) == want), None)
        if base and not str(d.get("name") or "").strip():
            d = {**d, "name": base.get("name")}
        if base:
            d = {**d, "id": base["id"]}
    board = clean_board(d, base)
    host, user, port = board["host"], board["user"], board["port"]
    password = d.get("password") or None
    if not SAFE_HOST.match(host):
        raise AppError("Enter a valid host name or IP address.")
    if not SAFE_USER.match(user):
        raise AppError("Enter a valid user name.")

    computer.private_dir(KNOWN_HOSTS.parent)
    KNOWN_HOSTS.touch(mode=0o600, exist_ok=True)
    try:
        trusted = known_hosts()              # before anything is added to it
    except ValueError as exc:
        raise AppError(f"The list of known devices is damaged: {KNOWN_HOSTS}. Repair or remove that file. ({exc})")

    async with studio.lock:
        if studio.connected and board.get("id") == (studio.board or {}).get("id") and (host, port, user) == tuple(studio.info.get(k) for k in ("host", "port", "user")):
            return web.json_response(status_payload())      # another window was faster: never end its connection for a second one to the same robot
        others = studio.connected
        await studio.disconnect()
        if others:                    # it was another robot. Told now, because the login below may fail
            await studio.broadcast({"type": "status", **status_payload()})
        if d.get("trust"):
            key = await board_host_key(host, port)
            line = f"{known_hosts_pattern(host, port)} {key.export_public_key('openssh').decode().strip()}\n"
            with open(KNOWN_HOSTS, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line)
            trusted = known_hosts()
        try:
            conn = await asyncio.wait_for(asyncssh.connect(          # else a silent address takes minutes
                host, port, username=user, password=password, known_hosts=trusted, **ssh_config(),
                login_timeout=15, keepalive_interval=15, keepalive_count_max=3), 30)
        except asyncssh.HostKeyNotVerifiable:
            if trusted_keys_for(host, port):
                raise AppError(
                    "The robot's identity key CHANGED since you last connected. This is normal after "
                    "re-flashing the robot; otherwise someone may be intercepting the connection.",
                    409, host_key_changed=True)
            key = await board_host_key(host, port)
            raise AppError("First connection to this robot: please confirm its fingerprint.", 409,
                           need_trust=True, fingerprint=key.get_fingerprint(), algorithm=key.algorithm.decode())
        except asyncssh.PermissionDenied:
            raise AppError("Wrong user or password." if password else "This robot needs a password.", 401,
                           need_password=True)
        except (OSError, asyncio.TimeoutError, asyncssh.ConnectionLost) as exc:
            raise connect_error(host, exc)

        studio.conn, studio.seen = conn, True
        studio.sftp = await conn.start_sftp_client()
        probe = await conn.run(in_bash(
            "echo \"$HOME\"; ls /opt/ros 2>/dev/null | tr '\\n' ' '; echo; "
            "tr -d '\\0' < /proc/device-tree/model 2>/dev/null; echo; "
            ". /etc/os-release 2>/dev/null; echo \"$PRETTY_NAME\"; uname -m; hostname"), check=False)
        lines = (probe.stdout or "").split("\n") + [""] * 6
        home, distros, model, os_name, arch, hostname = (x.strip() for x in lines[:6])
        distros = distros.split()
        if not board["ros_setup"] or not any(f"/opt/ros/{x}/" in board["ros_setup"] for x in distros):
            if distros and (not board["ros_setup"] or board["ros_setup"].startswith("/opt/ros/")):
                board["ros_setup"] = f"/opt/ros/{distros[-1]}/setup.bash"
        if password is None:
            board["key_auth"] = True
        if d.get("save", True):
            board = upsert_board(board)
        studio.board = board
        studio.info = {"host": host, "port": port, "user": user, "home": home, "ros_distros": distros,
                       "model": model, "os": os_name, "arch": arch, "hostname": hostname,
                       "key_auth": password is None}
    await studio.broadcast({"type": "status", **status_payload()})
    return web.json_response(status_payload())


async def api_disconnect(request):
    async with studio.lock:
        await studio.disconnect()
    await studio.broadcast({"type": "status", **status_payload()})
    return web.json_response({"ok": True})


async def api_forget_host(request):
    d = await request.json()
    host, port = str(d.get("host", "")).strip(), int(d.get("port") or 22)
    if not SAFE_HOST.match(host):
        raise AppError("Invalid host")
    if computer.WINDOWS or not shutil.which("ssh-keygen"):
        try:
            computer.forget_known_host(KNOWN_HOSTS, known_hosts_pattern(host, port))
        except OSError as exc:
            raise AppError(f"Could not change {KNOWN_HOSTS}: {exc.strerror}")
        return web.json_response({"ok": True, "output": ""})
    res = subprocess.run(["ssh-keygen", "-R", known_hosts_pattern(host, port), "-f", str(KNOWN_HOSTS)],
                         capture_output=True, text=True)
    return web.json_response({"ok": res.returncode == 0, "output": (res.stdout + res.stderr).strip()})


# --------------------------------------------------------------------------
# SSH key setup (password once, never again)
# --------------------------------------------------------------------------
def local_public_key():
    for name in ("id_ed25519", "id_ecdsa", "id_rsa"):
        p = Path.home() / ".ssh" / f"{name}.pub"
        if p.exists() and (Path.home() / ".ssh" / name).exists():
            return p
    return None


def make_key(target: Path, pub: Path, comment: str):
    """What ssh-keygen does, for computers without it. A key that is there already is never replaced."""
    try:
        if target.exists():                  # only its public half is missing
            asyncssh.read_private_key(str(target)).write_public_key(str(pub))
            return
        key = asyncssh.generate_private_key("ssh-ed25519", comment=comment)
        with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
            fh.write(key.export_private_key())
        key.write_public_key(str(pub))
    except (OSError, asyncssh.KeyImportError, asyncssh.KeyExportError) as exc:
        raise AppError(f"Could not create an SSH key: {exc}")


async def api_install_key(request):
    studio.require()
    pub = local_public_key()
    if pub is None:
        target = Path.home() / ".ssh" / "id_ed25519"
        computer.private_dir(target.parent)
        pub = target.with_suffix(".pub")
        comment = f"{os.environ.get('USER') or os.environ.get('USERNAME') or 'user'}@odroid-ros-studio"
        if computer.WINDOWS or not shutil.which("ssh-keygen"):
            make_key(target, pub, comment)
        else:
            res = subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, "-f", str(target)],
                                 capture_output=True, text=True)
            if res.returncode != 0:
                raise AppError("Could not create an SSH key: " + (res.stderr or res.stdout).strip())
    key = pub.read_text(encoding="utf-8", errors="replace").strip()
    if not key.startswith(("ssh-", "ecdsa-")) or "\n" in key:
        raise AppError(f"{pub} does not look like a public key.")
    q = shlex.quote(key)
    cmd = ("umask 077; mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && "
           f"(grep -qxF {q} ~/.ssh/authorized_keys || echo {q} >> ~/.ssh/authorized_keys) && echo OK")
    res = await run_remote(cmd, 20)
    if "OK" not in (res.stdout or ""):
        raise AppError("Could not add the key on the robot: " + (res.stderr or "").strip())
    if studio.board:
        studio.board["key_auth"] = True
        upsert_board(studio.board)
    return web.json_response({"ok": True, "key": pub.name})


# --------------------------------------------------------------------------
# Network scan (find the board)
# --------------------------------------------------------------------------
def probe_ssh(ip, port=22, timeout=0.6):
    try:
        with socket.create_connection((ip, port), timeout=timeout) as s:
            s.settimeout(1.0)
            try:
                return True, (s.recv(256).decode("ascii", "replace").strip().splitlines() or [""])[0]
            except OSError:
                return True, ""
    except OSError:
        return False, ""


def resolve_name(ip):
    if shutil.which("avahi-resolve-address"):
        res = _cmd(["avahi-resolve-address", ip], timeout=3)
        if res and res.returncode == 0 and len(res.stdout.split()) >= 2:
            return res.stdout.split()[1]
    try:
        return socket.gethostbyaddr(ip)[0]
    except OSError:
        return ""


def scan_worker(cancel: threading.Event, emit):
    """Blocking LAN sweep for SSH hosts; calls emit(dict) with progress and results."""
    found = {}

    def report(ip):
        h = found[ip]
        h["odroid"] = h.get("mac", "").startswith(HARDKERNEL_OUIS) or any(
            k in (h.get("name") or "").lower() for k in NAME_HINTS) or "odroid" in (h.get("banner") or "").lower()
        emit({"type": "scan_host", "host": dict(h)})

    pool = ThreadPoolExecutor(max_workers=8)
    asked, until = [(n, pool.submit(socket.gethostbyname, n)) for n in KNOWN_NAMES], time.monotonic() + 2.5      # Windows needs seconds for a name nobody has
    for n, answer in asked:
        try:
            ip = answer.result(timeout=max(0.05, until - time.monotonic()))
        except Exception:
            continue
        if ip.startswith("127.") or ip in found:
            continue
        ok, banner = probe_ssh(ip)
        if ok:
            found[ip] = {"ip": ip, "name": n, "banner": banner, "mac": ""}
            report(ip)
    pool.shutdown(wait=False)

    targets = []
    for _ifname, own, net in local_networks():
        if net.num_addresses > 1024:
            net = ipaddress.ip_network(f"{own}/24", strict=False)
        targets += [str(h) for h in net.hosts() if str(h) != own]
    targets = list(dict.fromkeys(targets))
    total = len(targets) or 1
    emit({"type": "scan_progress", "done": 0, "total": total})
    done = 0
    with ThreadPoolExecutor(max_workers=128) as ex:
        futs = [ex.submit(lambda ip: (ip, *((False, "") if cancel.is_set() else probe_ssh(ip))), ip) for ip in targets]
        for fut in as_completed(futs):
            done += 1
            ip, ok, banner = fut.result()
            if ok and ip not in found:
                found[ip] = {"ip": ip, "name": "", "banner": banner, "mac": ""}
                report(ip)
            if done % 16 == 0 or done == total:
                emit({"type": "scan_progress", "done": done, "total": total})
    if not cancel.is_set():
        macs = neighbours()
        with ThreadPoolExecutor(max_workers=16) as ex:
            names = {ip: ex.submit(resolve_name, ip) for ip in found}
            for ip, h in found.items():
                h["mac"] = macs.get(ip, h.get("mac", ""))
                try:
                    h["name"] = h["name"] or names[ip].result(timeout=4)
                except Exception:
                    pass
                report(ip)
    emit({"type": "scan_done", "count": len(found), "cancelled": cancel.is_set()})


async def api_scan(request):
    if studio.scan_cancel and not studio.scan_cancel.is_set():
        studio.scan_cancel.set()
        await asyncio.sleep(0.3)
    loop = asyncio.get_running_loop()
    cancel = threading.Event()
    studio.scan_cancel = cancel

    def emit(msg):
        asyncio.run_coroutine_threadsafe(studio.broadcast(msg), loop)

    loop.run_in_executor(None, scan_worker, cancel, emit)
    return web.json_response({"ok": True})


async def api_scan_stop(request):
    if studio.scan_cancel:
        studio.scan_cancel.set()
    return web.json_response({"ok": True})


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


def ws_root() -> str:
    return remote_path(board_setting("ws")).rstrip("/")


async def api_fs_list(request):
    studio.require()
    path = remote_path(request.query.get("path"))
    hidden = request.query.get("hidden") == "1"
    entries = []
    for e in await studio.sftp.readdir(path):
        if e.filename in (".", "..") or (not hidden and e.filename.startswith(".")):
            continue
        perms = e.attrs.permissions or 0
        is_dir, is_link = st.S_ISDIR(perms), st.S_ISLNK(perms)
        if is_link:
            try:
                is_dir = st.S_ISDIR((await studio.sftp.stat(path.rstrip("/") + "/" + e.filename)).permissions or 0)
            except (asyncssh.SFTPError, OSError):
                pass
        entries.append({"name": e.filename, "dir": is_dir, "link": is_link,
                        "size": e.attrs.size or 0, "mtime": e.attrs.mtime or 0,
                        "exec": bool(perms & 0o111) and not is_dir})
    entries.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return web.json_response({"path": path, "entries": entries})


async def api_fs_read(request):
    studio.require()
    path = remote_path(request.query.get("path"))
    attrs = await studio.sftp.stat(path)
    if st.S_ISDIR(attrs.permissions or 0):
        raise AppError("That is a folder.")
    if (attrs.size or 0) > MAX_EDIT_BYTES:
        raise AppError(f"File is larger than {MAX_EDIT_BYTES // 1024 // 1024} MB; open it in the terminal.", 413)
    async with studio.sftp.open(path, "rb") as fh:
        data = await fh.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise AppError("This is a binary file, it can't be shown in the editor.", 415)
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
                raise AppError("The file changed on the robot since you opened it.", 409, conflict=True)
        except asyncssh.SFTPNoSuchFile:
            pass
    data = str(d.get("content", "")).encode("utf-8")
    try:
        lattrs = await studio.sftp.lstat(path)
        mode = lattrs.permissions
    except asyncssh.SFTPNoSuchFile:
        lattrs, mode = None, None
    if lattrs is not None and st.S_ISLNK(lattrs.permissions or 0):
        async with studio.sftp.open(path, "wb") as fh:  # keep symlinks (colcon --symlink-install)
            await fh.write(data)
        return web.json_response({"ok": True, "mtime": (await studio.sftp.stat(path)).mtime or 0})
    tmp = f"{path}.studio-tmp"
    async with studio.sftp.open(tmp, "wb") as fh:
        await fh.write(data)
    if mode is not None:
        await studio.sftp.chmod(tmp, st.S_IMODE(mode))
    await studio.sftp.posix_rename(tmp, path)
    return web.json_response({"ok": True, "mtime": (await studio.sftp.stat(path)).mtime or 0})


async def api_fs_op(request):
    studio.require()
    d = await request.json()
    op = d.get("op")
    path = remote_path(d.get("path"))
    sftp = studio.sftp
    if op == "mkdir":
        await sftp.makedirs(path, exist_ok=True)
    elif op == "newfile":
        async with sftp.open(path, "x"):
            pass
    elif op == "delete":
        attrs = await sftp.lstat(path)
        if st.S_ISDIR(attrs.permissions or 0):
            if path.rstrip("/") in ("", studio.info.get("home", "").rstrip("/"), ws_root()):
                raise AppError("Refusing to delete the root, home or workspace folder.")
            await sftp.rmtree(path)
        else:
            await sftp.remove(path)
    elif op == "rename":
        await sftp.posix_rename(path, remote_path(d.get("new_path")))
    elif op == "chmodx":
        mode = (await sftp.stat(path)).permissions or 0o644
        await sftp.chmod(path, st.S_IMODE(mode) | 0o111)
    else:
        raise AppError("Unknown operation")
    return web.json_response({"ok": True})


async def api_fs_upload(request):
    studio.require()
    reader = await request.multipart()
    directory, saved = None, []
    async for part in reader:
        if part.name == "dir":
            directory = remote_path(await part.text())
        elif part.name == "file" and part.filename:
            if directory is None:
                raise AppError("Missing target folder")
            fname = os.path.basename(part.filename)
            if not fname or fname in (".", ".."):
                continue
            size = 0
            async with studio.sftp.open(directory.rstrip("/") + "/" + fname, "wb") as fh:
                while chunk := await part.read_chunk(65536):
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise AppError("File too large (64 MB max)")
                    await fh.write(chunk)
            saved.append(fname)
    return web.json_response({"ok": True, "saved": saved})


async def api_fs_download(request):
    studio.require()
    path = remote_path(request.query.get("path"))
    attrs = await studio.sftp.stat(path)
    if st.S_ISDIR(attrs.permissions or 0) or (attrs.size or 0) > MAX_UPLOAD_BYTES:
        raise AppError("Only files up to 64 MB can be downloaded.")
    async with studio.sftp.open(path, "rb") as fh:
        data = await fh.read()
    name = posixpath.basename(path).replace('"', "")
    return web.Response(body=data, content_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})


PRUNE = "\\( -name build -o -name install -o -name log -o -name .git -o -name __pycache__ -o -name node_modules \\) -prune"


async def api_fs_find(request):
    """All files of the workspace (for quick-open)."""
    root = ws_root()
    cmd = f"cd {shpath(root)} 2>/dev/null && find . {PRUNE} -o -type f -print 2>/dev/null | head -8000"
    res = await run_remote(cmd, 25)
    files = [root + ln[1:] for ln in (res.stdout or "").splitlines() if ln.startswith("./")]
    return web.json_response({"root": root, "files": files})


async def api_fs_grep(request):
    q = request.query.get("q", "")
    if not q or len(q) > 200 or "\n" in q:
        raise AppError("Enter something to search for.")
    root = ws_root()
    flags = "-rnI" + ("" if request.query.get("case") == "1" else "i")
    cmd = (f"cd {shpath(root)} 2>/dev/null && grep {flags} -F --exclude-dir=build --exclude-dir=install "
           f"--exclude-dir=log --exclude-dir=.git --exclude-dir=__pycache__ -m 20 -- {shlex.quote(q)} . 2>/dev/null | head -400")
    res = await run_remote(cmd, 30)
    hits = []
    for ln in (res.stdout or "").splitlines():
        m = re.match(r"^\./(.+?):(\d+):(.*)$", ln)
        if m:
            hits.append({"path": f"{root}/{m.group(1)}", "line": int(m.group(2)), "text": m.group(3)[:240]})
    return web.json_response({"hits": hits})


# --------------------------------------------------------------------------
# Workspace: packages, executables, launch files, node templates
# --------------------------------------------------------------------------
PKG_SCRIPT = r"""
find src \( -name build -o -name install -o -name log -o -name .git \) -prune -o -name package.xml -print0 2>/dev/null |
while IFS= read -r -d '' f; do
  d=$(dirname "$f")
  n=$(sed -n 's:.*<name>[[:space:]]*\([^<[:space:]]*\)[[:space:]]*</name>.*:\1:p' "$f" | head -1)
  b=$(sed -n 's:.*<build_type>[[:space:]]*\([^<[:space:]]*\)[[:space:]]*</build_type>.*:\1:p' "$f" | head -1)
  desc=$(sed -n 's:.*<description>\(.*\)</description>.*:\1:p' "$f" | head -1)
  [ -f "$d/COLCON_IGNORE" ] && continue
  built=0; [ -d "install/$n" ] && built=1
  printf 'PKG|%s|%s|%s|%s|%s\n' "$n" "$b" "$d" "$built" "$desc"
done
find src \( -name build -o -name install -o -name log -o -name .git \) -prune -o -type f -path '*/launch/*' \
  \( -name '*.py' -o -name '*.xml' -o -name '*.yaml' -o -name '*.yml' \) -print 2>/dev/null | sed 's/^/LAUNCH|/'
echo 'EXES'
timeout 30 ros2 pkg executables 2>/dev/null | sed 's/^/EXE|/'
"""


async def api_ws_packages(request):
    res = await run_remote(wrap_command(PKG_SCRIPT), 60)
    root = ws_root()
    pkgs, launches, exes = {}, [], {}
    for ln in (res.stdout or "").splitlines():
        parts = ln.split("|")
        if parts[0] == "PKG" and len(parts) >= 6 and parts[1]:
            pkgs[parts[1]] = {"name": parts[1], "build_type": parts[2] or "ament_cmake",
                              "path": f"{root}/{parts[3]}", "built": parts[4] == "1",
                              "description": "|".join(parts[5:])[:160], "executables": [], "launch": []}
        elif parts[0] == "LAUNCH" and len(parts) == 2:
            launches.append(parts[1])
        elif parts[0] == "EXE" and len(parts) == 2:
            bits = parts[1].split()
            if len(bits) == 2:
                exes.setdefault(bits[0], []).append(bits[1])
    for lf in launches:
        full = f"{root}/{lf}"
        owner = max((p for p in pkgs.values() if full.startswith(p["path"] + "/")),
                    key=lambda p: len(p["path"]), default=None)
        if owner:
            owner["launch"].append({"file": posixpath.basename(lf), "path": full})
    for name, p in pkgs.items():
        p["executables"] = sorted(exes.get(name, []))
    others = {k: sorted(v) for k, v in sorted(exes.items()) if k not in pkgs}
    return web.json_response({"root": root, "packages": sorted(pkgs.values(), key=lambda p: p["name"]),
                              "system": others})


CPP_TEMPLATES = {
    "publisher": ("std_msgs", '''#include <chrono>
#include <memory>
#include <string>

#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/string.hpp"

using namespace std::chrono_literals;

class {cls} : public rclcpp::Node
{{
public:
  {cls}() : Node("{name}")
  {{
    publisher_ = create_publisher<std_msgs::msg::String>("chatter", 10);
    timer_ = create_wall_timer(500ms, [this]() {{
      std_msgs::msg::String msg;
      msg.data = "Hello from the ODROID #" + std::to_string(count_++);
      RCLCPP_INFO(get_logger(), "Publishing: '%s'", msg.data.c_str());
      publisher_->publish(msg);
    }});
  }}

private:
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr publisher_;
  rclcpp::TimerBase::SharedPtr timer_;
  size_t count_ = 0;
}};

int main(int argc, char ** argv)
{{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<{cls}>());
  rclcpp::shutdown();
  return 0;
}}
'''),
    "subscriber": ("std_msgs", '''#include <memory>

#include "rclcpp/rclcpp.hpp"
#include "std_msgs/msg/string.hpp"

class {cls} : public rclcpp::Node
{{
public:
  {cls}() : Node("{name}")
  {{
    subscription_ = create_subscription<std_msgs::msg::String>(
      "chatter", 10, [this](const std_msgs::msg::String & msg) {{
        RCLCPP_INFO(get_logger(), "I heard: '%s'", msg.data.c_str());
      }});
  }}

private:
  rclcpp::Subscription<std_msgs::msg::String>::SharedPtr subscription_;
}};

int main(int argc, char ** argv)
{{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<{cls}>());
  rclcpp::shutdown();
  return 0;
}}
'''),
    "blank": (None, '''#include <chrono>
#include <memory>

#include "rclcpp/rclcpp.hpp"

using namespace std::chrono_literals;

class {cls} : public rclcpp::Node
{{
public:
  {cls}() : Node("{name}")
  {{
    timer_ = create_wall_timer(1s, [this]() {{ RCLCPP_INFO(get_logger(), "tick"); }});
  }}

private:
  rclcpp::TimerBase::SharedPtr timer_;
}};

int main(int argc, char ** argv)
{{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<{cls}>());
  rclcpp::shutdown();
  return 0;
}}
'''),
}


async def sftp_read_text(path):
    async with studio.sftp.open(path, "rb") as fh:
        return (await fh.read()).decode("utf-8")


async def sftp_write_text(path, text):
    async with studio.sftp.open(path, "wb") as fh:
        await fh.write(text.encode("utf-8"))


async def sftp_exists(path):
    try:
        await studio.sftp.stat(path)
        return True
    except asyncssh.SFTPNoSuchFile:
        return False


def add_xml_depend(xml: str, dep: str) -> str:
    if re.search(rf"<(depend|exec_depend|build_depend)>\s*{re.escape(dep)}\s*</", xml):
        return xml
    line = f"  <depend>{dep}</depend>\n"
    for anchor in ("  <test_depend>", "  <export>", "</package>"):
        i = xml.find(anchor)
        if i != -1:
            return xml[:i] + line + xml[i:]
    return xml


async def api_ws_new_node(request):
    studio.require()
    d = await request.json()
    pkg, pkg_path = str(d.get("package", "")), remote_path(d.get("path"))
    name, lang, tmpl = str(d.get("name", "")).strip(), d.get("lang"), d.get("template", "blank")
    if not SAFE_IDENT.match(pkg) or not SAFE_IDENT.match(name):
        raise AppError("Names may only use lowercase letters, digits and _ (and start with a letter).")
    if not pkg_path.startswith(ws_root() + "/"):
        raise AppError("Package must be inside the workspace.")
    cls = "".join(p.capitalize() for p in name.split("_") if p) or "MyNode"
    notes = []
    xml_path = f"{pkg_path}/package.xml"
    xml = await sftp_read_text(xml_path)

    if lang == "python":
        if tmpl not in PY_TEMPLATES:
            raise AppError("Unknown template")
        dep, code = PY_TEMPLATES[tmpl]
        mod_dir = f"{pkg_path}/{pkg}"
        await studio.sftp.makedirs(mod_dir, exist_ok=True)
        if not await sftp_exists(f"{mod_dir}/__init__.py"):
            await sftp_write_text(f"{mod_dir}/__init__.py", "")
        target = f"{mod_dir}/{name}.py"
        if await sftp_exists(target):
            raise AppError(f"{name}.py already exists.")
        await sftp_write_text(target, code.format(cls=cls, name=name))
        setup_path = f"{pkg_path}/setup.py"
        try:
            setup = await sftp_read_text(setup_path)
            entry = f"{name} = {pkg}.{name}:main"
            if entry not in setup:
                m = re.search(r"""(['"])console_scripts\1\s*:\s*\[""", setup)
                if m:
                    setup = setup[:m.end()] + f"\n            '{entry}'," + setup[m.end():]
                    await sftp_write_text(setup_path, setup)
                else:
                    notes.append("Could not find console_scripts in setup.py; add the entry point yourself.")
        except asyncssh.SFTPNoSuchFile:
            notes.append("No setup.py found (is this an ament_python package?).")
        for dp in ("rclpy", dep):
            if dp:
                xml = add_xml_depend(xml, dp)
    elif lang == "cpp":
        if tmpl not in CPP_TEMPLATES:
            raise AppError("Unknown template")
        dep, code = CPP_TEMPLATES[tmpl]
        await studio.sftp.makedirs(f"{pkg_path}/src", exist_ok=True)
        target = f"{pkg_path}/src/{name}.cpp"
        if await sftp_exists(target):
            raise AppError(f"src/{name}.cpp already exists.")
        await sftp_write_text(target, code.format(cls=cls, name=name))
        cm_path = f"{pkg_path}/CMakeLists.txt"
        cm = await sftp_read_text(cm_path)
        deps = ["rclcpp"] + ([dep] if dep else [])
        block = []
        for dp in deps:
            if not re.search(rf"find_package\(\s*{dp}\b", cm):
                block.append(f"find_package({dp} REQUIRED)")
        if not re.search(rf"add_executable\(\s*{name}\b", cm):
            links = " ".join(["rclcpp::rclcpp"] + [f"${{{dp}_TARGETS}}" for dp in deps[1:]])
            block += [f"add_executable({name} src/{name}.cpp)",
                      f"target_link_libraries({name} PUBLIC {links})",
                      f"install(TARGETS {name} DESTINATION lib/${{PROJECT_NAME}})"]
        if block:
            i = cm.rfind("ament_package()")
            text = "\n".join(block) + "\n\n"
            cm = (cm[:i] + text + cm[i:]) if i != -1 else (cm + "\n" + text)
            await sftp_write_text(cm_path, cm)
        for dp in deps:
            xml = add_xml_depend(xml, dp)
    else:
        raise AppError("Choose Python or C++")
    await sftp_write_text(xml_path, xml)
    return web.json_response({"ok": True, "file": target, "notes": notes})


# --------------------------------------------------------------------------
# Board setup check and hardware
# --------------------------------------------------------------------------
async def api_board_check(request):
    studio.require()
    ws_ok = True
    try:
        await studio.sftp.makedirs(ws_root() + "/src", exist_ok=True)
    except (asyncssh.SFTPError, OSError):
        ws_ok = False
    res = await run_remote(wrap_command(hardware.CHECK_SCRIPT, False), 60)
    kv = hardware.parse_kv(res.stdout)
    checks = hardware.evaluate_checks(kv, time.time(), ws_ok)
    studio.check = {"checks": checks, "facts": {k: kv.get(k) for k in ("ARCH", "OS_NAME", "OS_CODENAME", "AGENT", "PIO")},
                    "agent": kv.get("AGENT") == "1", "pio": kv.get("PIO") == "1"}
    return web.json_response(studio.check)


async def api_board_fix(request):
    d = await request.json()
    ids = [i for i in d.get("ids") or [] if i in hardware.FIXES]
    job = await start_job({"kind": "fix", "ids": ids, "cols": d.get("cols"), "rows": d.get("rows")})
    return web.json_response({**job.summary(), "reconnect": bool(set(ids) & hardware.NEEDS_RECONNECT)})


def remembered_devices() -> dict:
    return load_config().get("devices", {})


async def scan_hardware() -> dict:
    res = await run_remote(hardware.SCAN_SCRIPT, 40)
    result = hardware.parse_scan(res.stdout, remembered_devices())
    studio.hw = result
    return result


async def api_hardware(request):
    studio.require()
    result = await scan_hardware()
    try:
        sig = await run_remote(hardware.SIGNATURE_SCRIPT, 15)
        studio.hw_sig = sig.stdout
    except AppError:
        pass
    return web.json_response(result)


async def api_hardware_remember(request):
    d = await request.json()
    key = str(d.get("key") or "")[:200]
    if not key:
        raise AppError("Missing device")
    cfg = load_config()
    devs = cfg.setdefault("devices", {})
    entry = devs.setdefault(key, {})
    if d.get("type") in hardware.DEVICE_TYPES:
        entry["type"] = d["type"]
    for k in ("microros", "bridge", "auto_agent"):
        if k in d:
            entry[k] = d[k]
    save_config(cfg)
    return web.json_response(entry)


async def api_microros_project(request):
    """Write a PlatformIO project (micro-ROS or serial-bridge firmware) into ~/microros/<name>."""
    studio.require()
    d = await request.json()
    typ, name, port = str(d.get("type")), str(d.get("name", "")).strip(), dev_arg(d)
    microros = bool(d.get("microros", True))
    t = hardware.DEVICE_TYPES.get(typ)
    if not t or not (t.get("mcu") if microros else (t.get("bridge") or t.get("mcu"))):
        raise AppError("This board type can't be programmed automatically.")
    if not SAFE_IDENT.match(name):
        raise AppError("Name: lowercase letters, digits and _ (start with a letter).")
    project = remote_path(f"~/microros/{name}")
    await studio.sftp.makedirs(project + "/src", exist_ok=True)
    distro = ros_distro_name()
    await sftp_write_text(f"{project}/platformio.ini", hardware.platformio_ini(typ, name, distro, port, microros))
    main = f"{project}/src/main.cpp"
    if d.get("overwrite", True) or not await sftp_exists(main):
        await sftp_write_text(main, hardware.microros_firmware(name, distro) if microros else hardware.BRIDGE_MAIN)
    return web.json_response({"ok": True, "project": project, "main": main,
                              "distro": hardware.microros_distro(distro)})


async def api_microros_probe(request):
    """Does the microcontroller already run micro-ROS? (needs the agent on the board)"""
    studio.require()
    d = await request.json()
    port = dev_arg(d)
    res = await run_remote(wrap_command(hardware.probe_command(port), False), 25)
    return web.json_response({"microros": res.exit_status == 0 and bool((res.stdout or "").strip())})


async def api_microros_sensors(request):
    """Which I2C sensors does a micro-ROS board report on /<node>/sensors?"""
    node = request.query.get("node", "")
    if not SAFE_IDENT.match(node):
        raise AppError("Invalid node name")
    res = await run_remote(wrap_command(f"timeout 6 ros2 topic echo --once /{node}/sensors std_msgs/msg/String", False), 20)
    m = re.search(r"data:\s*'?([^'\n]*)'?", res.stdout or "")
    if not m:
        return web.json_response({"online": False, "sensors": []})
    sensors = hardware.i2c_names(m.group(1))
    for s_ in sensors:
        s_["topic"] = f"/{node}/imu" if s_["template"] == "mpu6050" else None
    return web.json_response({"online": True, "sensors": sensors})


HW_PKG = "board_devices"


async def ensure_python_package(pkg: str, description: str) -> str:
    base = f"{ws_root()}/src/{pkg}"
    if not await sftp_exists(f"{base}/package.xml"):
        files = {
            "package.xml": PACKAGE_XML.format(pkg=pkg, description=description,
                                              depends="  <depend>rclpy</depend>\n  <depend>std_msgs</depend>"),
            "setup.py": SETUP_PY.format(pkg=pkg, description=description, scripts=""),
            "setup.cfg": SETUP_CFG.format(pkg=pkg), f"resource/{pkg}": "", f"{pkg}/__init__.py": "",
        }
        for rel, text in files.items():
            await studio.sftp.makedirs(posixpath.dirname(f"{base}/{rel}"), exist_ok=True)
            await sftp_write_text(f"{base}/{rel}", text)
    return base


async def api_hardware_node(request):
    """Create a ready-to-run node for a detected sensor in the package board_devices."""
    studio.require()
    d = await request.json()
    tmpl, name = d.get("template"), str(d.get("name", "")).strip()
    if tmpl not in hardware.NODE_TEMPLATES or not SAFE_IDENT.match(name):
        raise AppError("Choose a template and a valid name (lowercase letters, digits, _).")
    code, deps = hardware.NODE_TEMPLATES[tmpl]
    try:
        bus, addr = int(d.get("bus") or 1), int(d.get("addr") or 0)
    except (TypeError, ValueError):
        raise AppError("Invalid bus or address")
    port = dev_arg(d) if tmpl == "serial_bridge" else "/dev/ttyUSB0"
    base = await ensure_python_package(HW_PKG, "Nodes for the sensors and devices connected to this robot")
    target = f"{base}/{HW_PKG}/{name}.py"
    if await sftp_exists(target) and not d.get("overwrite"):
        raise AppError(f"{name}.py already exists in {HW_PKG}.", 409, exists=True, file=target)
    await sftp_write_text(target, code.format(name=name, bus=bus, addr=f"0x{addr:02x}", port=port))
    setup = await sftp_read_text(f"{base}/setup.py")
    entry = f"{name} = {HW_PKG}.{name}:main"
    if entry not in setup:
        m = re.search(r"""(['"])console_scripts\1\s*:\s*\[""", setup)
        if m:
            setup = setup[:m.end()] + f"\n            '{entry}'," + setup[m.end():]
            await sftp_write_text(f"{base}/setup.py", setup)
    xml = await sftp_read_text(f"{base}/package.xml")
    for dep in deps:
        xml = add_xml_depend(xml, dep)
    await sftp_write_text(f"{base}/package.xml", xml)
    return web.json_response({"ok": True, "package": HW_PKG, "path": base, "file": target, "executable": name})


async def hardware_watch(app):
    """Notice devices being plugged in or out (cheap fingerprint every 4 s, full scan on change)."""
    while True:
        await asyncio.sleep(4)
        if not studio.connected or not studio.clients or studio.hw_sig is None:
            continue
        try:
            sig = (await run_remote(hardware.SIGNATURE_SCRIPT, 15)).stdout
            if sig == studio.hw_sig:
                continue
            old = {d["key"] for d in (studio.hw or {}).get("devices", [])}
            studio.hw_sig = sig
            await asyncio.sleep(1.5)  # let the device finish appearing (serial/by-id links)
            result = await scan_hardware()
            studio.hw_sig = (await run_remote(hardware.SIGNATURE_SCRIPT, 15)).stdout
            new = {d["key"] for d in result["devices"]}
            await studio.broadcast({"type": "hardware", **result, "added": sorted(new - old), "removed": sorted(old - new)})
        except Exception:
            continue


async def api_examples(request):
    return web.json_response([{"id": k, "title": v["title"], "summary": v["summary"], "learn": v["learn"],
                               "nodes": list(v["nodes"]), "launch": list(v["launch"]), "open": v["open"]}
                              for k, v in EXAMPLES.items()])


async def api_ws_example(request):
    """Create one of the ready-made example packages in <workspace>/src."""
    studio.require()
    d = await request.json()
    ex_id = d.get("id")
    if ex_id not in EXAMPLES:
        raise AppError("Unknown example")
    pkg = str(d.get("package") or ex_id).strip()
    if not SAFE_IDENT.match(pkg):
        raise AppError("Package name: lowercase letters, digits and _.")
    base = f"{ws_root()}/src/{pkg}"
    if await sftp_exists(base):
        raise AppError(f"A package folder named {pkg} already exists.", 409, exists=True)
    files = example_files(ex_id, pkg)
    for rel, text in files.items():
        path = f"{base}/{rel}"
        await studio.sftp.makedirs(posixpath.dirname(path), exist_ok=True)
        await sftp_write_text(path, text)
    return web.json_response({"ok": True, "package": pkg, "path": base,
                              "open": f"{base}/{pkg}/{EXAMPLES[ex_id]['open']}.py"})


async def api_ws_new_launch(request):
    """Write launch/<name>.launch.py that starts the chosen nodes, and make sure it gets installed."""
    studio.require()
    d = await request.json()
    pkg, pkg_path = str(d.get("package", "")), remote_path(d.get("path"))
    name = str(d.get("name", "")).strip()
    nodes = [str(n) for n in d.get("nodes") or []]
    if not SAFE_IDENT.match(pkg) or not SAFE_IDENT.match(name):
        raise AppError("Names may only use lowercase letters, digits and _.")
    if not nodes or not all(SAFE_NAME.match(n) for n in nodes):
        raise AppError("Choose at least one node.")
    if not pkg_path.startswith(ws_root() + "/"):
        raise AppError("Package must be inside the workspace.")
    target = f"{pkg_path}/launch/{name}.launch.py"
    if await sftp_exists(target):
        raise AppError(f"launch/{name}.launch.py already exists.")
    await studio.sftp.makedirs(f"{pkg_path}/launch", exist_ok=True)
    await sftp_write_text(target, launch_file(pkg, [{"executable": n} for n in nodes], "Starts: " + ", ".join(nodes) + "."))
    notes = []
    if await sftp_exists(f"{pkg_path}/setup.py"):
        setup = await sftp_read_text(f"{pkg_path}/setup.py")
        if "launch/*" not in setup and "/launch'" not in setup:
            m = re.search(r"data_files\s*=\s*\[", setup)
            if m:
                setup = setup[:m.end()] + f"\n        ('share/{pkg}/launch', glob('launch/*.launch.py'))," + setup[m.end():]
                if not re.search(r"^from glob import glob", setup, re.M):
                    setup = "from glob import glob\n" + setup
                await sftp_write_text(f"{pkg_path}/setup.py", setup)
            else:
                notes.append("Add the launch folder to data_files in setup.py so it gets installed.")
    elif await sftp_exists(f"{pkg_path}/CMakeLists.txt"):
        cm = await sftp_read_text(f"{pkg_path}/CMakeLists.txt")
        if not re.search(r"install\(\s*DIRECTORY[^)]*launch", cm):
            line = "install(DIRECTORY launch DESTINATION share/${PROJECT_NAME})\n\n"
            i = cm.rfind("ament_package()")
            cm = (cm[:i] + line + cm[i:]) if i != -1 else cm + "\n" + line
            await sftp_write_text(f"{pkg_path}/CMakeLists.txt", cm)
    xml_path = f"{pkg_path}/package.xml"
    xml = await sftp_read_text(xml_path)
    for dep in ("launch", "launch_ros"):
        xml = add_xml_depend(xml, dep)
    await sftp_write_text(xml_path, xml)
    return web.json_response({"ok": True, "file": target, "notes": notes})


# --------------------------------------------------------------------------
# Jobs
# --------------------------------------------------------------------------
async def pump_job(job: Job):
    proc = job.proc
    try:
        while True:
            data = await proc.stdout.read(8192)
            if not data:
                break
            job.buffer += data
            job.total += len(data)
            if len(job.buffer) > JOB_BUFFER_BYTES:
                del job.buffer[:len(job.buffer) - JOB_BUFFER_BYTES]
            await studio.broadcast({"type": "out", "job": job.id, "end": job.total,
                                    "data": base64.b64encode(data).decode()})
    except (asyncssh.Error, OSError):
        pass
    try:
        await proc.wait(check=False)
    except (asyncssh.Error, OSError):
        pass
    job.status = "exited"
    job.ended = time.time()
    job.code = proc.returncode if proc.returncode is not None else -1
    await studio.broadcast({"type": "exit", "job": job.id, "code": job.code, "summary": job.summary()})


MOVES = ("run", "launch", "custom", "pub", "call")        # what may move the robot, like moveJobs() on the page


async def start_job(spec: dict) -> Job:
    conn, asked = studio.require(), studio.stops
    title, command = build_command(spec)
    cols, rows = int(spec.get("cols") or 120), int(spec.get("rows") or 30)
    job = Job(studio.next_job, title, command, spec)
    studio.next_job += 1
    job.proc = await conn.create_process(command, term_type="xterm-256color", term_size=(cols, rows),
                                         request_pty="force", encoding=None)
    job.status = "running"
    studio.jobs[job.id] = job
    # keep the list bounded: drop the oldest finished jobs
    finished = [j for j in studio.jobs.values() if j.status != "running"]
    for old in finished[:-30]:
        studio.jobs.pop(old.id, None)
    asyncio.create_task(pump_job(job))
    await studio.broadcast({"type": "start", "job": job.summary()})
    if studio.stops != asked and job.kind in MOVES:      # Stop was pressed while it was starting
        await stop_job(job)
    return job


async def api_job_start(request):
    job = await start_job(await request.json())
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


async def stop_job(job: Job):
    if job.status == "running":
        try:
            job.proc.stdin.write(b"\x03")
        except Exception:
            pass
        asyncio.create_task(escalate_stop(job))


async def api_job_stop(request):
    job = get_job(request)
    job.stops += 1
    await stop_job(job)
    return web.json_response(job.summary())


async def api_jobs_stop_all(request):
    studio.stops += 1
    for job in list(studio.jobs.values()):
        await stop_job(job)
    return web.json_response({"ok": True})


async def api_job_restart(request):
    old = job = get_job(request)
    if old.restarting:                       # a second click: one new copy is enough
        return web.json_response(old.summary())
    asked, old.restarting = (studio.stops, old.stops), True
    try:
        if old.status == "running":
            await stop_job(old)
            for _ in range(40):
                if old.status != "running":
                    break
                await asyncio.sleep(0.25)
        if (studio.stops, old.stops) == asked:       # else Stop was pressed meanwhile
            job = await start_job(dict(old.spec))
            if old.stops != asked[1]:                # or while the new one was starting
                await stop_job(job)
    finally:
        old.restarting = False
    return web.json_response(job.summary())


async def api_job_output(request):
    job = get_job(request)
    return web.json_response({"job": job.summary(), "end": job.total,
                              "data": base64.b64encode(bytes(job.buffer)).decode()})


async def api_job_remove(request):
    job = get_job(request)
    if job.status == "running":
        raise AppError("Stop the job first.")
    studio.jobs.pop(job.id, None)
    return web.json_response({"ok": True})


async def api_jobs_clear(request):
    for jid in [j.id for j in studio.jobs.values() if j.status != "running"]:
        studio.jobs.pop(jid, None)
    return web.json_response({"ok": True})


# --------------------------------------------------------------------------
# ROS inspector
# --------------------------------------------------------------------------
async def api_ros_list(request):
    kind = request.query.get("kind", "")
    cmds = {"nodes": "ros2 node list", "topics": "ros2 topic list -t", "services": "ros2 service list -t",
            "interfaces": "ros2 interface list -m"}
    if kind not in cmds:
        raise AppError("Unknown kind")
    res = await run_remote(wrap_command(cmds[kind], True), 45)
    if res.exit_status != 0:
        raise AppError((res.stderr or res.stdout or "ros2 failed").strip()[-600:], 502)
    items = []
    for ln in res.stdout.splitlines():
        ln = ln.strip()
        if not ln or ln.endswith(":"):
            continue
        m = re.match(r"^(\S+)\s+\[(.+)\]$", ln)
        items.append({"name": m.group(1), "type": m.group(2)} if m else {"name": ln, "type": ""})
    return web.json_response({"items": items})


async def api_ros_interface(request):
    t = request.query.get("type", "").split(",")[0].strip()
    if not SAFE_TYPE.match(t):
        raise AppError("Invalid interface type")
    res = await run_remote(wrap_command(
        f"ros2 interface proto {shlex.quote(t)}; echo '@@@'; ros2 interface show {shlex.quote(t)}", False), 30)
    proto, _, show = (res.stdout or "").partition("@@@")
    proto = proto.strip()
    if proto.startswith('"') and proto.endswith('"'):
        proto = proto[1:-1]
    return web.json_response({"type": t, "proto": proto.replace('\\n', '\n'), "definition": show.strip()})


# --------------------------------------------------------------------------
# Board health
# --------------------------------------------------------------------------
STATS_CMD = ("cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | tr '\\n' ' '; echo; "
             "grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree):' /proc/meminfo | awk '{print $2}' | tr '\\n' ' '; echo; "
             "cat /proc/loadavg; head -1 /proc/stat; nproc; df -B1 --output=size,used / | tail -1; "
             "cut -d' ' -f1 /proc/uptime; "
             "echo $(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq 2>/dev/null | sort -n | tail -1); "       # always one line
             "ip -4 -o addr show scope global 2>/dev/null | awk '{print $2\"=\"$4}' | tr '\\n' ' '; echo; " + blocks_api.AUTO_NAME)


async def api_board_stats(request):
    res = await run_remote(STATS_CMD, 15)
    lines = (res.stdout or "").split("\n") + [""] * 10
    try:
        temps = [int(x) / 1000 for x in lines[0].split() if x.lstrip("-").isdigit()]
        mem = [int(x) * 1024 for x in lines[1].split()] + [0, 0, 0, 0]
        load = lines[2].split()[:3]
        cpu = [int(x) for x in lines[3].split()[1:]]
        ncpu = int(lines[4] or 1)
        disk = [int(x) for x in lines[5].split()] + [0, 0]
        uptime = float(lines[6] or 0)
        freq = int(lines[7]) * 1000 if lines[7].strip().isdigit() else 0
        ips = lines[8].split()
    except (ValueError, IndexError):
        raise AppError("Could not read the health of the robot")
    usage = None
    if cpu:
        idle, total = cpu[3] + (cpu[4] if len(cpu) > 4 else 0), sum(cpu)
        if studio.cpu_prev:
            di, dt = idle - studio.cpu_prev[0], total - studio.cpu_prev[1]
            usage = round(100 * (1 - di / dt), 1) if dt > 0 else None
        studio.cpu_prev = (idle, total)
    return web.json_response({
        "temp": max(temps) if temps else None, "temps": temps,
        "mem_total": mem[0], "mem_avail": mem[1], "swap_total": mem[2], "swap_free": mem[3],
        "load": [float(x) for x in load] if load else [], "cpus": ncpu, "cpu": usage,
        "disk_total": disk[0], "disk_used": disk[1], "uptime": uptime, "freq": freq, "ips": ips, "autostart_running": lines[9].strip(),
    })


async def api_board_power(request):
    d = await request.json()
    action = d.get("action")
    if action not in ("reboot", "poweroff"):
        raise AppError("Unknown action")
    job = await start_job({"kind": "custom", "command": f"sudo {action}"})
    return web.json_response(job.summary())


# --------------------------------------------------------------------------
# WebSockets
# --------------------------------------------------------------------------
async def stop_when_alone(runner):
    await asyncio.sleep(4)                # a page reload is back within this time
    async with runner.lock:
        if not studio.clients:
            await runner.stop()


async def ws_events(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    studio.clients.add(ws)
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                data = json.loads(msg.data)
                job = studio.jobs.get(int(data.get("job", 0)))
            except (ValueError, TypeError):
                continue
            if not job or job.status != "running":
                continue
            try:
                if data.get("type") == "stdin":
                    job.proc.stdin.write(base64.b64decode(data["data"]))
                elif data.get("type") == "resize":
                    job.proc.change_terminal_size(int(data["cols"]), int(data["rows"]))
            except Exception:
                pass
    finally:
        studio.clients.discard(ws)
        if not studio.clients:            # the last window was closed: don't leave a robot driving
            runner = request.app["runner"]
            runner.alone = asyncio.create_task(stop_when_alone(runner))
    return ws


async def ws_term(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    if not studio.connected:
        await ws.send_str("\r\n\x1b[31mNot connected to a robot.\x1b[0m\r\n")
        await ws.close()
        return ws
    cols, rows = int(request.query.get("cols", 100)), int(request.query.get("rows", 28))
    ros = request.query.get("ros") == "1"
    command = None
    if ros:
        # an interactive shell with ROS + the workspace already sourced
        setup, wsdir = board_setting("ros_setup"), board_setting("ws")
        dom = str((studio.board or {}).get("domain_id") or "")
        rc = (f"[ -f ~/.bashrc ] && . ~/.bashrc; "
              + (f"export ROS_DOMAIN_ID={int(dom)}; " if dom.isdigit() else "")
              + (f"source {shpath(setup)}; " if setup else "")
              + f"cd {shpath(wsdir)} 2>/dev/null && {{ [ -f install/setup.bash ] && source install/setup.bash; }}; "
              + "PS1='\\[\\e[38;5;81m\\]ros\\[\\e[0m\\] \\[\\e[1;32m\\]\\u@\\h\\[\\e[0m\\]:\\[\\e[1;34m\\]\\w\\[\\e[0m\\]\\$ '")
        command = "bash --rcfile <(echo " + shlex.quote(rc) + ") -i"
        command = "bash -c " + shlex.quote(command)
    proc = await studio.conn.create_process(command, term_type="xterm-256color", term_size=(cols, rows),
                                            request_pty="force" if command else True, encoding=None)

    async def pump():
        try:
            while True:
                data = await proc.stdout.read(8192)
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
                try:
                    data = json.loads(msg.data)
                    if "resize" in data:
                        proc.change_terminal_size(int(data["resize"][0]), int(data["resize"][1]))
                except (ValueError, TypeError, asyncssh.Error):
                    pass
    finally:
        task.cancel()
        proc.close()
    return ws


async def watchdog(app):
    """Tell the UI when the SSH connection drops on its own (board rebooted, Wi-Fi lost...)."""
    while True:
        await asyncio.sleep(3)
        if studio.lock.locked():      # somebody is connecting or disconnecting, and says so at the end
            continue
        now = studio.connected
        if studio.seen and not now:
            for job in studio.jobs.values():
                if job.status == "running":
                    job.status, job.code, job.ended = "exited", -1, time.time()
            lost = {"lost": dict(studio.info)} if studio.conn else {}      # without a connection somebody has disconnected
            studio.conn = studio.sftp = None
            await studio.broadcast({"type": "status", **status_payload(), **lost})
        studio.seen = now


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------
async def index(request):
    """Serve the page with versioned asset URLs, so an updated app never runs stale cached files."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for f in [*STATIC.glob("*.js"), *STATIC.glob("*.css")]:
        html = html.replace(f"/static/{f.name}\"", f"/static/{f.name}?v={int(f.stat().st_mtime)}\"")
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})


def make_app(port: int, token: str) -> web.Application:
    app = web.Application(middlewares=[security], client_max_size=MAX_UPLOAD_BYTES + 1024 * 1024)
    app["port"], app["token"] = port, token
    app.add_routes([
        web.get("/", index),
        web.static("/static", STATIC, follow_symlinks=False),
        web.get("/api/config", api_config),
        web.post("/api/boards", api_board_save),
        web.delete("/api/boards/{bid}", api_board_delete),
        web.post("/api/ui", api_ui_save),
        web.get("/api/status", api_status),
        web.post("/api/connect", api_connect),
        web.post("/api/disconnect", api_disconnect),
        web.post("/api/forget_host", api_forget_host),
        web.post("/api/install_key", api_install_key),
        web.post("/api/scan", api_scan),
        web.post("/api/scan/stop", api_scan_stop),
        web.get("/api/fs/list", api_fs_list),
        web.get("/api/fs/read", api_fs_read),
        web.post("/api/fs/write", api_fs_write),
        web.post("/api/fs/op", api_fs_op),
        web.post("/api/fs/upload", api_fs_upload),
        web.get("/api/fs/download", api_fs_download),
        web.get("/api/fs/find", api_fs_find),
        web.get("/api/fs/grep", api_fs_grep),
        web.get("/api/ws/packages", api_ws_packages),
        web.post("/api/ws/new_node", api_ws_new_node),
        web.get("/api/examples", api_examples),
        web.get("/api/board/check", api_board_check),
        web.post("/api/board/fix", api_board_fix),
        web.get("/api/hardware", api_hardware),
        web.post("/api/hardware/remember", api_hardware_remember),
        web.post("/api/hardware/node", api_hardware_node),
        web.post("/api/microros/project", api_microros_project),
        web.post("/api/microros/probe", api_microros_probe),
        web.get("/api/microros/sensors", api_microros_sensors),
        web.post("/api/ws/example", api_ws_example),
        web.post("/api/ws/new_launch", api_ws_new_launch),
        web.post("/api/jobs", api_job_start),
        web.post("/api/jobs/stop_all", api_jobs_stop_all),
        web.post("/api/jobs/clear", api_jobs_clear),
        web.post("/api/jobs/{jid}/stop", api_job_stop),
        web.post("/api/jobs/{jid}/restart", api_job_restart),
        web.get("/api/jobs/{jid}/output", api_job_output),
        web.delete("/api/jobs/{jid}", api_job_remove),
        web.get("/api/ros/list", api_ros_list),
        web.get("/api/ros/interface", api_ros_interface),
        web.get("/api/board/stats", api_board_stats),
        web.post("/api/board/power", api_board_power),
        web.get("/ws/events", ws_events),
        web.get("/ws/term", ws_term),
    ])

    blocks_api.setup(app, sys.modules[__name__])

    async def on_startup(_app):
        _app["watchdog"] = asyncio.create_task(watchdog(_app))
        _app["hwwatch"] = asyncio.create_task(hardware_watch(_app))

    async def on_cleanup(_app):
        _app["watchdog"].cancel()
        _app["hwwatch"].cancel()
        if studio.scan_cancel:
            studio.scan_cancel.set()
        await studio.disconnect()
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def bind_socket(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # on Windows, REUSEADDR would let two programs share the port; EXCLUSIVEADDRUSE is what REUSEADDR means elsewhere
    sock.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
    sock.bind(("127.0.0.1", port))
    sock.listen(128)
    sock.setblocking(False)
    return sock


async def serve(sock: socket.socket, token: str, ready: threading.Event | None = None,
                stop: asyncio.Event | None = None):
    port = sock.getsockname()[1]
    runner = web.AppRunner(make_app(port, token), access_log=None)
    await runner.setup()
    await web.SockSite(runner, sock).start()
    if ready:
        ready.set()
    try:
        await (stop.wait() if stop else asyncio.Event().wait())
    finally:
        await runner.cleanup()


def main():
    ap = argparse.ArgumentParser(description=f"{APP_NAME} (web mode)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    token = os.environ.get("STUDIO_TOKEN") or secrets.token_urlsafe(24)
    try:
        sock = bind_socket(args.port)
    except OSError:
        sock = bind_socket(0)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/?token={token}"
    print(f"\n  {APP_NAME} {VERSION}\n  Open: {url}\n  (listening on 127.0.0.1 only; Ctrl+C to quit)\n", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        asyncio.run(serve(sock, token))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

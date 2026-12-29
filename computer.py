"""The user's own computer: everything that Linux and Windows do differently, in one place.

(The robot always runs Linux; nothing here is about it.) Only the standard library: studio.py needs this
before the dependencies are installed.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

WINDOWS = os.name == "nt"
APP_ID = "odroid-ros-studio"
WINDOWS_APP_ID = "ioannis-madimenos.odroid-ros-studio"        # the taskbar groups by it; the same as in packaging/windows/installer.nsi
# for subprocess calls: programs without a window of their own must not flash a black one
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
WINDOWLESS = WINDOWS and Path(sys.executable).stem.lower() == "pythonw"       # started from the menu: there is no console


# --------------------------------------------------------------------------
# Folders and files
# --------------------------------------------------------------------------
def config_dir() -> Path:
    """Saved robots, settings and programs."""
    if os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"]) / APP_ID
    if WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_ID
    return Path.home() / ".config" / APP_ID


def log_file() -> Path:
    """Windows only: what the app says when it has no console."""
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_ID / "studio.log"


def private_dir(path: Path):
    """~/.ssh. On Windows it inherits the rights of the user's folder, which are private and what ssh.exe expects."""
    if WINDOWS:
        path.mkdir(parents=True, exist_ok=True)
    else:
        path.mkdir(mode=0o700, exist_ok=True)


def move(src: Path, dst: Path):
    """Replace dst by src. On Windows a virus scanner or a backup may hold a file for a moment: try again."""
    for pause in (0.02, 0.05, 0.1, 0.2) if WINDOWS else ():
        try:
            return src.replace(dst)
        except PermissionError:
            time.sleep(pause)
    return src.replace(dst)


_RESERVED = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9¹²³]) *(\.|$)", re.I)


def to_file_name(name: str, windows: bool = WINDOWS) -> str:
    """The name of a program as (the start of) a file name. Windows refuses some names that are fine on Linux, and "a:b" would even
    end up hidden inside a file called "a". What it can't have is written as %XX there."""
    if not windows:
        return name
    esc = lambda c: f"%{ord(c):02X}"  # noqa: E731
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]|%(?=[0-9A-Fa-f]{2})|[. ]$', lambda m: esc(m[0]), name)
    return esc(name[0]) + name[1:] if _RESERVED.match(name) else name


def from_file_name(stem: str, windows: bool = WINDOWS) -> str:
    return re.sub(r"%([0-9A-Fa-f]{2})", lambda m: chr(int(m[1], 16)), stem) if windows else stem


# --------------------------------------------------------------------------
# Programs
# --------------------------------------------------------------------------
def venv_python(venv: Path) -> Path:
    return venv / "Scripts" / "python.exe" if WINDOWS else venv / "bin" / "python"


def restart(argv):
    """Go on as another program. Windows can't replace a running one, so this one waits for it there."""
    argv = [str(a) for a in argv]
    if not WINDOWS:
        os.execv(argv[0], argv)
    if WINDOWLESS:
        argv[0] = str(Path(argv[0]).with_name("pythonw.exe"))
    p = subprocess.Popen(argv)
    while True:
        try:
            sys.exit(p.wait())
        except KeyboardInterrupt:            # the other one gets the same Ctrl+C and ends by itself
            pass


# --------------------------------------------------------------------------
# Networks this computer is in
# --------------------------------------------------------------------------
VIRTUAL = ("docker", "veth", "br-", "virbr", "tun", "tailscale", "zt", "wg")
VIRTUAL_WINDOWS = re.compile(r"vethernet \((default switch|wsl|dockernat|nat)|virtualbox|vmware|docker|tailscale|zerotier|wireguard|wintun|tap-windows|openvpn|bluetooth|npcap|loopback", re.I)


def _cmd(cmd, timeout=8):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **QUIET)
    except (OSError, subprocess.TimeoutExpired):
        return None


def local_networks() -> list:
    """[(name, own address, network)] of the real network cards (IPv4)."""
    if WINDOWS:
        try:
            return [(name, ip, ipaddress.ip_interface(f"{ip}/{prefix}").network) for name, ip, prefix in _windows_cards()]
        except (OSError, AttributeError, ValueError):
            return []
    res = _cmd(["ip", "-j", "-4", "addr", "show"])
    nets = []
    if not res or res.returncode != 0:
        return nets
    try:
        data = json.loads(res.stdout)
    except ValueError:
        return nets
    for itf in data:
        name = itf.get("ifname", "")
        if not name or name == "lo" or name.startswith(VIRTUAL):
            continue
        if str(itf.get("operstate", "")).upper() == "DOWN":
            continue
        for a in itf.get("addr_info", []):
            if a.get("family") == "inet" and a.get("local"):
                iface = ipaddress.ip_interface(f'{a["local"]}/{a.get("prefixlen", 24)}')
                nets.append((name, str(iface.ip), iface.network))
    return nets


def neighbours() -> dict:
    """{IPv4 address: hardware address} of the devices this computer has just talked to."""
    if WINDOWS:
        try:
            return _windows_neighbours()
        except (OSError, AttributeError):
            return {}
    res = _cmd(["ip", "-j", "neigh", "show"])
    out = {}
    if res and res.returncode == 0:
        try:
            for e in json.loads(res.stdout):
                dst, mac = e.get("dst", ""), e.get("lladdr")
                if mac and ":" not in dst:
                    out[dst] = mac.lower()
        except ValueError:
            pass
    return out


def _windows_cards() -> list:
    """[(name, address, prefix length)], asked from Windows itself: the words of ipconfig depend on the language."""
    import ctypes
    import socket
    from ctypes import POINTER, Structure, c_char_p, c_int, c_ubyte, c_ulong, c_ulonglong, c_void_p, c_wchar_p

    class SocketAddress(Structure):
        _fields_ = [("sockaddr", POINTER(c_ubyte)), ("length", c_int)]

    class Unicast(Structure):                # IP_ADAPTER_UNICAST_ADDRESS
        pass
    Unicast._fields_ = [("size", c_ulong), ("flags", c_ulong), ("next", POINTER(Unicast)), ("address", SocketAddress), ("prefix_origin", c_int),
                        ("suffix_origin", c_int), ("dad", c_int), ("valid", c_ulong), ("preferred", c_ulong), ("lease", c_ulong), ("prefix", c_ubyte)]

    class Adapter(Structure):                # IP_ADAPTER_ADDRESSES, its first part
        pass
    Adapter._fields_ = [("size", c_ulong), ("index", c_ulong), ("next", POINTER(Adapter)), ("guid", c_char_p), ("unicast", POINTER(Unicast)),
                        ("anycast", c_void_p), ("multicast", c_void_p), ("dns", c_void_p), ("dns_suffix", c_wchar_p), ("description", c_wchar_p),
                        ("name", c_wchar_p), ("mac", c_ubyte * 8), ("mac_length", c_ulong), ("flags", c_ulong), ("mtu", c_ulong),
                        ("type", c_ulong), ("status", c_int)]

    ask = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
    ask.argtypes, ask.restype = [c_ulong, c_ulong, c_void_p, c_void_p, POINTER(c_ulong)], c_ulong
    size = c_ulong(16384)
    for _ in range(4):
        buf = (c_ulonglong * (size.value // 8 + 1))()                # aligned like the structures in it
        err = ask(socket.AF_INET, 0x2 | 0x4 | 0x8, None, buf, ctypes.byref(size))       # without anycast, multicast and DNS servers
        if err != 111:                       # ERROR_BUFFER_OVERFLOW: size now says how much it needs
            break
    if err:                                  # also 232: no network at all
        return []
    out, card = [], ctypes.cast(buf, POINTER(Adapter))
    while card:
        a = card.contents
        # 24: loopback, 131: tunnel, 23: dial-up and VPN; status 1: up
        if a.status == 1 and a.type not in (23, 24, 131) and not VIRTUAL_WINDOWS.search(f"{a.description} {a.name}"):
            u = a.unicast
            while u:
                raw = u.contents.address
                if raw.length >= 8:
                    ip = ".".join(str(raw.sockaddr[i]) for i in range(4, 8))
                    if not ip.startswith("169.254.") or not u.contents.next:         # an address it gave itself: only without a better one
                        out.append((a.name or "", ip, u.contents.prefix))
                u = u.contents.next
        card = a.next
    return out


def _windows_neighbours() -> dict:
    import ctypes
    from ctypes import Structure, c_ubyte, c_ulong

    class Row(Structure):                    # MIB_IPNETROW
        _fields_ = [("index", c_ulong), ("mac_length", c_ulong), ("mac", c_ubyte * 8), ("ip", c_ubyte * 4), ("type", c_ulong)]

    ask, size = ctypes.WinDLL("iphlpapi").GetIpNetTable, c_ulong(0)
    ask.argtypes, ask.restype = [ctypes.c_void_p, ctypes.POINTER(c_ulong), ctypes.c_int], c_ulong
    for _ in range(4):
        buf = (c_ulong * (size.value // 4 + 1))()
        err = ask(buf, ctypes.byref(size), 0)
        if err != 122:                       # ERROR_INSUFFICIENT_BUFFER
            break
    if err:
        return {}
    rows = (Row * buf[0]).from_buffer(buf, ctypes.sizeof(c_ulong))
    return {".".join(map(str, r.ip)): ":".join(f"{b:02x}" for b in r.mac[:6]) for r in rows if r.type != 2 and r.mac_length == 6}      # 2: no longer valid


# --------------------------------------------------------------------------
# ~/.ssh/known_hosts (Windows may not have ssh-keygen)
# --------------------------------------------------------------------------
def forget_known_host(path: Path, pattern: str) -> int:
    """Remove every key of this host, like ssh-keygen -R. pattern: "host" or "[host]:port". Returns how many lines went."""
    def about(line: bytes) -> bool:
        words = line.split()
        if not words or words[0].startswith(b"#"):
            return False
        if words[0].startswith(b"@"):        # @revoked and @cert-authority are not keys of one host
            return False
        for name in words[0].decode("utf-8", "replace").split(","):
            if name.lower() == pattern.lower():
                return True
            if name.startswith("|1|"):       # hashed: HMAC-SHA1 of the name
                try:
                    salt, digest = (base64.b64decode(x) for x in name[3:].split("|"))
                except ValueError:
                    continue
                if hmac.compare_digest(hmac.new(salt, pattern.lower().encode(), hashlib.sha1).digest(), digest):
                    return True
        return False
    lines = path.read_bytes().splitlines(keepends=True)
    keep = [x for x in lines if not about(x)]
    if len(keep) < len(lines):
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(b"".join(keep))
        move(tmp, path)
    return len(lines) - len(keep)

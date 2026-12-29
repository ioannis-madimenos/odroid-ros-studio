"""Tests for computer.py: what Linux and Windows do differently on the user's computer."""
import base64
import hashlib
import hmac
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import computer  # noqa: E402

to, back = (lambda n: computer.to_file_name(n, True)), (lambda n: computer.from_file_name(n, True))


class FileNames(unittest.TestCase):
    def test_there_and_back(self):
        for name in ("Dance", "Γειά σου 🤖", "Mission 1: Wake up", "What?", 'a<b>|"*\\/', "tab\there", "x.", "x..", "x ", "...", "con", "CON", "nul.txt", "com1.a.b",
                     "LPT9", "com¹", "conin$", "aux ", "console", "common", "50%", "50%2", "50%25", "%41", "%%41", "a%3Ab"):
            f = to(name)
            self.assertEqual(back(f), name)
            self.assertNotRegex(f, r'[\x00-\x1f<>:"/\\|?*]|[. ]$')
            self.assertFalse(computer._RESERVED.match(f), f)
        self.assertEqual([to(n) for n in ("Dance 2.0", "50%", "What?", "con", "console")], ["Dance 2.0", "50%", "What%3F", "%63on", "console"])

    def test_different_names_stay_different(self):
        names = ["a:b", "a%3Ab", "a%253Ab", "a.", "a%2E", "con", "%63on"]
        self.assertEqual(len({to(n) for n in names}), len(names))

    def test_linux_keeps_every_name(self):
        for name in ("What?", "a%3Ab", "con", "x."):
            self.assertEqual((computer.to_file_name(name, False), computer.from_file_name(name, False)), (name, name))


class KnownHosts(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "known_hosts"

    def test_one_host_is_forgotten(self):
        salt = b"0123456789abcdefghij"
        digest = lambda n: base64.b64encode(hmac.new(salt, n.encode(), hashlib.sha1).digest()).decode()  # noqa: E731
        hashed = lambda n: f"|1|{base64.b64encode(salt).decode()}|{digest(n)}"  # noqa: E731
        stay = ["# robot ssh-rsa A", "", "robot2 ssh-rsa A", "[robot]:2222 ssh-rsa A", f"{hashed('other')} ssh-rsa A", "|1|damaged ssh-rsa A", "|1|a|b ssh-rsa A", "@revoked robot ssh-rsa A"]
        go = ["robot ssh-ed25519 A", "Robot,10.0.0.7 ssh-rsa A", f"{hashed('robot')} ssh-rsa A"]
        self.file.write_bytes("\r\n".join([*stay, *go, "last ssh-rsa Käse"]).encode("latin-1"))
        self.assertEqual(computer.forget_known_host(self.file, "robot"), 3)
        self.assertEqual(self.file.read_bytes(), "\r\n".join([*stay, "last ssh-rsa Käse"]).encode("latin-1"))
        self.assertEqual(computer.forget_known_host(self.file, "[robot]:2222"), 1)
        self.assertEqual(computer.forget_known_host(self.file, "nobody"), 0)


class Moving(unittest.TestCase):
    def test_a_file_that_is_held_for_a_moment(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            a.write_text("new"), b.write_text("old")
            real, tries = Path.replace, []

            def held(src, dst):
                tries.append(1)
                if len(tries) < 3:
                    raise PermissionError(13, "held")
                return real(src, dst)
            with mock.patch.object(computer, "WINDOWS", True), mock.patch.object(Path, "replace", held):
                computer.move(a, b)
            self.assertEqual((b.read_text(), a.exists(), len(tries)), ("new", False, 3))
            a.write_text("x")
            with mock.patch.object(computer, "WINDOWS", True), mock.patch.object(Path, "replace", side_effect=PermissionError(13, "held")), self.assertRaises(PermissionError):
                computer.move(a, b)


class Folders(unittest.TestCase):
    def test_settings(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/x"}):
            self.assertEqual(computer.config_dir(), Path("/x/odroid-ros-studio"))
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "", "APPDATA": str(Path.home() / "Roaming")}):
            self.assertEqual(computer.config_dir(), Path.home() / ("Roaming" if os.name == "nt" else ".config") / "odroid-ros-studio")


@unittest.skipUnless(os.name == "nt", "asks Windows")
class Windows(unittest.TestCase):
    def test_networks(self):
        nets = computer.local_networks()
        self.assertTrue(nets)
        for name, ip, net in nets:
            self.assertTrue(name)
            self.assertIn(computer.ipaddress.ip_address(ip), net)
            self.assertFalse(net.is_loopback)

    def test_neighbours(self):
        for ip, mac in computer.neighbours().items():
            computer.ipaddress.ip_address(ip)
            self.assertRegex(mac, r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")

    def test_going_on_as_another_program(self):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); import computer; computer.restart([sys.executable, '-c', 'import sys; print(sys.argv[1]); sys.exit(7)', 'two words'])"
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
        self.assertEqual((r.stdout.strip(), r.returncode), ("two words", 7), r.stderr)


if __name__ == "__main__":
    unittest.main()

"""The scripts that fix the setup of the robot, run with a pretended sudo."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hardware  # noqa: E402


class FixGroups(unittest.TestCase):
    def run_it(self, sudo_works):
        with tempfile.TemporaryDirectory() as d:
            for name, body in (("sudo", f"exit {0 if sudo_works else 1}"), ("getent", '[ "$2" = dialout ]')):      # a robot without the other groups
                with open(os.path.join(d, name), "w") as f:
                    f.write("#!/bin/sh\n" + body + "\n")
                os.chmod(os.path.join(d, name), 0o755)
            return subprocess.run(["bash", "-c", hardware.fix_script(["groups"], 0)], env={"PATH": d + ":/usr/bin:/bin", "USER": "x", "HOME": d}, capture_output=True, text=True, timeout=20)

    def test_a_group_that_is_missing_is_no_failure(self):
        r = self.run_it(True)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("Reconnect to the robot", r.stdout)

    def test_a_failure_is_told(self):
        r = self.run_it(False)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("Reconnect to the robot", r.stdout)


if __name__ == "__main__":
    unittest.main()

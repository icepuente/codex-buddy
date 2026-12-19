"""Exercise Windows focus detection in a disposable, hidden console."""

import os
import subprocess
import sys
import unittest


@unittest.skipUnless(os.name == "nt", "Windows console API")
class ConsoleFocus(unittest.TestCase):
    def test_console_title_match_and_detach(self):
        # The GUI runs without an inherited console. Create one separate test
        # console with our own title instead of touching an interactive shell.
        child = """
import ctypes, sys
assert ctypes.windll.kernel32.SetConsoleTitleW("Read source - example-project")
print("ready",flush=True)
sys.stdin.readline()
"""
        with subprocess.Popen(
            [sys._base_executable, "-c", child],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
            text=True,
        ) as proc:
            try:
                self.assertEqual(proc.stdout.readline().strip(), "ready")
                probe = f"""
from buddy.focus import console_matches,kernel
assert not kernel.GetConsoleWindow()
assert console_matches({proc.pid},1,"Read source - example-project")
assert not console_matches({proc.pid},1,"A different terminal tab")
assert not kernel.GetConsoleWindow()
"""
                result = subprocess.run(
                    [sys._base_executable, "-c", probe],
                    creationflags=0x8,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            finally:
                proc.stdin.close()

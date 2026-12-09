"""`sofia restart` / `sofia install` on Windows: Sofia's output goes to logs/sofia.log (2026-12-09 07:15: with
stdout = DEVNULL the log got no line at all, not even "Sofia started")."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sofia import cli, config  # noqa: E402


@unittest.skipUnless(sys.platform == "win32", "Windows only: macOS keeps launchd's own redirect")
class WinStartLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        self.addCleanup(os.environ.pop, "SOFIA_HOME", None)

    def test_her_output_goes_to_the_log(self):
        seen = []

        def popen(cmd, **kw):
            seen.append(kw)
            # what the started Sofia would print, through the very handle she is given
            os.write(kw["stdout"].fileno(), b"Sofia started\n")
            return mock.Mock(pid=1)
        log = config.path("logs", "sofia.log")
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "w", encoding="utf-8") as f:
            f.write("earlier line\n")
        with mock.patch.object(subprocess, "Popen", popen), mock.patch.object(cli, "win_running_pid",
                                                                              lambda: 1234):
            self.assertEqual(cli.win_start(), 1234)
        self.assertIs(seen[0]["stdout"], seen[0]["stderr"])
        self.assertNotEqual(seen[0]["stdout"], subprocess.DEVNULL)
        self.assertTrue(seen[0]["stdout"].closed)   # the parent lets go of it; the child keeps its own
        with open(log, encoding="utf-8") as f:
            self.assertEqual(f.read(), "earlier line\nSofia started\n")   # appended, not overwritten


if __name__ == "__main__":
    unittest.main()

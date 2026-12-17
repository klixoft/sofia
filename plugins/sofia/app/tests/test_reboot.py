"""A run the computer's own restart killed goes on by itself in the same session, once (Windows Update
2026-12-08: Tim Hortons and Nikon were marked "Failed ❌ exit code None")."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sofia import config, runner  # noqa: E402
from sofia.daemon import REBOOT_NUDGE, Sofia  # noqa: E402

BOOT_TIME = runner.boot_time   # the real one (setUp replaces it)
SID = "11111111-2222-3333-4444-555555555555"


class FakeProc:
    pid = 4242

    def poll(self):
        return None


class RebootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        self.addCleanup(os.environ.pop, "SOFIA_HOME", None)
        cfg = dict(config.DEFAULTS, telegram_token="T", chat_id=-1, allowed_user_ids=[7],
                   workspace=self.tmp, claude_bin="claude")
        self.sofia = Sofia(cfg, config.load_state(), tg=object())
        self.said, self.started = [], []
        self.sofia.say = lambda text, ticket=None, **kw: self.said.append(text)
        self.sofia.trip = lambda *a, **kw: None
        self.now = time.time()
        self.boot = self.now - 120   # the PC came back two minutes ago
        self.alive = set()

        def start(cmd, cwd, out, mode=None):
            self.started.append(cmd)
            return FakeProc()
        for name, fake in (("boot_time", lambda: self.boot), ("start", start),
                           ("transcript_path", lambda sid: "/fake/%s.jsonl" % sid if sid else None),
                           ("pid_alive", lambda pid: pid in self.alive)):
            patch = mock.patch.object(runner, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def ticket(self, **kw):
        out = os.path.join(self.tmp, "run-1.json")
        t = dict(id="t1", title="Tim Hortons", state="running", pid=999, session_id=SID, runs=1,
                 out=out, started=self.boot - 3600)   # started an hour before the restart
        t.update(kw)
        self.sofia.state["tickets"]["t1"] = t
        return t

    def test_a_run_killed_by_a_restart_resumes_the_same_session_once(self):
        t = self.ticket()
        self.sofia.adopt()
        self.assertEqual(t["state"], "running")
        self.assertEqual(len(self.started), 1)
        cmd = self.started[0]
        self.assertEqual(cmd[cmd.index("--resume") + 1], SID)          # the same session, not a new build
        self.assertEqual(cmd[cmd.index("-p") + 1], REBOOT_NUDGE)
        self.assertEqual(t["runs"], 2)
        self.assertTrue(t["reboot_resumed"])
        self.assertIn("t1", self.sofia.procs)
        self.assertEqual(len(self.said), 1)
        self.assertEqual(len(self.said[0].splitlines()), 1)                # one line to the user
        self.assertIn("PC restarted", self.said[0])
        self.assertNotIn("exit code None", self.said[0])

        # the computer restarts again under the resumed run: reported as failed, as before
        self.sofia.procs.clear()
        self.boot = time.time() + 1
        self.sofia.adopt()
        self.assertEqual(t["state"], "failed")
        self.assertEqual(len(self.started), 1)
        self.assertIn("Failed ❌", self.said[-1])

    def test_a_new_run_may_be_resumed_after_a_restart_again(self):
        t = self.ticket(reboot_resumed=True, built=True)
        self.sofia.start_run(t, "make the logo bigger")
        self.assertNotIn("reboot_resumed", t)

    def test_a_run_that_died_without_a_restart_still_fails(self):
        t = self.ticket(started=self.boot + 30)   # started after the PC came up
        self.sofia.adopt()
        self.assertEqual(t["state"], "failed")
        self.assertFalse(self.started)
        self.assertIn("exit code None", self.said[-1])

    def test_a_live_run_is_still_adopted(self):
        t = self.ticket(started=self.boot + 30)
        self.alive.add(999)
        self.sofia.adopt()
        self.assertEqual(t["state"], "running")
        self.assertIsNone(self.sofia.procs["t1"])
        self.assertFalse(self.started)

    def test_a_pid_reused_after_the_restart_is_not_the_run(self):
        t = self.ticket()
        self.alive.add(999)   # another program got the old pid
        self.sofia.adopt()
        self.assertEqual(len(self.started), 1)
        self.assertTrue(t["reboot_resumed"])

    def test_without_a_session_on_disk_it_fails_as_before(self):
        t = self.ticket()
        with mock.patch.object(runner, "transcript_path", lambda sid: None):
            self.sofia.adopt()
        self.assertEqual(t["state"], "failed")
        self.assertFalse(self.started)

    def test_an_answer_written_before_the_restart_counts(self):
        t = self.ticket(built=True)
        with open(t["out"], "w", encoding="utf-8") as f:
            json.dump({"type": "result", "is_error": False,
                       "result": "Done.\nSOFIA_STATUS: question"}, f)
        self.sofia.adopt()
        self.assertEqual(t["state"], "question")
        self.assertFalse(self.started)

    def test_the_boot_time_comes_from_the_system(self):
        boot = BOOT_TIME()
        self.assertIsNotNone(boot)
        self.assertLess(boot, time.time())
        self.assertGreater(boot, time.time() - 365 * 86400)


if __name__ == "__main__":
    unittest.main()

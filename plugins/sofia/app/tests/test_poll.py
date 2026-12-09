"""An MRM check whose session had no MRM connector is a failed check, not "0 tickets" (2026-12-09 07:14:
`me` was the session's excuse, tickets [], and the log said "poll: 0 tickets")."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sofia import config  # noqa: E402
from sofia.daemon import Sofia  # noqa: E402

ME = "c1d9b964-5d1d-443a-8806-bed737488a94"


class NoTelegram:
    def delete(self, *a):
        pass


class PollTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        self.addCleanup(os.environ.pop, "SOFIA_HOME", None)
        cfg = dict(config.DEFAULTS, telegram_token="T", chat_id=-1, allowed_user_ids=[7], workspace=self.tmp)
        self.sofia = Sofia(cfg, config.load_state(), tg=NoTelegram())
        self.said = []
        self.sofia.say = lambda text, ticket=None, **kw: self.said.append(text)
        self.sofia.state["tickets"]["t1"] = dict(id="t1", title="Nikon", state="review", runs=1)

    def poll(self, answer):
        out = config.path("runs", "poll.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"type": "result", "is_error": False, "result": "done", "structured_output": answer}, f)
        self.sofia.finish_poll(0)

    def test_a_session_without_the_mrm_connector_is_a_failed_check(self):
        excuse = ("unavailable: the MRM connector (mcp__claude_ai_MRM__whoami) is not loaded in this session, "
                  "so no user id was returned")
        self.poll({"me": excuse, "tickets": []})
        self.assertIn("not loaded in this session", self.sofia.state["poll_error"])
        self.assertTrue(any(m.startswith("Could not check MRM: ") and "not loaded" in m for m in self.said))
        self.assertFalse(self.sofia.state["first_poll_done"])          # nothing was taken as MRM's answer
        self.assertEqual(self.sofia.state["tickets"]["t1"]["state"], "review")

    def test_an_empty_or_odd_id_is_a_failed_check(self):
        for me in ("", None, "unknown", 42):
            self.said.clear()
            self.sofia.state["poll_error"] = None
            self.poll({"me": me, "tickets": []})
            self.assertTrue(self.sofia.state["poll_error"], me)
            self.assertIn("whoami", self.sofia.state["poll_error"])

    def test_a_real_id_is_a_check(self):
        self.poll({"me": ME, "tickets": [{"ticket_id": "m1", "title": "Tim Hortons", "designer_id": ME},
                                         {"ticket_id": "m2", "title": "Not mine", "designer_id": "x"}]})
        self.assertIsNone(self.sofia.state["poll_error"])
        self.assertTrue(self.sofia.state["first_poll_done"])
        self.assertIn("m1", self.sofia.state["tickets"])
        self.assertNotIn("m2", self.sofia.state["tickets"])


if __name__ == "__main__":
    unittest.main()

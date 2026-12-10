"""The showcase link for the panel's "Open Showcase": a slug MRM gave becomes an address, and both MRM
helpers ask for the slug."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sofia import config, runner, showcase, web  # noqa: E402


class ShowcaseLinkTest(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(config.DEFAULTS, mrm_server="MRM")

    def test_a_slug_becomes_the_showcase_address(self):
        self.assertEqual(showcase.address("auto-showcase-bDD3rvNT"), "https://mrm.sofiapulse.com/p/auto-showcase-bDD3rvNT")
        self.assertEqual(showcase.address("https://mrm.sofiapulse.com/p/abc123"), "https://mrm.sofiapulse.com/p/abc123")
        for bad in (None, "", "no showcase yet", "a/b?c", 7):
            self.assertEqual(showcase.address(bad), "")

    def test_the_mrm_check_asks_for_the_showcase_of_rework_tickets_once(self):
        prompt = runner.poll_prompt(self.cfg, ["t-1"])
        self.assertIn("mcp__MRM__presentation_summary", prompt)
        self.assertIn("already known: t-1", prompt)
        self.assertNotIn("already known", runner.poll_prompt(self.cfg))
        self.assertIn("mcp__MRM__presentation_summary", runner.poll_cmd(self.cfg))
        self.assertIn("showcase_slug", runner.POLL_SCHEMA["properties"]["tickets"]["items"]["properties"])

    def test_the_hand_in_asks_for_the_showcase_in_both_forms(self):
        ticket = {"id": "t-1", "title": "T", "link": "https://flow.example/c/1"}
        for t in (ticket, dict(ticket, status_only=True)):
            self.assertIn("presentation_summary", runner.handin_prompt(t, self.cfg))
            self.assertIn("mcp__MRM__presentation_summary", runner.handin_cmd(self.cfg, t))

    def test_the_card_carries_the_showcase(self):
        ticket = {"id": "t-1", "title": "T", "state": "approved", "showcase": "https://mrm.sofiapulse.com/p/abc123"}
        state = {"paused": False}
        self.assertEqual(web.ticket_card(ticket, self.cfg, state, 0)["showcase"], "https://mrm.sofiapulse.com/p/abc123")
        self.assertEqual(web.ticket_card(dict(ticket, showcase=None), self.cfg, state, 0)["showcase"], "")


from tests.test_flow import FlowTest  # noqa: E402


class OldTicketsTest(unittest.TestCase):
    """The one-time lookup for tickets handed in before Sofia kept the showcase."""
    # FlowTest's Sofia with the fake Telegram and the fake Claude, without its tests
    setUp, set_tickets, spin, claude_calls = FlowTest.setUp, FlowTest.set_tickets, FlowTest.spin, FlowTest.claude_calls

    def old_ticket(self):
        os.environ["FAKE_SHOWCASE"] = "auto-showcase-x"
        self.addCleanup(os.environ.pop, "FAKE_SHOWCASE", None)
        state = self.sofia.state
        state["first_poll_done"], state["last_poll"] = True, 9e12   # no MRM check in this test
        state["tickets"] = {
            "old": {"id": "old", "title": "Old", "state": "approved", "link": "https://flow.example/c/9", "inbox": [], "runs": 1},
            "new": {"id": "new", "title": "New", "state": "manual", "inbox": [], "runs": 0}}
        return state

    def lookups(self):
        return [c for c in self.claude_calls() if "presentation_summary once" in c["args"][1]]

    def test_old_tickets_get_their_showcase_once(self):
        state = self.old_ticket()
        self.spin(lambda: state.get("showcases_done"))
        self.assertEqual(state["tickets"]["old"]["showcase"], "https://mrm.sofiapulse.com/p/auto-showcase-x")
        self.assertNotIn("showcase", state["tickets"]["new"])   # no Flow link: never handed in, not asked
        self.assertIn("- old", self.lookups()[0]["args"][1])
        self.assertNotIn("- new", self.lookups()[0]["args"][1])
        state["tickets"]["later"] = dict(state["tickets"]["old"], id="later", showcase=None)
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(len(self.lookups()), 1)   # once only: later ones come with the hand-in
        self.assertEqual(self.fake.sent(), [])     # quiet: nothing is written to the chat

    def test_nothing_to_look_up_means_no_run(self):
        state = self.old_ticket()
        state["tickets"]["old"]["showcase"] = "https://mrm.sofiapulse.com/p/known"
        self.spin(lambda: state.get("showcases_done"))
        self.assertEqual(self.lookups(), [])


# FlowTest's own tests run from tests.test_flow, not a second time from here
del FlowTest


if __name__ == "__main__":
    unittest.main()

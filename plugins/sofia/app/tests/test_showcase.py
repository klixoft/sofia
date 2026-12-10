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


if __name__ == "__main__":
    unittest.main()

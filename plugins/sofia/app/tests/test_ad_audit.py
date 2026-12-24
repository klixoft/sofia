"""Tickets marked [ad audit] go to the ad-enhancer plugin; every other ticket goes to banner-kit as before."""
import json, os, tempfile, unittest

import test_flow
from sofia import runner


def ticket(title, **more):
    return dict({"id": "t", "title": title, "session_id": "s", "link": "https://flow.example/c/1"}, **more)


class Mark(unittest.TestCase):
    def test_what_counts_as_the_mark(self):
        for title in ("[ad audit] Nike - Equativ", "Nike [AD AUDIT]", "Nike - [Ad-Audit] - Dec", "[ ad  audit ] Nike · Production"):
            self.assertTrue(runner.ad_audit(ticket(title)), title)
        self.assertTrue(runner.AD_MARK.search("Hello\\n\\\\[ad audit\\\\] please"))   # an AI brief escapes the brackets
        for title in ("Nike - Equativ - Dec 2026", "Ad Audit Company - Dec 2026", "[ad] audit", "[bad auditor]", "", None):
            self.assertFalse(runner.ad_audit(ticket(title)), title)


class ReadBrief(unittest.TestCase):
    """the mark is looked for in what MRM answered, whatever the model said"""

    def mark(self, content, name="mark.json"):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            json.dump([{"type": "system"}, {"type": "user", "message": {"content": [
                {"type": "tool_result", "content": content}]}}, {"type": "result", "result": "done"}], f)
        return runner.brief_mark(os.path.join(folder, name))

    def test_the_client_text_the_ai_brief_and_a_linked_doc(self):
        base = {"title": "Nike", "source_brief": "Banners", "content": "# Creatives", "source_docs": []}
        self.assertIs(self.mark([{"type": "text", "text": json.dumps(base)}]), False)
        for more in ({"source_brief": "Hi\n[Ad Audit]\nhttps://ad.example"}, {"content": "\\[ad audit\\] Nike"},
                     {"source_docs": [{"text": "[AD AUDIT]"}]}):
            self.assertIs(self.mark([{"type": "text", "text": json.dumps(dict(base, **more))}]), True, more)

    def test_a_long_brief_kept_in_a_file(self):
        path = os.path.join(tempfile.mkdtemp(), "with space", "brief.txt")
        os.makedirs(os.path.dirname(path))
        for words, found in (("[ad audit]", True), ("three banners", False)):
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"source_brief": "x" * 9000 + words}))
            self.assertIs(self.mark("Error: result (90,000 characters) exceeds maximum allowed tokens. Output has been "
                                    "saved to %s.\nFormat: Plain text" % path), found)
        os.remove(path)
        self.assertIsNone(self.mark("Error: result exceeds maximum allowed tokens. Output has been saved to %s.\n" % path))

    def test_no_answer_is_not_a_no(self):
        self.assertIsNone(self.mark([{"type": "text", "text": '{"error": "ticket_not_found"}'}]))
        self.assertIsNone(runner.brief_mark("/nowhere/mark.json"))


class Prompts(unittest.TestCase):
    def setUp(self):
        from sofia import config
        self.cfg = dict(config.DEFAULTS, workspace="/nowhere")

    @staticmethod
    def protocol(cfg, t):
        cmd = runner.build_cmd(cfg, t, "x", False)
        return cmd[cmd.index("--append-system-prompt") + 1]

    def every_text(self, t, mode):
        cfg = dict(self.cfg, mode=mode)
        return [runner.build_prompt(t, cfg), runner.rework_prompt(t, cfg, True), runner.rework_prompt(t, cfg, False),
                runner.revision_note(t), self.protocol(cfg, t)]

    def test_a_marked_ticket_never_names_the_kit_as_its_way(self):
        for mode in ("auto", "manual"):
            for text in self.every_text(ticket("[ad audit] Nike"), mode):
                self.assertIn(runner.AD_SKILL, text)
                self.assertNotIn("/banner-kit:", text)
                self.assertNotIn("mrm-ticket.md", text)

    def test_an_ordinary_ticket_never_names_the_enhancer(self):
        for mode in ("auto", "manual"):
            for text in self.every_text(ticket("Nike - Equativ"), mode):
                self.assertNotIn("ad-enhancer", text)
                self.assertIn("mrm-ticket.md", text)


class Cycle(test_flow.FlowTest):
    """the same fake Telegram and Claude Code as in test_flow"""

    def setUp(self):
        super().setUp()
        self.claude_dir = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.tmp
        self.set_tickets([{"ticket_id": "ad", "title": "[ad audit] Client Brand"}])

    def tearDown(self):
        os.environ.pop("CLAUDE_CONFIG_DIR")
        if self.claude_dir is not None:
            os.environ["CLAUDE_CONFIG_DIR"] = self.claude_dir
        super().tearDown()

    def install(self):
        os.makedirs(os.path.join(self.tmp, "plugins"))
        with open(os.path.join(self.tmp, "plugins", "installed_plugins.json"), "w") as f:
            json.dump({"plugins": {"ad-enhancer@ad-enhancer-marketplace": []}}, f)

    def brief(self, text, title="Client Brand"):
        os.environ["FAKE_BRIEF"] = text
        self.addCleanup(os.environ.pop, "FAKE_BRIEF", None)
        self.set_tickets([{"ticket_id": "ad", "title": title}])

    def briefs_read(self):
        try:
            return len(open(os.environ["FAKE_CLAUDE_LOG"] + ".briefs").readlines())
        except OSError:
            return 0

    def test_the_mark_in_the_brief_only(self):
        self.install()
        self.brief("Please improve this one. [ad audit] https://ad.example/300x600")
        self.take()
        self.spin(lambda: self.finished("ad"))
        self.assertTrue(self.builds()[0][1].startswith('/ad-enhancer:ad-audit MRM ticket "Client Brand"'))
        self.assertIn(runner.AD_DECIDES, self.builds()[0][self.builds()[0].index("--append-system-prompt") + 1])
        t = self.sofia.state["tickets"]["ad"]
        self.sofia.take_feedback(t, "Bigger button")   # the revision goes the same way, the brief is not read again
        self.spin(lambda: len(self.builds()) == 2 and self.finished("ad"))
        self.assertIn("/ad-enhancer:ad-audit § A revision", self.builds()[1][1])
        self.assertEqual(self.briefs_read(), 1)

    def test_a_brief_without_the_mark_is_banner_kits(self):
        self.brief("Three banners, please")
        self.take()
        self.spin(lambda: self.finished("ad"))
        self.assertTrue(self.builds()[0][1].startswith('/banner-kit:banner-brief MRM ticket "Client Brand"'))
        self.assertNotIn("ad-enhancer", " ".join(self.builds()[0]))

    def test_restart_reads_the_brief_again(self):
        self.install()
        self.brief("Three banners, please")
        self.take()
        self.spin(lambda: self.finished("ad"))
        os.environ["FAKE_BRIEF"] = "[ad audit]"
        self.sofia.restart(self.sofia.state["tickets"]["ad"])
        self.spin(lambda: len(self.builds()) == 2 and self.finished("ad"))
        self.assertTrue(self.builds()[1][1].startswith("/ad-enhancer:ad-audit"))

    def test_an_unread_brief_is_tried_twice_and_the_session_is_told(self):
        self.brief("UNREAD")
        self.take()
        self.spin(lambda: self.finished("ad"))
        self.assertEqual(self.briefs_read(), 2)
        self.assertTrue(self.builds()[0][1].startswith("/banner-kit:banner-brief"))
        self.assertIn(runner.AD_UNREAD, " ".join(self.builds()[0]))

    def take(self):
        self.spin(lambda: "ad" in self.sofia.state["tickets"])
        self.sofia.state["tickets"]["ad"]["state"] = "queued"

    def builds(self):
        return [c["args"] for c in self.claude_calls() if "--json-schema" not in c["args"]]

    def test_build_then_a_message(self):
        self.install()
        self.mode("manual")
        self.take()
        self.spin(lambda: self.finished("ad"))
        self.assertTrue(self.builds()[0][1].startswith('/ad-enhancer:ad-audit MRM ticket "[ad audit] Client Brand"'))
        t = self.sofia.state["tickets"]["ad"]
        t["state"] = "approved"
        self.sofia.take_feedback(t, "Make the button bigger")
        self.spin(lambda: len(self.builds()) == 2 and self.finished("ad"))
        self.assertIn("/ad-enhancer:ad-audit § A revision", self.builds()[1][1])
        self.assertIn("Make the button bigger", self.builds()[1][1])

    def test_without_the_plugin_nothing_starts_and_she_says_why_once(self):
        self.take()
        self.spin(lambda: self.state("ad") == "failed")
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.builds(), [])
        self.assertFalse(self.sofia.state["paused"])   # other tickets go on
        self.assertEqual(len([m for m in self.fake.sent() if "ad-enhancer plugin is not installed" in m["text"]]), 1)


# only the setup of test_flow is wanted here, not its tests a second time
for name in [n for n in dir(test_flow.FlowTest) if n.startswith("test_")]:
    setattr(Cycle, name, None)

if __name__ == "__main__":
    unittest.main()

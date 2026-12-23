"""Other designers: their tickets to look at, and MRM's list of designers (the user 2026-12-16)."""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sofia import config, runner, web  # noqa: E402
from sofia.daemon import Sofia  # noqa: E402

ME = "c1d9b964-5d1d-443a-8806-bed737488a94"
ANNA = "a0000000-0000-4000-8000-00000000000a"
BEN = "b0000000-0000-4000-8000-00000000000b"


class NoTelegram:
    def delete(self, *a):
        pass


class OthersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        self.addCleanup(os.environ.pop, "SOFIA_HOME", None)
        self.cfg = dict(config.DEFAULTS, telegram_token="T", chat_id=-1, allowed_user_ids=[7], workspace=self.tmp)
        self.sofia = Sofia(self.cfg, config.load_state(), tg=NoTelegram())
        self.said = []
        self.sofia.say = lambda text, ticket=None, **kw: self.said.append(text)

    def poll(self, rows):
        out = config.path("runs", "poll.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"type": "result", "is_error": False, "result": "done",
                       "structured_output": {"me": ME, "tickets": rows}}, f)
        self.sofia.finish_poll(0)

    ROWS = [
        {"ticket_id": "m1", "title": "Mine", "designer_id": ME, "designer_email": "me@studio.com"},
        {"ticket_id": "m2", "title": "Annas", "designer_id": ANNA, "designer_email": "Anna@Studio.com",
         "space": "Design Mockups", "mrm_status": "Rework Needed"},
        {"ticket_id": "m3", "title": "Assigned to Ben", "designer_id": None, "assigned_to_id": BEN,
         "assigned_to_email": "ben@studio.com"},
        {"ticket_id": "m4", "title": "Nobodys", "designer_id": None, "assigned_to_id": None},
    ]

    def cards(self):
        class Chan:
            seen = 0

            def feed(self, *a):
                return []
        config.save_state(self.sofia.state)
        return web.snapshot(Chan())

    def test_other_designers_tickets_are_only_shown(self):
        self.poll(self.ROWS)
        self.assertEqual(list(self.sofia.state["tickets"]), ["m1"])       # only her own login's can be taken
        self.assertFalse(any("Annas" in m or "Ben" in m for m in self.said))
        s = self.cards()
        self.assertEqual([(c["id"], c["owner"], c["label"]) for c in s["others"]],
                         [("m2", "anna@studio.com", "Rework needed"), ("m3", "ben@studio.com", "Assigned")])
        self.assertTrue(all(c["view"] and not c["actions"] for c in s["others"]))
        self.assertEqual([c["owner"] for c in s["tickets"]], ["me@studio.com"])
        self.poll([])                                                      # an empty answer: the last list stays
        self.assertEqual(len(self.cards()["others"]), 2)

    def test_done_is_ordered_by_creation(self):
        """The user 2026-12-23: Done shows the newest created ticket on top, also when an old one was just revised."""
        rows = [dict(self.ROWS[0], ticket_id=i, title=i, created_at=c) for i, c in (
            ("old", "2026-12-01T10:00:00.5+00:00"), ("new", "2026-12-20T10:00:00Z"), ("mid", "2026-12-10T10:00:00+00:00"))]
        self.poll(rows)
        now = time.time()
        for i, closed in (("old", now), ("new", now - 7200), ("mid", now - 3600)):
            self.sofia.state["tickets"][i].update(state="closed", closed_at=closed)
        self.assertEqual([c["id"] for c in self.cards()["tickets"]], ["new", "mid", "old"])
        kept = self.sofia.state["tickets"]["old"]["created_at"]
        self.poll([dict(rows[0], created_at=None)])                        # an answer without it: the date stays
        self.assertEqual(self.sofia.state["tickets"]["old"]["created_at"], kept)
        self.assertIsNone(config.when("yesterday"))
        self.assertIn("created_at", runner.poll_prompt(self.cfg))

    def test_before_the_first_check_the_panel_knows_it_is_not_asked_yet(self):
        s = self.cards()
        self.assertIsNone(s["others"])
        plugin = os.path.join(os.path.dirname(__file__), "..", "..", ".claude-plugin", "plugin.json")
        with open(plugin, encoding="utf-8") as f:
            self.assertEqual(s["version"], json.load(f)["version"])

    def test_a_restart_after_the_update_asks_mrm_at_once(self):
        class Stop(Exception):
            pass

        def tick():
            raise Stop
        self.sofia.setup_menu = self.sofia.adopt = lambda: None
        self.sofia.tick = tick
        for known, last in ((False, 0), (True, 123)):
            self.sofia.state["last_poll"] = 123
            if known:
                self.sofia.state["others"] = []
            with self.assertRaises(Stop):
                self.sofia.run()
            self.assertEqual(self.sofia.state["last_poll"], last)

    def test_auto_mode_never_starts_them(self):
        self.sofia.cfg = dict(self.cfg, mode="auto")
        self.sofia.state["first_poll_done"] = True
        started = []
        self.sofia.start_run = lambda t, feedback, **k: started.append(t["id"])
        self.poll([dict(r, am_brief_ready=True) for r in self.ROWS])
        self.sofia.schedule()
        self.assertEqual(started, ["m1"])

    def test_what_team_mode_took_and_never_started_leaves_the_list(self):
        base = dict(title="x", inbox=[], first_seen=1)
        self.sofia.state["tickets"].update({
            "m2": dict(base, id="m2", state="queued", runs=0, owner_id=ANNA),
            "old": dict(base, id="old", state="review", runs=1, owner_id=ANNA),
            "m1": dict(base, id="m1", state="backlog", runs=0, owner_id=ME)})
        self.poll(self.ROWS)
        self.assertEqual(sorted(self.sofia.state["tickets"]), ["m1", "old"])


class AlsoForTest(unittest.TestCase):
    """0.1.70: Sofia works under the team's account and also takes the tickets of the designers in `also_for`, each
    with an Auto / Manual switch of their own (the user 2026-12-22)."""
    poll, cards = OthersTest.poll, OthersTest.cards
    ANNAS = {"ticket_id": "a1", "title": "Annas RFP", "designer_id": ANNA, "designer_email": "Anna@Studio.com",
             "space": "Design Mockups", "mrm_status": "Assigned", "reason": "proactive"}
    MINE = {"ticket_id": "m1", "title": "Mine", "designer_id": ME, "designer_email": "me@studio.com",
            "space": "Design Mockups", "mrm_status": "Assigned", "reason": "proactive"}
    BENS = dict(ANNAS, ticket_id="b1", title="Bens", designer_id=BEN, designer_email="ben@studio.com")

    def setUp(self):
        OthersTest.setUp(self)
        self.sofia.cfg.update(also_for=[" Anna@studio.com "], modes={}, allowed_user_ids=[web.USER_ID])
        config.save_config(self.sofia.cfg)
        self.sofia.state["first_poll_done"] = True
        self.sofia.ensure_topic = lambda t: None
        self.started = []

        def start_run(t, feedback, **k):
            self.started.append(t["id"])
            t.update(state="running", inbox=[])
            t.pop("from_mrm", None)
        self.sofia.start_run = start_run

    def states(self):
        return {k: t["state"] for k, t in self.sofia.state["tickets"].items()}

    def switch(self, mode, by):
        """What the panel sends: relay -> WebChannel.write -> Sofia."""
        chan = web.WebChannel(chat_id=-1)
        chan.write("/" + mode, by=by)
        for upd in chan.get_updates(0, timeout=0):
            self.sofia.handle_update(upd)

    def test_auto_takes_theirs_and_leaves_the_others(self):
        self.poll([self.MINE, self.ANNAS, self.BENS])
        self.sofia.schedule()
        self.assertEqual(sorted(self.started), ["a1", "m1"])
        self.assertEqual([c["id"] for c in self.cards()["others"]], ["b1"])
        self.assertEqual({c["id"]: c["owner"] for c in self.cards()["tickets"]},
                         {"m1": "me@studio.com", "a1": "anna@studio.com"})
        self.poll([self.MINE, self.ANNAS, self.BENS])   # still there after the next check
        self.assertEqual(sorted(self.states()), ["a1", "m1"])

    def test_their_switch_is_about_their_tickets_only(self):
        self.switch("manual", "ANNA@studio.com")
        self.assertEqual(self.sofia.cfg["mode"], "auto")
        self.assertEqual(config.load_config()["modes"], {"anna@studio.com": "manual"})   # survives a restart
        self.poll([self.MINE, self.ANNAS])
        self.sofia.schedule()
        self.assertEqual(self.started, ["m1"])
        self.assertEqual(self.states()["a1"], "backlog")
        snap = self.cards()
        self.assertEqual((snap["mode"], snap["modes"]), ("auto", {"anna@studio.com": "manual"}))
        self.assertIn("take:a1", [a["data"] for c in snap["tickets"] if c["id"] == "a1" for a in c["actions"]])
        self.switch("auto", "anna@studio.com")          # back to auto: what was only offered is taken
        self.sofia.schedule()
        self.assertEqual(self.started, ["m1", "a1"])

    def test_the_general_switch_leaves_their_own_mode_alone(self):
        self.switch("auto", "anna@studio.com")
        self.switch("manual", "boss@studio.com")        # not in also_for: the general mode
        self.assertEqual(self.sofia.cfg["mode"], "manual")
        self.poll([self.MINE, self.ANNAS])
        self.sofia.schedule()
        self.assertEqual(self.started, ["a1"])
        self.assertEqual(self.states()["m1"], "backlog")

    def test_with_no_mode_of_their_own_the_general_one_counts(self):
        self.switch("manual", None)                     # Telegram, the local panel
        self.poll([self.ANNAS])
        self.sofia.schedule()
        self.assertEqual((self.started, self.states()["a1"]), ([], "backlog"))
        self.assertEqual(self.cards()["modes"], {"anna@studio.com": "manual"})

    def test_revisions_follow_the_owners_mode(self):
        self.switch("manual", "anna@studio.com")
        self.poll([dict(self.ANNAS, mrm_status="Rework Needed"), dict(self.MINE, mrm_status="Rework Needed")])
        self.sofia.schedule()
        self.assertEqual(self.started, ["m1"])
        self.assertEqual({c["id"]: c["label"] for c in self.cards()["tickets"]}["a1"], "Rework: waiting for you")
        self.switch("auto", "anna@studio.com")
        self.sofia.schedule()
        self.assertEqual(self.started, ["m1", "a1"])

    def test_a_session_is_told_its_owners_mode(self):
        self.sofia.cfg["modes"] = {"anna@studio.com": "manual"}
        def prompt(owner):
            cmd = runner.build_cmd(self.sofia.cfg, {"id": "x", "title": "T", "session_id": "s", "owner_email": owner}, "p", False)
            return cmd[cmd.index("--append-system-prompt") + 1]
        self.assertNotIn(runner.AUTO, prompt("anna@studio.com"))
        self.assertIn(runner.AUTO, prompt("me@studio.com"))

    def test_a_mode_of_someone_no_longer_named_is_ignored(self):
        self.sofia.cfg.update(also_for=[], modes={"anna@studio.com": "manual"})
        config.save_config(self.sofia.cfg)
        self.poll([self.ANNAS])
        self.assertEqual(self.states(), {})
        self.assertEqual(self.cards()["modes"], {})


class DesignersTest(unittest.TestCase):
    """MRM's designers, for the panel's person picker (the user 2026-12-16)."""
    setUp = OthersTest.setUp

    def answer(self, rows):
        out = config.path("runs", "designers.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"type": "result", "is_error": False, "result": "done", "structured_output": {"people": [dict({"tickets": 10}, **r) for r in rows]}}, f)
        self.sofia.finish_designers(0)

    def test_the_list_is_kept_clean_and_survives_a_bad_answer(self):
        rows = [{"id": BEN, "name": "Ben ", "email": "Ben@Studio.com"}, {"id": ANNA, "name": "Anna", "email": "anna@studio.com"},
                {"id": ANNA, "name": "Anna", "email": "anna@studio.com"}, {"id": "unknown", "name": "X", "email": "x@x.com"},
                {"id": ME, "name": "No mail", "email": None},
                {"id": ME, "name": "An account manager", "email": "am@studio.com", "tickets": 5}]
        self.answer(rows)
        good = [{"id": ANNA, "name": "Anna", "email": "anna@studio.com"}, {"id": BEN, "name": "Ben", "email": "ben@studio.com"}]
        self.assertEqual(self.sofia.state["designers"], good)
        self.answer([])
        self.assertEqual(self.sofia.state["designers"], good)

    def test_asked_once_a_day_and_only_for_the_web_panel(self):
        from unittest import mock
        self.sofia.state["first_poll_done"] = True
        with mock.patch.object(runner, "start", return_value=None) as start:
            self.sofia.cfg["channel"] = "telegram"
            self.sofia.maybe_designers()
            self.assertFalse(start.called)
            self.sofia.cfg["channel"] = "web"
            self.sofia.maybe_designers()
            self.assertEqual(start.call_count, 1)
            self.assertNotIn("designers", self.sofia.running_builds())   # it takes no build slot
            del self.sofia.procs["designers"]
            self.answer([{"id": ANNA, "name": "Anna", "email": "anna@studio.com"}])
            self.sofia.maybe_designers()
            self.assertEqual(start.call_count, 1)

    def test_the_panel_gets_the_list_and_an_owner_for_old_tickets(self):
        self.sofia.state.update(me=ME, designers=[{"id": ME, "name": "Me", "email": "me@studio.com"}])
        self.assertEqual(web.my_email(self.sofia.state), "me@studio.com")
        old = {"id": "o", "title": "Old", "state": "backlog", "inbox": []}
        self.assertEqual(web.ticket_card(old, self.cfg, self.sofia.state, 0)["owner"], "me@studio.com")
        self.assertEqual(web.ticket_card(dict(old, owner_email="ben@studio.com"), self.cfg, self.sofia.state, 0)["owner"],
                         "ben@studio.com")
        self.sofia.state["tickets"]["o"] = old
        config.save_state(self.sofia.state)

        class Chan:
            seen = 0

            def feed(self, *a):
                return []
        self.assertEqual(web.snapshot(Chan())["designers"], [{"name": "Me", "email": "me@studio.com"}])


if __name__ == "__main__":
    unittest.main()

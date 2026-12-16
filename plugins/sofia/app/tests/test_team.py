"""Team mode (sofia/team.py, 2026-12-15): one Sofia works every designer's tickets, acting in MRM as each one."""
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sofia import config, runner, team  # noqa: E402
from sofia.daemon import Sofia  # noqa: E402

ME = "c1d9b964-5d1d-443a-8806-bed737488a94"
ANNA = "a0000000-0000-4000-8000-00000000000a"
BEN = "b0000000-0000-4000-8000-00000000000b"


class NoTelegram:
    def delete(self, *a):
        pass


class Answer:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TeamTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        self.addCleanup(os.environ.pop, "SOFIA_HOME", None)
        self.cfg = dict(config.DEFAULTS, telegram_token="T", chat_id=-1, allowed_user_ids=[7], workspace=self.tmp,
                        team=True, team_secret="s3cret", lobby_api="https://api.example.test")
        self.sofia = Sofia(self.cfg, config.load_state(), tg=NoTelegram())
        self.said = []
        self.sofia.say = lambda text, ticket=None, **kw: self.said.append(text)

    def poll(self, answer):
        out = config.path("runs", "poll.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"type": "result", "is_error": False, "result": "done", "structured_output": answer}, f)
        self.sofia.finish_poll(0)

    def rows(self):
        return [
            {"ticket_id": "m1", "title": "Mine", "designer_id": ME, "designer_email": "me@sofiapulse.com"},
            {"ticket_id": "m2", "title": "Anna's", "designer_id": ANNA, "designer_email": "Anna@SofiaPulse.com",
             "people": [{"email": "am@sofiapulse.com", "relation": "account_manager"},
                        {"email": "anna@sofiapulse.com", "relation": "space_assignee"}]},
            {"ticket_id": "m3", "title": "No designer, assigned to Ben", "designer_id": None,
             "assigned_to_id": BEN, "assigned_to_email": "ben@sofiapulse.com"},
            {"ticket_id": "m4", "title": "Nobody's", "designer_id": None, "assigned_to_id": None},
        ]

    def test_team_mode_keeps_every_owned_ticket_with_its_owner_and_people(self):
        self.poll({"me": ME, "tickets": self.rows()})
        t = self.sofia.state["tickets"]
        self.assertEqual(sorted(t), ["m1", "m2", "m3"])                    # nobody's ticket is not taken
        self.assertEqual(t["m2"]["owner_id"], ANNA)
        self.assertEqual(t["m2"]["owner_email"], "anna@sofiapulse.com")
        self.assertEqual(t["m2"]["people"], ["am@sofiapulse.com", "anna@sofiapulse.com"])
        self.assertEqual(t["m3"]["owner_id"], BEN)
        self.assertEqual(self.sofia.state["me"], ME)

    def test_without_team_mode_only_her_own_login_counts(self):
        self.sofia.cfg = dict(self.cfg, team=False)
        self.poll({"me": ME, "tickets": self.rows()})
        self.assertEqual(sorted(self.sofia.state["tickets"]), ["m1"])

    def test_team_mode_needs_the_secret(self):
        self.assertFalse(team.enabled(dict(self.cfg, team_secret=None)))
        self.assertFalse(team.needs_owner(dict(self.cfg, team_secret=None), {"owner_id": ANNA}, ME))
        self.assertFalse(team.needs_owner(self.cfg, {"owner_id": ME}, ME))      # her own: no grant
        self.assertTrue(team.needs_owner(self.cfg, {"owner_id": ANNA}, ME))

    def test_a_grant_becomes_a_private_per_run_mcp_config(self):
        sent = []

        def opener(req, timeout):
            sent.append((req.full_url, req.headers.get("Authorization"), json.loads(req.data)))
            return Answer({"token": "mcp_at_xyz", "user": {"id": ANNA, "email": "anna@sofiapulse.com", "name": "Anna"},
                           "ticket": "m2", "expires_at": "2026-12-15T20:00:00"})

        acc = team.access(self.cfg, {"id": "m2", "owner_id": ANNA}, "build", "m2", opener)
        url, auth, body = sent[0]
        self.assertEqual(url, "https://api.example.test/api/sofia/grant")
        self.assertEqual(auth, "Bearer s3cret")
        self.assertEqual(body, {"ticket_id": "m2", "user_id": ANNA, "purpose": "build", "minutes": 255})
        with open(acc["path"]) as f:
            server = json.load(f)["mcpServers"][team.SERVER]
        self.assertEqual(server["url"], "https://api.example.test/mcp")
        self.assertEqual(server["headers"]["Authorization"], "Bearer mcp_at_xyz")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(acc["path"]).st_mode) & 0o077, 0)   # only this user reads it
        team.forget(acc)
        self.assertFalse(os.path.exists(acc["path"]))

    def test_a_refused_or_wrong_grant_starts_nothing(self):
        def refused(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b'{"detail":"not_holder"}'))

        with self.assertRaisesRegex(team.NoAccess, "403: not_holder"):
            team.grant(self.cfg, {"id": "m2", "owner_id": ANNA}, "build", 60, refused)
        with self.assertRaisesRegex(team.NoAccess, "someone else"):
            team.grant(self.cfg, {"id": "m2", "owner_id": ANNA}, "build", 60,
                       lambda req, timeout: Answer({"token": "t", "user": {"id": BEN}}))
        self.sofia.state["me"] = ME
        self.sofia.owner_access = lambda t, purpose, key: (_ for _ in ()).throw(team.NoAccess("MRM said 403"))
        t = dict(id="m2", title="Anna's", state="queued", owner_id=ANNA, owner_email="anna@sofiapulse.com",
                 inbox=[], runs=0)
        self.sofia.state["tickets"]["m2"] = t
        started = []
        runner_start, runner.start = runner.start, lambda *a, **k: started.append(a)
        try:
            self.sofia.start_run(t, None)
        finally:
            runner.start = runner_start
        self.assertEqual(started, [])
        self.assertEqual(t["state"], "failed")
        self.assertTrue(any("anna@sofiapulse.com" in m and "access" in m for m in self.said))

    def test_runs_as_the_owner_use_the_per_run_server_only(self):
        acc = {"path": "/x/mcp.json", "server": team.SERVER, "user": {"name": "Anna", "email": "anna@sofiapulse.com"}}
        t = {"id": "m2", "title": "Anna's", "session_id": "s", "link": "https://flow.sofiapulse.com/demo/c/campaign/x",
             "mrm_id": "m2", "space": "Design Mockups"}
        build = runner.build_cmd(self.cfg, t, "go", False, acc)
        self.assertIn("--mcp-config", build)
        self.assertEqual(build[build.index("--disallowedTools") + 1], "mcp__claude_ai_MRM")
        self.assertIn("Anna (anna@sofiapulse.com)", build[build.index("--append-system-prompt") + 1])
        handin = runner.handin_cmd(self.cfg, t, acc)
        prompt = handin[handin.index("-p") + 1]
        self.assertIn("mcp__mrm_owner__set_status", prompt)
        self.assertNotIn("claude_ai_MRM__set_status", prompt)
        self.assertIn("mcp__mrm_owner__set_status", handin[handin.index("--allowedTools"):])
        self.assertNotIn("--mcp-config", runner.build_cmd(self.cfg, t, "go", False))   # her own: as before

    def test_background_work_takes_turns_between_designers(self):
        started = []
        self.sofia.start_run = lambda t, feedback, **k: (started.append(t["id"]), self.sofia.procs.__setitem__(t["id"], None),
                                                          t.__setitem__("state", "running"))
        self.sofia.cfg = dict(self.cfg, max_parallel=3, team_max_per_owner=2)
        for n, (owner, prio) in enumerate([(ANNA, "high"), (ANNA, "high"), (ANNA, "high"), (BEN, "low")]):
            self.sofia.state["tickets"]["t%d" % n] = dict(id="t%d" % n, title="t%d" % n, state="queued", inbox=[],
                                                          owner_id=owner, priority=prio, first_seen=n)
        self.sofia.schedule()
        # Anna's three are more urgent, but she gets two at once and Ben's turn comes before her second
        self.assertEqual(started, ["t0", "t3", "t1"])
        self.assertEqual(Sofia.queue_places(self.sofia.state), {"t2": 1})

    def test_peoples_own_requests_have_their_own_limit(self):
        started = []
        self.sofia.start_run = lambda t, feedback, **k: (started.append(t["id"]), self.sofia.procs.__setitem__(t["id"], None),
                                                          t.__setitem__("state", "running"))
        self.sofia.cfg = dict(self.cfg, max_parallel=1, team_max_interactive=2)
        for n in range(3):
            self.sofia.state["tickets"]["r%d" % n] = dict(id="r%d" % n, title="r%d" % n, state="review",
                                                          inbox=["change the CTA"], owner_id=ANNA, first_seen=n)
        self.sofia.state["tickets"]["q"] = dict(id="q", title="q", state="queued", inbox=[], owner_id=BEN, first_seen=9)
        self.sofia.schedule()
        self.assertEqual(sorted(started), ["q", "r0", "r1"])   # two messages and, apart from them, one from MRM


class DesignersTest(unittest.TestCase):
    """MRM's designers, for the panel's person picker (the user 2026-12-16)."""
    setUp = TeamTest.setUp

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
        from sofia import web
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

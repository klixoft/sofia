"""War Room (2026-12-19): MRM's doorbell, and clients writing on their own card through MRM.
Offline only: the in-process web channel, a fake Claude Code, no Redis (the relay's handle() is called directly)."""
import json, os, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from sofia import config, web  # noqa: E402
from sofia.daemon import CLIENT_NOTE, CLIENT_RECEIVED, CLIENT_REWORK_NOTE, NO_MRM_NOTE, Sofia  # noqa: E402
from sofia.relay import Relay  # noqa: E402

CLIENT = {"kind": "send", "by": "anna@client.com", "client": True, "org": "Warroom"}


class WarRoomTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        os.environ["FAKE_CLAUDE_LOG"] = os.path.join(self.tmp, "claude.log")
        os.environ["FAKE_TICKETS"] = os.path.join(self.tmp, "tickets.json")
        with open(os.environ["FAKE_TICKETS"], "w") as f:
            json.dump([], f)
        self.chan = web.WebChannel(None)
        cfg = dict(config.DEFAULTS, channel="web", workspace=self.tmp, max_parallel=2,
                   claude_bin=os.path.join(HERE, "fake_claude.py"), relay_url="x", relay_token="x")
        config.save_config(cfg)
        self.sofia = Sofia(config.load_config(), tg=self.chan)
        self.sofia.state["first_poll_done"] = True
        self.sofia.state["last_poll"] = time.time()   # just checked: no check of its own during the test
        self.relay = Relay(self.chan, config.load_config())
        self.relay.fetch = lambda f: self.fail("a client's file must not be fetched")
        tickets = self.sofia.state["tickets"]
        for tid, title, company in (("wr1", "Gucci - Warroom - Dec 2026", "Warroom"), ("st1", "Studio Brand", None)):
            tickets[tid] = dict(id=tid, title=title, state="review", runs=1, built=True, session_id="s-" + tid,
                                link="https://flow.example/c/1", company=company, inbox=[], first_seen=time.time())

    def tick(self, n=3):
        for _ in range(n):
            self.sofia.tick(tg_timeout=0)

    def calls(self):
        try:
            with open(os.environ["FAKE_CLAUDE_LOG"]) as f:
                return [json.loads(line)["args"] for line in f if '"args"' in line]
        except OSError:
            return []

    def wait_runs(self, n, limit=10):
        end = time.time() + limit
        while time.time() < end:
            self.tick(1)
            builds = [a for a in self.calls() if "--json-schema" not in a]
            if len(builds) >= n and not any(k != "poll" for k in self.sofia.procs):
                return builds
            time.sleep(0.05)
        self.fail("runs: %s" % self.calls())

    # ---------- the doorbell ----------

    def test_a_ring_checks_mrm_soon_but_at_most_once_a_minute(self):
        self.sofia.state["last_poll"] = time.time() - 120   # the half-hour check is far off
        self.relay.handle({"kind": "ring", "by": "mrm", "ticket": "m-9", "event": "new_request", "title": "Gucci"})
        self.tick(1)
        self.assertIn("poll", self.sofia.procs)
        started = self.sofia.state["last_poll"]
        while "poll" in self.sofia.procs:
            self.tick(1)
        self.relay.handle({"kind": "ring", "by": "mrm", "ticket": "m-9", "event": "comment"})
        self.tick(2)
        self.assertEqual(self.sofia.state["last_poll"], started)    # rung again within a minute: it waits
        self.sofia.state["last_poll"] -= 61
        self.tick(1)
        self.assertIn("poll", self.sofia.procs)                     # ... and checks once the minute is up

    def test_an_unknown_kind_is_skipped(self):
        self.relay.handle({"kind": "something_new", "by": "mrm", "ticket": "wr1"})
        self.tick()
        self.assertEqual(self.chan.pending, [])

    # ---------- a client writing on their card ----------

    def test_a_client_message_waits_for_the_studio_then_runs_without_mrm(self):
        self.relay.handle(dict(CLIENT, ticket="wr1", text="Make the logo bigger"))
        self.tick()
        t = self.sofia.state["tickets"]["wr1"]
        self.assertEqual([m["text"] for m in t["client_inbox"]], ["Make the logo bigger"])
        self.assertEqual([a for a in self.calls() if "--json-schema" not in a], [])   # nothing started
        self.assertIn("ca:wr1", [a["data"] for a in web.ticket_card(t, self.sofia.cfg, self.sofia.state, time.time())["actions"]])
        self.chan.press("ca:wr1", wait=0)                              # someone at the studio presses Apply
        run = self.wait_runs(1)[-1]
        self.assertIn("--disallowedTools", run)
        self.assertEqual(run[run.index("--disallowedTools") + 1], "mcp__claude_ai_MRM")
        prompt = run[run.index("-p") + 1]
        self.assertIn(CLIENT_NOTE, prompt)
        self.assertIn(NO_MRM_NOTE, prompt)
        self.assertIn("anna@client.com (Warroom) wrote:\n> Make the logo bigger", prompt)
        self.assertNotIn("client_inbox", t)
        # the studio's own next message is an ordinary run again, with MRM
        self.chan.write("Also the CTA", "wr1", None, by="pavel@studio.com")
        run = self.wait_runs(2)[-1]
        self.assertNotIn("--disallowedTools", run)

    def test_the_client_reads_a_plain_received_line(self):
        self.relay.handle(dict(CLIENT, ticket="wr1", text="Make the logo bigger"))
        self.tick()
        line = [m for m in self.chan.messages if m.get("text") == CLIENT_RECEIVED]
        self.assertEqual(len(line), 1)
        self.assertNotIn("anna@client.com", line[0]["text"])

    def test_a_client_rework_needed_runs_without_mrm(self):
        t = self.sofia.state["tickets"]["wr1"]
        t.update(state="approved", showcase="https://mrm.sofiapulse.com/p/gucci-wr")
        self.sofia.rework_from_mrm(t)
        run = self.wait_runs(1)[-1]
        self.assertEqual(run[run.index("--disallowedTools") + 1], "mcp__claude_ai_MRM")
        prompt = run[run.index("-p") + 1]
        self.assertIn(NO_MRM_NOTE, prompt)
        self.assertIn(CLIENT_REWORK_NOTE % "https://mrm.sofiapulse.com/p/gucci-wr", prompt)
        # a studio ticket back in Rework Needed keeps its MRM tools
        s = self.sofia.state["tickets"]["st1"]
        s["state"] = "approved"
        self.sofia.rework_from_mrm(s)
        run = self.wait_runs(2)[-1]
        self.assertNotIn("--disallowedTools", run)
        self.assertNotIn(CLIENT_REWORK_NOTE[:40], run[run.index("-p") + 1])

    def test_a_client_cannot_run_commands_or_press_buttons(self):
        self.relay.handle(dict(CLIENT, ticket="wr1", text="/pause"))
        self.relay.handle({"kind": "command", "by": "anna@client.com", "client": True, "cmd": "/auto"})
        self.relay.handle({"kind": "press", "by": "anna@client.com", "client": True, "data": "ap:wr1"})
        self.tick()
        self.assertFalse(self.sofia.state["paused"])
        t = self.sofia.state["tickets"]["wr1"]
        self.assertEqual(t["state"], "review")                          # not approved
        self.assertEqual([m["text"] for m in t["client_inbox"]], ["/pause"])   # kept as words, held for the studio

    def test_a_client_writes_only_on_a_war_room_card(self):
        self.relay.handle(dict(CLIENT, ticket="st1", text="Hello"))      # a studio ticket of another company
        self.relay.handle(dict(CLIENT, ticket="nope", text="Hello"))     # not one of Sofia's
        self.relay.handle(dict(CLIENT, ticket=None, text="Hello"))       # no card at all
        self.relay.handle(dict(CLIENT, ticket="wr1", thread=999, text="Hello"))   # another card's thread
        self.sofia.state["tickets"]["wr1"]["thread_id"] = 5
        self.tick()
        for t in self.sofia.state["tickets"].values():
            self.assertNotIn("client_inbox", t)
        self.assertEqual([a for a in self.calls() if "--json-schema" not in a], [])

    def test_a_client_file_is_not_fetched(self):
        self.relay.handle(dict(CLIENT, ticket="wr1", text="See attached", file={"url": "https://x.blob.vercel-storage.com/a.pdf", "name": "a.pdf"}))
        self.tick()
        self.assertEqual([m["text"] for m in self.sofia.state["tickets"]["wr1"]["client_inbox"]], ["See attached"])

    # ---------- the MRM check keeps who made the ticket ----------

    def test_the_check_keeps_company_made_by_and_kind(self):
        with open(os.environ["FAKE_TICKETS"], "w") as f:
            json.dump([{"ticket_id": "m-9", "title": "Gucci - Warroom - Dec 2026", "company": "Warroom",
                        "made_by": "claudia", "kind": "self_managed", "reason": "proactive"}], f)
        self.sofia.state["last_poll"] = 0
        self.tick(1)
        while "poll" in self.sofia.procs:
            self.tick(1)
        t = self.sofia.state["tickets"]["m-9"]
        self.assertEqual((t["company"], t["made_by"], t["mrm_kind"]), ("Warroom", "claudia", "self_managed"))
        self.assertTrue(self.sofia.client_ticket(t))


if __name__ == "__main__":
    unittest.main()

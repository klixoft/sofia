"""The web panel (sofia.web) end to end: the real dispatcher behind it, a fake Claude Code, requests over HTTP."""
import base64, json, os, sys, tempfile, threading, time, unittest, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


class WebPanelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        os.environ["FAKE_CLAUDE_LOG"] = os.path.join(self.tmp, "claude.log")
        os.environ["FAKE_TICKETS"] = os.path.join(self.tmp, "tickets.json")
        with open(os.environ["FAKE_TICKETS"], "w") as f:
            json.dump([{"ticket_id": "pro", "title": "Pro Brand", "priority": "high", "reason": "proactive"},
                       {"ticket_id": "rfp", "title": "Rfp Brand", "reason": "rfp", "am_brief_ready": False},
                       {"ticket_id": "rdy", "title": "Ready Brand", "reason": "rfp", "am_brief_ready": True}],
                      f)
        from sofia import config, web
        from sofia.daemon import Sofia
        self.chan = web.WebChannel(None)
        cfg = dict(config.DEFAULTS, channel="web", workspace=self.tmp, max_parallel=1,
                   claude_bin=os.path.join(HERE, "fake_claude.py"))
        config.save_config(cfg)
        self.sofia = Sofia(config.load_config(), tg=self.chan)
        self.server = web.serve(self.chan, 0)
        self.base = "http://127.0.0.1:%d" % self.server.server_port
        self.stop = False
        self.loop = threading.Thread(target=self.run_sofia, daemon=True)
        self.loop.start()

    def run_sofia(self):
        while not self.stop:
            self.sofia.tick(tg_timeout=0.1)

    def tearDown(self):
        self.stop = True
        self.loop.join(5)
        self.server.shutdown()

    def get(self, path="/api/state", host=None):
        req = urllib.request.Request(self.base + path, headers={"Host": host} if host else {})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read()) if path.startswith("/api") else r.read().decode()

    def post(self, path, body, header=True):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **({"X-Sofia": "1"} if header else {})})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())

    def wait(self, until, limit=10, ticket=None):
        end = time.time() + limit
        while time.time() < end:
            s = self.get("/api/state" + ("?ticket=" + ticket if ticket else ""))
            if until(s):
                return s
            time.sleep(0.1)
        self.fail("timed out: %s" % [(t["id"], t["state"]) for t in s["tickets"]])

    @staticmethod
    def card(s, tid):
        return next(t for t in s["tickets"] if t["id"] == tid)

    def test_panel_runs_the_bot(self):
        self.assertIn("<title>Sofia</title>", self.get("/"))
        # first MRM check: the tickets are listed (not started) with their brief marks
        s = self.wait(lambda s: len(s["tickets"]) == 3)
        self.assertTrue(s["alive"])
        self.assertEqual({t["id"]: t["brief"] for t in s["tickets"]}, {"pro": "proactive", "rfp": "notready", "rdy": "ready"})
        self.assertEqual({t["group"] for t in s["tickets"]}, {"new"})
        self.assertTrue(any("Which should I take" in m["text"] for m in s["feed"]))   # the bot's offer, in the panel
        # pause / resume / mode / model: the bot's own commands
        self.post("/api/command", {"cmd": "/pause"})
        self.wait(lambda s: s["paused"] and s["paused_by"] == "user")
        self.post("/api/command", {"cmd": "/ready"})
        self.wait(lambda s: not s["paused"])
        self.post("/api/command", {"cmd": "/manual"})
        self.wait(lambda s: s["mode"] == "manual")
        self.post("/api/command", {"cmd": "/auto"})
        self.wait(lambda s: s["mode"] == "auto")
        note = self.post("/api/press", {"data": "md:opus"})["note"]
        self.assertEqual(note, "Model: Opus")
        self.wait(lambda s: s["model"] == "opus")
        self.post("/api/command", {"cmd": "/manual"})   # a finished project waits for Approve only in manual mode
        self.wait(lambda s: s["mode"] == "manual")
        # take one by its card: built, then on review with the Flow link and an approve action
        take = next(a for a in self.card(s, "pro")["actions"] if a["data"].startswith("take:"))
        self.assertEqual(self.post("/api/press", {"data": take["data"]})["note"], "Starting: Pro Brand")
        s = self.wait(lambda s: self.card(s, "pro")["state"] == "review", ticket="pro")
        pro = self.card(s, "pro")
        self.assertEqual(pro["link"], "https://flow.example/c/1")
        self.assertEqual(s["selected"]["id"], "pro")
        self.assertTrue(any("The campaign is ready" in m["text"] for m in s["feed"]))   # its own feed
        approve = [b for m in s["feed"] for row in m["buttons"] for b in row if b["callback_data"] == "ap:pro"]
        self.assertTrue(approve)
        # the user writes revisions with a file in the ticket's feed: the session gets both
        data = base64.b64encode(b"%PDF-1.4 fake").decode()
        self.post("/api/send", {"ticket": "pro", "thread": pro["thread"], "text": "Заголовок крупнее",
                                "file": {"name": "notes.pdf", "data": data}})
        s = self.wait(lambda s: any(m["from"] == "user" for m in s["feed"]) and
                      self.card(s, "pro")["state"] == "review" and
                      len([c for c in self.claude_calls() if "--resume" in c["args"]]) == 1, ticket="pro")
        resumed = [c for c in self.claude_calls() if "--resume" in c["args"]][0]["args"]
        prompt = resumed[resumed.index("-p") + 1]
        self.assertIn("Заголовок крупнее", prompt)
        self.assertIn("notes.pdf", prompt)
        # approve from the card: hand-in to MRM
        msg = next(m for m in reversed(s["feed"]) if any(b["callback_data"] == "ap:pro" for r in m["buttons"] for b in r))
        self.assertEqual(self.post("/api/press", {"data": "ap:pro", "message_id": msg["id"]})["note"], "Approved")
        s = self.wait(lambda s: self.card(s, "pro")["state"] == "approved", ticket="pro")
        pressed = next(m for m in s["feed"] if m["id"] == msg["id"])
        self.assertEqual(pressed["buttons"], [])   # as in Telegram: the pressed message loses its buttons

    def claude_calls(self):
        try:
            with open(os.environ["FAKE_CLAUDE_LOG"]) as f:
                return [json.loads(l) for l in f]
        except OSError:
            return []

    def test_only_this_computer(self):
        with self.assertRaises(urllib.error.HTTPError) as e:   # another page in the browser cannot post
            self.post("/api/command", {"cmd": "/pause"}, header=False)
        self.assertEqual(e.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as e:   # DNS rebinding: a foreign host name
            self.get("/api/state", host="evil.example:8788")
        self.assertEqual(e.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.post("/api/command", {"cmd": "/pause; rm -rf"})
        self.assertEqual(e.exception.code, 400)

    def test_messages_survive_a_restart(self):
        from sofia import web
        self.wait(lambda s: len(s["tickets"]) == 3)
        again = web.WebChannel(None)
        self.assertTrue(any("Which should I take" in m["text"] for m in again.feed()))


if __name__ == "__main__":
    unittest.main(verbosity=1)

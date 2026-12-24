"""End-to-end test of Sofia against a fake Telegram server and a fake Claude Code."""
import json, os, re, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


class FakeTelegram:
    def __init__(self):
        self.calls, self.updates, self.next_id, self.forum = [], [], 100, True
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                method = self.path.rsplit("/", 1)[-1]
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
                fake.calls.append((method, body))
                ok, result = True, True
                if method == "getUpdates":
                    result = [u for u in fake.updates if u["update_id"] >= body.get("offset", 0)]
                elif method == "sendMessage":
                    fake.next_id += 1
                    result = {"message_id": fake.next_id}
                elif method == "createForumTopic":
                    if fake.forum:
                        fake.next_id += 1
                        result = {"message_thread_id": fake.next_id}
                    else:
                        ok = False
                data = json.dumps({"ok": ok, "result": result, "description": "not a forum"}).encode()
                self.send_response(200 if ok else 400)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def push(self, **upd):
        upd["update_id"] = len(self.updates) + 1
        self.updates.append(upd)

    def sent(self):
        return [b for m, b in self.calls if m == "sendMessage"]


USER, CHAT = 7, -1001


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        os.environ["FAKE_CLAUDE_LOG"] = os.path.join(self.tmp, "claude.log")
        os.environ["FAKE_TICKETS"] = os.path.join(self.tmp, "tickets.json")
        self.set_tickets([{"ticket_id": "t-low", "title": "Low Brand", "priority": "low", "due_date": "2026-11-25"},
                          {"ticket_id": "t-high", "title": "High Brand", "priority": "high", "due_date": "2026-11-20"}])
        from sofia import config
        from sofia.daemon import Sofia
        self.fake = FakeTelegram()
        cfg = dict(config.DEFAULTS, telegram_token="T", chat_id=CHAT, allowed_user_ids=[USER],
                   workspace=self.tmp, claude_bin=os.path.join(HERE, "fake_claude.py"),
                   api_base=self.fake.base, max_parallel=1)
        self.sofia = Sofia(cfg, config.load_state())

    def set_tickets(self, tickets):
        json.dump(tickets, open(os.environ["FAKE_TICKETS"], "w"))

    def spin(self, until, limit=10):
        end = time.time() + limit
        while time.time() < end:
            self.sofia.tick(tg_timeout=0)
            if until():
                return
            time.sleep(0.05)
        self.fail("timed out; states: %s" % {k: v["state"] for k, v in self.sofia.state["tickets"].items()})

    def queue_as_sofia(self):
        """the tickets wait the way Sofia's own picks do (auto mode): one at a time, max_parallel=1"""
        for t in self.sofia.state["tickets"].values():
            t["state"] = "queued"

    def mode(self, mode):
        """auto (as Sofia starts): a finished project is handed in to MRM by itself; manual: it waits for Approve"""
        self.sofia.cfg["mode"] = mode

    def finished(self, tid):
        """The ticket's build or revisions are done: on review in manual mode, handed in to MRM in auto mode."""
        if self.sofia.manual():
            return self.state(tid) == "review"
        return self.state(tid) == "approved" and bool(self.sofia.state["tickets"][tid].get("handed_in"))

    def tearDown(self):
        # the user 2026-12-08: Sofia writes only in English (what the user himself wrote may be in Russian)
        russian = [m["text"] for m in self.fake.sent() if re.search("[а-яё]", m["text"], re.I)]
        self.assertEqual(russian, [])

    def claude_calls(self):
        try:
            return [json.loads(l) for l in open(os.environ["FAKE_CLAUDE_LOG"])]
        except OSError:
            return []

    def state(self, tid):
        return self.sofia.state["tickets"][tid]["state"]

    def test_full_cycle(self):
        tickets = self.sofia.state["tickets"]
        # first poll: existing tickets are offered, not started
        self.spin(lambda: len(tickets) == 2)
        self.assertEqual({t["state"] for t in tickets.values()}, {"backlog"})
        offer = self.fake.sent()[-1]
        self.assertEqual(offer["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "takeall")
        # a stranger's click is ignored
        self.fake.push(callback_query={"id": "c0", "from": {"id": 999}, "data": "takeall", "message": {"message_id": 1}})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-high"), "backlog")
        # take all (manual mode: each one waits for Approve)
        self.mode("manual")
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "takeall", "message": {"message_id": 1}})
        self.spin(lambda: self.state("t-high") == "review")
        builds = [c for c in self.claude_calls() if "--json-schema" not in c["args"] and '"High Brand"' in c["args"][1]]
        self.assertIn('/banner-kit:banner-brief MRM ticket "High Brand"', builds[0]["args"][1])
        # Sofia only relays (2026-11-30): where the brief is and how to build is banner-kit's mrm-ticket.md
        self.assertIn("references/mrm-ticket.md", builds[0]["args"][1])
        self.assertIn("priority high", builds[0]["args"][1])
        self.assertEqual(builds[0]["cwd"], os.path.realpath(self.tmp))
        self.spin(lambda: self.state("t-low") == "review")
        high = tickets["t-high"]
        done = [m for m in self.fake.sent() if m.get("message_thread_id") == high["thread_id"]][-1]
        self.assertIn("https://flow.example/c/1", done["text"])
        self.assertNotIn("SOFIA_STATUS", done["text"])
        self.assertEqual(done["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "ap:t-high")
        # feedback in the topic resumes the same session
        self.fake.push(message={"message_id": 500, "chat": {"id": CHAT}, "from": {"id": USER},
                                "message_thread_id": high["thread_id"], "text": "Поменяй заголовок"})
        self.spin(lambda: any("--resume" in c["args"] for c in self.claude_calls()) and self.state("t-high") == "review")
        resume = [c for c in self.claude_calls() if "--resume" in c["args"]][0]["args"]
        self.assertEqual(resume[resume.index("--resume") + 1], high["session_id"])
        self.assertIn("Поменяй заголовок", resume[1])
        # a stranger's message is ignored
        self.fake.push(message={"message_id": 501, "chat": {"id": CHAT}, "from": {"id": 999},
                                "message_thread_id": high["thread_id"], "text": "hack"})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(high["inbox"], [])
        # approval
        self.fake.push(callback_query={"id": "c2", "from": {"id": USER}, "data": "ap:t-high", "message": {"message_id": 2}})
        self.spin(lambda: self.state("t-high") == "approved")
        # ... puts the Flow link into MRM and moves the ticket to Waiting Review
        self.spin(lambda: high.get("handed_in"))
        handin = [c["args"] for c in self.claude_calls() if "add_demo_link" in c["args"][1]]
        self.assertEqual(len(handin), 1)
        self.assertIn("url='https://flow.example/c/1'", handin[0][1])
        self.assertIn("status='Waiting Review'", handin[0][1])
        self.assertIn("mcp__claude_ai_MRM__set_status", handin[0])
        self.assertIn("Done in MRM", self.fake.sent()[-1]["text"])
        # MRM refuses the move: Sofia says why and offers to try again
        os.environ["FAKE_HANDIN"] = "REFUSED"
        self.addCleanup(os.environ.pop, "FAKE_HANDIN", None)
        low = tickets["t-low"]
        self.fake.push(callback_query={"id": "c3", "from": {"id": USER}, "data": "ap:t-low", "message": {"message_id": 3}})
        self.spin(lambda: any("Could not update MRM" in m["text"] for m in self.fake.sent()))
        refused = [m for m in self.fake.sent() if "Could not update MRM" in m["text"]][-1]
        self.assertIn("checklist: add GIFs first", refused["text"])
        self.assertEqual(refused["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "ap:t-low")
        self.assertFalse(low.get("handed_in"))
        os.environ.pop("FAKE_HANDIN")
        # manual mode: a question waits for the user
        self.set_tickets([{"ticket_id": "t-new", "title": "New ASKS Brand", "priority": "medium", "reason": "proactive"}])
        self.fake.push(message={"message_id": 502, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/poll"})
        self.spin(lambda: "t-new" in tickets)
        self.fake.push(callback_query={"id": "c4", "from": {"id": USER}, "data": "take:t-new", "message": {"message_id": 4}})
        self.spin(lambda: self.state("t-new") == "question")
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-new"), "question")
        asking = [c["args"] for c in self.claude_calls() if '"New ASKS Brand"' in c["args"][1]][0]
        self.assertNotIn("AUTO MODE", asking[asking.index("--append-system-prompt") + 1])
        asked = [m for m in self.fake.sent() if m.get("message_thread_id") == tickets["t-new"]["thread_id"]][-1]["text"]
        self.assertIn("Which video", asked)
        self.assertIn("No Flow link yet", asked)     # a question always says where the link stands
        # state survives a restart
        from sofia import config
        self.assertEqual(config.load_state()["tickets"]["t-high"]["state"], "approved")

    def test_auto_mode_hands_a_finished_project_in_by_itself(self):
        # the user 2026-12-08: the link into Deliverables and the status, with no Approve button
        self.set_tickets([{"ticket_id": "au", "title": "Auto Brand"}])
        self.spin(lambda: "au" in self.sofia.state["tickets"])
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:au", "message": {"message_id": 1}})
        self.spin(lambda: self.finished("au"))
        self.assertEqual(self.state("au"), "approved")
        handin = [c["args"][1] for c in self.claude_calls() if "add_demo_link" in c["args"][1]]
        self.assertEqual(len(handin), 1)
        self.assertIn("url='https://flow.example/c/1'", handin[0])
        self.assertTrue(any("Auto mode: handing it in to MRM" in m["text"] for m in self.fake.sent()))
        self.assertFalse(any("ap:au" in json.dumps(m.get("reply_markup") or {}) for m in self.fake.sent()))

    def decided(self):
        return [c["args"] for c in self.claude_calls() if "--resume" in c["args"] and "nobody will answer" in c["args"][1]]

    def take_asking(self):
        self.set_tickets([{"ticket_id": "q", "title": "ASKS Brand"}])
        self.spin(lambda: "q" in self.sofia.state["tickets"])
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:q", "message": {"message_id": 1}})
        return self.sofia.state["tickets"]["q"]

    def test_auto_mode_never_waits_for_an_answer(self):
        # the user 2026-12-17: an unclear brief is published as it is, the manager asks for revisions
        t = self.take_asking()
        self.spin(lambda: self.finished("q"))
        self.assertEqual(len(self.decided()), 1)
        self.assertEqual(t["link"], "https://flow.example/c/1")
        self.assertFalse(any("Answer in this topic" in m["text"] for m in self.fake.sent()))
        build = [c["args"] for c in self.claude_calls() if "--session-id" in c["args"]][0]
        self.assertIn("AUTO MODE", build[build.index("--append-system-prompt") + 1])

    def test_auto_mode_still_asking_with_a_campaign_is_handed_in(self):
        os.environ["FAKE_RESUME"] = "Built. Is the sky ok?\nSOFIA_STATUS: question\nSOFIA_LINK: https://flow.example/c/2"
        self.addCleanup(os.environ.pop, "FAKE_RESUME", None)
        t = self.take_asking()
        self.spin(lambda: self.finished("q"))
        self.assertEqual((len(self.decided()), t["link"]), (1, "https://flow.example/c/2"))

    def test_auto_mode_without_any_campaign_stops_after_two_tries(self):
        os.environ["FAKE_RESUME"] = "Where is the brief?\nSOFIA_STATUS: question"
        self.addCleanup(os.environ.pop, "FAKE_RESUME", None)
        self.take_asking()
        self.spin(lambda: any("Answer in this topic" in m["text"] for m in self.fake.sent()))
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual((self.state("q"), len(self.decided())), ("question", 2))

    def test_switching_to_auto_moves_on_a_waiting_question(self):
        self.mode("manual")
        self.take_asking()
        self.spin(lambda: self.state("q") == "question")
        self.sofia.state["paused"], self.sofia.state["paused_by"] = True, "limit"
        self.mode("auto")
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.decided(), [])       # nothing runs at the usage limit
        self.sofia.state["paused"] = False
        self.spin(lambda: self.finished("q"))
        self.assertEqual(len(self.decided()), 1)

    def test_a_session_that_stops_midway_is_continued(self):
        """No SOFIA_STATUS line and no link = the session stopped in the middle: Sofia resumes it herself."""
        self.set_tickets([{"ticket_id": "st", "title": "STALLS Brand"}])
        self.spin(lambda: "st" in self.sofia.state["tickets"])
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:st", "message": {"message_id": 1}})
        self.spin(lambda: self.finished("st"))
        t = self.sofia.state["tickets"]["st"]
        self.assertEqual(t["link"], "https://flow.example/c/1")
        nudges = [c for c in self.claude_calls() if "--resume" in c["args"] and "Sofia (automatic" in c["args"][1]]
        self.assertEqual(len(nudges), 1)
        self.assertFalse(any("waiting for the publisher" in m["text"] for m in self.fake.sent()))

    def test_restart_builds_a_taken_ticket_from_scratch(self):
        self.set_tickets([{"ticket_id": "r", "title": "Again Brand"}])
        self.spin(lambda: "r" in self.sofia.state["tickets"])
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:r", "message": {"message_id": 1}})
        self.spin(lambda: self.finished("r"))
        t = self.sofia.state["tickets"]["r"]
        first_session, topic = t["session_id"], t["thread_id"]
        # /restart outside a topic offers the taken tickets
        self.fake.push(message={"message_id": 700, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/restart"})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.fake.sent()[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "rs:r")
        # on pause it still starts, in the same topic, as a new session and not a --resume
        self.sofia.state["paused"], self.sofia.state["paused_by"] = True, "user"
        self.fake.push(message={"message_id": 701, "chat": {"id": CHAT}, "from": {"id": USER},
                                "message_thread_id": topic, "text": "/restart"})
        self.spin(lambda: t.get("runs") == 2 and self.finished("r"))
        builds = [c["args"] for c in self.claude_calls() if "--json-schema" not in c["args"]]
        self.assertEqual(len(builds), 2)
        self.assertNotIn("--resume", builds[1])
        self.assertIn("/banner-kit:banner-brief MRM ticket", builds[1][1])
        self.assertNotEqual(t["session_id"], first_session)
        self.assertEqual(t["thread_id"], topic)
        self.assertTrue(any("Starting from scratch" in m["text"] for m in self.fake.sent()))

    def test_model_is_picked_in_telegram(self):
        """/model: buttons → the coordinator's model, saved in config.json, passed to the next build as --model"""
        from sofia import config
        self.set_tickets([{"ticket_id": "m", "title": "Model Brand"}])
        self.spin(lambda: "m" in self.sofia.state["tickets"])
        self.fake.push(message={"message_id": 800, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/model"})
        self.sofia.tick(tg_timeout=0)
        offer = self.fake.sent()[-1]
        datas = [r[0]["callback_data"] for r in offer["reply_markup"]["inline_keyboard"]]
        self.assertEqual(datas, ["md:fable", "md:opus", "md:sonnet", "md:default"])
        self.assertIn("Coordinator model now: Claude Code default", offer["text"])
        # a stranger cannot change it
        self.fake.push(callback_query={"id": "c0", "from": {"id": 999}, "data": "md:sonnet", "message": {"message_id": 1}})
        self.sofia.tick(tg_timeout=0)
        self.assertIsNone(self.sofia.cfg["build_model"])
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "md:opus", "message": {"message_id": 1}})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.sofia.cfg["build_model"], "opus")
        self.assertEqual(config.load_config()["build_model"], "opus")          # survives a restart
        self.assertIn("Coordinator is now: Opus", self.fake.sent()[-1]["text"])
        self.fake.push(callback_query={"id": "c2", "from": {"id": USER}, "data": "take:m", "message": {"message_id": 1}})
        self.spin(lambda: self.finished("m"))
        build = [c["args"] for c in self.claude_calls() if "--json-schema" not in c["args"]][0]
        self.assertEqual(build[build.index("--model") + 1], "opus")
        # /model sonnet sets it at once; /status names it; "default" drops the flag
        self.fake.push(message={"message_id": 801, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/model sonnet"})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.sofia.cfg["build_model"], "sonnet")
        self.fake.push(message={"message_id": 802, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/status"})
        self.sofia.tick(tg_timeout=0)
        self.assertIn("Coordinator model: Sonnet", self.fake.sent()[-1]["text"])
        self.fake.push(message={"message_id": 803, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/model gpt"})
        self.sofia.tick(tg_timeout=0)
        self.assertIn("I do not know the model", self.fake.sent()[-1]["text"])
        self.assertEqual(self.sofia.cfg["build_model"], "sonnet")
        self.fake.push(callback_query={"id": "c3", "from": {"id": USER}, "data": "md:default", "message": {"message_id": 2}})
        self.sofia.tick(tg_timeout=0)
        self.assertIsNone(self.sofia.cfg["build_model"])
        self.assertNotIn("build_model", json.load(open(config.path("config.json"))))

    def test_a_one_model_limit_offers_the_other_models(self):
        self.sofia.trip("You've hit your Fable limit · resets Nov 24 at 11pm. Switch to another model", limit=True)
        msg = self.fake.sent()[-1]
        self.assertIn("the limit of one model (Fable)", msg["text"])
        self.assertEqual(msg["reply_markup"]["inline_keyboard"][1][0]["callback_data"], "md:opus")
        self.sofia.state["paused"] = False
        self.sofia.trip("You've hit your weekly limit · resets Nov 23 at 10pm", limit=True)
        msg = self.fake.sent()[-1]
        self.assertNotIn("the limit of one model", msg["text"])
        self.assertNotIn("reply_markup", msg)

    def test_ticket_taken_by_button_starts_on_pause(self):
        self.spin(lambda: len(self.sofia.state["tickets"]) == 2)
        self.sofia.state["paused"], self.sofia.state["paused_by"] = True, "user"
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:t-low", "message": {"message_id": 1}})
        self.spin(lambda: self.finished("t-low"))
        self.assertEqual(self.state("t-high"), "backlog")   # the rest still waits for /resume
        self.assertTrue(self.sofia.state["paused"])

    def test_list_checks_mrm_first(self):
        self.spin(lambda: len(self.sofia.state["tickets"]) == 2)
        polls = lambda: len([c for c in self.claude_calls() if "list_tickets" in c["args"][1]])
        lists = lambda: [m for m in self.fake.sent() if "Not started" in m["text"]]
        # MRM changed since Sofia looked: one ticket left Assigned
        self.sofia.state["last_poll_ok"] = time.time() - 600
        self.set_tickets([{"ticket_id": "t-high", "title": "High Brand", "priority": "high"}])
        before = polls()
        self.fake.push(message={"message_id": 950, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/list"})
        self.spin(lambda: lists())
        self.assertEqual(polls(), before + 1)
        self.assertIn("Not started (1), MRM checked at", lists()[-1]["text"])
        self.assertNotIn("Low Brand", lists()[-1]["text"])
        self.assertIn("▶ Running · mode", lists()[-1]["text"])          # one message: work + tickets
        self.assertTrue(any("Refreshing from MRM" in m["text"] for m in self.fake.sent()))
        # asked again right away: answers at once, MRM is not asked twice
        self.fake.push(message={"message_id": 951, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/list"})
        self.spin(lambda: len(lists()) == 2)
        self.assertEqual(polls(), before + 1)

    def test_telegram_outage_is_reported_only_when_asked(self):
        lost = lambda: [m for m in self.fake.sent() if "The connection to Telegram was down" in m["text"]]
        self.sofia.tg_down_since = time.time() - 900        # e.g. the computer slept
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(lost(), [])                        # off by default
        self.sofia.cfg["telegram_gap_minutes"] = 5          # a machine that never sleeps
        self.sofia.tg_down_since = time.time() - 900
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(len(lost()), 1)

    def test_errors_are_reported_to_telegram(self):
        self.spin(lambda: len(self.sofia.state["tickets"]) == 2)
        # a step of the loop breaks: Sofia keeps running and says so once, not on every tick
        def boom():
            raise RuntimeError("disk full")
        self.sofia.schedule = boom
        for _ in range(3):
            self.sofia.tick(tg_timeout=0)
        alerts = [m["text"] for m in self.fake.sent() if "Internal error" in m["text"]]
        self.assertEqual(len(alerts), 1)
        self.assertIn("disk full", alerts[0])
        # a message that cannot be handled is reported too
        self.sofia.on_command = lambda *a: 1 / 0
        self.fake.push(message={"message_id": 800, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/status"})
        self.sofia.tick(tg_timeout=0)
        self.assertTrue(any("Could not handle" in m["text"] for m in self.fake.sent()))
        # an MRM request that never answers is stopped and reported
        import subprocess
        from sofia import daemon
        self.sofia.procs["poll"] = subprocess.Popen(["sleep", "30"], start_new_session=True)
        self.sofia.helper_since["poll"] = time.time() - daemon.HELPER_TIMEOUT - 1
        self.sofia.tick(tg_timeout=0)
        self.assertNotIn("poll", self.sofia.procs)
        self.assertTrue(any("Could not check MRM" in m["text"] for m in self.fake.sent()))

    def test_broken_setup_pauses_queue(self):
        self.set_tickets([{"ticket_id": "a", "title": "BROKEN one"}, {"ticket_id": "b", "title": "BROKEN two"}])
        self.spin(lambda: len(self.sofia.state["tickets"]) == 2)
        self.queue_as_sofia()
        self.spin(lambda: self.sofia.state["paused"])
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(sorted(t["state"] for t in self.sofia.state["tickets"].values()), ["failed", "queued"])
        self.assertTrue(any("Stopping the queue" in m["text"] for m in self.fake.sent()))

    def test_usage_limit_stops_the_rest_until_ready(self):
        self.set_tickets([{"ticket_id": "a", "title": "LIMITED one"}, {"ticket_id": "b", "title": "Second"},
                          {"ticket_id": "c", "title": "LIMITED third"}])
        self.spin(lambda: len(self.sofia.state["tickets"]) == 3)
        self.queue_as_sofia()
        self.spin(lambda: self.sofia.state["paused"])
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual([self.state(k) for k in "abc"], ["failed", "queued", "queued"])   # the rest wait
        alerts = [m["text"] for m in self.fake.sent() if "Claude usage limit reached" in m["text"]]
        self.assertEqual(len(alerts), 1)
        self.assertIn("weekly limit", alerts[0])
        self.assertIn("/ready", alerts[0])
        # a project the user picks by hand still starts; on the limit it only reports in its topic
        self.sofia.restart(self.sofia.state["tickets"]["c"])
        self.spin(lambda: self.state("c") == "failed")
        self.assertEqual(self.state("b"), "queued")
        self.assertEqual(len([m for m in self.fake.sent() if "Claude usage limit reached" in m["text"]]), 1)
        # limits renewed, /ready: the stopped ones and the queue go on
        open(os.environ["FAKE_CLAUDE_LOG"] + ".limit-lifted", "w").close()
        self.fake.push(message={"message_id": 900, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/ready"})
        self.spin(lambda: all(self.finished(k) for k in "abc"))
        self.assertFalse(self.sofia.state["paused"])
        self.assertTrue(any("stopped by the limit: 2" in m["text"] for m in self.fake.sent()))

    def test_what_the_user_starts_has_no_limit_and_every_project_has_its_topic(self):
        # the user 2026-12-04: the limit is for Sofia's own picks; «сколько я запускаю — столько и работает»
        tickets = self.sofia.state["tickets"]
        self.set_tickets([{"ticket_id": k, "title": "STALLS " + k} for k in "abc"])
        self.spin(lambda: len(tickets) == 3)
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "takeall", "message": {"message_id": 1}})
        self.spin(lambda: [self.state(k) for k in "abc"] == ["running"] * 3)   # max_parallel is 1; the briefs are read first
        threads = [tickets[k].get("thread_id") for k in "abc"]
        self.assertEqual(len(set(threads) - {None}), 3)
        taken = [m for m in self.fake.sent() if m["text"].startswith("Taken: STALLS")]
        self.assertEqual(sorted(m.get("message_thread_id") for m in taken), sorted(threads))   # none in the group itself

    def test_sofias_own_picks_keep_the_limit(self):
        tickets = self.sofia.state["tickets"]
        self.set_tickets([{"ticket_id": k, "title": "STALLS " + k} for k in "abc"])
        self.spin(lambda: len(tickets) == 3)
        self.queue_as_sofia()
        most = []   # a brief being read holds a place too, so reading never lets more than the limit start
        self.spin(lambda: most.append(len(self.sofia.procs)) or "running" in [self.state(k) for k in "abc"])
        self.assertEqual(max(most), 1)
        self.assertEqual(sorted(self.state(k) for k in "abc"), ["queued", "queued", "running"])

    def test_a_project_that_lived_in_the_group_gets_its_topic(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        t = tickets["t-low"]
        t.update(root_message=55, link="https://flow.example/c/9", state="review", built=True)   # as 0.1.43 left it
        self.sofia.say("Done.", t)
        self.assertTrue(t.get("thread_id"))
        self.assertEqual(self.sofia.state["threads"][str(t["thread_id"])], "t-low")
        mine = [m for m in self.fake.sent() if m.get("message_thread_id") == t["thread_id"]]
        self.assertIn("This is the topic of project", mine[0]["text"])
        self.assertIn("https://flow.example/c/9", mine[0]["text"])
        self.assertEqual(mine[-1]["text"], "Done.")
        self.assertIsNone(mine[-1].get("reply_to_message_id"))

    def test_a_pressed_button_leaves_the_other_buttons(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        tickets["t-high"].update(from_mrm=True, in_rework=True, state="rework", inbox=["x"])
        self.sofia.state["paused"] = True   # nothing starts by itself: only the buttons are looked at
        rows = [[{"text": "t", "callback_data": d}] for d in ("take:t-low", "rw:t-high", "take:other")]
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "rw:t-high",
                                       "message": {"message_id": 77, "reply_markup": {"inline_keyboard": rows}}})
        self.sofia.tick(tg_timeout=0)
        edit = [b for m, b in self.fake.calls if m == "editMessageReplyMarkup"][-1]
        self.assertEqual(edit["message_id"], 77)
        self.assertEqual([r[0]["callback_data"] for r in edit["reply_markup"]["inline_keyboard"]],
                         ["take:t-low", "take:other"])

    def test_group_without_topics_uses_replies(self):
        self.fake.forum = False
        self.mode("manual")
        self.set_tickets([{"ticket_id": "x", "title": "Plain"}])
        self.spin(lambda: "x" in self.sofia.state["tickets"])
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:x", "message": {"message_id": 1}})
        self.spin(lambda: self.finished("x"))
        last = self.fake.sent()[-1]
        self.fake.push(message={"message_id": 600, "chat": {"id": CHAT}, "from": {"id": USER},
                                "reply_to_message": {"message_id": self.fake.next_id}, "text": "правка"})
        self.spin(lambda: any("--resume" in c["args"] for c in self.claude_calls()))
        self.assertIsNotNone(last.get("reply_to_message_id"))


class RulesTest(FlowTest):
    def test_proactive_starts_rfp_waits_for_brief(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)             # first poll: the two backlog tickets
        rows = [{"ticket_id": "pro", "title": "Pro Brand", "reason": "proactive", "am_brief_ready": False},
                {"ticket_id": "rfp", "title": "Rfp Brand", "reason": "rfp", "am_brief_ready": False},
                {"ticket_id": "rdy", "title": "Ready Brand", "reason": "rfp", "am_brief_ready": True}]
        self.set_tickets(rows)
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: "pro" in tickets and self.finished("pro") and self.finished("rdy"))
        self.assertEqual(self.state("rfp"), "hold")
        self.assertEqual(self.state("t-high"), "backlog")   # the first-run list stays manual
        self.assertFalse(tickets["t-high"]["listed"])
        self.assertTrue(any("waiting for brief ready" in m["text"] and "Rfp Brand" in m["text"] for m in self.fake.sent()))
        text, buttons = self.sofia.list_text()
        self.assertIn("⏳ RFP · brief not ready — Rfp Brand", text)
        self.assertNotIn("High Brand", text)                # no longer Assigned in MRM
        rows[1]["am_brief_ready"] = True                    # the AM approves the brief
        self.set_tickets(rows)
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: self.finished("rfp"))
        self.assertTrue(any("Brief ready" in m["text"] for m in self.fake.sent()))

    def test_ticket_gone_from_mrm_is_closed_here_and_comes_back(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        self.sofia.state["tickets"]["t-high"]["state"] = "review"   # waiting for the user
        def poll(rows):
            self.set_tickets(rows)
            self.sofia.state["last_poll"] = 0
            n = len([c for c in self.claude_calls()])
            self.spin(lambda: len(self.claude_calls()) > n and "poll" not in self.sofia.procs)
        low = [{"ticket_id": "t-low", "title": "Low Brand"}]
        poll([])                                            # an empty answer closes nothing
        self.assertEqual(self.state("t-high"), "review")
        poll(low)                                           # one miss is not enough
        self.assertEqual(self.state("t-high"), "review")
        poll(low)
        self.assertEqual(self.state("t-high"), "closed")
        self.assertEqual(self.state("t-low"), "backlog")
        self.assertTrue(any("Closed on my side" in m["text"] and "High Brand" in m["text"] for m in self.fake.sent()))
        self.assertNotIn("set_status", open(os.environ["FAKE_CLAUDE_LOG"]).read())   # MRM untouched
        poll(low + [{"ticket_id": "t-high", "title": "High Brand"}])
        self.assertEqual(self.state("t-high"), "review")    # back where it was

    test_full_cycle = test_broken_setup_pauses_queue = test_group_without_topics_uses_replies = None


class RevisionTest(FlowTest):
    """A delivered ticket gets revisions: by hand in Telegram, or by MRM's Rework Needed."""
    def setUp(self):
        super().setUp()
        from sofia import runner
        self._tp = runner.transcript_path
        runner.transcript_path = lambda sid: "/fake/%s.jsonl" % sid if sid else None   # the session is on disk
        self.addCleanup(setattr, runner, "transcript_path", self._tp)
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        self.mode("manual")
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:t-high", "message": {"message_id": 1}})
        self.spin(lambda: self.state("t-high") == "review")
        self.fake.push(callback_query={"id": "c2", "from": {"id": USER}, "data": "ap:t-high", "message": {"message_id": 2}})
        self.spin(lambda: tickets["t-high"].get("handed_in"))
        self.high = tickets["t-high"]
        self.mode("auto")

    def runs(self):
        return [c["args"] for c in self.claude_calls() if "--json-schema" not in c["args"]]

    def poll(self, rows):
        self.set_tickets(rows)
        self.sofia.state["last_poll"] = 0
        n = len(self.claude_calls())
        self.spin(lambda: len(self.claude_calls()) > n and "poll" not in self.sofia.procs)

    def test_an_old_revision_closes_when_mrm_no_longer_lists_the_ticket(self):
        # McDonalds / Patek 2026-11-25: revisions from days ago kept finished projects in /status
        old = time.time() - 2 * 86400
        self.high.update(state="review", revision=True, revision_at=old, last_activity=old, started=old)
        self.poll([{"ticket_id": "x", "title": "X"}])
        self.poll([{"ticket_id": "x", "title": "X"}])
        self.assertEqual(self.state("t-high"), "closed")

    def test_revisions_by_hand_after_the_ticket_was_closed(self):
        self.mode("manual")
        self.high.update(state="closed", closed_from="approved")   # left MRM's Assigned list
        n = len(self.runs())
        self.fake.push(message={"message_id": 600, "chat": {"id": CHAT}, "from": {"id": USER},
                                "message_thread_id": self.high["thread_id"], "text": "Пришли правки: логотип крупнее"})
        self.spin(lambda: len(self.runs()) > n and self.state("t-high") == "review")
        run = self.runs()[-1]
        self.assertEqual(run[run.index("--resume") + 1], self.high["session_id"])   # the same session
        self.assertIn("already delivered", run[1])
        self.assertIn("after delivery", run[1])
        self.assertIn("https://flow.example/c/1", run[1])
        self.assertIn("логотип крупнее", run[1])
        self.assertTrue(any("Got your revisions" in m["text"] for m in self.fake.sent()))
        last = self.fake.sent()[-1]
        self.assertEqual(last["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "ap:t-high")
        self.poll([]) ; self.poll([]) ; self.poll([{"ticket_id": "x", "title": "X"}])
        self.poll([{"ticket_id": "x", "title": "X"}])
        self.assertEqual(self.state("t-high"), "review")   # under revision: never closed by itself
        self.fake.push(callback_query={"id": "c3", "from": {"id": USER}, "data": "ap:t-high", "message": {"message_id": 3}})
        # revisions to the SAME campaign: only the status changes, the link is not added again
        self.spin(lambda: len([c for c in self.claude_calls() if "set_status" in c["args"][1]]) == 2)
        last = [c["args"] for c in self.claude_calls() if "set_status" in c["args"][1]][-1]
        self.assertIn("Do NOT add or change any link", last[1])
        self.assertNotIn("mcp__claude_ai_MRM__add_demo_link", last)
        self.spin(lambda: any("link untouched" in m["text"] for m in self.fake.sent()))
        handin = [c["args"] for c in self.claude_calls() if "add_demo_link" in c["args"][1]][-1]
        self.assertIn("status='Waiting Review'", handin[1])
        self.assertFalse(self.high.get("revision"))

    def test_a_message_in_the_group_asks_which_ticket(self):
        n = len(self.runs())
        self.fake.push(message={"message_id": 601, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "Правки по High"})
        self.sofia.tick(tg_timeout=0)
        ask = self.fake.sent()[-1]
        self.assertIn("Which ticket is this message for", ask["text"])
        self.assertEqual(ask["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "rv:t-high")
        self.fake.push(callback_query={"id": "c4", "from": {"id": USER}, "data": "rv:t-high", "message": {"message_id": 9}})
        self.spin(lambda: len(self.runs()) > n and self.finished("t-high"))
        self.assertIn("Правки по High", self.runs()[-1][1])
        self.assertIn("already delivered", self.runs()[-1][1])

    def test_rework_needed_in_mrm_starts_revisions_from_the_brief(self):
        n = len(self.runs())
        os.environ["FAKE_HANDIN"] = "REFUSED"               # MRM does not move the ticket: it stays in Rework Needed
        self.addCleanup(os.environ.pop, "FAKE_HANDIN", None)
        self.poll([{"ticket_id": "t-high", "title": "High Brand", "mrm_status": "Rework Needed"}])
        self.spin(lambda: any("Could not update MRM" in m["text"] for m in self.fake.sent()))
        run = self.runs()[-1]
        self.assertIn("--resume", run)
        self.assertIn("back in Rework Needed", run[1])
        self.assertIn("mrm-ticket.md § Revisions", run[1])
        self.assertIn("delivered campaign https://flow.example/c/1", run[1])
        self.assertTrue(any("came back to Rework Needed" in m["text"] for m in self.fake.sent()))
        poll = [c["args"] for c in self.claude_calls() if "list_tickets" in c["args"][1]][-1][1]
        self.assertIn("status='Rework Needed'", poll)
        self.poll([{"ticket_id": "t-high", "title": "High Brand", "mrm_status": "Rework Needed"}])
        self.assertEqual(len(self.runs()), n + 1)          # still in Rework: not started twice
        os.environ.pop("FAKE_HANDIN")
        self.fake.push(callback_query={"id": "c5", "from": {"id": USER}, "data": "ap:t-high", "message": {"message_id": 5}})
        self.spin(lambda: self.finished("t-high"))          # «Retry in MRM»: handed in
        self.poll([{"ticket_id": "x", "title": "X"}])        # now in Waiting Review
        self.poll([{"ticket_id": "t-high", "title": "High Brand", "mrm_status": "Rework Needed"}])
        self.spin(lambda: len(self.runs()) == n + 2)       # a second round of revisions starts again
        # BRP 2026-11-26: handed in, then an EMPTY MRM answer, then Rework Needed again: a third round
        self.spin(lambda: self.finished("t-high") and not self.high.get("in_rework"))
        self.poll([])                                      # nothing on you (an empty answer is not trusted)
        self.poll([{"ticket_id": "t-high", "title": "High Brand", "mrm_status": "Rework Needed"}])
        self.spin(lambda: len(self.runs()) == n + 3)

    def test_old_session_gone_starts_a_new_revision_session(self):
        from sofia import runner
        runner.transcript_path = lambda sid: None
        old = self.high["session_id"]
        self.poll([{"ticket_id": "t-high", "title": "High Brand", "mrm_status": "Rework Needed"}])
        self.spin(lambda: self.finished("t-high") and self.high["session_id"] != old)
        run = self.runs()[-1]
        self.assertNotIn("--resume", run)
        self.assertIn("Revisions for an existing project", run[1])

    def test_rework_for_a_ticket_sofia_never_built_finds_the_link_itself(self):
        # LinkedIn - Klever 2026-11-24: built by hand, back with the client's comments on the showcase
        n = len(self.runs())
        self.poll([{"ticket_id": "t-old", "title": "Old Brand", "mrm_status": "Rework Needed"}])
        self.spin(lambda: len(self.runs()) > n and self.finished("t-old"))
        run = self.runs()[-1][1]
        self.assertIn("Revisions for an existing project", run)
        # Sofia only relays (2026-11-30): HOW to find the revisions is banner-kit's mrm-ticket.md
        self.assertIn("references/mrm-ticket.md § Revisions", run)
        self.assertIn("Rework Needed", run)
        self.assertEqual(run.count("MRM ticket "), 1)       # the rework prompt once, not twice
        self.assertNotIn("(The ticket came back from MRM", run)
        self.assertFalse(any("No Flow link" in m["text"] for m in self.fake.sent()))



for _name in [n for n in vars(FlowTest) if n.startswith("test_")]:
    setattr(RevisionTest, _name, None)   # RevisionTest runs only its own tests


class SoftPauseTest(FlowTest):
    def test_pause_finishes_what_is_started_and_starts_nothing_new(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        self.fake.push(callback_query={"id": "c1", "from": {"id": USER}, "data": "take:t-high", "message": {"message_id": 1}})
        self.spin(lambda: "t-high" in self.sofia.procs)               # building
        self.fake.push(message={"message_id": 700, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/pause"})
        self.sofia.tick(tg_timeout=0)
        said = [m["text"] for m in self.fake.sent()]
        self.assertTrue(any("Finishing what is started (1): High Brand" in x for x in said))
        self.spin(lambda: self.finished("t-high"))            # the started one is finished
        self.spin(lambda: any("Started work is finished" in m["text"] for m in self.fake.sent()))
        # MRM is still read; a new proactive ticket and a Rework Needed one wait for /ready
        self.sofia.state["tickets"]["t-high"]["state"] = "approved"
        self.set_tickets([{"ticket_id": "t-pro", "title": "Pro Brand", "reason": "proactive"},
                          {"ticket_id": "t-high", "title": "High Brand", "mrm_status": "Rework Needed"}])
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: "t-pro" in tickets)
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-pro"), "queued")
        self.assertEqual(self.state("t-high"), "rework")
        # the user's own revisions run even on pause
        self.fake.push(message={"message_id": 701, "chat": {"id": CHAT}, "from": {"id": USER},
                                "message_thread_id": tickets["t-high"]["thread_id"], "text": "Логотип крупнее"})
        self.spin(lambda: self.finished("t-high"))
        self.assertEqual(self.state("t-pro"), "queued")
        self.fake.push(message={"message_id": 702, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/ready"})
        self.spin(lambda: self.finished("t-pro"))

    test_full_cycle = test_broken_setup_pauses_queue = test_group_without_topics_uses_replies = None


class ModeTest(FlowTest):
    def test_manual_mode_ready_after_the_limit_starts_the_stopped_ticket(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        self.sofia.set_mode("manual")
        t = tickets["t-high"]
        t.update(state="failed", limit_hit=True, runs=1)          # stopped by the usage limit before it was built
        self.sofia.trip("You've hit your weekly limit", limit=True)
        self.fake.push(message={"message_id": 810, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/ready"})
        self.spin(lambda: self.state("t-high") == "review")
        self.assertEqual(self.state("t-low"), "backlog")            # the rest still waits for a click

    def test_manual_mode_offers_and_auto_takes(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        self.fake.push(message={"message_id": 800, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/mode"})
        self.sofia.tick(tg_timeout=0)
        ask = self.fake.sent()[-1]
        self.assertIn("Mode now: 🤖 automatic", ask["text"])
        self.fake.push(callback_query={"id": "m1", "from": {"id": USER}, "data": "mo:manual", "message": {"message_id": 5}})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.sofia.cfg["mode"], "manual")
        from sofia import config
        self.assertEqual(config.load_config()["mode"], "manual")              # survives a restart
        # a new proactive ticket is offered, not started
        self.set_tickets([{"ticket_id": "t-pro", "title": "Pro Brand", "reason": "proactive"}])
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: "t-pro" in tickets)
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-pro"), "backlog")
        offer = [m for m in self.fake.sent() if "mode ✋ manual" in m["text"]][-1]
        self.assertEqual(offer["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "take:t-pro")
        self.assertIn("Mode: ✋ manual", self.sofia.status_text())
        # the user picks it: it starts
        self.fake.push(callback_query={"id": "m2", "from": {"id": USER}, "data": "take:t-pro", "message": {"message_id": 6}})
        self.spin(lambda: self.state("t-pro") == "review")
        # Rework Needed is offered with a button, started only on the click
        tickets["t-pro"]["state"] = "approved"
        self.set_tickets([{"ticket_id": "t-pro", "title": "Pro Brand", "mrm_status": "Rework Needed"}])
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: tickets["t-pro"].get("in_rework"))
        for _ in range(5):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-pro"), "rework")
        rw = [m for m in self.fake.sent() if "came back to Rework Needed 🔁" in m["text"]][-1]
        self.assertEqual(rw["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "rw:t-pro")
        text, buttons = self.sofia.list_text()                  # /list shows it too, with the button
        self.assertIn("🔁 Came back with revisions (Rework Needed / Sent but needs revision): 1", text)
        self.assertIn("waiting to start, press it — Pro Brand", text)
        self.assertIn(("🔁 Pro Brand", "rw:t-pro"), buttons)
        self.fake.push(callback_query={"id": "m3", "from": {"id": USER}, "data": "rw:t-pro", "message": {"message_id": 7}})
        self.spin(lambda: self.state("t-pro") == "review")
        self.assertIn("revisions waiting for your review — Pro Brand", self.sofia.list_text()[0])
        # back to auto: a ticket offered while manual is taken by the rules
        self.set_tickets([{"ticket_id": "t-pro2", "title": "Pro Two", "reason": "proactive"}])
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: "t-pro2" in tickets)
        self.fake.push(message={"message_id": 801, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/auto"})
        self.spin(lambda: self.finished("t-pro2"))
        self.assertTrue(any("Taking: Pro Two" in m["text"] for m in self.fake.sent()))

    test_full_cycle = test_broken_setup_pauses_queue = test_group_without_topics_uses_replies = None


class BoardsTest(FlowTest):
    def test_design_production_is_a_separate_project_by_the_same_rules(self):
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        poll = [c["args"] for c in self.claude_calls() if "list_tickets" in c["args"][1]][-1][1]
        for want in ("space='Design Mockups', status='Assigned'",
                     "space='Design Mockups', status='Rework Needed'",
                     "space='Design Production', status='Assigned'",
                     "space='Design Production', status='Sent but needs revision'", "__whoami"):
            self.assertIn(want, poll)
        # the same MRM ticket on the Production board: a new project, built from scratch
        rows = [{"ticket_id": "t-high", "title": "High Brand", "space": "Design Production",
                 "mrm_status": "Assigned", "reason": "proactive",
                 "designer_id": None, "assigned_to_id": "c0ffee00-0000-4000-8000-00000000a11e"},              # no designer on the board: assigned to you
                {"ticket_id": "t-else", "title": "Someone Else", "space": "Design Production",
                 "mrm_status": "Assigned", "reason": "proactive",
                 "designer_id": "u-other", "assigned_to_id": "c0ffee00-0000-4000-8000-00000000a11e"},         # another designer's: not yours
                {"ticket_id": "t-none", "title": "Nobody", "space": "Design Production",
                 "mrm_status": "Assigned", "reason": "proactive",
                 "designer_id": None, "assigned_to_id": "u-other"}]
        # hand-in: link + status Ready on the Production board; the board has no designer, so MRM
        # refuses the status (not_yours): the link counts as handed in, the status is the user's
        os.environ["FAKE_HANDIN"] = "NOT_YOURS"
        self.addCleanup(os.environ.pop, "FAKE_HANDIN", None)
        self.set_tickets(rows)
        self.sofia.state["last_poll"] = 0
        key = "t-high@Design Production"
        self.spin(lambda: key in tickets and self.finished(key))
        prod = tickets[key]
        self.assertEqual(prod["title"], "High Brand · Production")
        self.assertFalse(any(k.startswith(("t-else", "t-none")) for k in tickets))
        self.assertEqual(self.state("t-high"), "backlog")              # the mockup record is untouched
        build = [c["args"] for c in self.claude_calls() if "--json-schema" not in c["args"]][-1]
        self.assertIn("(ticket_id t-high,", build[1])
        # the stage is a fact Sofia passes; same link vs new campaign is banner-kit's call (mrm-ticket.md)
        self.assertIn("MRM space Design Production", build[1])
        self.assertIn('a later stage, label "Production"', build[1])
        self.assertNotEqual(prod["thread_id"], tickets["t-high"].get("thread_id"))
        os.environ.pop("FAKE_HANDIN")
        self.assertIn("Set the status Ready yourself", self.fake.sent()[-1]["text"])
        self.assertIn("in Design Production you are not", self.fake.sent()[-1]["text"])
        self.assertFalse(any("Could not update MRM" in m["text"] for m in self.fake.sent()))
        handin = [c["args"] for c in self.claude_calls() if "add_demo_link" in c["args"][1]][-1][1]
        self.assertIn("ticket_id='t-high'", handin)
        self.assertIn("status='Ready'", handin)
        self.assertIn("space='Design Production'", handin)
        # sent back with revisions on Production
        from sofia import runner
        tp = runner.transcript_path
        runner.transcript_path = lambda sid: "/fake/%s" % sid
        self.addCleanup(setattr, runner, "transcript_path", tp)
        n = len([c for c in self.claude_calls() if "--json-schema" not in c["args"]])
        rows[0]["mrm_status"] = "Sent but needs revision"
        self.set_tickets(rows)
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: len([c for c in self.claude_calls() if "--json-schema" not in c["args"] and "add_demo_link" not in c["args"][1]]) > n
                  and self.finished(key))
        run = [c["args"] for c in self.claude_calls() if "--resume" in c["args"]][-1]
        self.assertIn("back in Sent but needs revision", run[1])
        self.assertIn("(ticket_id t-high,", run[1])

    test_full_cycle = test_broken_setup_pauses_queue = test_group_without_topics_uses_replies = None


class ManualAndTimeoutTest(FlowTest):
    def test_a_ticket_you_handle_yourself_is_never_handed_in(self):
        self.mode("manual")
        tickets = self.sofia.state["tickets"]
        self.spin(lambda: len(tickets) == 2)
        self.fake.push(callback_query={"id": "k1", "from": {"id": USER}, "data": "take:t-high", "message": {"message_id": 1}})
        self.spin(lambda: self.state("t-high") == "review")
        review = [m for m in self.fake.sent() if m.get("reply_markup")][-1]
        datas = [b["callback_data"] for row in review["reply_markup"]["inline_keyboard"] for b in row]
        self.assertEqual(datas, ["ap:t-high", "mn:t-high"])          # approve, or "I handle it myself"
        self.fake.push(message={"message_id": 900, "chat": {"id": CHAT}, "from": {"id": USER},
                                "message_thread_id": tickets["t-high"]["thread_id"], "text": "/byhand"})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-high"), "manual")
        self.assertIn("hand nothing in to MRM", self.fake.sent()[-1]["text"])
        self.fake.push(callback_query={"id": "k2", "from": {"id": USER}, "data": "ap:t-high", "message": {"message_id": 2}})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-high"), "manual")
        self.assertFalse([c for c in self.claude_calls() if "add_demo_link" in c["args"][1]])   # no hand-in
        self.assertIn("✋ You handle them (1)", self.sofia.list_text()[0])
        self.assertIn("You handle them ✋: High Brand", self.sofia.status_text())
        # Rework Needed in MRM does not pull it back
        self.set_tickets([{"ticket_id": "t-high", "title": "High Brand", "mrm_status": "Rework Needed"}])
        self.sofia.state["last_poll"] = 0
        self.spin(lambda: tickets["t-high"].get("in_rework"))
        for _ in range(3):
            self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.state("t-high"), "manual")

    def test_a_session_that_says_manual_is_not_put_on_review(self):
        from sofia import runner
        status, link, text = runner.parse_answer(
            {"result": "Changed nothing, the designer handles the ticket.\nSOFIA_STATUS: manual\nSOFIA_LINK: https://x/1"}, 0)
        self.assertEqual(status, "manual")
        t = {"id": "m1", "title": "Trout", "state": "running", "thread_id": 9, "inbox": [],
             "out": os.path.join(self.tmp, "none.json")}
        self.sofia.state["tickets"]["m1"] = t
        open(t["out"], "w").write(json.dumps({"type": "result", "is_error": False,
            "result": "Changed nothing.\nSOFIA_STATUS: manual"}))
        self.sofia.finish_run(t, 0)
        self.assertEqual(t["state"], "manual")
        self.assertFalse(any(b.get("reply_markup") and "ap:m1" in json.dumps(b["reply_markup"]) for b in self.fake.sent()))

    def test_manual_for_her_own_campaign_goes_on_review_unless_the_user_said_by_hand(self):
        # OpenAI Six Nations 2026-11-24: «утверждаю как есть» -> nothing changed -> manual -> «ведёте вы»
        self.mode("manual")
        for i, (said, want) in enumerate((("Утверждаю набор как есть.", "review"),
                                          ("Этот тикет веду сам, не трогай.", "manual"))):
            tid = "own%d" % i
            t = {"id": tid, "title": "Six Nations", "state": "running", "thread_id": 9, "inbox": [],
                 "built": True, "link": "https://flow.example/c/9", "last_feedback": said,
                 "out": os.path.join(self.tmp, tid + ".json")}
            self.sofia.state["tickets"][tid] = t
            open(t["out"], "w").write(json.dumps({"type": "result", "is_error": False,
                "result": "Changed nothing in Flow.\nSOFIA_STATUS: manual\nSOFIA_LINK:"}))
            self.sofia.finish_run(t, 0)
            self.assertEqual(t["state"], want)
            last = self.fake.sent()[-1]
            if want == "review":
                self.assertIn("https://flow.example/c/9", last["text"])
                self.assertIn("ap:" + tid, json.dumps(last.get("reply_markup")))
            else:
                self.assertIn("hand nothing in to MRM", last["text"])

    def test_a_new_list_replaces_the_old_one_and_the_buttons_are_commands(self):
        self.sofia.setup_menu()
        kb = [b for b in self.fake.sent() if "keyboard" in (b.get("reply_markup") or {})]
        self.assertEqual(len(kb), 1)
        from sofia import daemon
        self.assertEqual(kb[0]["reply_markup"]["keyboard"][0][0]["text"], daemon.KEY_ALL)
        self.assertIn("setMyCommands", [m for m, _ in self.fake.calls])
        self.sofia.setup_menu()   # once per version, not at every start
        self.assertEqual(len([b for b in self.fake.sent() if "keyboard" in (b.get("reply_markup") or {})]), 1)
        self.sofia.state["last_poll_ok"] = time.time()
        self.fake.push(message={"message_id": 50, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/list"})
        self.sofia.tick(tg_timeout=0)
        first = list(self.sofia.state["replace"]["list"])
        self.assertTrue(first)
        t = {"id": "kb1", "title": "Topic", "state": "review", "thread_id": 77, "inbox": []}
        self.sofia.state["tickets"]["kb1"] = t
        self.fake.push(message={"message_id": 51, "chat": {"id": CHAT}, "from": {"id": USER},
                                "message_thread_id": 77, "text": daemon.KEY_ALL})
        self.sofia.tick(tg_timeout=0)
        deleted = [b["message_id"] for m, b in self.fake.calls if m == "deleteMessage"]
        self.assertEqual(sorted(deleted), sorted([50, 51] + first))   # both requests and the old list
        self.assertEqual(t["inbox"], [])                               # a button is never feedback
        self.assertNotEqual(self.sofia.state["replace"]["list"], first)
        # /status (typed or the button) replaces its previous answer too
        self.fake.push(message={"message_id": 52, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/status"})
        self.sofia.tick(tg_timeout=0)
        status1 = list(self.sofia.state["replace"]["status"])
        self.fake.push(message={"message_id": 53, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/status"})
        self.sofia.tick(tg_timeout=0)
        deleted = [b["message_id"] for m, b in self.fake.calls if m == "deleteMessage"]
        self.assertTrue(set([52, 53] + status1) <= set(deleted))
        self.assertNotIn(self.sofia.state["replace"]["status"][0], deleted)

    def test_the_pause_and_mode_buttons_are_switches(self):
        from sofia import daemon
        self.sofia.setup_menu()
        rows = lambda b: [k["text"] for row in b["reply_markup"]["keyboard"] for k in row]
        first = rows([b for b in self.fake.sent() if "keyboard" in (b.get("reply_markup") or {})][-1])
        self.assertIn(daemon.KEY_PAUSE, first)
        self.assertIn(daemon.KEY_MANUAL if not self.sofia.manual() else daemon.KEY_AUTO, first)
        self.fake.push(message={"message_id": 60, "chat": {"id": CHAT}, "from": {"id": USER}, "text": daemon.KEY_PAUSE})
        self.sofia.tick(tg_timeout=0)
        self.assertTrue(self.sofia.state["paused"])
        self.assertIn(daemon.KEY_UNPAUSE, rows(self.fake.sent()[-1]))       # now it offers to lift the pause
        self.fake.push(message={"message_id": 61, "chat": {"id": CHAT}, "from": {"id": USER}, "text": daemon.KEY_MANUAL})
        self.sofia.tick(tg_timeout=0)
        self.assertEqual(self.sofia.cfg["mode"], "manual")
        self.assertIn(daemon.KEY_AUTO, rows(self.fake.sent()[-1]))
        self.fake.push(message={"message_id": 62, "chat": {"id": CHAT}, "from": {"id": USER}, "text": daemon.KEY_UNPAUSE})
        self.sofia.tick(tg_timeout=0)
        self.assertFalse(self.sofia.state["paused"])
        self.assertIn(daemon.KEY_PAUSE, rows(self.fake.sent()[-1]))

    def test_the_check_message_and_its_notes_go_away(self):
        self.fake.push(message={"message_id": 70, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/poll"})
        self.sofia.tick(tg_timeout=0)
        checking = list(self.sofia.state["replace"]["poll"])
        self.spin(lambda: self.sofia.state.get("last_poll_ok"))      # the check ran: «Проверяю MRM.» is gone
        deleted = lambda: [b["message_id"] for m, b in self.fake.calls if m == "deleteMessage"]
        self.assertTrue(set(checking) <= set(deleted()))
        answer = [b for b in self.fake.sent() if "MRM checked" in b["text"]]   # never silence after «Проверяю»
        self.assertTrue(answer)
        self.assertIn("Yours in MRM", answer[-1]["text"])
        # pressed as a button, «Проверяю MRM…» carries the buttons: the answer takes them over
        from sofia import daemon
        self.sofia.state["keyboard_rows"] = self.sofia.keyboard_rows()
        self.fake.push(message={"message_id": 72, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/poll"})
        self.sofia.key_pressed = True   # as after a switch: «Проверяю MRM…» carries the buttons
        self.sofia.tick(tg_timeout=0)
        carrier = self.sofia.state["keyboard_msg"]
        self.assertEqual(self.sofia.state["replace"]["poll"], [carrier])
        self.sofia.state["last_poll_ok"] = 0
        self.spin(lambda: self.sofia.state.get("last_poll_ok"))
        self.assertIn(carrier, deleted())
        last = self.fake.sent()[-1]
        self.assertIn("MRM checked", last["text"])
        self.assertIn("keyboard", last["reply_markup"])
        self.assertEqual(self.sofia.state["keyboard_msg"], self.sofia.state["replace"]["poll"][-1])
        notes = self.sofia.say("Closed on my side: X", note="poll_note") + self.sofia.say("Waiting for brief ready: Y", note="poll_note")
        self.sofia.state["last_poll_ok"] = time.time()
        self.fake.push(message={"message_id": 71, "chat": {"id": CHAT}, "from": {"id": USER}, "text": "/list"})
        self.sofia.tick(tg_timeout=0)
        self.assertTrue(set(notes) <= set(deleted()))                # the list replaces the check's notes

    def test_timeout_says_where_it_got_and_stays_resumable(self):
        cc = os.path.join(self.tmp, "cc")
        os.environ["CLAUDE_CONFIG_DIR"] = cc
        self.addCleanup(os.environ.pop, "CLAUDE_CONFIG_DIR", None)
        sub = os.path.join(cc, "projects", "p", "sid-9", "subagents")
        os.makedirs(sub)
        with open(os.path.join(cc, "projects", "p", "sid-9.jsonl"), "w") as f:
            f.write(json.dumps({"message": {"role": "assistant", "content": [
                {"type": "text", "text": "READY. Publishing to Flow."}]}}) + "\n")
        json.dump({"agentType": "banner-kit:banner-flow-publisher", "description": "Publish VW"},
                  open(os.path.join(sub, "a1.meta.json"), "w"))
        open(os.path.join(sub, "a1.jsonl"), "w").close()
        t = {"id": "v", "title": "VWG T-Roc", "state": "running", "session_id": "sid-9", "thread_id": 7,
             "started": time.time() - 241 * 60, "inbox": []}
        self.sofia.state["tickets"]["v"] = t
        self.sofia.timed_out(t)
        text = self.fake.sent()[-1]["text"]
        self.assertIn("stopped at the time limit", text)
        self.assertIn("Now: Flow publishing — Publish VW", text)
        self.assertIn("READY. Publishing to Flow.", text)
        self.assertIn("No campaign link in Flow yet", text)
        self.assertEqual(t["state"], "failed")
        self.assertTrue(t["built"])                        # a message resumes the same session

    test_full_cycle = test_broken_setup_pauses_queue = test_group_without_topics_uses_replies = None


class HeartbeatTest(FlowTest):
    def test_progress_and_stall(self):
        cc = os.path.join(self.tmp, "cc")
        os.environ["CLAUDE_CONFIG_DIR"] = cc
        os.makedirs(os.path.join(cc, "projects", "p"))
        log = os.path.join(cc, "projects", "p", "sid-1.jsonl")
        with open(log, "w") as f:
            f.write(json.dumps({"message": {"role": "assistant", "content": [
                {"type": "text", "text": "Building OLV and CTV."}]}}) + "\n")
        now = time.time()
        t = {"id": "h", "title": "Beat", "state": "running", "session_id": "sid-1",
             "started": now - 1800, "thread_id": 5}
        self.sofia.state["tickets"]["h"] = t
        self.sofia.heartbeat(t)
        self.assertIn("30 min in progress", self.fake.sent()[-1]["text"])
        self.assertIn("Coordinator: Building OLV and CTV.", self.fake.sent()[-1]["text"])
        self.assertTrue(self.fake.sent()[-1]["disable_notification"])
        count = len(self.fake.sent())
        self.sofia.heartbeat(t)                      # too soon: nothing new
        self.assertEqual(len(self.fake.sent()), count)
        os.utime(log, (now - 1500, now - 1500))      # 25 minutes of silence
        t["checked_at"] = 0
        self.sofia.heartbeat(t)
        self.assertIn("silent for 25 min", self.fake.sent()[-1]["text"])
        t["checked_at"] = 0
        self.sofia.heartbeat(t)                      # warned once only
        self.assertEqual(len(self.fake.sent()), count + 1)
        os.utime(log, None)
        t["checked_at"] = 0
        self.sofia.heartbeat(t)
        self.assertIn("working again", self.fake.sent()[-1]["text"])
        # the agents at work are named, the finished ones counted
        sub = os.path.join(cc, "projects", "p", "sid-1", "subagents")
        os.makedirs(sub)
        for name, kind, what, fin in (("a1", "banner-kit:banner-kit-researcher", "Brand kit", True),
                                      ("a2", "banner-kit:banner-unit-builder", "OLV builder", True),
                                      ("a3", "banner-kit:banner-unit-builder", "CTV builder", True),
                                      ("a4", "banner-kit:banner-qa-reviewer", "QA round 1", False)):
            json.dump(dict({"agentType": kind, "description": what}, **({"finished": True} if fin else {})),
                      open(os.path.join(sub, name + ".meta.json"), "w"))
            open(os.path.join(sub, name + ".jsonl"), "w").close()
        t["checked_at"] = t["progress_at"] = 0
        self.sofia.heartbeat(t)
        text = self.fake.sent()[-1]["text"]
        self.assertIn("Now: QA review — QA round 1", text)
        self.assertIn("Done: brand research, unit builder ×2", text)
        del os.environ["CLAUDE_CONFIG_DIR"]

    test_full_cycle = test_broken_setup_pauses_queue = test_group_without_topics_uses_replies = None


if __name__ == "__main__":
    unittest.main()


class ShowcaseTest(unittest.TestCase):
    """The client's comments per unit from the showcase API (LinkedIn - Klever, 2026-11-24)."""

    def test_revisions_per_unit(self):
        from sofia import showcase
        deck = {"demo_url": "https://flow.sofiapulse.com/demo/x/campaign/1", "title": "LinkedIn",
                "sections": [{"label": "Display 300×250", "variants": [{"flow_mockup_id": "a"}, {"flow_mockup_id": "b"}]},
                             {"label": "Display 970×250", "variants": [{"flow_mockup_id": "c"}]}]}
        fb = [
            {"section_index": 0, "variant_index": 0, "reaction": "needs_changes", "comment": "old", "created_at": "2026-11-20T22:16", "resolved_at": "x"},
            {"section_index": 0, "variant_index": 0, "reaction": "needs_changes", "comment": "new headline", "created_at": "2026-11-24T15:52:49"},
            {"section_index": 0, "variant_index": 1, "reaction": "needs_changes", "comment": "was", "created_at": "2026-11-20T22:17"},
            {"section_index": 0, "variant_index": 1, "reaction": "approve", "comment": None, "created_at": "2026-11-24T15:54"},
            {"section_index": 1, "variant_index": 0, "reaction": "needs_changes", "comment": "round 1", "created_at": "2026-11-20T22:34"},
            {"section_index": 1, "variant_index": 0, "reaction": "needs_changes", "comment": "economy", "created_at": "2026-11-24T15:55"},
        ]
        opener = FakeOpener({"/slug-1": deck, "/slug-1/feedback": fb})
        r = showcase.report("https://mrm.sofiapulse.com/p/slug-1", "2026-11-24T15:52", opener)
        self.assertEqual(r["demo_url"], "https://flow.sofiapulse.com/demo/x/campaign/1")
        self.assertEqual(r["showcase"], "https://mrm.sofiapulse.com/p/slug-1")
        u = {x["unit"]: x for x in r["units"]}
        self.assertEqual(list(u), ["Display 300×250 #1", "Display 300×250 #2", "Display 970×250"])
        self.assertEqual([c["comment"] for c in u["Display 300×250 #1"]["todo"]], ["new headline"])  # resolved one skipped
        self.assertEqual(u["Display 300×250 #2"]["todo"], [])                                        # approved last
        self.assertEqual([(c["comment"], c["round"]) for c in u["Display 970×250"]["todo"]],
                         [("round 1", "earlier"), ("economy", "this")])


class FakeOpener:
    def __init__(self, pages):
        self.pages = pages

    def __call__(self, req, timeout=None):
        import io
        path = req.full_url.split("/public", 1)[1]
        return _Resp(json.dumps(self.pages[path]).encode())


class _Resp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

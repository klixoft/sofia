"""The MRM Lobby's campaign chat (sofia.lobby): a message in Redis -> the writer's MRM token from MRM -> a Claude
Code run with that token only -> the answer in the chat's feed. Fake Upstash, fake MRM, fake Claude Code."""
import http.server, json, os, stat, sys, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

SECRET = "s3cret"
UID, OTHER = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
TICKET = "33333333-3333-4333-8333-333333333333"


class FakeRedis:
    """The few Upstash commands the lobby uses, in memory."""
    def __init__(self):
        self.kv, self.lists = {}, {}

    def pipeline(self, *commands):
        out = []
        for c in commands:
            op, args = c[0], [str(x) for x in c[1:]]
            if op == "SET":
                self.kv[args[0]] = args[1]; out.append("OK")
            elif op == "GET":
                out.append(self.kv.get(args[0]))
            elif op == "RPUSH":
                self.lists.setdefault(args[0], []).extend(args[1:]); out.append(len(self.lists[args[0]]))
            elif op == "LTRIM":
                out.append("OK")
            elif op == "LPOP":
                lst = self.lists.get(args[0], []); n = int(args[1]) if len(args) > 1 else 1
                taken, self.lists[args[0]] = lst[:n], lst[n:]
                out.append(taken or None)
            else:
                raise AssertionError(op)
        return out

    def feed(self, ticket=TICKET, uid=UID):
        return [json.loads(x) for x in self.lists.get("sofia:lobby:feed:%s:%s" % (ticket, uid), [])]


class Grants(http.server.BaseHTTPRequestHandler):
    """MRM's /api/sofia/lobby-grant: one token per message id, once, for the right secret."""
    given = {}
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/api/sofia/lobby-grant" or self.headers.get("Authorization") != "Bearer " + SECRET:
            return self.reply(404, {})
        g = self.given.pop(body["id"], None)
        if g is None:
            return self.reply(410, {})
        self.reply(200, g)
    def reply(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(raw))); self.end_headers()
        self.wfile.write(raw)
    def log_message(self, *a):
        pass


class LobbyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["SOFIA_HOME"] = os.path.join(self.tmp, "home")
        os.environ["FAKE_CLAUDE_LOG"] = self.log = os.path.join(self.tmp, "claude.log")
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Grants)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        from sofia import config, lobby
        self.cfg = dict(config.DEFAULTS, workspace=self.tmp, claude_bin=os.path.join(HERE, "fake_claude.py"),
                        relay_url="x", relay_token="x", lobby_secret=SECRET,
                        lobby_api="http://127.0.0.1:%d" % self.server.server_port)
        self.redis = FakeRedis()
        self.lobby = lobby.Lobby(self.cfg, redis=self.redis)

    def tearDown(self):
        self.server.shutdown()

    def send(self, text, aid, uid=UID, token="mcp_at_PERSON", grant_uid=None):
        Grants.given[aid] = {"token": token, "ticket": TICKET, "user": {"id": grant_uid or uid, "name": "Dana Staff",
                                                                         "email": "dana@sofiapulse.com"}}
        self.redis.pipeline(["RPUSH", "sofia:lobby:actions", json.dumps({
            "id": aid, "ticket": TICKET, "org": "o", "user_id": uid, "by": "dana@sofiapulse.com", "name": "Dana Staff",
            "title": "tesla · Dec 2026", "text": text, "links": {"showcase": "https://mrm.sofiapulse.com/p/x"}})])

    def wait_for(self, n, uid=UID):
        end = time.time() + 15
        while time.time() < end:
            if len([m for m in self.redis.feed(uid=uid) if m.get("kind") != "status"]) >= n and not self.lobby.busy:
                return self.redis.feed(uid=uid)
            time.sleep(0.05)
        self.fail("no answer: %r" % self.redis.feed(uid=uid))

    def runs(self):
        with open(self.log) as f:
            return [json.loads(l) for l in f if l.strip()]

    def test_answers_with_the_writers_own_token_and_resumes(self):
        self.send("Make the headline shorter", "a1")
        self.lobby.tick()
        feed = self.wait_for(1)
        self.assertEqual(feed[0]["kind"], "status")
        self.assertIn("Lobby answer with Bearer mcp_at_PERSON to: Make the headline shorter", feed[-1]["text"])
        self.assertIsNotNone(self.redis.kv.get("sofia:lobby:seen"))
        calls = [r for r in self.runs() if "args" in r]
        args = calls[-1]["args"]
        # the studio's own MRM connector is off, and no shell / file writing for a message from the web
        i = args.index("--disallowedTools")
        self.assertEqual(args[i + 1:i + 6], ["mcp__claude_ai_MRM", "Bash", "Write", "Edit", "NotebookEdit"])
        self.assertIn("--session-id", args)
        self.assertIn('campaign "tesla · Dec 2026" (MRM ticket %s)' % TICKET, args[args.index("-p") + 1])
        self.assertIn("Showcase: https://mrm.sofiapulse.com/p/x", args[args.index("-p") + 1])
        # the token is on disk only while the run goes
        mcp = args[args.index("--mcp-config") + 1]
        self.assertFalse(os.path.exists(mcp))
        # the next message goes on in the same session, with that message's own token
        self.send("Thanks", "a2", token="mcp_at_SECOND")
        self.lobby.tick()
        feed = self.wait_for(2)
        self.assertIn("Bearer mcp_at_SECOND to: Thanks", feed[-1]["text"])
        args2 = [r for r in self.runs() if "args" in r][-1]["args"]
        self.assertEqual(args2[args2.index("--resume") + 1], args[args.index("--session-id") + 1])

    def test_each_person_has_their_own_chat_and_session(self):
        self.send("mine", "b1")
        self.send("theirs", "b2", uid=OTHER, token="mcp_at_OTHER")
        self.lobby.tick()
        self.wait_for(1); self.wait_for(1, uid=OTHER)
        self.assertIn("mcp_at_PERSON to: mine", self.redis.feed()[-1]["text"])
        self.assertIn("mcp_at_OTHER to: theirs", self.redis.feed(uid=OTHER)[-1]["text"])
        sids = {r["args"][r["args"].index("--session-id") + 1] for r in self.runs() if "args" in r}
        self.assertEqual(len(sids), 2)

    def test_no_grant_no_run(self):
        self.redis.pipeline(["RPUSH", "sofia:lobby:actions", json.dumps({
            "id": "nogrant", "ticket": TICKET, "user_id": UID, "text": "hi"})])
        self.lobby.tick()
        feed = self.wait_for(1)
        self.assertEqual(feed[-1]["kind"], "error")
        self.assertIn("expired", feed[-1]["text"])
        self.assertFalse(os.path.exists(self.log))

    def test_grant_for_someone_else_is_refused(self):
        self.send("hi", "c1", grant_uid=OTHER)
        self.lobby.tick()
        feed = self.wait_for(1)
        self.assertIn("someone else", feed[-1]["text"])
        self.assertFalse(os.path.exists(self.log))

    def test_wrong_secret(self):
        self.cfg["lobby_secret"] = "wrong"
        self.send("hi", "d1")
        self.lobby.tick()
        feed = self.wait_for(1)
        self.assertIn("MRM said 404", feed[-1]["text"])

    def test_mrm_refusal_is_said(self):
        self.send("FAILS please", "e1")
        self.lobby.tick()
        feed = self.wait_for(1)
        self.assertEqual(feed[-1]["kind"], "error")
        self.assertIn("not_permitted", feed[-1]["text"])


if __name__ == "__main__":
    unittest.main()

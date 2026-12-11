"""The Lobby's campaign chat (MRM, staff test, 2026-12-11): a Sofia staff member writes on a campaign in the
client Lobby, and a Claude Code session on this computer answers, acting in MRM as THAT person.

MRM and Sofia never talk directly through Redis about anything secret. The keys (the MRM side is taskflow's
app/services/sofia_lobby.py):

  MRM   -> Redis  sofia:lobby:actions                  a message: {id, ticket, org, user_id, by, name, title, text, links}
                  sofia:lobby:feed:<ticket>:<user_id>  MRM adds the person's own line at once
                  sofia:lobby:viewer                   someone has a chat open: check every 2 s, else every 10 s
  Sofia -> Redis  sofia:lobby:feed:<ticket>:<user_id>  her replies and "working on it" lines
                  sofia:lobby:seen                     her heartbeat (MRM shows her offline after ~1 min)
  Sofia -> MRM    POST <lobby_api>/api/sofia/lobby-grant {id}, with `lobby_secret`: that person's 1-hour MRM
                  token, used for this run only. The token never passes through Redis.

One Claude Code session per campaign and person, resumed for each message. Its MRM tools come from a per-run MCP
config holding that person's token (deleted after the run); the studio's own MRM connector (`mrm_server`) is
switched off in it, so MRM checks every call against the person's own permissions. A message from the web
gets no shell and no file-writing tools. Standard library only.
"""
import json
import os
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid

from . import config, runner

ACTIONS = "sofia:lobby:actions"
SEEN = "sofia:lobby:seen"
VIEWER = "sofia:lobby:viewer"
FAST, SLOW = 2, 10
HEARTBEAT = 20
FEED_KEEP = 200
NO_TOOLS = ["Bash", "Write", "Edit", "NotebookEdit"]

PROTOCOL = """You are Sofia, the SofiaPulse studio's assistant, answering a Sofia staff member in the campaign chat of
the client Lobby (MRM). Each message names the campaign (its MRM ticket id) and who is writing.

- MRM: use ONLY the tools of the `mrm` MCP server. They act as the person writing, with their own MRM permissions;
  if MRM refuses something, say so plainly: it is their permission, not a fault to work around.
- Creative changes: use the Flow tools on this campaign's Flow campaign (its links are in the message), the same
  campaign, never a new one unless they ask.
- You have no shell and cannot write files on this computer.
- Answer in English, short and plain (no markdown tables). Say what you did, and give the link when there is one."""


def configured(cfg):
    return bool(cfg.get("relay_url") and cfg.get("relay_token") and cfg.get("lobby_secret") and cfg.get("lobby_api"))


def log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "lobby:", *parts, flush=True)


def feed_key(ticket, user_id):
    return "sofia:lobby:feed:%s:%s" % (ticket, user_id)


def folder(*parts):
    return config.path("lobby", *parts)


class Lobby:
    def __init__(self, cfg, redis=None):
        from .relay import Redis
        self.cfg = cfg
        self.redis = redis or Redis(cfg["relay_url"], cfg["relay_token"])
        self.lock = threading.Lock()
        self.busy = {}        # chat key -> list of actions waiting while a run is going
        self.last_beat = 0
        self.fast_until = 0

    # ---------- the loop ----------

    def tick(self):
        now = time.time()
        actions, viewer = self.redis.pipeline(["LPOP", ACTIONS, "10"], ["GET", VIEWER])
        if now - self.last_beat > HEARTBEAT or actions:
            self.redis.pipeline(["SET", SEEN, "%.3f" % now])
            self.last_beat = now
        try:
            if viewer and now - float(viewer) < 90:
                self.fast_until = now + 90
        except ValueError:
            pass
        if isinstance(actions, str):
            actions = [actions]
        for raw in actions or []:
            try:
                a = json.loads(raw)
                if isinstance(a, str):
                    a = json.loads(a)
                self.submit(a)
            except Exception:
                log("bad action:", str(raw)[:200], traceback.format_exc())
        return bool(actions)

    def run(self):
        log("Lobby chat on (%s)" % self.cfg["lobby_api"])
        failing = False
        while True:
            try:
                self.tick()
                if failing:
                    log("connection back")
                failing = False
            except Exception as e:
                if not failing:
                    log("check failed (will keep trying):", repr(e)[:300])
                failing = True
            time.sleep(FAST if time.time() < self.fast_until else SLOW)

    # ---------- one chat ----------

    def submit(self, a):
        """Run the message now, or after the run this chat already has going (then together with any others)."""
        if not (a.get("id") and a.get("ticket") and a.get("user_id")):
            return
        key = "%s:%s" % (a["ticket"], a["user_id"])
        with self.lock:
            if key in self.busy:
                self.busy[key].append(a)
                return
            self.busy[key] = []
        threading.Thread(target=self.work, args=(key, [a]), name="sofia-lobby", daemon=True).start()

    def work(self, key, batch):
        while batch:
            try:
                self.answer(batch)
            except Exception:
                log("run failed:", traceback.format_exc())
                self.say(batch[-1], "Something went wrong on Sofia's computer. Try again in a minute.", kind="error")
            with self.lock:
                batch = self.busy.get(key) or []
                if batch:
                    self.busy[key] = []
                else:
                    self.busy.pop(key, None)

    def say(self, a, text, kind="sofia"):
        line = {"id": str(uuid.uuid4()), "from": "sofia", "kind": kind, "text": text, "time": time.time()}
        k = feed_key(a["ticket"], a["user_id"])
        self.redis.pipeline(["RPUSH", k, json.dumps(line, ensure_ascii=False)], ["LTRIM", k, str(-FEED_KEEP), "-1"])

    def grant(self, a):
        """That person's MRM token for this message, from MRM itself (one use per message)."""
        req = urllib.request.Request(
            self.cfg["lobby_api"].rstrip("/") + "/api/sofia/lobby-grant",
            data=json.dumps({"id": a["id"]}).encode("utf-8"), method="POST",
            headers={"Authorization": "Bearer " + self.cfg["lobby_secret"], "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))

    def answer(self, batch):
        last = batch[-1]
        self.say(last, "On it…", kind="status")
        try:
            g = self.grant(last)
        except urllib.error.HTTPError as e:
            log("grant refused:", e.code)
            return self.say(last, "I couldn't get your MRM access for this message (%s). Send it again from the "
                                  "Lobby." % ("it expired" if e.code == 410 else "MRM said %d" % e.code), kind="error")
        if str(g.get("user", {}).get("id")) != str(last["user_id"]) or str(g.get("ticket")) != str(last["ticket"]):
            return self.say(last, "MRM gave access for someone else, so I stopped.", kind="error")
        base = folder("%s-%s" % (last["ticket"], last["user_id"]))
        os.makedirs(base, exist_ok=True)
        mcp = os.path.join(base, "mcp.json")
        config.write_json(mcp, {"mcpServers": {"mrm": {
            "type": "http", "url": self.cfg["lobby_api"].rstrip("/") + "/mcp",
            "headers": {"Authorization": "Bearer " + g["token"]}}}}, private=True)
        sessions = config.read_json(folder("sessions.json"), {})
        key = "%s:%s" % (last["ticket"], last["user_id"])
        sid, resume = sessions.get(key), True
        if not sid:
            sid, resume = str(uuid.uuid4()), False
        out = os.path.join(base, "run-%d.json" % (time.time() * 1000))
        try:
            proc = runner.start(self.cmd(batch, g["user"], mcp, sid, resume), self.cfg["workspace"], out)
            try:
                proc.wait(timeout=60 * int(self.cfg.get("lobby_timeout_minutes") or 30))
            except Exception:
                runner.kill_tree(proc.pid)
                return self.say(last, "That took too long, so I stopped. Ask again, a smaller step at a time.",
                                kind="error")
        finally:
            try:
                os.remove(mcp)   # the token lives on disk only while its run is going
            except OSError:
                pass
        res = runner.read_result(out) or {}
        if not resume and not res.get("is_error"):
            sessions[key] = sid
            config.write_json(folder("sessions.json"), sessions)
        text = (res.get("result") or "").strip()
        if res.get("is_error") or not text:
            log("run error:", text[:300])
            if resume and "No conversation found" in text:   # the session is gone: the next message starts afresh
                sessions.pop(key, None)
                config.write_json(folder("sessions.json"), sessions)
            return self.say(last, "I couldn't finish that: %s" % (text[:300] or "no answer from Claude Code"),
                            kind="error")
        self.say(last, text)

    def cmd(self, batch, user, mcp, sid, resume):
        last = batch[-1]
        links = last.get("links") or {}
        where = "".join("\n%s: %s" % (k.capitalize(), v) for k, v in links.items() if v)
        said = "\n\n".join(a.get("text") or "" for a in batch)
        prompt = ("From %s (%s), Sofia staff, in the Lobby chat of the campaign \"%s\" (MRM ticket %s).%s\n\n%s"
                  % (user.get("name") or last.get("name") or "a staff member", user.get("email") or last.get("by"),
                     last.get("title") or "", last["ticket"], where, said))
        cmd = [self.cfg["claude_bin"], "-p", prompt, "--output-format", "json",
               "--permission-mode", self.cfg["permission_mode"], "--permission-prompts", "none",
               "--mcp-config", mcp,
               "--disallowedTools", "mcp__%s" % self.cfg["mrm_server"], *NO_TOOLS,
               "--append-system-prompt", PROTOCOL]
        cmd += ["--resume", sid] if resume else ["--session-id", sid, "--name", "Lobby · %s" % (last.get("title") or last["ticket"])]
        if self.cfg.get("build_model"):
            cmd += ["--model", self.cfg["build_model"]]
        return cmd


def start(cfg):
    if not configured(cfg):
        return None
    lobby = Lobby(cfg)
    threading.Thread(target=lobby.run, name="sofia-lobby-loop", daemon=True).start()
    return lobby

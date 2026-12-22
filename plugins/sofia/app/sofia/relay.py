"""Sofia's web panel on Vercel (the user 2026-12-08: reach Sofia from anywhere, with the team).

The panel (repo folder panel/, deployed on Vercel) and Sofia never talk directly: they share one Upstash Redis.
Sofia only connects OUT, so nothing on this computer is opened to the internet.

  Sofia -> Redis   sofia:state     the same snapshot the local panel shows (web.snapshot, without the feed)
                   sofia:messages  the last messages of every feed (Sofia's and the team's)
                   sofia:seen      when Sofia last synced (the panel shows her as offline after ~1 min)
  panel -> Redis   sofia:actions   a list of what the team pressed or wrote: command / press / send
  MRM   -> Redis   sofia:actions   also: ring (the doorbell: new or changed work, check MRM now), and send with
                                   "client": true (a War Room client wrote on their own card)
                   sofia:viewer    when someone last had the panel open (Sofia syncs every 2 s then, else 10 s)
  Sofia -> Redis   sofia:ans:<id>  Sofia's short note for a pressed button ("Approved", "Queued: 2")

Everything an action carries goes through the same WebChannel calls as the local panel, so the dispatcher
(daemon.Sofia) cannot tell the two apart. Standard library only.
"""
import hashlib
import json
import os
import re
import threading
import time
import traceback
import urllib.request
from urllib.parse import urlparse

from . import config

FAST, SLOW = 2, 10           # seconds between syncs: someone has the panel open / nobody does
VIEWER_SECONDS = 90
HEARTBEAT = 25               # sofia:seen is written at least this often
MESSAGES = 600               # messages kept in sofia:messages
MAX_FILE = 60 * 1024 * 1024
COMMAND = re.compile(r"^/[a-z]+( [\w.-]+)?$")


def log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "relay:", *parts, flush=True)


class Redis:
    """The few Upstash REST calls the relay needs."""

    def __init__(self, url, token):
        self.url, self.token = url.rstrip("/"), token

    def pipeline(self, *commands):
        body = json.dumps([[str(x) for x in c] for c in commands]).encode("utf-8")
        req = urllib.request.Request(self.url + "/pipeline", data=body, method="POST", headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            answers = json.loads(r.read().decode("utf-8"))
        for a in answers:
            if a.get("error"):
                raise RuntimeError(a["error"])
        return [a.get("result") for a in answers]


def configured(cfg):
    return bool(cfg.get("relay_url") and cfg.get("relay_token"))


class Relay:
    def __init__(self, chan, cfg):
        self.chan = chan
        self.redis = Redis(cfg["relay_url"], cfg["relay_token"])
        self.last_state = self.last_messages = None
        self.last_beat = 0
        self.fast_until = 0

    # ---------- Sofia -> panel ----------

    def push(self):
        from . import web
        snap = web.snapshot(self.chan, None)
        snap.pop("feed", None)
        snap["topics"] = dict(self.chan.topics)
        with self.chan.cond:
            messages = [dict(m) for m in self.chan.messages[-MESSAGES:]]
        state_json = json.dumps(snap, ensure_ascii=False)
        messages_json = json.dumps(messages, ensure_ascii=False)
        # `now` and the running minutes change every call: compare without them
        key = hashlib.sha1(json.dumps({k: v for k, v in snap.items() if k != "now"}, sort_keys=True,
                                      ensure_ascii=False).encode("utf-8")).hexdigest()
        commands = []
        if key != self.last_state:
            commands.append(["SET", "sofia:state", state_json])
        if messages_json != self.last_messages:
            commands.append(["SET", "sofia:messages", messages_json])
        now = time.time()
        if commands or now - self.last_beat > HEARTBEAT:
            commands.append(["SET", "sofia:seen", "%.3f" % now])
            self.redis.pipeline(*commands)
            self.last_state, self.last_messages, self.last_beat = key, messages_json, now

    # ---------- panel -> Sofia ----------

    def pull(self):
        actions, viewer = self.redis.pipeline(["LPOP", "sofia:actions", "20"], ["GET", "sofia:viewer"])
        try:
            if viewer and time.time() - float(viewer) < VIEWER_SECONDS:
                self.fast_until = time.time() + VIEWER_SECONDS
        except ValueError:
            pass
        if isinstance(actions, str):
            actions = [actions]
        for raw in actions or []:
            try:
                action = json.loads(raw)
                if isinstance(action, str):   # the client library may encode an already-encoded string again
                    action = json.loads(action)
                self.handle(action)
            except Exception:
                log("action failed:", raw[:300], traceback.format_exc())
        return bool(actions)

    def handle(self, a):
        kind, by = a.get("kind"), str(a.get("by") or "")[:120]
        ticket, thread = a.get("ticket"), a.get("thread")
        log(kind, "by", by or "?", (a.get("cmd") or a.get("data") or "")[:80])
        client = bool(a.get("client"))
        if client and kind != "send":   # a client only writes: never a command, never a button
            return log("refused: a client's", kind, "for", ticket)
        if kind == "ring":
            self.chan.ring(a)
        elif kind == "command":
            cmd = str(a.get("cmd") or "")
            if COMMAND.match(cmd):
                self.chan.write(cmd, ticket, thread, by=by)
        elif kind == "press":
            # a button waits up to 8 s for Sofia's note: in its own thread, so the sync goes on meanwhile
            threading.Thread(target=self.press, args=(a,), daemon=True).start()
        elif kind == "send" and client:
            # a client's words: only text (no files yet), only on a named card; Sofia decides what happens to it
            text = str(a.get("text") or "")[:4000]
            if text.strip() and ticket:
                self.chan.write(text, ticket, thread, by=by, client={"by": by, "org": str(a.get("org") or "")[:120]})
        elif kind == "send":
            text = str(a.get("text") or "")
            attachment = self.fetch(a["file"]) if a.get("file") else None
            if text.strip() or attachment:
                self.chan.write(text, ticket, thread, attachment, by=by)

    def press(self, a):
        try:
            note = self.chan.press(str(a.get("data") or ""), a.get("message_id"), by=str(a.get("by") or "")[:120])
            if a.get("id"):
                self.redis.pipeline(["SET", "sofia:ans:" + str(a["id"]), note or "Done", "EX", "300"])
        except Exception:
            log("press failed:", traceback.format_exc())

    def fetch(self, f):
        """A file the team attached: the panel put it into Vercel Blob; save it where the local panel would."""
        url = str(f.get("url") or "")
        host = urlparse(url).hostname or ""
        if not (url.startswith("https://") and host.endswith(".blob.vercel-storage.com")):
            raise ValueError("not a Vercel Blob address: %r" % url)
        name = os.path.basename(str(f.get("name") or "file")) or "file"
        folder = config.path("runs", "_web")
        os.makedirs(folder, exist_ok=True)
        saved = os.path.join(folder, "%d-%s" % (time.time() * 1000, name))
        with urllib.request.urlopen(url, timeout=120) as r, open(saved, "wb") as out:
            data = r.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                raise ValueError("file too large")
            out.write(data)
        return saved, name

    # ---------- the loop ----------

    def run(self):
        log("syncing with the Vercel panel")
        failing = False
        while True:
            try:
                self.push()
                busy = self.pull()
                if busy:
                    self.push()   # her answer to what was just pressed shows at once
                if failing:
                    log("connection back")
                failing = False
            except Exception as e:
                if not failing:
                    log("sync failed (will keep trying):", repr(e)[:300])
                failing = True
            time.sleep(FAST if time.time() < self.fast_until else SLOW)


def start(chan, cfg):
    if not configured(cfg):
        return None
    relay = Relay(chan, cfg)
    threading.Thread(target=relay.run, name="sofia-relay", daemon=True).start()
    return relay


def read_env(path):
    """KEY=value lines of a .env file (`vercel env pull`), quotes stripped."""
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def credentials(env):
    """The Upstash REST address and token, under whichever names the Vercel integration gave them."""
    url = env.get("KV_REST_API_URL") or env.get("UPSTASH_REDIS_REST_URL")
    token = env.get("KV_REST_API_TOKEN") or env.get("UPSTASH_REDIS_REST_TOKEN")
    return url, token

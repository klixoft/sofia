"""Sofia's web panel: the Telegram bot's controls and conversation as a page on this computer.

WebChannel speaks the Telegram client's language (send, create_topic, get_updates, ...), so the dispatcher
(daemon.Sofia) runs unchanged: what Sofia says lands in the panel, what the user presses or writes there
becomes an update for her. The projects list reads ~/.sofia/state.json, the journal `sofia status` reads.
Standard library only; the page is served on 127.0.0.1 (this computer only).
"""
import base64
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import config
from .daemon import MODELS, RESTARTABLE, Sofia, claude_default_model

USER_ID = 1            # the panel's only user
KEEP = 2000            # messages kept in web.json
ALIVE_SECONDS = 90     # Sofia asks for updates at least every ~20 s; silence longer than this = she is down
MAX_BODY = 60 * 1024 * 1024


class WebChannel:
    """In-process stand-in for telegram.Telegram."""
    trusted = True     # daemon.Sofia.allowed(): whoever opens the panel on this computer is the user

    def __init__(self, chat_id=None, store=None):
        self.chat_id = chat_id
        self.store = store or config.path("web.json")
        self.cond = threading.Condition()
        data = config.read_json(self.store, {})
        self.messages = data.get("messages") or []
        self.topics = data.get("topics") or {}
        self.next_id = data.get("next_id") or 1
        self.pending, self.answers = [], {}
        self.update_id = 0
        self.seen = 0      # when Sofia last asked for updates

    def _new_id(self):
        self.next_id += 1
        return self.next_id - 1

    def _save(self):
        self.messages = self.messages[-KEEP:]
        config.write_json(self.store, {"messages": self.messages, "topics": self.topics, "next_id": self.next_id})
        self.cond.notify_all()

    # ---------- what daemon.Sofia calls (Telegram's interface) ----------

    def send(self, chat_id, text, thread_id=None, reply_to=None, buttons=None, silent=False, keyboard=None):
        with self.cond:
            mid = self._new_id()
            self.messages.append({
                "id": mid, "thread": thread_id, "from": "sofia", "time": time.time(), "silent": bool(silent),
                "text": (text or "").strip() or "(empty)",
                "buttons": [[{"text": t, "callback_data": d}] for t, d in (buttons or [])]})
            self._save()
            return [mid]

    def create_topic(self, chat_id, name):
        with self.cond:
            tid = self._new_id()
            self.topics[str(tid)] = name[:128]
            self._save()
            return tid

    def answer_callback(self, callback_id, text=None):
        with self.cond:
            self.answers[callback_id] = text or ""
            self.cond.notify_all()

    def clear_buttons(self, chat_id, message_id):
        self.set_buttons(chat_id, message_id, [])

    def set_buttons(self, chat_id, message_id, rows):
        with self.cond:
            for m in self.messages:
                if m["id"] == message_id:
                    m["buttons"] = rows
                    self._save()
                    return

    def delete(self, chat_id, message_id):
        with self.cond:
            left = [m for m in self.messages if m["id"] != message_id]
            if len(left) == len(self.messages):
                return False
            self.messages = left
            self._save()
            return True

    def set_commands(self, commands):
        pass

    def call(self, method, **params):
        if method == "getChat":
            return {"id": self.chat_id, "is_forum": True}
        return {}

    def download(self, file_id, dest):
        """file_id is the path the panel saved the upload to."""
        with open(file_id, "rb") as src, open(dest, "wb") as out:
            out.write(src.read())
        return dest

    def get_updates(self, offset, timeout=20):
        with self.cond:
            self.seen = time.time()
            if not self.pending and timeout:
                # at most 5 s: between updates Sofia also watches her sessions and the queue, and the panel
                # shows that at once (Telegram's long poll waits 20 s, the panel has no reason to)
                self.cond.wait(min(timeout, 5))
            self.seen = time.time()
            out, self.pending = self.pending, []
            return out

    # ---------- what the page does ----------

    def _push(self, update):
        with self.cond:
            self.update_id += 1
            update["update_id"] = self.update_id
            self.pending.append(update)
            self.cond.notify_all()

    def write(self, text, ticket=None, thread=None, attachment=None, by=None):
        """The user wrote (or pressed a control, text = a /command). Commands are not kept in the feed,
        just as the bot deletes them in Telegram. `by` = who wrote it, from the Vercel panel's sign-in."""
        text = (text or "").strip()
        with self.cond:
            mid = self._new_id()
            if not text.startswith("/"):
                shown = text + ("\n📎 " + attachment[1] if attachment else "")
                self.messages.append({"id": mid, "thread": thread, "ticket": ticket, "from": "user",
                                      "by": by or None, "time": time.time(), "text": shown.strip(),
                                      "buttons": []})
                self._save()
        msg = {"message_id": mid, "chat": {"id": self.chat_id}, "from": {"id": USER_ID, "first_name": "You"},
               "date": int(time.time())}
        if text:
            msg["text" if not attachment else "caption"] = text
        if thread:
            msg["message_thread_id"] = thread
        if ticket:
            msg["sofia_ticket"] = ticket
        if attachment:
            msg["document"] = {"file_id": attachment[0], "file_name": attachment[1]}
        self._push({"message": msg})

    def press(self, data, message_id=None, wait=8):
        """A button: under one of Sofia's messages (message_id) or on a project's card. -> Sofia's note."""
        with self.cond:
            m = next((m for m in self.messages if m["id"] == message_id), None) if message_id else None
            cid = "web-%d" % self._new_id()
        message = {"message_id": message_id, "reply_markup": {"inline_keyboard": m["buttons"]}} if m else {}
        self._push({"callback_query": {"id": cid, "from": {"id": USER_ID}, "data": data, "message": message}})
        end = time.time() + wait
        with self.cond:
            while cid not in self.answers and time.time() < end:
                self.cond.wait(end - time.time())
            return self.answers.pop(cid, None)

    def feed(self, ticket=None, thread=None, limit=150):
        with self.cond:
            if ticket:
                rows = [m for m in self.messages if m.get("ticket") == ticket or (thread and m["thread"] == thread)]
            else:
                rows = [m for m in self.messages if not m["thread"] and not m.get("ticket")]
            return [dict(m) for m in rows[-limit:]]

    def note(self, text):
        """Sofia's own words from outside the dispatcher (the supervisor: she crashed and restarts)."""
        self.send(self.chat_id, text)


# ---------- the projects list ----------

STATES = {   # state -> (label, group)
    "running": ("Building", "work"),
    "question": ("Waiting for your answer", "you"),
    "review": ("Ready for your review", "you"),
    "failed": ("Failed", "you"),
    "rework": ("Revisions queued", "queue"),
    "queued": ("Queued", "queue"),
    "backlog": ("Not taken", "new"),
    "hold": ("Waiting for brief ready", "new"),
    "manual": ("You handle it", "manual"),
    "approved": ("Approved", "done"),
    "closed": ("Closed", "done"),
}
DONE_SHOWN = 30
DONE_DAYS = 21


def ticket_card(t, cfg, state, now):
    label, group = STATES.get(t["state"], (t["state"], "queue"))
    kind, _ = Sofia.kind(t)
    reason = (t.get("reason") or "").lower()
    if reason == "proactive":
        brief = ("proactive", "Proactive")
    elif t.get("brief_ready"):
        brief = ("ready", "Brief ready")
    else:
        brief = ("notready", "Brief not ready")
    board = config.board_of(cfg, t)
    waiting_click = t.get("from_mrm") and t["state"] != "running"
    if waiting_click:
        label = "Rework: waiting for you" if (cfg.get("mode") == "manual" or state["paused"]) else "Rework: queued"
        group = "queue" if group == "done" else group
    actions = []
    if t["state"] in ("backlog", "hold"):
        actions.append(("Take it", "take:" + t["id"], "primary", None))
    if waiting_click:
        actions.append(("🔁 Apply revisions", "rw:" + t["id"], "primary", None))
    if t["state"] == "review":
        actions.append(("✅ Approve and hand in to MRM", "ap:" + t["id"], "primary", None))
    if t["state"] not in ("manual", "closed", "backlog", "hold", "approved"):
        actions.append(("✋ I'll handle it", "mn:" + t["id"], "", None))
    if t["state"] in RESTARTABLE:
        actions.append(("Rebuild from scratch", "rs:" + t["id"], "danger",
                        "Rebuild \"%s\" from scratch? Its session and conversation are dropped, the brief is read again." % t["title"]))
    started = t.get("started") or 0
    return {
        "id": t["id"], "title": t["title"], "state": t["state"], "label": label, "group": group,
        "kind": kind, "brief": brief[0], "brief_label": brief[1], "rework": bool(t.get("in_rework")),
        "board": board.get("label") or "", "priority": t.get("priority") or "", "due": t.get("due_date") or "",
        "link": t.get("link") or "", "thread": t.get("thread_id"),
        "minutes": int((now - started) / 60) if t["state"] == "running" and started else None,
        "quiet": int((now - (t.get("last_activity") or started)) / 60) if t["state"] == "running" and started else None,
        "progress": t.get("progress_text") or "", "listed": t.get("listed", True),
        "at": max(t.get("approved_at") or 0, t.get("closed_at") or 0, started, t.get("first_seen") or 0),
        "actions": [{"text": a, "data": d, "style": s, "confirm": c} for a, d, s, c in actions],
    }


def model_name(value):
    if value is None:
        return "Claude Code default (%s)" % claude_default_model()
    return dict(MODELS).get(value, value)


def snapshot(chan, ticket=None):
    cfg, state = config.load_config(), config.load_state()
    now = time.time()
    cards = []
    for t in state["tickets"].values():
        card = ticket_card(t, cfg, state, now)
        if card["group"] == "new" and not card["listed"]:
            continue   # Sofia's list hides tickets MRM no longer gives you
        if card["group"] == "done" and now - card["at"] > DONE_DAYS * 86400:
            continue
        cards.append(card)
    prio = {"urgent": 0, "high": 1, "medium": 2, "low": 3}
    cards.sort(key=lambda c: (prio.get(c["priority"].lower(), 2), c["due"] or "9999", c["title"].lower()))
    done = sorted([c for c in cards if c["group"] == "done"], key=lambda c: -c["at"])[:DONE_SHOWN]
    cards = [c for c in cards if c["group"] != "done"] + done
    paused_by = state.get("paused_by")
    last_poll = state.get("last_poll") or 0
    polling = not state["paused"] or paused_by == "user"
    selected = next((c for c in cards if c["id"] == ticket), None) if ticket else None
    if ticket and not selected and ticket in state["tickets"]:
        selected = ticket_card(state["tickets"][ticket], cfg, state, now)
    return {
        "now": now,
        "alive": now - chan.seen < ALIVE_SECONDS,
        "paused": bool(state["paused"]),
        "paused_by": paused_by,
        "mode": cfg.get("mode") or "auto",
        "model": cfg.get("build_model"),
        "model_label": model_name(cfg.get("build_model")),
        "models": [{"value": v or "default", "label": model_name(v)} for v, _ in MODELS],
        "last_poll": state.get("last_poll_ok") or 0,
        "next_poll": last_poll + cfg["poll_minutes"] * 60 if polling and last_poll else None,
        "poll_error": state.get("poll_error") or "",
        "max_parallel": cfg["max_parallel"],
        "workspace": cfg["workspace"],
        "tickets": cards,
        "selected": selected,
        "feed": chan.feed(ticket, selected and selected["thread"]) if ticket else chan.feed(),
    }


# ---------- the server ----------

LOCAL_HOST = re.compile(r"^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$", re.I)


def handler_for(chan):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Sofia"

        def log_message(self, *args):
            pass

        def reply(self, code, body, kind="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def local(self):
            # another site in the browser must not drive Sofia: only this computer's own address (no DNS
            # rebinding), and every change carries a header a foreign page cannot send without asking
            return bool(LOCAL_HOST.match(self.headers.get("Host") or ""))

        def do_GET(self):
            if not self.local():
                return self.reply(403, {"error": "forbidden"})
            url = urlparse(self.path)
            if url.path in ("/", "/index.html"):
                return self.reply(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/api/state":
                ticket = (parse_qs(url.query).get("ticket") or [None])[0]
                try:
                    return self.reply(200, snapshot(chan, ticket))
                except Exception as e:   # a half-written journal must not break the page
                    return self.reply(500, {"error": repr(e)})
            return self.reply(404, {"error": "not found"})

        def do_POST(self):
            if not self.local() or self.headers.get("X-Sofia") != "1":
                return self.reply(403, {"error": "forbidden"})
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                return self.reply(413, {"error": "too large"})
            try:
                body = json.loads(self.rfile.read(size) or b"{}")
            except ValueError:
                return self.reply(400, {"error": "bad json"})
            path = urlparse(self.path).path
            if path == "/api/command":
                cmd = str(body.get("cmd") or "")
                if not re.match(r"^/[a-z]+( [\w.-]+)?$", cmd):
                    return self.reply(400, {"error": "bad command"})
                chan.write(cmd, body.get("ticket"), body.get("thread"))
                return self.reply(200, {"ok": True})
            if path == "/api/press":
                note = chan.press(str(body.get("data") or ""), body.get("message_id"))
                return self.reply(200, {"ok": True, "note": note})
            if path == "/api/send":
                text = str(body.get("text") or "")
                attachment = None
                upload = body.get("file")
                if upload:
                    name = os.path.basename(str(upload.get("name") or "file")) or "file"
                    folder = config.path("runs", "_web")
                    os.makedirs(folder, exist_ok=True)
                    saved = os.path.join(folder, "%d-%s" % (time.time() * 1000, name))
                    with open(saved, "wb") as f:
                        f.write(base64.b64decode(upload.get("data") or ""))
                    attachment = (saved, name)
                if not text.strip() and not attachment:
                    return self.reply(400, {"error": "empty"})
                chan.write(text, body.get("ticket"), body.get("thread"), attachment)
                return self.reply(200, {"ok": True})
            return self.reply(404, {"error": "not found"})

    return Handler


def serve(chan, port):
    """Start the panel in a background thread. -> the server (raises OSError when the port is taken)."""
    server = ThreadingHTTPServer(("127.0.0.1", port), handler_for(chan))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="sofia-web", daemon=True).start()
    return server


def url(cfg):
    return "http://localhost:%d" % cfg["web_port"]


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sofia</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='14' fill='%236246ea'/%3E%3Ctext x='16' y='22' font-size='17' text-anchor='middle' fill='white' font-family='Georgia,serif'%3ES%3C/text%3E%3C/svg%3E">
<style>
:root{
  --bg:#f5f4f0; --card:#fff; --ink:#1c1b22; --muted:#6c6a75; --line:#e7e4dd; --soft:#f0eee8;
  --accent:#6246ea; --accent-soft:#ece8ff; --ok:#1f9d63; --ok-soft:#e2f5ec; --warn:#b7791f; --warn-soft:#fbf0db;
  --bad:#d14343; --bad-soft:#fbe5e5; --info:#2f6fde; --info-soft:#e4edfc; --shadow:0 1px 2px rgba(20,18,30,.05),0 4px 14px rgba(20,18,30,.05);
}
@media (prefers-color-scheme: dark){:root{
  --bg:#141318; --card:#1d1c23; --ink:#ecebf1; --muted:#9a98a6; --line:#2c2a34; --soft:#25232c;
  --accent:#9b87ff; --accent-soft:#2b2547; --ok:#4cc38a; --ok-soft:#163327; --warn:#e2b04a; --warn-soft:#3a2f17;
  --bad:#f07070; --bad-soft:#3d1d1f; --info:#79a6ff; --info-soft:#1b2a45; --shadow:none;
}}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
button{font:inherit;color:inherit;cursor:pointer}
a{color:var(--accent)}
.wrap{max-width:1380px;margin:0 auto;padding:22px 26px 30px;display:flex;flex-direction:column;gap:16px;min-height:100%}
header{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:12px;margin-right:auto}
.logo{width:40px;height:40px;border-radius:12px;background:var(--accent);color:#fff;display:grid;place-items:center;font:600 22px Georgia,serif;position:relative}
.logo i{position:absolute;right:-3px;bottom:-3px;width:13px;height:13px;border-radius:50%;border:2.5px solid var(--bg);background:var(--ok)}
.logo i.paused{background:var(--warn)} .logo i.down{background:var(--bad)}
.brand h1{font:600 21px/1.1 Georgia,"Times New Roman",serif;margin:0;letter-spacing:.2px}
.brand small{color:var(--muted);font-size:12.5px}
.controls{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.btn{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:8px 13px;display:inline-flex;align-items:center;gap:6px;box-shadow:var(--shadow);transition:transform .06s,background .15s,border-color .15s;white-space:nowrap}
.btn:hover{border-color:var(--accent)} .btn:active{transform:translateY(1px)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn.primary:hover{filter:brightness(1.07)}
.btn.danger{color:var(--bad)} .btn.danger:hover{border-color:var(--bad)}
.btn.small{padding:5px 10px;font-size:12.5px;border-radius:8px;box-shadow:none}
.btn[disabled]{opacity:.5;pointer-events:none}
.seg{display:inline-flex;background:var(--soft);border-radius:11px;padding:3px;gap:2px;border:1px solid var(--line)}
.seg button{border:0;background:transparent;border-radius:8px;padding:6px 11px;color:var(--muted)}
.seg button.on{background:var(--card);color:var(--ink);box-shadow:var(--shadow);font-weight:600}
select{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:10px;padding:7px 10px;box-shadow:var(--shadow)}
.strip{display:flex;gap:10px;flex-wrap:wrap}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:9px 14px;box-shadow:var(--shadow);min-width:120px}
.stat b{display:block;font-size:19px;line-height:1.2}
.stat span{color:var(--muted);font-size:12px}
.stat.wide{flex:1;min-width:260px}
.banner{border-radius:12px;padding:10px 14px;border:1px solid}
.banner.warn{background:var(--warn-soft);border-color:transparent;color:var(--ink)}
.banner.bad{background:var(--bad-soft);border-color:transparent}
main{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(360px,1fr);gap:16px;flex:1;min-height:0}
@media (max-width:980px){main{grid-template-columns:1fr}}
.panel{background:var(--card);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow);overflow:hidden;display:flex;flex-direction:column;min-height:0}
.panel>h2{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin:0;padding:14px 18px 10px;display:flex;align-items:center;gap:8px}
.panel>h2 .grow{flex:1}
.list{overflow:auto;padding:0 10px 12px;max-height:calc(100vh - 250px)}
.group{margin:8px 6px 4px;font-size:12px;font-weight:600;color:var(--muted);display:flex;align-items:center;gap:8px}
.group .n{background:var(--soft);border-radius:20px;padding:0 8px;font-weight:500}
.group button{margin-left:auto}
.card{border:1px solid transparent;border-radius:12px;padding:11px 12px;margin:2px 0;cursor:pointer;display:grid;grid-template-columns:12px 1fr auto;gap:2px 10px;align-items:start}
.card:hover{background:var(--soft)}
.card.sel{background:var(--accent-soft);border-color:color-mix(in srgb,var(--accent) 35%,transparent)}
.dot{width:10px;height:10px;border-radius:50%;margin-top:5px;background:var(--muted)}
.dot.work{background:var(--info);box-shadow:0 0 0 0 var(--info);animation:pulse 1.8s infinite}
.dot.you{background:var(--warn)} .dot.queue{background:var(--accent)} .dot.new{background:transparent;border:2px solid var(--muted)}
.dot.manual{background:var(--muted)} .dot.done{background:var(--ok)} .dot.failed{background:var(--bad)}
@keyframes pulse{0%{box-shadow:0 0 0 0 color-mix(in srgb,var(--info) 50%,transparent)}70%{box-shadow:0 0 0 7px transparent}100%{box-shadow:0 0 0 0 transparent}}
.title{font-weight:600;overflow-wrap:anywhere}
.meta{grid-column:2;display:flex;flex-wrap:wrap;gap:5px 6px;align-items:center;color:var(--muted);font-size:12.5px}
.prog{grid-column:2/4;color:var(--muted);font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.acts{grid-column:2/4;display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.tag{border-radius:6px;padding:1px 7px;font-size:11.5px;font-weight:600;background:var(--soft);color:var(--muted)}
.tag.state-work{background:var(--info-soft);color:var(--info)}
.tag.state-you{background:var(--warn-soft);color:var(--warn)}
.tag.state-failed{background:var(--bad-soft);color:var(--bad)}
.tag.state-queue{background:var(--accent-soft);color:var(--accent)}
.tag.state-done{background:var(--ok-soft);color:var(--ok)}
.tag.proactive{background:var(--ok-soft);color:var(--ok)}
.tag.ready{background:var(--info-soft);color:var(--info)}
.tag.notready{background:var(--warn-soft);color:var(--warn)}
.tag.rework{background:var(--bad-soft);color:var(--bad)}
.flow{font-size:12.5px;text-decoration:none;font-weight:600;white-space:nowrap}
.empty{color:var(--muted);text-align:center;padding:40px 20px}
.feed{flex:1;overflow:auto;padding:4px 16px 12px;display:flex;flex-direction:column;gap:10px;max-height:calc(100vh - 330px);min-height:280px}
.msg{max-width:92%;align-self:flex-start;background:var(--soft);border-radius:14px 14px 14px 4px;padding:9px 12px;white-space:pre-wrap;overflow-wrap:anywhere}
.msg.user{align-self:flex-end;background:var(--accent);color:#fff;border-radius:14px 14px 4px 14px}
.msg.user a{color:#fff}
.msg .when{display:block;font-size:11px;color:var(--muted);margin-top:4px}
.msg.user .when{color:rgba(255,255,255,.75)}
.msg .by{display:block;font-size:11.5px;opacity:.85;margin-bottom:2px}
.msg .mbtns{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;white-space:normal}
.compose{border-top:1px solid var(--line);padding:10px 12px;display:flex;gap:8px;align-items:flex-end}
.compose textarea{flex:1;resize:none;border:1px solid var(--line);border-radius:12px;padding:9px 12px;font:inherit;color:var(--ink);background:var(--bg);min-height:42px;max-height:180px}
.compose textarea:focus{outline:2px solid color-mix(in srgb,var(--accent) 40%,transparent);border-color:var(--accent)}
.file{font-size:12px;color:var(--muted);padding:0 14px 8px;display:none}
.toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%) translateY(20px);background:var(--ink);color:var(--bg);padding:10px 16px;border-radius:12px;opacity:0;transition:.25s;pointer-events:none;max-width:80vw}
.toast.show{opacity:1;transform:translateX(-50%) translateY(0)}
.hint{color:var(--muted);font-size:12px;padding:0 18px 10px}
.back{display:none}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <div class="logo">S<i id="alive"></i></div>
      <div><h1>Sofia</h1><small id="sub">banner project dispatcher · MRM → Claude → Flow</small></div>
    </div>
    <div class="controls">
      <button class="btn" id="pause"></button>
      <div class="seg" title="Auto: Sofia takes new tickets and Rework Needed herself. Manual: she only lists them and starts what you pick.">
        <button data-mode="auto">🤖 Auto</button><button data-mode="manual">✋ Manual</button>
      </div>
      <select id="model" title="Coordinator model: applies from the next run"></select>
      <button class="btn primary" id="check">🔄 Check MRM now</button>
    </div>
  </header>
  <div id="banners"></div>
  <div class="strip" id="strip"></div>
  <main>
    <section class="panel">
      <h2><span class="grow">Projects</span><label style="text-transform:none;letter-spacing:0;font-weight:400"><input type="checkbox" id="showdone"> approved and closed</label></h2>
      <div class="list" id="list"></div>
    </section>
    <section class="panel">
      <h2><button class="btn small back" id="back">← General</button><span class="grow" id="feedtitle">General</span><a class="flow" id="feedlink" target="_blank"></a></h2>
      <div class="hint" id="feedhint"></div>
      <div class="feed" id="feed"></div>
      <div class="file" id="filebox"></div>
      <div class="compose">
        <button class="btn" id="attach" title="Attach a file (PDF, image, document)">📎</button>
        <input type="file" id="fileinput" hidden>
        <textarea id="text" rows="1" placeholder="Message to Sofia…"></textarea>
        <button class="btn primary" id="send">Send</button>
      </div>
    </section>
  </main>
</div>
<div class="toast" id="toast"></div>
<script>
const $ = s => document.querySelector(s);
let S = null, sel = decodeURIComponent(location.hash.slice(1)) || null, file = null, lastFeed = "", lastList = "", busy = false;
const GROUPS = [["work","🔨 Building"],["you","👀 Waiting for you"],["queue","⏳ Queued"],["new","📥 Not taken yet"],["manual","✋ You handle them"],["done","✅ Approved and closed"]];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const linkify = s => esc(s).replace(/https?:\/\/[^\s<]+[^\s<.,;:!?)\]]/g, u => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
const hm = t => t ? new Date(t*1000).toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit"}) : "—";
const when = t => { const d = new Date(t*1000), now = new Date(); return d.toDateString()===now.toDateString() ? hm(t) : d.toLocaleDateString("en-GB",{day:"numeric",month:"short"})+" "+hm(t); };
function toast(t){ if(!t) return; const el=$("#toast"); el.textContent=t; el.classList.add("show"); clearTimeout(el._t); el._t=setTimeout(()=>el.classList.remove("show"),2600); }
async function api(path, body){
  const r = await fetch(path, body ? {method:"POST", headers:{"Content-Type":"application/json","X-Sofia":"1"}, body:JSON.stringify(body)} : {});
  if(!r.ok) throw new Error((await r.json().catch(()=>({}))).error || r.status);
  return r.json();
}
async function command(cmd){ try{ await api("/api/command",{cmd}); soon(); }catch(e){ toast("Failed: "+e.message); } }
async function press(data, message_id, confirmText){
  if(confirmText && !confirm(confirmText)) return;
  try{ const r = await api("/api/press",{data, message_id}); toast(r.note || "Done"); }catch(e){ toast("Failed: "+e.message); }
  soon();
}
function soon(){ setTimeout(load,400); setTimeout(load,1500); }
function select(id){ sel = id; history.replaceState(null,"",id ? "#"+encodeURIComponent(id) : location.pathname); lastFeed=""; load(); }

function render(){
  const s = S;
  const dot = $("#alive"); dot.className = !s.alive ? "down" : s.paused ? "paused" : "";
  const why = {limit:"Claude usage limit reached", user:"by you", sofia:"stopped after a failure"}[s.paused_by] || "";
  const pb = $("#pause");
  pb.innerHTML = s.paused ? "▶️ Resume" : "⏸ Pause";
  pb.title = s.paused ? "Take new tickets again" : "Take no new tickets: Sofia finishes what she started and still applies your revisions";
  pb.onclick = () => command(s.paused ? "/ready" : "/pause");
  document.querySelectorAll(".seg button").forEach(b => { b.classList.toggle("on", b.dataset.mode===s.mode); b.onclick = () => b.dataset.mode!==s.mode && command("/"+b.dataset.mode); });
  const m = $("#model");
  if(document.activeElement !== m){
    m.innerHTML = s.models.map(x => `<option value="${esc(x.value)}">Coordinator: ${esc(x.label)}</option>`).join("");
    m.value = s.model || "default";
  }
  let b = "";
  if(!s.alive) b += `<div class="banner bad">⚠️ Sofia is not responding: the panel is up but the dispatcher is not. Restart it: <code>sofia restart</code></div>`;
  if(s.paused) b += `<div class="banner warn">⏸ Paused (${esc(why)}): no new tickets${s.paused_by==="user" ? "; started work is finished and your revisions are applied" : ""}. Press “Resume” to go on.</div>`;
  if(s.poll_error) b += `<div class="banner bad">MRM did not answer: ${esc(s.poll_error)}</div>`;
  if($("#banners").innerHTML !== b) $("#banners").innerHTML = b;
  const c = g => s.tickets.filter(t => t.group===g).length;
  const running = s.tickets.filter(t=>t.state==="running").length;
  $("#strip").innerHTML = [
    [s.paused ? "⏸ Paused" : "▶ Running", s.mode==="manual" ? "✋ manual mode" : "🤖 auto mode"],
    [running + " / " + s.max_parallel, "building (limit for auto starts)"],
    [c("you"), "waiting for your answer or review"],
    [c("queue"), "queued"],
    [c("new"), "not taken yet"],
  ].map(([v,l]) => `<div class="stat"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("")
   + `<div class="stat wide"><b style="font-size:15px">MRM checked at ${hm(s.last_poll)}</b><span>${s.next_poll ? "next check ≈ "+hm(s.next_poll) : "no scheduled checks while paused"} · folder ${esc(s.workspace)}</span></div>`;

  const showDone = $("#showdone").checked;
  let html = "";
  for(const [g,label] of GROUPS){
    if(g==="done" && !showDone) continue;
    const ts = s.tickets.filter(t => t.group===g);
    if(!ts.length) continue;
    html += `<div class="group">${label} <span class="n">${ts.length}</span>${g==="new" && ts.length>1 ? `<button class="btn small" data-press="takeall">Take all</button>` : ""}</div>`;
    for(const t of ts){
      const st = t.state==="failed" ? "failed" : g;
      const tags = [`<span class="tag state-${st}">${esc(t.label)}</span>`,
        `<span class="tag ${t.brief}">${esc(t.brief_label)}</span>`,
        t.rework ? `<span class="tag rework">Rework Needed</span>` : "",
        t.board ? `<span class="tag">${esc(t.board)}</span>` : "",
        t.priority ? `<span>${esc(t.priority)}</span>` : "",
        t.due ? `<span>due ${esc(t.due)}</span>` : ""].filter(Boolean).join("");
      const prog = t.state==="running" ? `⏳ ${t.minutes} min${t.quiet ? " · quiet "+t.quiet+" min" : ""}${t.progress ? " · "+esc(t.progress.split("\n")[0]) : ""}` : "";
      const acts = t.actions.map((a,i) => `<button class="btn small ${a.style}" data-tid="${esc(t.id)}" data-act="${i}">${esc(a.text)}</button>`).join("");
      html += `<div class="card ${sel===t.id ? "sel" : ""}" data-id="${esc(t.id)}">
        <div class="dot ${st}"></div><div class="title">${esc(t.title)}</div>
        <div>${t.link ? `<a class="flow" href="${esc(t.link)}" target="_blank" rel="noopener">Flow ↗</a>` : ""}</div>
        <div class="meta">${tags}</div>${prog ? `<div class="prog">${prog}</div>` : ""}
        ${acts ? `<div class="acts">${acts}</div>` : ""}</div>`;
    }
  }
  html = html || `<div class="empty">No active projects.<br>Press “Check MRM now” to look for new tickets.</div>`;
  if(html !== lastList){ lastList = html; $("#list").innerHTML = html; }
  $("#list").querySelectorAll(".card").forEach(el => el.onclick = e => { if(e.target.closest("button,a")) return; select(el.dataset.id===sel ? null : el.dataset.id); });
  $("#list").querySelectorAll("[data-act]").forEach(el => el.onclick = () => { const t = s.tickets.find(x=>x.id===el.dataset.tid) || s.selected; const a = t.actions[+el.dataset.act]; press(a.data, null, a.confirm); });
  $("#list").querySelectorAll("[data-press]").forEach(el => el.onclick = () => press(el.dataset.press, null, "Take every ticket that is not taken yet?"));

  const t = s.selected;
  $("#feedtitle").textContent = t ? t.title : "General";
  $("#back").style.display = t ? "inline-flex" : "none";
  const fl = $("#feedlink"); fl.textContent = t && t.link ? "Flow ↗" : ""; fl.href = t && t.link ? t.link : "#";
  $("#feedhint").textContent = t ? `${t.label} · ${t.brief_label}. A message here goes to this ticket's session (revisions, answers, “continue”).`
                                 : "Sofia's messages that are not about one ticket. Pick a project on the left to see its progress.";
  $("#text").placeholder = t ? "Revisions or an answer for “"+t.title+"”…" : "Message to Sofia (she will ask which ticket it is for)…";
  const key = JSON.stringify(s.feed.map(m => [m.id, m.buttons]));
  if(key !== lastFeed){
    const f = $("#feed"), atBottom = f.scrollHeight - f.scrollTop - f.clientHeight < 60 || !lastFeed;
    lastFeed = key;
    f.innerHTML = s.feed.length ? s.feed.map(m => `<div class="msg ${m.from==="user" ? "user" : ""}">${m.by ? `<b class="by">${esc(m.by)}</b>` : ""}${linkify(m.text)}${
      m.buttons && m.buttons.length ? `<div class="mbtns">${m.buttons.flat().map(b => `<button class="btn small" data-mid="${m.id}" data-data="${esc(b.callback_data)}">${esc(b.text)}</button>`).join("")}</div>` : ""
    }<span class="when">${when(m.time)}</span></div>`).join("") : `<div class="empty">Nothing here yet.</div>`;
    f.querySelectorAll("[data-mid]").forEach(el => el.onclick = () => press(el.dataset.data, +el.dataset.mid));
    if(atBottom) f.scrollTop = f.scrollHeight;
  }
}

async function load(){
  if(busy) return; busy = true;
  try{ S = await api("/api/state" + (sel ? "?ticket="+encodeURIComponent(sel) : "")); render(); }
  catch(e){ $("#alive").className="down"; $("#banners").innerHTML = `<div class="banner bad">⚠️ No connection to Sofia (${esc(e.message)}). Is she running? Command: <code>sofia restart</code></div>`; }
  finally{ busy = false; }
}

$("#check").onclick = () => { command("/list"); toast("Checking MRM… the result will appear in General"); };
$("#model").onchange = e => press("md:"+e.target.value);
$("#showdone").onchange = render;
$("#back").onclick = () => select(null);
$("#attach").onclick = () => $("#fileinput").click();
$("#fileinput").onchange = e => { file = e.target.files[0] || null; const fb = $("#filebox"); fb.style.display = file ? "block" : "none"; fb.innerHTML = file ? "📎 "+esc(file.name)+' <a href="#" id="unfile">remove</a>' : ""; if(file) $("#unfile").onclick = ev => { ev.preventDefault(); file=null; $("#fileinput").value=""; fb.style.display="none"; }; };
const ta = $("#text");
ta.oninput = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight,180)+"px"; };
ta.onkeydown = e => { if(e.key==="Enter" && (e.ctrlKey||e.metaKey)){ e.preventDefault(); send(); } };
$("#send").onclick = send;
async function send(){
  const text = ta.value.trim();
  if(!text && !file) return;
  const body = {text, ticket: sel, thread: S && S.selected ? S.selected.thread : null};
  if(text.startsWith("/") && !file){ await command(text.split(/\s+/).slice(0,2).join(" ")); ta.value=""; return; }
  $("#send").disabled = true;
  try{
    if(file){ body.file = {name:file.name, data: await new Promise((ok,no)=>{ const r=new FileReader(); r.onload=()=>ok(r.result.split(",")[1]); r.onerror=no; r.readAsDataURL(file); })}; }
    await api("/api/send", body);
    ta.value=""; ta.oninput(); file=null; $("#fileinput").value=""; $("#filebox").style.display="none"; lastFeed=""; soon();
  }catch(e){ toast("Not sent: "+e.message); }
  finally{ $("#send").disabled = false; }
}
load(); setInterval(load, 3000);
</script>
</body>
</html>
"""

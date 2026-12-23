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

from . import VERSION, config, credits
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

    def write(self, text, ticket=None, thread=None, attachment=None, by=None, client=None):
        """The user wrote (or pressed a control, text = a /command). Commands are not kept in the feed,
        just as the bot deletes them in Telegram. `by` = who wrote it, from the Vercel panel's sign-in.
        client = {"by", "org"}: a client wrote through MRM; never a command, Sofia holds it for the studio."""
        text = (text or "").strip()
        with self.cond:
            mid = self._new_id()
            if client or not text.startswith("/"):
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
        if client:
            msg["sofia_client"] = dict(client)
        if by:
            msg["sofia_by"] = by   # the mode switch is personal for the designers in `also_for`
        self._push({"message": msg})

    def ring(self, a):
        """MRM's doorbell: new or changed work on a ticket. Sofia checks MRM soon (daemon.on_ring)."""
        self._push({"ring": {k: str(a.get(k) or "")[:300] for k in ("ticket", "event", "title", "source")}})

    def press(self, data, message_id=None, wait=8, by=None):
        """A button: under one of Sofia's messages (message_id) or on a project's card. -> Sofia's note."""
        with self.cond:
            m = next((m for m in self.messages if m["id"] == message_id), None) if message_id else None
            cid = "web-%d" % self._new_id()
        message = {"message_id": message_id, "reply_markup": {"inline_keyboard": m["buttons"]}} if m else {}
        self._push({"callback_query": {"id": cid, "from": {"id": USER_ID}, "data": data, "message": message,
                                       "sofia_by": by or None}})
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
        label = "Rework: waiting for you" if (config.mode_of(cfg, t) == "manual" or state["paused"]) else "Rework: queued"
        group = "queue" if group == "done" else group
    actions = []
    if t["state"] in ("backlog", "hold"):
        actions.append(("Take it", "take:" + t["id"], "primary", None))
    if waiting_click:
        actions.append(("🔁 Apply revisions", "rw:" + t["id"], "primary", None))
    if t["state"] == "review":
        actions.append(("✅ Approve and hand in to MRM", "ap:" + t["id"], "primary", None))
    if t.get("client_inbox"):
        actions.append(("✅ Apply client message (%d)" % len(t["client_inbox"]), "ca:" + t["id"], "primary", None))
    if t["state"] not in ("manual", "closed", "approved"):   # also a ticket Sofia has not taken yet
        actions.append(("✋ I'll handle it", "mn:" + t["id"], "", None))
    if t["state"] in RESTARTABLE:
        actions.append(("Rebuild from scratch", "rs:" + t["id"], "danger",
                        "Rebuild \"%s\" from scratch? Its session and conversation are dropped, the brief is read again." % t["title"]))
    started = t.get("started") or 0
    return {
        "id": t["id"], "title": t["title"], "state": t["state"], "label": label, "group": group,
        "kind": kind, "brief": brief[0], "brief_label": brief[1], "rework": bool(t.get("in_rework")),
        "board": board.get("label") or "", "priority": t.get("priority") or "", "due": t.get("due_date") or "",
        "link": t.get("link") or "", "showcase": t.get("showcase") or "", "thread": t.get("thread_id"),
        "minutes": int((now - started) / 60) if t["state"] == "running" and started else None,
        "quiet": int((now - (t.get("last_activity") or started)) / 60) if t["state"] == "running" and started else None,
        "progress": t.get("progress_text") or "", "listed": t.get("listed", True),
        "owner": t.get("owner_email") or my_email(state),
        "at": max(t.get("approved_at") or 0, t.get("closed_at") or 0, started, t.get("first_seen") or 0),
        "created": t.get("created_at") or t.get("first_seen") or 0,
        "actions": [{"text": a, "data": d, "style": s, "confirm": c} for a, d, s, c in actions],
    }


def other_card(t, cfg):
    """Another designer's ticket: the same card with nothing to press."""
    brief = (("proactive", "Proactive") if (t.get("reason") or "").lower() == "proactive" else
             ("ready", "Brief ready") if t.get("brief_ready") else ("notready", "Brief not ready"))
    return {"id": t["id"], "title": t["title"], "state": "view", "view": True, "group": "new",
            "label": "Rework needed" if t.get("rework") else "Assigned", "kind": Sofia.kind(t)[0],
            "brief": brief[0], "brief_label": brief[1], "rework": bool(t.get("rework")),
            "board": config.board_of(cfg, t).get("label") or "", "priority": t.get("priority") or "",
            "due": t.get("due_date") or "", "owner": t["owner_email"], "link": "", "showcase": "", "thread": None,
            "minutes": None, "quiet": None, "progress": "", "listed": True, "at": 0, "actions": []}


def my_email(state):
    """Sofia's own MRM login: whose a ticket is when its record names no owner (taken before owners were kept)."""
    return next((d["email"] for d in state.get("designers") or [] if d["id"] == state.get("me")), "")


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
    # the last 30 worked on, shown by when the ticket was created, the newest on top (the user 2026-12-23)
    done.sort(key=lambda c: -c["created"])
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
        # who has a switch of their own: the Vercel panel shows each of them their own mode as `mode`
        "modes": {e: config.own_mode(cfg, e) or cfg.get("mode") or "auto" for e in sorted(config.also_for(cfg))},
        "model": cfg.get("build_model"),
        "model_label": model_name(cfg.get("build_model")),
        "models": [{"value": v or "default", "label": model_name(v)} for v, _ in MODELS],
        "last_poll": state.get("last_poll_ok") or 0,
        "next_poll": last_poll + cfg["poll_minutes"] * 60 if polling and last_poll else None,
        "poll_error": state.get("poll_error") or "",
        "max_parallel": cfg["max_parallel"],
        "designers": [{"name": d["name"], "email": d["email"]} for d in state.get("designers") or []],
        "credits": credits.snapshot(cfg, state),
        "workspace": cfg["workspace"],
        "tickets": cards,
        # other designers' tickets, to look at only; apart from hers, so nothing here can take them. None = not asked yet
        "others": [other_card(t, cfg) for t in state["others"] if t["id"] not in {c["id"] for c in cards}]
        if "others" in state else None,
        "version": VERSION,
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
.logo{position:relative;display:block;margin:0;line-height:0;color:var(--ink)}
.logo svg{display:block;height:30px;width:auto}
.logo i{position:absolute;left:17px;top:18px;width:12px;height:12px;border-radius:50%;border:2.5px solid var(--bg);background:var(--ok)}
.logo i.paused{background:var(--warn)} .logo i.down{background:var(--bad)}
.brand small{display:block;margin-top:5px;color:var(--muted);font-size:12.5px}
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
.compose textarea::placeholder{white-space:nowrap;overflow:hidden}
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
      <div>
        <h1 class="logo"><svg viewBox="0 0 267 44" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="SofiaPulse"><path d="M34.0611 27.3736C34.0611 33.0697 28.4462 37.7239 21.9119 37.7239H3.51771C1.21391 37.7239 -0.289233 35.6097 0.743859 33.8062L4.77288 26.7925C3.33672 25.9087 2.14898 24.6933 1.31602 23.255C0.483059 21.8168 0.0308887 20.2006 0 18.5513C0 12.8602 5.61487 8.20605 12.1492 8.20605H30.5434C32.8523 8.20605 34.3503 10.3202 33.3172 12.1187L29.283 19.1325C30.7205 20.0153 31.9095 21.2304 32.7434 22.6688C33.5774 24.1071 34.0301 25.7237 34.0611 27.3736Z" fill-rule="evenodd" clip-rule="evenodd" fill="#824DF1"/><path d="M33.3446 12.1231L29.3103 19.1369C28.7428 18.7664 28.143 18.4446 27.5179 18.175C25.8535 17.4594 24.0543 17.0858 22.2337 17.0778H18.1788C13.4162 17.0778 9.06172 19.4124 6.92322 23.1197L5.09469 26.3009L4.8054 26.8019C3.36788 25.9179 2.17888 24.7018 1.345 23.2627C0.511122 21.8236 0.0583991 20.2063 0.0273438 18.5557C0.0273438 12.8646 5.64221 8.21046 12.1765 8.21046H30.5707C32.859 8.20545 34.3777 10.3196 33.3446 12.1231Z" fill-rule="evenodd" clip-rule="evenodd" fill="#A882F5"/><path d="M29.2823 19.137L28.9982 19.638L27.1645 22.8192C25.0312 26.5265 20.6715 28.8611 15.9141 28.8611H11.885H11.8541C10.0335 28.8525 8.23444 28.4789 6.56981 27.7639C5.94638 27.493 5.34685 27.173 4.77734 26.807L5.06664 26.3061L6.89523 23.1248C9.03374 19.4176 13.3882 17.083 18.1507 17.083H22.2056C24.0262 17.091 25.8255 17.4646 27.4899 18.1802C28.1149 18.4481 28.7146 18.7683 29.2823 19.137Z" fill-rule="evenodd" clip-rule="evenodd" fill="#6945CE"/><path d="M34.0634 27.3782C34.0634 33.0694 28.4536 37.7235 21.9142 37.7235H3.51997C1.21618 37.7235 -0.28697 35.6094 0.746123 33.8058L4.78032 26.7921C5.34982 27.158 5.94935 27.478 6.57278 27.7489C8.23741 28.464 10.0365 28.8375 11.857 28.8461H11.888H15.9171C20.6745 28.8461 25.0341 26.5115 27.1675 22.8043L29.0012 19.6231L29.2853 19.1221C30.7249 20.0063 31.9152 21.2238 32.7493 22.665C33.5833 24.1061 34.0349 25.7258 34.0634 27.3782Z" fill-rule="evenodd" clip-rule="evenodd" fill="#824DF1"/><path d="M54.9752 35.2538C52.9397 35.2622 50.9117 35.0146 48.9419 34.5173C47.3002 34.1516 45.7303 33.5307 44.293 32.6787L46.6278 27.7541C47.9019 28.4534 49.2604 28.9969 50.6724 29.3722C52.1504 29.7943 53.6824 30.0119 55.2231 30.0185C56.8709 30.0185 58.0383 29.8231 58.7253 29.4424C59.0351 29.2972 59.2963 29.0702 59.4791 28.7875C59.6618 28.5048 59.7586 28.1779 59.7584 27.8442C59.7654 27.5812 59.6935 27.3218 59.5514 27.0977C59.4092 26.8735 59.203 26.6943 58.9577 26.5818C58.2963 26.2607 57.5868 26.0425 56.8554 25.9355C55.9876 25.7902 55.0165 25.6399 53.9472 25.4946C52.8774 25.344 51.8169 25.1367 50.7705 24.8734C49.7488 24.6176 48.7646 24.2372 47.8416 23.7412C46.9567 23.2673 46.2158 22.5763 45.6929 21.7373C45.1188 20.7198 44.842 19.5696 44.8922 18.4107C44.874 16.9632 45.358 15.5517 46.2662 14.4029C47.2798 13.1638 48.6255 12.2192 50.1558 11.6726C52.0985 10.9677 54.1618 10.6276 56.2355 10.6706C57.9732 10.6714 59.7054 10.8579 61.401 11.2267C62.9274 11.5267 64.3999 12.0432 65.771 12.7597L63.3484 17.6793C62.2425 17.0531 61.0464 16.5905 59.7997 16.3066C58.6685 16.0487 57.5112 15.9143 56.3492 15.9058C54.7014 15.9058 53.5133 16.1163 52.7799 16.5271C52.4629 16.6694 52.1928 16.894 51.9995 17.1761C51.8062 17.4582 51.6973 17.7867 51.6848 18.1252C51.6798 18.4022 51.7539 18.6751 51.8988 18.9138C52.0438 19.1525 52.2539 19.3477 52.5061 19.4778C53.1746 19.8287 53.9023 20.0611 54.6549 20.1642C55.5382 20.3145 56.5145 20.4598 57.5838 20.6101C58.6476 20.7563 59.7014 20.9637 60.7398 21.2313C61.7522 21.4881 62.7274 21.8668 63.6428 22.3585C64.5277 22.8324 65.2687 23.5234 65.7916 24.3624C66.3644 25.3804 66.6412 26.5302 66.5923 27.6889C66.6084 29.097 66.1251 30.4678 65.2234 31.5715C64.1798 32.7979 62.8122 33.726 61.2667 34.2568C59.2508 34.9623 57.1178 35.3003 54.9752 35.2538Z" fill="currentColor"/><path d="M81.2741 35.2533C78.8634 35.2936 76.481 34.744 74.3472 33.6551C72.8724 32.8485 71.5774 31.766 70.5374 30.4702C69.4973 29.1744 68.7329 27.6913 68.2884 26.1068C67.8439 24.5223 67.7283 22.8679 67.9481 21.2397C68.168 19.6115 68.719 18.0419 69.5692 16.6218C70.7229 14.7779 72.3754 13.2757 74.3472 12.2783C76.4846 11.201 78.8657 10.6586 81.2741 10.7002C83.7059 10.6566 86.1107 11.1988 88.2733 12.2783C90.2535 13.2735 91.9149 14.7756 93.0772 16.6218C94.2555 18.5462 94.8566 20.7514 94.8128 22.9892C94.8584 25.2193 94.257 27.417 93.0772 29.3317C91.9064 31.1723 90.2472 32.6741 88.2733 33.6802C86.1118 34.7621 83.7059 35.3029 81.2741 35.2533ZM81.2741 29.5721C82.4022 29.5957 83.5165 29.3277 84.5025 28.7956C85.4561 28.2549 86.2317 27.4627 86.7392 26.5112C87.328 25.418 87.6196 24.1972 87.5863 22.9642C87.6264 21.7306 87.3344 20.5081 86.7392 19.4172C86.2145 18.4816 85.4332 17.7048 84.4818 17.1729C83.5098 16.6483 82.4121 16.3821 81.2999 16.4014C80.1813 16.3835 79.0773 16.6495 78.0973 17.1729C77.1425 17.7022 76.359 18.4795 75.8349 19.4172C75.2418 20.5089 74.95 21.7308 74.9877 22.9642C74.9569 24.1969 75.2483 25.4171 75.8349 26.5112C76.3474 27.4674 77.1328 28.2605 78.0973 28.7956C79.0667 29.3227 80.163 29.5906 81.2741 29.5721Z" fill="currentColor"/><path d="M95.2695 16.888V11.5625H112.316V16.888H95.2695ZM99.0661 34.9233V10.5255C99.0661 7.80685 99.8892 5.64762 101.535 4.04783C103.181 2.44803 105.528 1.64981 108.576 1.65315C109.576 1.65328 110.574 1.75741 111.551 1.96376C112.425 2.13011 113.26 2.44561 114.02 2.89557L112.145 7.95049C111.737 7.68114 111.289 7.47178 110.818 7.32925C110.315 7.18123 109.793 7.10693 109.268 7.10881C108.829 7.0815 108.39 7.14215 107.977 7.28696C107.563 7.43177 107.185 7.65766 106.866 7.95049C106.305 8.51493 106.022 9.40331 106.019 10.6157V12.83L106.251 15.7608V34.9233H99.0661ZM119.919 7.73005C118.729 7.78216 117.565 7.38535 116.67 6.62288C116.279 6.27115 115.967 5.84486 115.753 5.37073C115.54 4.89659 115.43 4.38482 115.43 3.86748C115.43 3.35014 115.54 2.83837 115.753 2.36423C115.967 1.8901 116.279 1.46381 116.67 1.11208C117.564 0.347762 118.729 -0.0493198 119.919 0.00490468C121.089 -0.0429527 122.236 0.327919 123.142 1.04695C123.548 1.37184 123.873 1.78196 124.091 2.24629C124.309 2.71063 124.416 3.217 124.403 3.72719C124.418 4.26167 124.316 4.79321 124.103 5.28643C123.89 5.77965 123.571 6.22326 123.168 6.5878C122.279 7.36044 121.112 7.76186 119.919 7.70498V7.73005ZM116.35 34.9233V11.0315H123.488V34.8982L116.35 34.9233Z" fill="currentColor"/><path d="M136.293 35.2539C134.607 35.2944 132.934 34.9673 131.396 34.297C130.11 33.7329 129.011 32.8347 128.219 31.7019C127.472 30.6117 127.082 29.3285 127.098 28.0197C127.046 26.6526 127.456 25.3063 128.265 24.1858C129.074 23.0654 130.239 22.232 131.582 21.8126C133.551 21.1572 135.627 20.8566 137.708 20.9258H144.201V24.9337H138.442C136.764 24.9337 135.613 25.1992 134.986 25.7303C134.685 25.975 134.445 26.2821 134.283 26.629C134.121 26.9758 134.042 27.3536 134.051 27.7342C134.038 28.1442 134.13 28.5509 134.317 28.9187C134.504 29.2864 134.782 29.6039 135.125 29.8433C135.981 30.3995 137 30.672 138.028 30.6198C139.172 30.6393 140.301 30.3626 141.298 29.8182C142.266 29.279 142.992 28.4091 143.333 27.3785L144.434 30.6198C143.945 32.0587 142.938 33.2788 141.598 34.0566C139.976 34.9208 138.141 35.3351 136.293 35.2539ZM143.793 34.8982V30.2391L143.333 29.2371V20.8808C143.37 20.2405 143.265 19.6 143.024 19.0028C142.783 18.4055 142.413 17.8653 141.939 17.419C141.009 16.594 139.583 16.1799 137.662 16.1765C136.349 16.1768 135.045 16.3797 133.798 16.7777C132.62 17.1306 131.514 17.6781 130.528 18.3959L128.012 13.5614C129.479 12.56 131.123 11.8297 132.863 11.4072C134.742 10.9217 136.678 10.6758 138.622 10.6758C142.372 10.6758 145.284 11.5341 147.357 13.2508C149.43 14.9675 150.463 17.6394 150.456 21.2665V34.8882L143.793 34.8982Z" fill="currentColor"/><path d="M156.414 43.5002V11.3874H160.624V17.7298L160.35 23.1854L160.805 28.6411V43.5002H156.414ZM169.266 35.1639C167.339 35.1844 165.439 34.7183 163.754 33.8113C162.058 32.8746 160.677 31.4829 159.777 29.8034C158.785 28.0299 158.289 25.8123 158.289 23.1504C158.289 20.4885 158.769 18.2708 159.73 16.4974C160.598 14.8087 161.97 13.4122 163.666 12.4895C165.385 11.5895 167.313 11.1324 169.266 11.1619C171.469 11.1167 173.646 11.635 175.578 12.6648C177.391 13.6533 178.892 15.1009 179.922 16.853C180.973 18.793 181.522 20.9515 181.522 23.1429C181.522 25.3342 180.973 27.4927 179.922 29.4327C178.898 31.1952 177.395 32.6523 175.578 33.6459C173.648 34.681 171.471 35.2045 169.266 35.1639ZM168.904 31.4366C170.365 31.4652 171.809 31.1196 173.088 30.4346C174.326 29.7537 175.34 28.7462 176.012 27.5289C176.751 26.1866 177.121 24.682 177.086 23.1604C177.128 21.6382 176.757 20.1319 176.012 18.7918C175.328 17.5948 174.316 16.6047 173.088 15.9313C171.809 15.2461 170.365 14.9004 168.904 14.9293C167.46 14.9052 166.034 15.2508 164.772 15.9313C163.544 16.6047 162.532 17.5948 161.848 18.7918C161.103 20.1319 160.732 21.6382 160.774 23.1604C160.738 24.682 161.109 26.1866 161.848 27.5289C162.52 28.7462 163.533 29.7537 164.772 30.4346C166.035 31.1148 167.46 31.4604 168.904 31.4366Z" fill="currentColor"/><path d="M195.539 35.1642C193.651 35.2036 191.78 34.8232 190.068 34.0521C188.51 33.3256 187.229 32.138 186.411 30.6604C185.483 28.8844 185.035 26.909 185.11 24.9192V11.3927H189.5V24.4182C189.5 26.7261 190.072 28.4561 191.215 29.6084C192.358 30.7606 193.967 31.3368 196.04 31.3368C197.424 31.3703 198.793 31.058 200.017 30.43C201.147 29.824 202.058 28.8952 202.626 27.7698C203.27 26.4465 203.583 24.9944 203.54 23.5315V11.3877H207.93V34.8987H203.767V28.5563L204.454 30.2396C203.685 31.7839 202.437 33.0559 200.885 33.8767C199.247 34.7469 197.405 35.1904 195.539 35.1642Z" fill="currentColor"/><path d="M213.996 34.8979V1.9834H218.387V34.8979H213.996Z" fill="currentColor"/><path d="M231.422 35.1643C229.479 35.175 227.545 34.9049 225.683 34.3628C224.15 33.9634 222.702 33.3036 221.406 32.4139L223.235 29.0423C224.424 29.7936 225.718 30.3757 227.078 30.7707C228.58 31.2417 230.148 31.4817 231.727 31.4821C233.765 31.4821 235.236 31.2016 236.138 30.6405C236.559 30.4003 236.906 30.0553 237.143 29.6413C237.38 29.2273 237.498 28.7593 237.486 28.2859C237.502 27.9551 237.435 27.6256 237.292 27.3249C237.149 27.0242 236.934 26.7611 236.665 26.5575C236.015 26.1027 235.274 25.7852 234.49 25.6256C233.591 25.4219 232.595 25.2382 231.5 25.0746C230.399 24.9093 229.304 24.7039 228.204 24.4534C227.157 24.2202 226.143 23.8617 225.187 23.3863C224.294 22.9496 223.537 22.291 222.992 21.4775C222.394 20.4939 222.107 19.3617 222.166 18.2212C222.139 16.8803 222.573 15.569 223.4 14.4939C224.308 13.3715 225.521 12.5177 226.902 12.029C228.622 11.4187 230.444 11.1264 232.274 11.1673C233.899 11.1727 235.517 11.3575 237.099 11.7184C238.521 12.005 239.877 12.5398 241.102 13.2965L239.227 16.6681C238.184 15.9825 237.022 15.4852 235.797 15.2002C234.627 14.9377 233.429 14.8049 232.228 14.8045C230.306 14.8045 228.874 15.1067 227.93 15.7112C227.504 15.9448 227.148 16.2829 226.899 16.6917C226.649 17.1006 226.515 17.5658 226.51 18.0408C226.49 18.3913 226.556 18.7413 226.703 19.0619C226.851 19.3825 227.075 19.6645 227.357 19.8844C228.013 20.3564 228.759 20.697 229.552 20.8864C230.538 21.1398 231.539 21.3389 232.548 21.4825C233.648 21.6478 234.743 21.8533 235.844 22.1038C236.88 22.3383 237.886 22.6879 238.84 23.1458C239.721 23.5784 240.476 24.2193 241.035 25.0095C241.642 25.9681 241.935 27.0823 241.877 28.2057C241.908 29.5407 241.454 30.8439 240.596 31.8879C239.637 32.9942 238.388 33.8286 236.98 34.3026C235.196 34.9136 233.313 35.2055 231.422 35.1643Z" fill="currentColor"/><path d="M255.892 35.164C253.513 35.2143 251.161 34.6801 249.052 33.611C247.148 32.6341 245.564 31.1588 244.481 29.3527C243.372 27.4616 242.81 25.3155 242.854 23.1405C242.811 20.9729 243.356 18.8323 244.434 16.9334C245.454 15.1603 246.957 13.6939 248.779 12.6951C250.686 11.6706 252.838 11.1522 255.018 11.1921C257.185 11.1519 259.325 11.6705 261.217 12.6951C263.008 13.6939 264.474 15.1608 265.448 16.9284C266.509 18.8903 267.042 21.0806 266.997 23.2958C266.997 23.4711 266.997 23.6816 266.997 23.917C266.997 24.1525 266.956 24.3729 266.93 24.5833H246.299V21.5223H264.642L262.86 22.5844C262.906 21.19 262.575 19.8081 261.899 18.5766C261.256 17.4228 260.298 16.4626 259.13 15.8011C257.875 15.1469 256.472 14.8045 255.047 14.8045C253.622 14.8045 252.219 15.1469 250.964 15.8011C249.782 16.461 248.815 17.4297 248.174 18.5966C247.488 19.8602 247.143 21.2718 247.172 22.6997V23.4111C247.146 24.8794 247.532 26.3271 248.288 27.5992C249.03 28.8233 250.118 29.8159 251.423 30.4599C252.855 31.1541 254.441 31.4981 256.041 31.4618C257.381 31.4804 258.71 31.2385 259.952 30.7504C261.136 30.2754 262.196 29.5476 263.051 28.6212L265.473 31.3716C264.364 32.6225 262.961 33.5967 261.382 34.2122C259.635 34.8773 257.769 35.2008 255.892 35.164Z" fill="currentColor"/></svg><i id="alive"></i></h1>
        <small id="sub">banner project dispatcher · MRM → Claude → Flow</small>
      </div>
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
// a placeholder stays on one line: cut to the field's width, with an ellipsis (CSS cannot do it in a textarea)
let phText = "", phCtx = null;
function fitPlaceholder(){
  const el = $("#text"), cs = getComputedStyle(el);
  const room = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 2;
  phCtx = phCtx || document.createElement("canvas").getContext("2d");
  phCtx.font = cs.font || (cs.fontSize + " " + cs.fontFamily);
  let text = phText, n = text.length;
  if(room > 0 && phCtx.measureText(text).width > room){
    while(n > 1 && phCtx.measureText(text.slice(0, n).trimEnd() + "…").width > room) n--;
    text = text.slice(0, n).trimEnd() + "…";
  }
  el.placeholder = text;
}
window.addEventListener("resize", fitPlaceholder);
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
  ].map(([v,l]) => `<div class="stat"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("");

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
  phText = t ? "Revisions or an answer for “"+t.title+"”…" : "Message to Sofia (she will ask which ticket it is for)…";
  fitPlaceholder();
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

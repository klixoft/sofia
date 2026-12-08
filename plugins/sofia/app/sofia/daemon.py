"""Sofia's main loop: MRM poll -> queue -> build sessions -> Telegram -> feedback -> approval."""
import os
import re
import time
import traceback
import uuid

from . import config, runner, transcribe
from .telegram import Telegram, TelegramError

PRIORITY = {"urgent": 0, "high": 1, "medium": 2, "low": 3}
IDLE_STATES = ("review", "question", "failed", "approved", "rework")   # rework = revisions wait for a slot
RESTARTABLE = IDLE_STATES + ("running", "queued")   # taken into work: /restart builds it from scratch
CLOSABLE = IDLE_STATES + ("queued", "backlog", "hold", "manual")  # closed here when it leaves MRM (never a live run)
# revisions keep a ticket MRM no longer lists open only while they are fresh: an old one (McDonalds,
# Patek 2026-11-25) is a finished project, gone from Assigned / Rework Needed / Sent but needs revision
REVISION_KEEP_SECONDS = 24 * 3600
CLOSE_AFTER_MISSES = 2   # MRM polls in a row without the ticket before it is closed (one bad poll is not enough)
HELPER_TIMEOUT = 600     # an MRM poll or hand-in that runs this long is stuck
LIST_FRESH = 60          # /list answers at once when MRM was checked this recently
ALERT_REPEAT = 1800      # the same alert is not repeated more often than this
TOPIC_RETRY = 600        # a group without topics is asked for one again no more often than this
FAST_FAIL_SECONDS = 90   # a build that dies this fast means a broken setup, not a bad brief
MAX_NUDGES = 2           # a session that stopped without its status lines is continued this many times
NUDGE = ("Sofia (automatic, not the user): your last turn ended WITHOUT the SOFIA_STATUS line, so the "
         "work is not finished and nobody was told anything. Check what is done (the campaign in Flow, "
         "the subagents' results), finish what is left yourself, and end with the full final message, "
         "the SOFIA_STATUS line and the campaign's PREVIEW link in SOFIA_LINK. Do not end the turn while "
         "a subagent is still running.")


# the coordinator's model (the session `claude -p /banner-kit:banner-brief` runs in; its agents keep the models their
# own definitions name). Aliases follow the latest model of each family; None = Claude Code's own default.
MODELS = (("fable", "Fable"), ("opus", "Opus"), ("sonnet", "Sonnet"), (None, "Как в Claude Code"))


def claude_default_model():
    """the model Claude Code starts with when none is given (its settings.json), for the /model message"""
    import json
    try:
        with open(os.path.expanduser("~/.claude/settings.json"), encoding="utf-8") as f:
            return json.load(f).get("model") or "стандартная"
    except (OSError, ValueError):
        return "стандартная"


def log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *parts, flush=True)


def pid_alive(pid):
    return runner.pid_alive(pid)


NOT_YOURS = re.compile(r"not_yours|aren't this ticket's designer|not this ticket's designer", re.I)
# the user's own words that he handles a ticket himself (a session's `manual` is trusted only with them,
# for a campaign Sofia built: OpenAI Six Nations 2026-11-24, «утверждаю как есть» became «ведёте вы»)
BY_HAND = re.compile(r"\bсам[аи]?\b|вручную|by hand|myself", re.I)
# the permanent buttons under the message box (2026-11-25, the user asked). The mode and pause buttons
# are switches: each shows what pressing it will DO, from the current state.
# One button for tickets, work and MRM (2026-11-26, the user asked): it checks MRM and shows everything
# in one message, with the ticket buttons under it.
KEY_ALL = "📋 Тикеты и работа (обновить MRM)"
KEY_PAUSE, KEY_UNPAUSE = "⏸ Пауза: новые не брать", "▶️ Снять паузу: снова брать новые"
KEY_AUTO, KEY_MANUAL = "🤖 Включить авторежим", "✋ Включить ручной режим"
KEY_COMMANDS = {KEY_ALL: "/list", KEY_PAUSE: "/pause", KEY_UNPAUSE: "/ready", KEY_AUTO: "/auto",
                KEY_MANUAL: "/manual",
                # earlier labels, still on screens that were not refreshed
                "📋 Тикеты, ещё не взятые": "/list", "📊 Что сейчас в работе": "/list",
                "🔄 Проверить MRM сейчас": "/list",
                "📋 Список": "/list", "📊 Статус": "/list", "⏸ Пауза": "/pause", "▶️ Продолжить": "/ready",
                "🔄 Проверить MRM": "/list", "⚙️ Режим": "/mode"}
KEYBOARD_VERSION = 5
# answers to commands that replace their previous copy instead of piling up in the chat (2026-11-25)
REPLACE = {"/list": "list", "/status": "status", "/pause": "control", "/ready": "control", "/resume": "control",
           "/auto": "control", "/manual": "control", "/mode": "control", "/poll": "poll", "/keys": "control",
           "/menu": "control", "/start": "control", "/model": "model"}
MENU = [("list", "что не запущено"), ("status", "что в работе"), ("pause", "не брать новые"),
        ("ready", "продолжить"), ("poll", "проверить MRM сейчас"), ("restart", "запустить тикет с нуля"),
        ("mode", "автоматический или ручной режим"), ("model", "модель координатора"),
        ("byhand", "в теме тикета: веду сам"), ("keys", "показать кнопки управления")]
REWORK_FROM_MRM = "(The ticket came back from MRM with revisions.)"


class Sofia:
    def __init__(self, cfg=None, state=None, tg=None):
        self.cfg = cfg or config.load_config()
        self.state = state or config.load_state()
        self.tg = tg or Telegram(self.cfg["telegram_token"], self.cfg["api_base"])
        self.procs = {}   # ticket_id or "poll" -> Popen (None for a run adopted after a restart)
        self.chat = self.cfg["chat_id"]
        self.alerts = {}          # alert text -> when it was last sent
        self.helper_since = {}    # "poll" / "handin:<id>" -> when it started
        self.tg_down_since = None
        self.key_pressed = False
        self.reply_kind = None    # the command being answered: its answer replaces the previous one
        self.list_waiting = []    # topics (None = the group) that asked for /list during an MRM check
        self.plain_group_at = 0   # when Telegram last said the group has no topics

    # ---------- telegram helpers ----------

    def say(self, text, ticket=None, buttons=None, silent=False, keyboard=None, replace=None, note=None):
        """replace=kind: delete the previous message(s) of that kind first. note=kind: keep it with the
        other messages of that kind, deleted together later (drop())."""
        """Write to a ticket's topic (or to the group itself when ticket is None)."""
        if ticket:
            self.ensure_topic(ticket)   # every project has its own topic, whatever is said about it first
        thread = ticket.get("thread_id") if ticket else None
        kind, self.reply_kind = replace or self.reply_kind, None
        old = self.state.setdefault("replace", {}).pop(kind, []) if kind else []
        if self.state.get("keyboard_msg") in old:
            self.key_pressed = True   # it carries the buttons: the new answer brings them first
        if keyboard is None and not buttons:
            rows = self.keyboard_rows()
            shown = self.state.get("keyboard_rows")   # None until the buttons were first shown (setup_menu)
            if shown is not None and (self.key_pressed or rows != shown):   # a switch changed: show it
                keyboard = rows
        if keyboard:
            self.key_pressed = False
            self.state["keyboard_rows"] = keyboard
        reply_to = None
        if ticket and not thread:
            reply_to = ticket.get("root_message")   # group without topics: keep one reply chain
        try:
            ids = self.tg.send(self.chat, text, thread_id=thread, reply_to=reply_to, buttons=buttons,
                               silent=silent, keyboard=keyboard)
        except TelegramError as e:
            log("telegram send failed:", e)
            return []
        if kind:
            self.state["replace"][kind] = ids
        if note:
            self.state.setdefault("replace", {}).setdefault(note, []).extend(ids)
        if keyboard and ids:
            self.state["keyboard_msg"] = ids[-1]
        for mid in old:   # the previous answer of this kind goes AFTER the new one is there, so the
            # buttons move to the new message and never disappear (2026-11-25)
            if mid != self.state.get("keyboard_msg"):
                self.tg.delete(self.chat, mid)
        if ticket:
            for mid in ids:
                self.state["messages"][str(mid)] = ticket["id"]
            if ids and not ticket.get("root_message"):
                ticket["root_message"] = ids[0]
        return ids

    def alert(self, text):
        """Tell the group that something went wrong. Every error ends here or in a ticket's topic."""
        log("alert:", text)
        now = time.time()
        if now - self.alerts.get(text, 0) < ALERT_REPEAT:
            return
        self.alerts[text] = now
        self.say("⚠️ " + text)

    def allowed(self, user_id):
        # the web panel (web.WebChannel) is opened only on this computer: whoever uses it is the user
        return getattr(self.tg, "trusted", False) or user_id in (self.cfg.get("allowed_user_ids") or [])

    # ---------- incoming ----------

    def handle_update(self, upd):
        if "callback_query" in upd:
            return self.on_button(upd["callback_query"])
        msg = upd.get("message")
        if not msg or msg.get("chat", {}).get("id") != self.chat:
            return
        sender = msg.get("from", {})
        if sender.get("is_bot") or not self.allowed(sender.get("id")):
            return
        text = (msg.get("text") or msg.get("caption") or "").strip()
        ticket = self.ticket_of(msg)
        if text in KEY_COMMANDS:   # a permanent button: a command, never feedback for the topic's ticket
            text = KEY_COMMANDS[text]
            self.key_pressed = True   # the answer carries the buttons as they are now
        if text.startswith("/"):
            words = text.split()
            cmd = words[0].split("@")[0].lower()
            self.tg.delete(self.chat, msg.get("message_id"))   # commands and button presses do not pile up
            self.reply_kind = REPLACE.get(cmd)
            try:
                return self.on_command(cmd, ticket, " ".join(words[1:]))
            finally:
                self.reply_kind = None
        if not ticket:
            return self.general_message(msg, text)
        feedback = self.message_to_text(msg, text, ticket)
        if feedback:
            self.take_feedback(ticket, feedback)

    def take_feedback(self, ticket, feedback):
        """A message for a ticket. One already delivered (approved, or closed because it left MRM)
        gets it as revisions to apply to the same Flow campaign."""
        ticket.pop("from_mrm", None)   # the user wrote: it runs even on pause
        if ticket["state"] == "manual":   # changed his mind: back to Sofia
            ticket["state"] = "question"
        if ticket["state"] in ("approved", "closed") or ticket.get("revision"):
            first = not ticket.get("revision")
            self.open_revision(ticket)
            ticket.setdefault("inbox", []).append(
                (runner.revision_note(ticket) + "\n\n" if first else "") + "Message from the user "
                "(Telegram):\n" + feedback)
            if ticket["id"] in self.procs:
                return self.say("Приняла правки. Передам, как только закончится текущий шаг.", ticket)
            return self.say("Приняла правки — внесу их в ту же кампанию%s и пришлю ссылку с кнопкой "
                            "«Одобрить»." % (": " + ticket["link"] if ticket.get("link") else ""), ticket)
        ticket.pop("from_mrm", None)
        ticket["last_feedback"] = feedback[:2000]
        ticket.setdefault("inbox", []).append(feedback)
        if ticket["id"] in self.procs:
            self.say("Приняла. Передам, как только закончится текущий шаг.", ticket)
        else:
            self.say("Приняла, передаю в работу.", ticket)

    def open_revision(self, t):
        """Back into work for revisions; it stays open (never auto-closed) until it is approved."""
        t["revision"] = True
        t["revision_at"] = time.time()
        for key in ("closed_from", "closed_at", "missed", "handed_in", "status_only"):
            t.pop(key, None)
        if t["id"] not in self.procs and t["state"] in ("approved", "closed", "review", "failed"):
            t["state"] = "rework"

    def general_message(self, msg, text):
        """A message in the group itself, not in a ticket's topic: ask which ticket it is for."""
        if not (text or msg.get("voice") or msg.get("photo") or msg.get("document")):
            return
        choices = sorted([t for t in self.state["tickets"].values() if t.get("link") or t.get("built")],
                         key=lambda t: -(t.get("approved_at") or t.get("started") or t.get("first_seen") or 0))
        if not choices:
            return self.say("Напишите правки в теме нужного тикета. Команды: /status /list /restart "
                            "/pause /ready /poll /model")
        feedback = self.message_to_text(msg, text, None)
        if not feedback:
            return
        self.state.setdefault("unrouted", []).append(feedback)
        self.say("К какому тикету это сообщение? Нажмите — передам его туда как правки (в ту же "
                 "кампанию во Flow).", buttons=[("✏️ " + t["title"][:55], "rv:" + t["id"])
                                                for t in choices[:12]])

    def ticket_of(self, msg):
        # the web panel names the ticket itself (a ticket may have no topic yet)
        tid = msg.get("sofia_ticket") or self.state["threads"].get(str(msg.get("message_thread_id")))
        if not tid and msg.get("reply_to_message"):
            tid = self.state["messages"].get(str(msg["reply_to_message"].get("message_id")))
        return self.state["tickets"].get(tid) if tid else None

    def message_to_text(self, msg, text, ticket):
        """Turn a Telegram message (text / voice / photo / file) into text for the session."""
        parts = [text] if text else []
        folder = config.path("runs", ticket["id"] if ticket else "_group", "inbox")
        os.makedirs(folder, exist_ok=True)
        voice = msg.get("voice") or msg.get("audio") or msg.get("video_note")
        try:
            if voice:
                audio = self.tg.download(voice["file_id"],
                                         os.path.join(folder, "%s.ogg" % msg["message_id"]))
                spoken = transcribe.transcribe(self.cfg, audio)
                if not spoken:
                    self.say("Голосовые я пока не расшифровываю. Напишите, пожалуйста, текстом.", ticket)
                    return None
                self.say("Расшифровка: " + spoken, ticket)
                parts.append(spoken)
            attachment = None
            if msg.get("photo"):
                attachment = (msg["photo"][-1]["file_id"], "%s.jpg" % msg["message_id"])
            elif msg.get("document"):
                name = os.path.basename(msg["document"].get("file_name") or "file")
                attachment = (msg["document"]["file_id"], "%s-%s" % (msg["message_id"], name))
            if attachment:
                saved = self.tg.download(attachment[0], os.path.join(folder, attachment[1]))
                parts.append("The user attached a file, look at it: " + saved)
        except (TelegramError, OSError) as e:
            log("attachment failed:", e)
            self.say("Не смогла получить вложение (%s)." % e, ticket)
        return "\n".join(parts).strip() or None

    def on_command(self, cmd, ticket=None, args=""):
        if cmd == "/byhand":
            if not ticket:
                return self.say("Напишите /byhand в теме тикета, который ведёте сами.")
            return self.mark_manual(ticket)
        if cmd == "/mode":
            return self.on_mode(args, ticket)
        if cmd in ("/auto", "/manual"):
            return self.set_mode(cmd[1:], ticket)
        if cmd == "/model":
            return self.on_model(args, ticket)
        if cmd == "/status":
            return self.say(self.status_text(), ticket)
        if cmd in ("/keys", "/menu", "/start"):
            return self.show_keyboard(ticket)
        if cmd == "/pause":
            self.state["paused"] = True
            self.state["paused_by"] = "user"
            running = [k for k in self.running_builds() if k in self.state["tickets"]]
            self.state["pause_waiting"] = running
            return self.say(("Пауза ⏸ Новые проекты не начинаю. " + (
                "Доделываю начатое (%d): %s — скажу, когда закончу. " % (
                    len(running), ", ".join(self.state["tickets"][k]["title"] for k in running
                                           if k in self.state["tickets"]))
                if running else "Сейчас ничего не собирается. ") +
                "Ваши правки в темах тикетов выполняю. MRM проверяю, новые тикеты и Rework Needed жду до "
                "/ready."), ticket)
        if cmd in ("/resume", "/ready"):
            self.state["paused"] = False
            self.state["paused_by"] = None
            self.state.pop("pause_waiting", None)
            back = [t for t in self.state["tickets"].values() if t.pop("limit_hit", None)]
            for t in back:   # stopped by the usage limit: go on from where each one stopped
                if t["state"] != "failed" or t["id"] in self.procs:
                    continue
                if t.get("built"):
                    t.setdefault("inbox", []).append(
                        "The previous run stopped because the Claude usage limit was reached. "
                        "The limit is lifted now: continue the work from where it stopped.")
                else:
                    t["state"] = "queued"
            return self.say("Продолжаю брать тикеты." + (
                "\nВозвращаю в работу остановленные лимитом: %d." % len(back) if back else ""), ticket)
        if cmd == "/list":
            self.key_pressed = False   # the buttons do not change: they stay where they are
            if time.time() - self.state.get("last_poll_ok", 0) < LIST_FRESH:
                return self.send_list(ticket)
            if ticket not in self.list_waiting:
                self.list_waiting.append(ticket)   # answered when MRM has been checked
            if "poll" not in self.procs:
                self.start_poll()
            # the overview replaces this note when MRM has answered
            return self.say("🔄 Обновляю из MRM…", ticket, keyboard=False)
        if cmd == "/poll":
            self.state["last_poll"] = 0
            self.state["poll_asked"] = {"ticket": ticket["id"] if ticket else None}   # answered with the result
            return self.say("Проверяю MRM…", ticket)
        if cmd == "/restart":
            if ticket:
                return self.restart(ticket)
            taken = sorted([t for t in self.state["tickets"].values() if t["state"] in RESTARTABLE],
                           key=self.order)
            if not taken:
                return self.say("Нет взятых в работу тикетов.")
            return self.say("Какой тикет запустить с нуля? Прежняя сессия и её переписка "
                            "отбрасываются, бриф читается заново.",
                            buttons=[("🔄 " + t["title"][:55], "rs:" + t["id"]) for t in taken[:90]])
        return self.say("Команды: /status — что в работе, /list — что не запущено, /restart — запустить "
                        "взятый тикет с нуля (в его теме или из списка), /pause — не брать новые, "
                        "/ready (или /resume) — продолжить после паузы или лимита, /poll — проверить MRM сейчас, "
                        "/model — модель координатора, /mode — автоматический или ручной режим, /byhand — в теме "
                        "тикета: его ведёте вы сами (София его не трогает и не сдаёт), /keys — показать "
                        "кнопки управления.", ticket)

    # ---------- auto / manual ----------

    def manual(self):
        return self.cfg.get("mode") == "manual"

    def mode_label(self, mode=None):
        return {"manual": "✋ ручной", "auto": "🤖 автоматический"}[mode or self.cfg.get("mode") or "auto"]

    def on_mode(self, args, ticket=None):
        """/mode — auto: Sofia starts new tickets and Rework Needed herself; manual: only what you pick."""
        arg = args.strip().lower()
        if arg in ("auto", "manual", "авто", "ручной"):
            return self.set_mode({"авто": "auto", "ручной": "manual"}.get(arg, arg), ticket)
        cur = self.cfg.get("mode") or "auto"
        return self.say("Режим сейчас: %s.\n🤖 Автоматический — новые тикеты беру сама (proactive сразу, RFP "
                        "с brief ready), правки по Rework Needed вношу сама.\n✋ Ручной — о новых тикетах и "
                        "Rework Needed только сообщаю с кнопкой, запускаю то, что вы выберете. Ваши правки в "
                        "темах выполняю в обоих режимах." % self.mode_label(),
                        ticket, buttons=[(("✓ " if m == cur else "") + self.mode_label(m).capitalize(), "mo:" + m)
                                         for m in ("auto", "manual")])

    def set_mode(self, mode, ticket=None):
        old = self.cfg.get("mode") or "auto"
        self.cfg["mode"] = mode
        config.save_config(self.cfg)
        log("mode ->", mode)
        tickets = self.state["tickets"].values()
        if mode == "manual":
            back = [t for t in tickets if t["state"] == "queued" and not t.get("restart")]
            for t in back:   # waiting for a slot, not chosen by hand: back to the list
                t["state"] = "backlog"
                t["offered"] = True
            note = (" Не начатые вернула в список (%d) — /list." % len(back)) if back else ""
            return self.say("Режим: ✋ ручной. Новые тикеты и Rework Needed не запускаю сама — присылаю "
                            "с кнопкой. Начатое доделываю.%s" % note, ticket)
        taken = []
        if old == "manual":
            for t in tickets:   # offered while manual: now by the automatic rules
                if t["state"] == "backlog" and t.pop("offered", None) and t.get("listed", True):
                    t["state"] = "queued" if self.kind(t)[1] else "hold"
                    if t["state"] == "queued":
                        taken.append(t["title"])
        return self.say("Режим: 🤖 автоматический. Новые тикеты беру сама: proactive сразу, RFP — с brief "
                        "ready; Rework Needed — тоже сама.%s" % (
                            ("\nБеру в работу: " + ", ".join(taken)) if taken else ""), ticket)

    def model_label(self, value=None, current=False):
        value = self.cfg.get("build_model") if current else value
        name = dict(MODELS).get(value, value)
        return "%s (%s)" % (name, claude_default_model()) if value is None else name

    def model_buttons(self):
        cur = self.cfg.get("build_model")
        return [(("✓ " if v == cur else "") + self.model_label(v), "md:" + (v or "default")) for v, _ in MODELS]

    def on_model(self, args, ticket=None):
        """/model — the coordinator's model for the next builds and feedback rounds; /model opus sets it at once"""
        arg = args.strip().lower()
        if arg:
            known = {v or "default": v for v, _ in MODELS}
            if arg not in known and not arg.startswith("claude-"):
                return self.say("Не знаю модель «%s». Выберите:" % args.strip(), ticket, buttons=self.model_buttons())
            return self.set_model(known.get(arg, arg), ticket)
        return self.say("Модель координатора сейчас: %s.\nАгенты внутри сборки (исследователь, сборщики, "
                        "арт-директор, QA, публикатор) работают на своих моделях. Выберите:"
                        % self.model_label(current=True), ticket, buttons=self.model_buttons())

    def set_model(self, value, ticket=None):
        self.cfg["build_model"] = value
        config.save_config(self.cfg)
        log("build model ->", value)
        running = len(self.running_builds())
        return self.say("Координатор теперь: %s. Действует со следующего запуска — новые тикеты и следующие "
                        "правки%s." % (self.model_label(current=True),
                                       "; идущие сейчас сессии (%d) доделают текущий шаг на прежней" % running
                                       if running else ""), ticket)

    def restart(self, t):
        """Throw away the ticket's session and build it again from the brief, as if never taken."""
        if t["id"] in self.procs:
            self.kill(t)
            del self.procs[t["id"]]
        for key in ("built", "session_id", "link", "pid", "out", "approved_at", "last_activity",
                    "handed_in"):
            t.pop(key, None)
        t["inbox"] = []
        t["state"] = "queued"
        t["restart"] = True   # the user asked for this one by name: it starts even on pause
        log("restart", t["title"])
        self.say("Запускаю с нуля: %s" % t["title"], t)

    def drop_button(self, msg, data):
        """Take the pressed button off its message and leave the others (the user 2026-12-04: «Внести
        правки» in the list took every other ticket's button away with it)."""
        rows = [[b for b in row if b.get("callback_data") != data]
                for row in (msg.get("reply_markup") or {}).get("inline_keyboard") or []]
        self.tg.set_buttons(self.chat, msg.get("message_id"), [row for row in rows if row])

    def on_button(self, cq):
        if not self.allowed(cq.get("from", {}).get("id")):
            return
        data = cq.get("data") or ""
        msg = cq.get("message") or {}
        note = None
        if data == "takeall":
            taken = [t for t in self.state["tickets"].values() if t["state"] == "backlog"]
            for t in taken:
                t["state"] = "queued"
                t["restart"] = True   # chosen by hand: starts even on pause
            note = "Взяла в очередь: %d" % len(taken)
            self.tg.clear_buttons(self.chat, msg.get("message_id"))
        elif data.startswith("take:"):
            t = self.state["tickets"].get(data[5:])
            if t and t["state"] in ("backlog", "hold"):
                t["state"] = "queued"
                t["restart"] = True   # chosen by hand: starts even on pause
                t.pop("offered", None)
                note = "Запускаю: " + t["title"][:150]
            else:
                note = "Уже взят"
            self.drop_button(msg, data)
        elif data.startswith("rs:"):
            t = self.state["tickets"].get(data[3:])
            if t and t["state"] in RESTARTABLE:
                self.restart(t)
                note = "С нуля: " + t["title"][:150]
            else:
                note = "Этот тикет не в работе"
        elif data.startswith("mo:"):
            self.tg.clear_buttons(self.chat, msg.get("message_id"))
            self.set_mode(data[3:])
            note = "Режим: " + self.mode_label(data[3:])
        elif data.startswith("rw:"):
            t = self.state["tickets"].get(data[3:])
            self.drop_button(msg, data)   # only this button: the list's other tickets keep theirs
            if t and t.pop("from_mrm", None):
                note = "Вношу правки: " + t["title"][:150]
                self.say("Запускаю правки: комментарии клиента в showcase и бриф.", t)
            else:
                note = "Уже в работе"
        elif data.startswith("md:"):
            value = None if data[3:] == "default" else data[3:]
            self.tg.clear_buttons(self.chat, msg.get("message_id"))
            self.set_model(value)
            note = "Модель: " + self.model_label(value)
        elif data.startswith("rv:"):
            t = self.state["tickets"].get(data[3:])
            waiting = self.state.pop("unrouted", [])
            self.tg.clear_buttons(self.chat, msg.get("message_id"))
            if t and waiting:
                self.take_feedback(t, "\n\n".join(waiting))
                note = "Передала: " + t["title"][:150]
            else:
                note = "Нечего передавать"
        elif data.startswith("mn:"):
            t = self.state["tickets"].get(data[3:])
            if t:
                self.tg.clear_buttons(self.chat, msg.get("message_id"))
                self.mark_manual(t)
                note = "Ведёте вы"
        elif data.startswith("ap:") and (self.state["tickets"].get(data[3:]) or {}).get("state") == "manual":
            note = "Тикет ведёте вы — в MRM не сдаю"
        elif data.startswith("ap:"):
            t = self.state["tickets"].get(data[3:])
            if t:
                t["status_only"] = runner.status_only(t)   # decided now: the approval ends the revision
                t.pop("revision", None)
                t["state"] = "approved"
                t["approved_at"] = time.time()
                self.tg.clear_buttons(self.chat, msg.get("message_id"))
                note = "Одобрено"
                self.hand_in(t)
        try:
            self.tg.answer_callback(cq["id"], note)
        except TelegramError as e:
            log("answer_callback failed:", e)

    # ---------- hand-in to MRM ----------

    def hand_in(self, t):
        """Approved: put the Flow link into the ticket's Deliverables, then move it to review."""
        status = config.board_of(self.cfg, t)["done"]
        if not t.get("link"):
            return self.say("Одобрено ✅\nСсылки на Flow у этого тикета нет, поэтому в MRM я ничего не "
                            "меняла: добавьте ссылку и статус %s вручную." % status, t)
        key = "handin:" + t["id"]
        if key in self.procs:
            return
        try:
            self.procs[key] = runner.start(runner.handin_cmd(self.cfg, t), config.home(),
                                           config.path("runs", t["id"], "handin.json"))
        except OSError as e:
            return self.handin_problem(t, "не могу запустить Claude Code: %s" % e)
        self.say("Одобрено ✅\nСсылка: %s\n%s %s." % (
            t["link"], "Кампания та же — ссылку не трогаю, только перевожу тикет в" if runner.status_only(t)
            else "Добавляю её в Deliverables тикета и перевожу его в", status), t)

    def finish_handin(self, t, exit_code):
        out = config.path("runs", t["id"], "handin.json")
        result = runner.read_result(out)
        answer = (result or {}).get("structured_output") or {}
        only = runner.status_only(t)
        if answer.get("link_added") or only:
            answer["link_added"] = True
            t["link_in_mrm"] = t.get("link")
        if answer.get("link_added") and answer.get("status_set"):
            t["handed_in"] = time.time()
            # she moved it out of Rework Needed herself: the next Rework Needed is a NEW round (BRP
            # 2026-11-26: an empty MRM answer in between kept the flag and the new revisions were missed)
            t.pop("in_rework", None)
            log("handed in", t["title"])
            return self.say("В MRM готово: %sстатус %s." % (
                "кампания та же, ссылку не трогала, " if only else "ссылка в Deliverables, ",
                config.board_of(self.cfg, t)["done"]), t)
        why = str(answer.get("detail") or (result or {}).get("result") or "")
        if answer.get("link_added") and NOT_YOURS.search(why):
            # the board has no designer (or another one): MRM lets only its designer move the status
            # (LinkedIn - Klever 2026-11-24, Design Production) — the link is in, the status is yours
            t["handed_in"] = time.time()
            log("handed in (link only, not the board's designer)", t["title"])
            b = config.board_of(self.cfg, t)
            return self.say("В MRM: %s Статус %s поставьте сами — в %s вы не "
                            "дизайнер этого тикета, и MRM не даёт мне его менять (или назначьте себя "
                            "дизайнером там — тогда дальше буду ставить сама)." % (
                                "кампания та же, ссылка уже в тикете ✅." if only else "ссылка в Deliverables ✅.",
                                b["done"], b["space"]), t)
        done = "ссылка добавлена, статус не сменился" if answer.get("link_added") else "ссылка не добавлена"
        why = (answer.get("detail") or (result or {}).get("result") or runner.tail(out + ".log")
               or "код %s" % exit_code)
        self.handin_problem(t, "%s. %s" % (done, str(why)[:500]))

    def handin_problem(self, t, text):
        log("hand-in problem:", t["title"], "-", text)
        self.say("Не получилось отметить в MRM ⚠️\n%s\n\nСсылка: %s" % (text, t.get("link") or "—"), t,
                 buttons=[("🔁 Повторить в MRM", "ap:" + t["id"])])

    def status_text(self):
        groups = {}
        for t in self.state["tickets"].values():
            groups.setdefault(t["state"], []).append(t["title"])
        why = {"limit": "лимит Claude исчерпан", "user": "по /pause"}.get(
            self.state.get("paused_by"), "остановилась после сбоя")
        lines = ["Пауза ⏸ (%s). Сама проекты не запускаю, выбранные вами — запускаю. Снять: /ready"
                 % why if self.state["paused"] else "Работаю ▶"]
        lines.append("Режим: %s (/mode)" % self.mode_label())
        for key, label in (("running", "В работе"), ("rework", "Правки ждут запуска"),
                           ("question", "Жду вашего ответа"), ("manual", "Ведёте вы ✋"),
                           ("review", "На проверке у вас"), ("failed", "С ошибкой")):
            for title in groups.get(key, []):
                lines.append("%s: %s" % (label, title))
        now = time.time()
        for t in self.state["tickets"].values():
            if t["state"] == "running":
                lines.append("  · %s — идёт %d мин, активность %d мин назад" % (
                    t["title"][:40], (now - t.get("started", now)) / 60,
                    (now - t.get("last_activity", t.get("started", now))) / 60))
        lines.append("В очереди: %d · не взято: %d · ждут brief ready: %d · одобрено: %d" % (
            len(groups.get("queued", [])), len(groups.get("backlog", [])),
            len(groups.get("hold", [])), len(groups.get("approved", []))))
        if self.state.get("last_poll"):
            lines.append("MRM проверен: " + time.strftime("%H:%M", time.localtime(self.state["last_poll"])))
        lines.append("Модель координатора: %s (/model)" % self.model_label(current=True))
        return "\n".join(lines)

    # ---------- MRM poll ----------

    def maybe_poll(self):
        if "poll" in self.procs or (self.state["paused"] and self.state.get("paused_by") != "user"):
            return   # the user's own pause is soft: MRM is still read, nothing new is started
        if time.time() - self.state.get("last_poll", 0) < self.cfg["poll_minutes"] * 60:
            return
        self.start_poll()

    def start_poll(self):
        self.state["last_poll"] = time.time()
        out = config.path("runs", "poll.json")
        try:
            self.procs["poll"] = runner.start(runner.poll_cmd(self.cfg), config.home(), out)
        except OSError as e:
            self.poll_problem("не могу запустить Claude Code: %s" % e)

    def asked_poll(self):
        """-> (asked, the topic it was asked in) for a check the user asked for with /poll."""
        asked = self.state.pop("poll_asked", None)
        return asked is not None, (self.state["tickets"].get(asked["ticket"]) if asked and asked.get("ticket") else None)

    def poll_answer(self, fresh):
        """The user pressed «Проверить MRM»: the result replaces «Проверяю MRM…» — never silence
        (2026-11-26: two «Проверяю MRM.» and nothing after them)."""
        asked, ticket = self.asked_poll()
        if not asked:
            return self.drop("poll")
        mine = sorted([t for t in self.state["tickets"].values() if t.get("listed") and t["state"] != "closed"],
                      key=self.order)
        label = {"running": "в работе", "backlog": "не взят", "hold": "ждёт brief ready", "queued": "в очереди"}
        lines = ["✅ MRM проверен в %s. %s" % (time.strftime("%H:%M"),
                 "Новых тикетов: %d (выше)." % len(fresh) if fresh else "Новых тикетов нет.")]
        if mine:
            lines.append("На вас в MRM (Assigned / Rework Needed): %d" % len(mine))
            lines.extend("· %s — %s" % (t["title"], self.rework_label(t) if t.get("in_rework") else
                                        label.get(t["state"]) or self.rework_label(t)) for t in mine)
        else:
            lines.append("На вас в MRM сейчас нет тикетов в Assigned и Rework Needed.")
        self.say("\n".join(lines), ticket, replace="poll")

    def poll_problem(self, text):
        log("poll problem:", text)
        asked, ticket = self.asked_poll()
        if asked:
            self.state["poll_error"] = text
            self.say("⚠️ Не получилось проверить MRM: " + text, ticket, replace="poll")
            return self.answer_lists("⚠️ MRM сейчас не ответил, список может быть устаревшим.")
        if self.state.get("poll_error") != text:   # say it once, not every hour
            self.state["poll_error"] = text
            self.say("Не получилось проверить MRM: " + text, note="poll_note")
        self.answer_lists("⚠️ MRM сейчас не ответил, список может быть устаревшим.")

    def answer_lists(self, note=None):
        """Send the list to everyone who asked for it while MRM was being checked."""
        waiting, self.list_waiting = self.list_waiting, []
        for ticket in waiting:
            self.send_list(ticket, note)

    def send_list(self, ticket=None, note=None):
        """A new list replaces the previous one: the old messages are deleted (2026-11-25)."""
        for mid in self.state.pop("list_messages", []):   # kept by 0.1.28
            self.tg.delete(self.chat, mid)
        self.drop("poll_note")   # what the last MRM check said: the list is the fresher answer
        text, buttons = self.overview()
        # keyboard=False: the buttons never ride on a message that the next list deletes
        self.say(text + ("\n" + note if note else ""), ticket, buttons=buttons, keyboard=False, replace="list")

    def overview(self):
        """Everything in one message (2026-11-26): pause and mode, what is being built, what waits for the
        user, then the tickets not started (with their buttons) and Rework Needed."""
        tickets = list(self.state["tickets"].values())
        lines = [("⏸ Пауза: новые тикеты не беру" if self.state["paused"] else "▶ Работаю") +
                 " · режим " + self.mode_label()]
        now = time.time()
        for key, label in (("running", "🔨 Собираю"), ("question", "❓ Жду вашего ответа"),
                           ("review", "👀 На проверке у вас"), ("failed", "❌ С ошибкой")):
            group = sorted([t for t in tickets if t["state"] == key and not t.get("in_rework")], key=self.order)
            if not group:
                continue
            lines.append("")
            lines.append("%s (%d):" % (label, len(group)))
            for t in group:
                extra = ""
                if key == "running":
                    extra = " — идёт %d мин" % ((now - t.get("started", now)) / 60)
                lines.append("· %s%s" % (t["title"], extra))
        if not any(t["state"] == "running" for t in tickets):
            lines.append("Сейчас ничего не собираю.")
        text, buttons = self.list_text()
        # pause and mode are already on the first line
        text = "\n".join(l for l in text.split("\n") if not l.startswith(("✋ Ручной режим:", "⏸ Пауза:")))
        return "\n".join(lines) + "\n\n" + text, buttons

    def drop(self, *kinds):
        """Delete the messages kept under these kinds, except the one the buttons live on («Проверяю MRM»
        carried them and its deletion took them away, 2026-11-25)."""
        for kind in kinds:
            for mid in self.state.setdefault("replace", {}).pop(kind, []):
                if mid != self.state.get("keyboard_msg"):   # the buttons live on it: it stays
                    self.tg.delete(self.chat, mid)

    def keyboard_rows(self):
        paused = self.state.get("paused")
        return [[KEY_ALL],
                [KEY_UNPAUSE if paused else KEY_PAUSE],
                [KEY_AUTO if self.manual() else KEY_MANUAL]]

    def show_keyboard(self, ticket=None):
        self.state["keyboard_version"] = KEYBOARD_VERSION
        return self.say(
            "Кнопки управления — под полем ввода (если их не видно, нажмите значок ▦ в поле ввода).\n\n"
            "Сейчас: режим %s%s.\n\n"
            "📋 Тикеты и работа — проверяю MRM и показываю всё одним сообщением: что собираю, что ждёт "
            "вашего ответа, что на проверке, какие тикеты ещё не взяты (с кнопками, чтобы взять) и что вернулось "
            "на правки. Новое сообщение заменяет прежнее.\n"
            "⏸ Пауза — новые тикеты не беру, начатое доделываю, ваши правки выполняю. "
            "▶️ Снять паузу — снова беру новые.\n"
            "🤖 Авторежим — новые тикеты и Rework Needed беру сама. ✋ Ручной режим — присылаю их вам с кнопкой "
            "и запускаю только выбранные.\n"
            "Кнопки паузы и режима — переключатели: на них написано, что произойдёт при нажатии.\n\n"
            "⚠️ Не удаляйте это сообщение: кнопки держатся на нём. Пропали — напишите /keys." % (
                self.mode_label(), ", ⏸ пауза" if self.state.get("paused") else ""),
            ticket, keyboard=self.keyboard_rows())

    def setup_menu(self):
        """Once per version: the "/" command menu and the permanent buttons in the group."""
        if getattr(self.tg, "trusted", False):
            return   # the web panel has its own buttons
        try:
            self.tg.set_commands(MENU)
        except TelegramError as e:
            log("setMyCommands failed:", e)
        if self.state.get("keyboard_version") != KEYBOARD_VERSION:
            self.show_keyboard()

    def finish_poll(self, exit_code):
        self.drop("poll_note")   # the previous check's notes are done with
        out = config.path("runs", "poll.json")
        result = runner.read_result(out)
        answer = (result or {}).get("structured_output") or {}
        tickets, me = answer.get("tickets"), answer.get("me")
        if tickets is None or not me:
            why = (result or {}).get("result") or runner.tail(out + ".log") or "код %s" % exit_code
            if tickets is not None:
                why = "MRM не сказал, кто вы (whoami) — не могу отобрать ваши тикеты"
            return self.poll_problem(str(why)[:500])
        tickets = [row for row in tickets if runner.mine(row, me)]
        self.state["poll_error"] = None
        first = not self.state["first_poll_done"]
        fresh, listed, rework = [], set(), set()
        all_boards = config.boards(self.cfg)
        for item in tickets:
            mrm = item.get("ticket_id")
            if not mrm:
                continue
            board = next((b for b in all_boards if b["space"].lower() == (item.get("space") or "").lower()),
                         all_boards[0])
            # the same MRM ticket on another board (Production) is another project of Sofia's
            tid = mrm if board is all_boards[0] else "%s@%s" % (mrm, board["space"])
            listed.add(tid)
            title = item.get("title") or mrm
            if board.get("label"):
                title = "%s · %s" % (title, board["label"])
            fields = {"title": title, "priority": item.get("priority"),
                      "due_date": item.get("due_date"), "reason": item.get("reason"),
                      "brief_ready": bool(item.get("am_brief_ready")), "space": board["space"], "mrm_id": mrm}
            known = self.state["tickets"].get(tid)
            if (item.get("mrm_status") or "").lower() == board["rework"].lower():
                rework.add(tid)
                if known:
                    known.update(fields)
                self.rework_from_mrm(known or dict(fields, id=tid, inbox=[], runs=0,
                                                   first_seen=time.time(), state="question"))
                continue
            if known:
                known.update(fields)
                if known["state"] == "closed":   # back in MRM: carry on where it was
                    known["state"] = known.pop("closed_from", None) or "backlog"
                    known.pop("closed_at", None)
                    self.say("Тикет снова в MRM на вас — вернула: %s" % known["title"], known)
                if known["state"] == "hold" and self.kind(known)[1]:
                    if self.manual():
                        known["state"] = "backlog"
                        known["offered"] = True
                        self.say("Бриф готов: %s" % known["title"], buttons=self.take_buttons([known]))
                    else:
                        known["state"] = "queued"
                        self.say("Бриф готов — беру в работу: %s" % known["title"])
                continue
            record = dict(fields, id=tid, inbox=[], runs=0, first_seen=time.time())
            record["state"] = "backlog" if first else ("queued" if self.kind(record)[1] else "hold")
            if self.manual() and not first:
                record["state"] = "backlog"
                record["offered"] = True
            self.state["tickets"][tid] = record
            fresh.append(record)
        closed = []
        for t in self.state["tickets"].values():
            t["listed"] = t["id"] in listed   # still Assigned (or Rework Needed) to you in MRM
            if tickets and t["id"] not in rework:   # an empty answer may be an MRM hiccup
                t.pop("in_rework", None)
            fresh_revision = t.get("revision") and time.time() - max(
                t.get("revision_at") or 0, t.get("last_activity") or 0, t.get("started") or 0) < REVISION_KEEP_SECONDS
            if t["listed"] or fresh_revision:
                t.pop("missed", None)
            elif tickets and t["state"] in CLOSABLE and t["id"] not in self.procs:
                # an empty answer may be an MRM hiccup, so it never counts as a miss
                t["missed"] = t.get("missed", 0) + 1
                if t["missed"] >= CLOSE_AFTER_MISSES:
                    # closed in Sofia's own journal only; nothing is changed in MRM
                    t.update(closed_from=t["state"], state="closed", closed_at=time.time(), inbox=[])
                    t.pop("missed", None)
                    closed.append(t)
        self.state["first_poll_done"] = True
        self.state["last_poll_ok"] = time.time()
        log("poll: %d tickets, %d new, %d closed" % (len(tickets), len(fresh), len(closed)))
        if closed:
            self.say("Закрыла у себя — в MRM их больше нет на вас (в MRM ничего не меняла):\n"
                     + "\n".join(t["title"] for t in closed), silent=True, note="poll_note")
        if first and fresh:
            self.say("В MRM уже есть %d тикетов %s. Какие взять в работу? %s"
                     % (len(fresh), self.cfg["mrm_status"],
                        "Режим ✋ ручной: новые тоже пришлю с кнопкой (/mode)." if self.manual() else
                        "Новые дальше беру сама: proactive сразу, RFP — когда у него появится brief ready."),
                     buttons=self.take_buttons(fresh, True))
        offered = [t for t in fresh if t.get("offered")]
        if offered:
            self.say("Новые тикеты в MRM (режим ✋ ручной). Нажмите, чтобы взять:", buttons=self.take_buttons(offered))
        held = [t for t in fresh if t["state"] == "hold"]
        if held:
            self.say("Новые тикеты ждут brief ready:\n" + "\n".join(
                "%s — %s" % (self.kind(t)[0], t["title"]) for t in held), note="poll_note")
        self.poll_answer(fresh)
        self.answer_lists()

    def rework_from_mrm(self, t):
        """The ticket is in Rework Needed in MRM. On the way in (once): take its revisions from the
        brief again and apply them to the same campaign."""
        if t.get("in_rework") or t.get("revision") or t.get("state") == "manual":   # seen / under way / yours
            t["in_rework"] = True
            return
        t["in_rework"] = True
        if t["id"] not in self.state["tickets"]:   # not built by Sofia: the campaign is the showcase's
            self.state["tickets"][t["id"]] = t      # demo link, found by the rework session itself
            t["state"] = "rework"
        self.open_revision(t)
        t["from_mrm"] = True   # Sofia's own pick, not the user's words: waits while paused
        t.setdefault("inbox", []).append(runner.rework_prompt(t, self.cfg, fresh_session=False)
                                         if t.get("built") else REWORK_FROM_MRM)
        self.ensure_topic(t)
        if self.manual():
            return self.say("Тикет вернулся в %s 🔁 (режим ✋ ручной). Нажмите — посмотрю комментарии клиента в "
                            "showcase и бриф, найду правки и внесу их в ту же кампанию%s. Или напишите правки сами в этой теме."
                            % (config.board_of(self.cfg, t)["rework"], ": " + t["link"] if t.get("link") else ""),
                            t, buttons=[("🔁 Внести правки", "rw:" + t["id"])])
        self.say("Тикет вернулся в %s 🔁\nСмотрю комментарии клиента в showcase и бриф, вношу правки в ту же "
                 "кампанию%s. Пришлю ссылку с кнопкой «Одобрить». Если правки пришли отдельно — "
                 "напишите их или приложите PDF в этой теме."
                 % (config.board_of(self.cfg, t)["rework"], ": " + t["link"] if t.get("link") else ""), t)

    def ensure_topic(self, t):
        """Every project has its own topic, made before the first message about it — whoever starts it
        (the user 2026-12-04: tickets that waited for a slot got «В очереди» in the group itself, that
        message became their reply chain and no topic was ever made). A ticket that lived in the group
        gets its topic with the next message. Only a group without topics keeps reply chains."""
        if t.get("thread_id") or time.time() - self.plain_group_at < TOPIC_RETRY:
            return
        try:
            t["thread_id"] = self.tg.create_topic(self.chat, t["title"])
        except TelegramError as e:
            log("no topic for", t["title"], "-", e)
            if "forum" in str(e).lower():   # plain group: reply chains instead
                self.plain_group_at = time.time()
            elif t.get("root_message"):
                self.alert("Не смогла создать тему для «%s»: %s. Пока пишу о нём в общем канале." % (t["title"], e))
            return
        self.state["threads"][str(t["thread_id"])] = t["id"]
        if t.get("root_message"):   # it lived in the group itself until now
            try:
                ids = self.tg.send(self.chat, "Это тема проекта «%s». Раньше я писала о нём в общем канале — "
                                   "теперь всё по нему здесь, правки пишите сюда.%s" % (
                                       t["title"], "\n🔗 " + t["link"] if t.get("link") else ""),
                                   thread_id=t["thread_id"])
            except TelegramError as e:
                log("telegram send failed:", e)
                ids = []
            for mid in ids:
                self.state["messages"][str(mid)] = t["id"]

    @staticmethod
    def kind(t):
        """-> (label, may Sofia start it herself). Proactive: always. Anything else: brief ready."""
        reason = (t.get("reason") or "").lower()
        if reason == "proactive":
            return "🟢 proactive", True
        name = "RFP" if reason == "rfp" else "без типа"
        if t.get("brief_ready"):
            return "📄 %s · brief ready" % name, True
        return "⏳ %s · бриф не готов" % name, False

    def take_buttons(self, tickets, with_all=False):
        tickets = sorted(tickets, key=self.order)
        buttons = [("Взять все (%d)" % len(tickets), "takeall")] if with_all else []
        return buttons + [("%s %s" % (self.kind(t)[0].split()[0], t["title"])[:60], "take:" + t["id"])
                          for t in tickets[:90]]

    def list_text(self):
        """Tickets Sofia knows about but has not started, with their type and brief mark, and the
        tickets in Rework Needed (waiting for a click, or where their revisions are)."""
        tickets = self.state["tickets"].values()
        waiting = sorted([t for t in tickets if t["state"] in ("backlog", "hold") and t.get("listed", True)],
                         key=self.order)
        rework = sorted([t for t in tickets if t.get("in_rework") and t["state"] != "closed"], key=self.order)
        rework_wait = [t for t in rework if t.get("from_mrm") and t["id"] not in self.procs]
        by_hand = sorted([t for t in tickets if t["state"] == "manual" and not t.get("in_rework")], key=self.order)
        checked = self.state.get("last_poll_ok")
        stamp = "MRM проверен в " + time.strftime("%H:%M", time.localtime(checked)) if checked else \
            "MRM ещё не проверен"
        if not waiting and not rework and not by_hand:
            return "Нет тикетов, ожидающих запуска. " + stamp + ".", None
        lines = []
        if waiting:
            lines.append("Не запущены (%d), %s. Нажмите, чтобы взять:" % (len(waiting), stamp))
        else:
            lines.append("Новых тикетов нет, %s." % stamp)
        if self.state["paused"]:
            lines.append("⏸ Пауза: сама новые тикеты не беру (/ready), выбранные кнопкой запускаю.")
        elif self.manual():
            lines.append("✋ Ручной режим: запускаю только выбранные кнопкой (/mode).")
        for t in waiting:
            lines.append("%s — %s · %s · срок %s" % (self.kind(t)[0], t["title"],
                                                    t.get("priority") or "—", t.get("due_date") or "—"))
        if rework:
            lines.append("")
            lines.append("🔁 Вернулись с правками (%s) — %d:" % (
                " / ".join(b["rework"] for b in config.boards(self.cfg)), len(rework)))
            for t in rework:
                lines.append("%s — %s · %s · срок %s" % (self.rework_label(t), t["title"],
                                                        t.get("priority") or "—", t.get("due_date") or "—"))
        if by_hand:
            lines.append("")
            lines.append("✋ Ведёте вы (%d) — Сама не беру, в MRM не сдаю:" % len(by_hand))
            lines.extend("%s · срок %s" % (t["title"], t.get("due_date") or "—") for t in by_hand)
        buttons = self.take_buttons(waiting) + [("🔁 " + t["title"][:55], "rw:" + t["id"])
                                                for t in rework_wait]
        return "\n".join(lines), buttons or None

    def rework_label(self, t):
        if t["id"] in self.procs:
            return "вношу правки"
        if t.get("from_mrm"):
            return "ждёт запуска — нажмите" if (self.manual() or self.state["paused"]) else "в очереди"
        if t["state"] == "question" and not t.get("built"):
            return "жду ссылку на кампанию"
        return {"manual": "ведёте вы ✋", "review": "правки на проверке у вас", "question": "жду вашего ответа",
                "failed": "с ошибкой", "rework": "в очереди", "approved": "одобрено"}.get(t["state"], t["state"])

    # ---------- build sessions ----------

    @staticmethod
    def order(t):
        return (PRIORITY.get((t.get("priority") or "").lower(), 2), t.get("due_date") or "9999",
                t.get("first_seen", 0))

    def running_builds(self):
        return [k for k in self.procs if k != "poll" and not k.startswith("handin:")]

    def schedule(self):
        waiting = self.state.get("pause_waiting")
        if waiting and self.state["paused"] and not any(k in self.procs for k in waiting):
            self.state.pop("pause_waiting")
            self.say("Начатое доделала ✅ Стою на паузе — новые проекты не начинаю. Продолжить: /ready")
        # max_parallel limits only what Sofia starts HERSELF (new tickets in auto mode, Rework Needed from
        # MRM). What the user starts — a ticket picked by a button, /restart, his message in a topic —
        # starts at once, however many are running (the user 2026-12-04: «сколько я запускаю — столько и
        # работает»).
        def full():
            return len(self.running_builds()) >= self.cfg["max_parallel"]
        tickets = self.state["tickets"].values()
        with_feedback = [t for t in tickets
                         if t.get("inbox") and t["id"] not in self.procs and t["state"] in IDLE_STATES
                         and not ((self.state["paused"] or self.manual()) and t.get("from_mrm"))]
        for t in sorted(with_feedback, key=self.order):
            if t.get("from_mrm") and full():
                continue
            self.start_run(t, "\n\n".join(t["inbox"]))
        queued = sorted([t for t in tickets if t["state"] == "queued"], key=self.order)
        for t in [t for t in queued if t.get("restart")] + [t for t in queued if not t.get("restart")]:
            # manual mode: a queued ticket is one you picked (the rest wait in the list), so it starts
            # even when trip() took its hand-picked mark (Bud's 2026-11-24: /ready after the limit, stuck)
            if self.state["paused"] and not t.get("restart"):
                continue
            if not (t.get("restart") or self.manual()) and full():
                continue
            self.start_run(t, None)

    def start_run(self, t, feedback, nudge=False):
        resume = bool(t.get("built"))
        if resume and t.get("revision") and not runner.transcript_path(t.get("session_id")):
            resume = False   # the old session is gone (another computer, cleaned up): a new one
        if nudge:
            prompt = NUDGE
        elif resume:
            prompt = feedback if t.get("revision") else "Message from the user (Telegram):\n" + feedback
        elif t.get("revision"):
            t["session_id"] = str(uuid.uuid4())
            prompt = runner.rework_prompt(t, self.cfg, fresh_session=True)
            self.ensure_topic(t)
            if feedback and feedback.strip() != REWORK_FROM_MRM and not feedback.startswith("MRM ticket "):
                prompt += "\n\n" + feedback
        else:
            t["session_id"] = str(uuid.uuid4())
            prompt = runner.build_prompt(t, self.cfg)
            if feedback:
                prompt += "\n\nMessage from the user (Telegram):\n" + feedback
            if not t.get("root_message"):
                self.say("Взяла в работу: %s\nПриоритет: %s · срок: %s" % (
                    t["title"], t.get("priority") or "—", t.get("due_date") or "—"), t)
        t["inbox"] = []
        t.pop("from_mrm", None)
        t.pop("restart", None)
        t.pop("wait_told", None)   # kept by 0.1.43
        t["runs"] = t.get("runs", 0) + 1
        t["out"] = config.path("runs", t["id"], "run-%d.json" % t["runs"])
        t["started"] = time.time()
        for key in ("checked_at", "progress_at", "progress_text", "stall_warned"):
            t.pop(key, None)
        try:
            proc = runner.start(runner.build_cmd(self.cfg, t, prompt, resume),
                                self.cfg["workspace"], t["out"])
        except OSError as e:
            t["state"] = "failed"
            self.say("Не могу запустить Claude Code: %s" % e, t)
            self.trip("Claude Code не запускается: %s" % e)
            return
        t["state"] = "running"
        t["pid"] = proc.pid
        self.procs[t["id"]] = proc
        log("started", "resume" if resume else "build", t["title"], "pid", proc.pid)

    def trip(self, why, limit=False):
        """Stop starting projects when the setup itself is broken or the usage limit is reached.

        Lifted only by the user (/ready). A project the user picks by hand after that still starts.
        """
        for t in self.state["tickets"].values():
            if t["state"] == "queued":   # nothing waiting starts now, hand-picked or not
                t.pop("restart", None)
        by = "limit" if limit else "sofia"
        if self.state["paused"] and self.state.get("paused_by") == by:
            return
        self.state["paused"] = True
        self.state["paused_by"] = by
        if limit:
            # «You've hit your Fable limit … Switch to another model»: the limit of ONE model — another one goes on
            # at once (the user 2026-11-23: the coordinator's model is picked in Telegram, /model)
            one = re.search(r"hit your (fable|opus|sonnet|haiku|mythos)\b[^·.]{0,12}limit", why or "", re.I)   # not «weekly»
            self.say("⛔ Лимит Claude исчерпан: %s\nДругие проекты не запускаю. Обновите лимиты (или "
                     "войдите в другой аккаунт: claude auth login) и отправьте /ready — продолжу "
                     "остановленное и очередь." % why
                     + ("\nЭто лимит одной модели (%s): выберите другую для координатора и отправьте /ready."
                        % one.group(1) if one else ""),
                     buttons=self.model_buttons() if one else None)
        else:
            self.say("Останавливаю очередь: %s\nИсправьте и отправьте /ready." % why)

    def reap(self):
        for key in list(self.procs):
            proc = self.procs[key]
            ticket = self.state["tickets"].get(key)
            if proc is not None:
                code = proc.poll()
                done = code is not None
            else:
                code, done = None, not pid_alive(ticket and ticket.get("pid"))
            if not done and not ticket:
                since = self.helper_since.setdefault(key, time.time())
                if proc is not None and time.time() - since > HELPER_TIMEOUT:
                    runner.kill_tree(proc.pid)
                    del self.procs[key]
                    self.helper_since.pop(key, None)
                    stuck = "не ответил за %d минут, я его остановила" % (HELPER_TIMEOUT // 60)
                    if key == "poll":
                        self.poll_problem("запрос " + stuck)
                    else:
                        handed = self.state["tickets"].get(key[len("handin:"):])
                        if handed:
                            self.handin_problem(handed, "Запрос в MRM " + stuck + ".")
                continue
            if not done:
                if ticket:
                    self.heartbeat(ticket)
                limit = self.cfg["run_timeout_minutes"] * 60
                if ticket and time.time() - ticket.get("started", 0) > limit:
                    self.kill(ticket)
                    del self.procs[key]
                    self.timed_out(ticket)
                continue
            del self.procs[key]
            self.helper_since.pop(key, None)
            if key == "poll":
                self.finish_poll(code)
            elif key.startswith("handin:"):
                handed = self.state["tickets"].get(key[len("handin:"):])
                if handed:
                    self.finish_handin(handed, code)
            elif ticket:
                self.finish_run(ticket, code)

    def heartbeat(self, t):
        """Report progress in the topic every few minutes; warn when the session goes silent."""
        now = time.time()
        if now - t.get("checked_at", t.get("started", now)) < 60:
            return
        t["checked_at"] = now
        last, text = runner.progress(t.get("session_id"))
        last = last or t.get("started", now)
        t["last_activity"] = last
        minutes = int((now - t.get("started", now)) / 60)
        silent_for = int((now - last) / 60)
        if silent_for >= self.cfg["stall_minutes"]:
            if not t.get("stall_warned"):
                t["stall_warned"] = True
                self.say("⚠️ Сессия молчит уже %d мин — возможно, зависла. Жду дальше; остановлю сама "
                         "через %d мин работы. Идёт %d мин." % (
                             silent_for, self.cfg["run_timeout_minutes"], minutes), t)
            return
        if t.get("stall_warned"):
            t["stall_warned"] = False
            self.say("Сессия снова работает.", t, silent=True)
        if now - t.get("progress_at", t.get("started", now)) < self.cfg["progress_minutes"] * 60:
            return
        t["progress_at"] = now
        t["progress_text"] = text
        self.say(self.progress_report(t, minutes, silent_for, text), t, silent=True)

    @staticmethod
    def progress_report(t, minutes, silent_for, text):
        """What the session is doing, in words: the agents at work now, what is done, its last line."""
        now = time.time()
        crew = runner.agents(t.get("session_id"))
        busy = [a for a in crew if not a["done"]]
        done = [a for a in crew if a["done"]]
        lines = ["⏳ %d мин в работе" % minutes]
        for a in busy:
            lines.append("Сейчас: %s — %s (%d мин)" % (a["role"], a["what"] or "без описания",
                                                     (now - a["started"]) / 60))
        if not busy:
            lines.append("Сейчас: координатор%s" % (" (последняя активность %d мин назад)" % silent_for
                                                     if silent_for else ""))
        if done:
            counts = {}
            for a in done:
                counts[a["role"]] = counts.get(a["role"], 0) + 1
            lines.append("Готово: " + ", ".join(r + (" ×%d" % n if n > 1 else "")
                                                for r, n in counts.items()))
        if text:
            lines.append("Координатор: " + text[:400])
        return "\n".join(lines)

    def timed_out(self, t):
        """Stopped after run_timeout_minutes: say where it got to, and keep it resumable."""
        t["state"] = "failed"
        if t.get("session_id") and runner.transcript_path(t["session_id"]):
            t["built"] = True   # the session is on disk: a message resumes it, never a rebuild from scratch
        now = time.time()
        last, text = runner.progress(t.get("session_id"))
        report = self.progress_report(t, int((now - t.get("started", now)) / 60),
                                      int((now - (last or now)) / 60), text)
        report = report.replace("⏳", "⛔", 1).replace(" в работе", " — остановила по лимиту времени (%d мин)"
                                                        % self.cfg["run_timeout_minutes"], 1)
        link = ("Ссылка на кампанию: " + t["link"]) if t.get("link") else "Ссылки на кампанию во Flow ещё нет."
        log("timeout", t["title"])
        self.say("%s\n%s\n\nНапишите сюда «продолжай» — продолжу ту же сессию с этого места; /restart — "
                 "собрать заново с нуля; ✋ — если доделаете сами." % (report, link), t,
                 buttons=[("✋ Веду сам", "mn:" + t["id"])])

    def mark_manual(self, t, why="вы ведёте его сами"):
        """The user handles this ticket himself: out of Sofia's queue, never handed in to MRM by her."""
        if t["id"] in self.procs:
            self.kill(t)
            del self.procs[t["id"]]
        t["state"] = "manual"
        t["inbox"] = []
        for key in ("revision", "from_mrm", "restart", "offered"):
            t.pop(key, None)
        log("manual", t["title"])
        self.say("Отметила: %s ✋ Я его не трогаю и в MRM ничего не сдаю. Передумаете — напишите сюда."
                 % why, t)

    def kill(self, ticket):
        runner.kill_tree(ticket.get("pid"))

    def finish_run(self, t, code):
        result = runner.read_result(t["out"])
        status, link, text = runner.parse_answer(result, code)
        log("finished", t["title"], "->", status, "exit", code)
        was_built = t.get("built")
        if status == "manual" and was_built and t.get("link") and not BY_HAND.search(t.get("last_feedback") or ""):
            # her own campaign and nothing to change (the user approved it as it is): it goes on review
            # with its link and the approve button, it is not taken out of her hands
            log("manual from the session ignored:", t["title"], "-> review")
            status = "done"
        t.pop("last_feedback", None)
        if link:
            t["link"] = link
        if status == "failed":
            t["state"] = "failed"
            detail = text or runner.tail(t["out"] + ".log") or "код завершения %s" % code
            if runner.is_limit(detail):
                t["limit_hit"] = True
                self.say("Остановилась на лимите Claude ⛔\n%s\n\nПосле /ready продолжу сама с этого "
                         "места." % detail[:500], t)
                self.trip(detail[:200], limit=True)
                return
            self.say("Не получилось ❌\n%s\n\nНапишите сюда, чтобы я попробовала ещё раз, или /restart — "
                     "запустить с нуля." % detail[:1500], t)
            if not t.get("built") and time.time() - t.get("started", 0) < FAST_FAIL_SECONDS:
                self.trip("сессия упала сразу после запуска (%s)" % detail[:200])
            return
        t["built"] = True
        if status == "unfinished":
            # the session stopped mid-work (no status line, no link): continue it, do not leave the
            # user looking at "waiting for the publisher…" (Cars.com 2026-11-21)
            if t.get("nudges", 0) < MAX_NUDGES and (not self.state.get("paused")
                                                     or self.state.get("paused_by") == "user"):
                t["nudges"] = t.get("nudges", 0) + 1
                log("unfinished", t["title"], "-> continue", t["nudges"])
                self.start_run(t, "", nudge=True)
                return
            t["state"] = "question"
            self.say("Сессия остановилась, не закончив работу и не прислав ссылку ⚠️\nПоследнее, что она "
                     "написала:\n%s\n\nНапишите сюда «продолжай», чтобы я довела до конца." % text[:1200], t)
            return
        t.pop("nudges", None)
        if status == "question":
            t["state"] = "question"
            # the campaign may already be in Flow while she asks (Midwest 2026-11-24): show its link
            self.say("%s%s\n\n❓ Ответьте в этой теме." % (
                text, "\n\n🔗 " + link if link else ("\n\n🔗 (прошлая) " + t["link"] if t.get("link") else
                                                    "\n\n🔗 Ссылки на Flow пока нет: кампания не опубликована.")), t)
            return
        if status == "manual":
            if text:
                self.say(text, t)
            return self.mark_manual(t, "тикет ведёте вы (сессия ничего не меняла)")
        t["state"] = "review"
        body = text + ("\n\n🔗 " + t["link"] if t.get("link") else "")
        self.say(body + "\n\nПравки — текстом или голосом в этой теме.", t,
                 buttons=[("✅ Одобрить", "ap:" + t["id"]), ("✋ Веду сам", "mn:" + t["id"])])

    # ---------- loop ----------

    def adopt(self):
        """After a restart: keep watching runs that are still alive, flag the ones that died."""
        for t in self.state["tickets"].values():
            if t.get("root_message") and t["state"] not in ("closed", "backlog", "hold"):
                self.ensure_topic(t)   # an open project that lived in the group itself: its topic now
            if t["state"] != "running" or t["id"] in self.procs:
                continue
            if pid_alive(t.get("pid")):
                self.procs[t["id"]] = None
            else:
                self.finish_run(t, None)

    def tick(self, tg_timeout=20):
        try:
            updates = self.tg.get_updates(self.state["offset"], timeout=tg_timeout)
        except TelegramError as e:
            log("telegram:", e)
            updates = []
            if self.tg_down_since is None:
                self.tg_down_since = time.time()
            time.sleep(min(tg_timeout, 5))
        else:
            down, self.tg_down_since = self.tg_down_since, None
            gap = self.cfg.get("telegram_gap_minutes")
            if gap and down and time.time() - down >= gap * 60:
                self.alert("Связь с Telegram пропадала на %d мин. Сообщения, отправленные за это "
                           "время, я получила только сейчас." % ((time.time() - down) / 60))
        for upd in updates:
            self.state["offset"] = upd["update_id"] + 1
            try:
                self.handle_update(upd)
            except Exception as e:   # one bad message must not stop Sofia
                log("update failed:", traceback.format_exc())
                self.alert("Не смогла обработать сообщение или кнопку: %r" % e)
        for name, step in (("проверка сессий", self.reap), ("проверка MRM", self.maybe_poll),
                           ("запуск очереди", self.schedule),
                           ("сохранение состояния", lambda: config.save_state(self.state))):
            try:
                step()
            except Exception as e:   # one broken step must not stop the others, nor go unseen
                log("step failed:", name, traceback.format_exc())
                self.alert("Внутренняя ошибка (%s): %r\nПодробности в журнале ~/.sofia/logs/sofia.log"
                           % (name, e))

    def run(self):
        log("Sofia started; workspace", self.cfg["workspace"])
        self.setup_menu()
        self.adopt()
        while True:
            self.tick()

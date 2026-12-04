"""A tiny Telegram Bot API client on the standard library only."""
import json
import urllib.error
import urllib.request

LIMIT = 4000  # Telegram refuses messages longer than 4096 characters


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(self, token, api_base="https://api.telegram.org"):
        self.token = token
        self.api_base = api_base.rstrip("/")

    def call(self, method, http_timeout=30, **params):
        body = json.dumps({k: v for k, v in params.items() if v is not None}).encode("utf-8")
        req = urllib.request.Request(
            "%s/bot%s/%s" % (self.api_base, self.token, method),
            data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=http_timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                data = json.loads(e.read().decode("utf-8"))
            except ValueError:
                raise TelegramError("%s: HTTP %s" % (method, e.code))
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise TelegramError("%s: %s" % (method, e))
        if not data.get("ok"):
            raise TelegramError("%s: %s" % (method, data.get("description", "unknown error")))
        return data["result"]

    def get_updates(self, offset, timeout=20):
        return self.call("getUpdates", http_timeout=timeout + 15, offset=offset,
                         timeout=timeout, allowed_updates=["message", "callback_query"])

    def send(self, chat_id, text, thread_id=None, reply_to=None, buttons=None, silent=False, keyboard=None):
        """Send text (split into several messages when long). Returns the message ids."""
        ids = []
        chunks = split_text(text) or ["(пусто)"]
        for i, chunk in enumerate(chunks):
            markup = None
            if buttons and i == len(chunks) - 1:
                markup = {"inline_keyboard": [[{"text": t, "callback_data": d}] for t, d in buttons]}
            elif keyboard and i == len(chunks) - 1:   # the permanent keyboard under the message box
                markup = {"keyboard": [[{"text": t} for t in row] for row in keyboard],
                          "is_persistent": True, "resize_keyboard": True}
            msg = self.call("sendMessage", chat_id=chat_id, text=chunk,
                            message_thread_id=thread_id,
                            reply_to_message_id=reply_to if i == 0 else None,
                            reply_markup=markup, disable_notification=silent or None,
                            link_preview_options={"is_disabled": True})
            ids.append(msg["message_id"])
        return ids

    def create_topic(self, chat_id, name):
        return self.call("createForumTopic", chat_id=chat_id, name=name[:128])["message_thread_id"]

    def answer_callback(self, callback_id, text=None):
        return self.call("answerCallbackQuery", callback_query_id=callback_id, text=text)

    def clear_buttons(self, chat_id, message_id):
        self.set_buttons(chat_id, message_id, [])

    def set_buttons(self, chat_id, message_id, rows):
        """rows: the inline keyboard as Telegram gave it (lists of {"text", "callback_data"})"""
        try:
            self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
                      reply_markup={"inline_keyboard": rows})
        except TelegramError:
            pass

    def delete(self, chat_id, message_id):
        try:
            self.call("deleteMessage", chat_id=chat_id, message_id=message_id)
            return True
        except TelegramError:
            return False

    def set_commands(self, commands):
        self.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in commands])

    def download(self, file_id, dest):
        info = self.call("getFile", file_id=file_id)
        url = "%s/file/bot%s/%s" % (self.api_base, self.token, info["file_path"])
        with urllib.request.urlopen(url, timeout=120) as resp, open(dest, "wb") as out:
            out.write(resp.read())
        return dest


def split_text(text):
    text = (text or "").strip()
    chunks = []
    while len(text) > LIMIT:
        cut = text.rfind("\n", 0, LIMIT)
        if cut < LIMIT // 2:
            cut = LIMIT
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks

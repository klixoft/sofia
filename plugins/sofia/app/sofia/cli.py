"""Commands: sofia setup | doctor | run | status | install | uninstall."""
import fcntl
import getpass
import json
import os
import shutil
import subprocess
import sys
import time

from . import config, showcase
from .daemon import Sofia
from .telegram import Telegram, TelegramError

LABEL = "com.sofia.dispatcher"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cmd_setup(args):
    cfg = config.load_config()
    interactive = sys.stdin.isatty() and "--clipboard" not in args
    print("Настройка Софии.\n")
    if interactive:
        print("1) Создайте бота у @BotFather (/newbot) и вставьте его токен (ввод скрыт).")
        token = getpass.getpass("Токен бота: ").strip() or cfg["telegram_token"]
    else:
        print("1) Беру токен бота из буфера обмена.")
        try:
            token = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            token = ""
        if ":" not in token or " " in token or len(token) > 80:
            sys.exit("В буфере обмена нет токена. Скопируйте токен у @BotFather и запустите ещё раз.")
    tg = Telegram(token, cfg["api_base"])
    try:
        me = tg.call("getMe")
    except TelegramError as e:
        sys.exit("Telegram не принял токен: %s" % e)
    print("   Бот: @%s\n" % me.get("username"))
    print("2) Создайте группу, включите в ней «Темы», добавьте бота администратором")
    print("   (право «Управление темами»). Затем напишите в группе любое сообщение.")
    print("   Жду сообщение (до 10 минут)…", flush=True)
    offset, found = 0, None
    deadline = time.time() + 600
    while not found and time.time() < deadline:
        try:
            updates = tg.get_updates(offset, timeout=20)
        except TelegramError as e:
            sys.exit("Telegram: %s" % e)
        for upd in updates:
            offset = upd["update_id"] + 1
            msg = upd.get("message") or {}
            if msg.get("chat", {}).get("type") in ("group", "supergroup"):
                found = msg
    if not found:
        sys.exit("Сообщение не пришло. Проверьте, что бот в группе, и запустите setup ещё раз.")
    chat, sender = found["chat"], found["from"]
    print("   Группа: %s · вы: %s" % (chat.get("title"), sender.get("first_name")))
    if not chat.get("is_forum"):
        print("   ⚠ В группе не включены темы: буду вести каждый тикет цепочкой ответов.")
    answer = ""
    if interactive:
        print("\n3) Папка с баннерами [%s]" % cfg["workspace"])
        answer = input("   Enter — оставить, или другой путь: ").strip()
    cfg.update(telegram_token=token, chat_id=chat["id"], allowed_user_ids=[sender["id"]],
               workspace=os.path.expanduser(answer) if answer else cfg["workspace"])
    config.save_config(cfg)
    print("\nГотово. Настройки: %s" % config.path("config.json"))
    print("Проверка: sofia doctor · запуск: sofia run · автозапуск: sofia install")


def cmd_doctor(_args):
    cfg = config.load_config()
    ok = True

    def check(name, good, hint=""):
        nonlocal ok
        ok = ok and good
        print("%s %s%s" % ("✅" if good else "❌", name, "" if good or not hint else " — " + hint))

    claude = shutil.which(cfg["claude_bin"])
    check("Claude Code установлен", bool(claude), "команда `%s` не найдена" % cfg["claude_bin"])
    if claude:
        try:
            auth = json.loads(subprocess.run([claude, "auth", "status"], capture_output=True,
                                             text=True, timeout=60).stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            auth = {}
        check("Claude Code вошёл в аккаунт", bool(auth.get("loggedIn")),
              "выполните в терминале: claude auth login")
        try:
            servers = subprocess.run([claude, "mcp", "list"], capture_output=True, text=True,
                                     timeout=120).stdout
        except (OSError, subprocess.TimeoutExpired):
            servers = ""
        lines = [l for l in servers.splitlines() if "Connected" in l]
        mrm_name = cfg["mrm_server"].replace("claude_ai_", "")
        check("Коннектор MRM подключён", any(mrm_name.lower() in l.lower() for l in lines),
              "подключите MRM в настройках аккаунта Claude, под которым вошёл Claude Code")
        check("Коннектор Flow подключён", any("flow" in l.lower() for l in lines),
              "подключите Flow в настройках аккаунта Claude, под которым вошёл Claude Code")
        plugins = os.path.expanduser("~/.claude/plugins")
        check("Плагин banner-kit установлен",
              any("banner-kit" in name for _r, dirs, _f in os.walk(plugins) for name in dirs),
              "claude plugin install banner-kit@banner-kit-marketplace")
    check("Папка с баннерами", os.path.isdir(cfg["workspace"]), cfg["workspace"])
    check("Telegram настроен", bool(cfg["telegram_token"] and cfg["chat_id"]), "запустите: sofia setup")
    if cfg["telegram_token"] and cfg["chat_id"]:
        tg = Telegram(cfg["telegram_token"], cfg["api_base"])
        try:
            chat = tg.call("getChat", chat_id=cfg["chat_id"])
            check("Группа доступна боту", True)
            check("В группе включены темы", bool(chat.get("is_forum")),
                  "без тем тикеты пойдут цепочками ответов")
        except TelegramError as e:
            check("Группа доступна боту", False, str(e))
    print("\nВсё готово." if ok else "\nЕсть что исправить (см. ❌).")
    return 0 if ok else 1


def cmd_run(_args):
    cfg = config.load_config()
    if not (cfg["telegram_token"] and cfg["chat_id"]):
        sys.exit("Сначала настройте: sofia setup")
    os.makedirs(config.home(), exist_ok=True)
    lock = open(config.path("sofia.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("София уже запущена.")
    try:
        Sofia(cfg).run()
    except Exception as e:
        report_crash(cfg, e)
        raise


def report_crash(cfg, error):
    """Sofia herself is going down: say so in the group (not more often than every 30 minutes)."""
    mark = config.path("last_crash")
    try:
        if time.time() - os.path.getmtime(mark) < 1800:
            return
    except OSError:
        pass
    try:
        open(mark, "w").close()
        Telegram(cfg["telegram_token"], cfg["api_base"]).send(
            cfg["chat_id"], "⚠️ София остановилась из-за ошибки: %r\nСистема запустит её снова сама. "
            "Если сообщение повторится — подробности в журнале ~/.sofia/logs/sofia.log" % error)
    except (TelegramError, OSError):
        pass


def cmd_status(_args):
    state = config.load_state()
    counts = {}
    for t in state["tickets"].values():
        counts[t["state"]] = counts.get(t["state"], 0) + 1
    print("Пауза" if state["paused"] else "Работает (если запущена)")
    for key in ("running", "rework", "question", "review", "queued", "backlog", "failed", "approved"):
        print("  %-9s %d" % (key, counts.get(key, 0)))
    for t in state["tickets"].values():
        if t["state"] in ("running", "question", "review", "failed") and t.get("session_id"):
            print("\n%s [%s]\n  открыть сессию: cd %s && claude --resume %s" % (
                t["title"], t["state"], config.load_config()["workspace"], t["session_id"]))


def plist_path():
    return os.path.expanduser("~/Library/LaunchAgents/%s.plist" % LABEL)


def cmd_install(_args):
    if sys.platform != "darwin":
        sys.exit("Автозапуск пока сделан только для macOS. На других системах: sofia run")
    os.makedirs(config.path("logs"), exist_ok=True)
    plist = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>%s</string>
  <key>ProgramArguments</key><array><string>%s</string><string>-m</string><string>sofia</string><string>run</string></array>
  <key>WorkingDirectory</key><string>%s</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>%s</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>AbandonProcessGroup</key><true/>
  <key>StandardOutPath</key><string>%s</string>
  <key>StandardErrorPath</key><string>%s</string>
</dict></plist>
""" % (LABEL, sys.executable, ROOT, os.environ.get("PATH", ""),
       config.path("logs", "sofia.log"), config.path("logs", "sofia.log"))
    with open(plist_path(), "w", encoding="utf-8") as f:
        f.write(plist)
    subprocess.run(["launchctl", "unload", plist_path()], capture_output=True)
    done = subprocess.run(["launchctl", "load", plist_path()], capture_output=True, text=True)
    if done.returncode:
        sys.exit("launchctl: %s" % done.stderr.strip())
    print("София запущена и будет стартовать при входе в систему.\nЖурнал: %s" % config.path("logs", "sofia.log"))


def cmd_uninstall(_args):
    subprocess.run(["launchctl", "unload", plist_path()], capture_output=True)
    if os.path.exists(plist_path()):
        os.remove(plist_path())
    print("Автозапуск убран. Настройки и журнал остались в %s" % config.home())


def cmd_restart(_args):
    if not os.path.exists(plist_path()):
        sys.exit("Автозапуск не включён. Запуск: sofia install")
    subprocess.run(["launchctl", "unload", plist_path()], capture_output=True)
    done = subprocess.run(["launchctl", "load", plist_path()], capture_output=True, text=True)
    if done.returncode:
        sys.exit("launchctl: %s" % done.stderr.strip())
    print("София перезапущена. Идущие сборки не прерваны: она подхватит их сама.")


COMMANDS = {"restart": cmd_restart, "setup": cmd_setup, "doctor": cmd_doctor, "run": cmd_run, "status": cmd_status,
            "install": cmd_install, "uninstall": cmd_uninstall, "showcase": showcase.main}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in COMMANDS:
        print("sofia setup      настроить (бот, группа, папка)\n"
              "sofia doctor     проверить, что всё готово\n"
              "sofia run        запустить в этом окне\n"
              "sofia install    запускать автоматически при входе (macOS)\n"
              "sofia restart    перезапустить (после обновления)\n"
              "sofia uninstall  убрать автозапуск\n"
              "sofia status     что сейчас в работе\n"
              "sofia showcase   ссылка на Flow и правки клиента из showcase тикета")
        return 0
    return COMMANDS[argv[0]](argv[1:]) or 0

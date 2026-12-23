"""Commands: sofia setup | doctor | run | status | install | uninstall."""
import getpass
import json
import os
import shutil
import subprocess
import sys
import time

from . import config, lobby, relay, runner, showcase
from .daemon import Sofia
from .telegram import Telegram, TelegramError

WINDOWS = sys.platform == "win32"

LABEL = "com.sofia.dispatcher"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cmd_setup(args):
    cfg = config.load_config()
    if "--web" in args or ("--telegram" not in args and config.channel(cfg) == "web"):
        return setup_web(cfg, args)
    interactive = sys.stdin.isatty() and "--clipboard" not in args
    print("Setting up Sofia.\n")
    if interactive:
        print("1) Create a bot with @BotFather (/newbot) and paste its token (the input is hidden).")
        token = getpass.getpass("Bot token: ").strip() or cfg["telegram_token"]
    else:
        print("1) Taking the bot token from the clipboard.")
        try:
            token = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            token = ""
        if ":" not in token or " " in token or len(token) > 80:
            sys.exit("No token in the clipboard. Copy the token from @BotFather and run this again.")
    tg = Telegram(token, cfg["api_base"])
    try:
        me = tg.call("getMe")
    except TelegramError as e:
        sys.exit("Telegram did not accept the token: %s" % e)
    print("   Bot: @%s\n" % me.get("username"))
    print("2) Create a group, turn on Topics in it and add the bot as an administrator")
    print("   (with the “Manage topics” right). Then write any message in the group.")
    print("   Waiting for the message (up to 10 minutes)…", flush=True)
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
        sys.exit("No message came. Check that the bot is in the group and run setup again.")
    chat, sender = found["chat"], found["from"]
    print("   Group: %s · you: %s" % (chat.get("title"), sender.get("first_name")))
    if not chat.get("is_forum"):
        print("   ⚠ Topics are off in this group: each ticket will be a chain of replies.")
    answer = ""
    if interactive:
        print("\n3) Banner folder [%s]" % cfg["workspace"])
        answer = input("   Enter to keep it, or another path: ").strip()
    cfg.update(telegram_token=token, chat_id=chat["id"], allowed_user_ids=[sender["id"]],
               workspace=os.path.expanduser(answer) if answer else cfg["workspace"])
    if "--telegram" in args:
        cfg["channel"] = "telegram"
    config.save_config(cfg)
    print("\nDone. Settings: %s" % config.path("config.json"))
    print("Check: sofia doctor · run: sofia run · start at login: sofia install")


def setup_web(cfg, args):
    """The web panel instead of Telegram: nothing to connect, only the banner folder (and the port)."""
    words = [a for a in args if not a.startswith("--")]
    if words:
        cfg["workspace"] = os.path.abspath(os.path.expanduser(words[0]))
    for a in args:
        if a.startswith("--port="):
            cfg["web_port"] = int(a.split("=", 1)[1])
    cfg["channel"] = "web"
    config.save_config(cfg)
    print("Setting up Sofia: the web panel instead of Telegram.")
    print("  Banner folder: %s%s" % (cfg["workspace"], "" if os.path.isdir(cfg["workspace"]) else "  ❌ no such folder"))
    print("  Panel: %s (opens only on this computer)" % web_url(cfg))
    print("Settings: %s\nCheck: sofia doctor · start: sofia install (now and at every login)"
          % config.path("config.json"))


def web_url(cfg):
    return "http://localhost:%d" % cfg["web_port"]


def git_bash():
    """Claude Code on Windows runs its commands in Git Bash."""
    found = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if found and os.path.isfile(found):
        return found
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")):
        p = os.path.join(base, "Git", "bin", "bash.exe") if base else ""
        if p and os.path.isfile(p):
            return p
    return shutil.which("bash")


def cmd_doctor(_args):
    cfg = config.load_config()
    ok = True

    def check(name, good, hint=""):
        nonlocal ok
        ok = ok and good
        print("%s %s%s" % ("✅" if good else "❌", name, "" if good or not hint else ": " + hint))

    claude = shutil.which(cfg["claude_bin"])
    check("Claude Code is installed", bool(claude), "command `%s` not found" % cfg["claude_bin"])
    if claude:
        try:
            auth = json.loads(subprocess.run([claude, "auth", "status"], capture_output=True,
                                             text=True, timeout=60).stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            auth = {}
        check("Claude Code is signed in", bool(auth.get("loggedIn")),
              "run in a terminal: claude auth login")
        try:
            servers = subprocess.run([claude, "mcp", "list"], capture_output=True, text=True,
                                     timeout=120).stdout
        except (OSError, subprocess.TimeoutExpired):
            servers = ""
        lines = [l for l in servers.splitlines() if "Connected" in l]
        mrm_name = cfg["mrm_server"].replace("claude_ai_", "")
        check("MRM connector is connected", any(mrm_name.lower() in l.lower() for l in lines),
              "connect MRM in the settings of the Claude account that Claude Code is signed in to")
        check("Flow connector is connected", any("flow" in l.lower() for l in lines),
              "connect Flow in the settings of the Claude account that Claude Code is signed in to")
        plugins = os.path.expanduser("~/.claude/plugins")
        check("banner-kit plugin is installed",
              any("banner-kit" in name for _r, dirs, _f in os.walk(plugins) for name in dirs),
              "claude plugin install banner-kit@banner-kit-marketplace")
        if not runner.ad_enhancer_installed():   # only [ad audit] tickets need it: a note, not a failure
            print("  · ad-enhancer plugin is not installed: tickets marked [ad audit] will not start here")
    check("Banner folder", os.path.isdir(cfg["workspace"]), cfg["workspace"])
    if WINDOWS:
        check("Git Bash (Claude Code needs it on Windows)", bool(git_bash()),
              "install Git for Windows: https://git-scm.com/download/win")
        check("Python %d.%d" % sys.version_info[:2], sys.version_info >= (3, 8), "Python 3.8 or newer is needed")
    if config.channel(cfg) == "web":
        check("Channel: web panel %s" % web_url(cfg), True)
        if relay.configured(cfg):
            try:
                relay.Redis(cfg["relay_url"], cfg["relay_token"]).pipeline(["PING"])
                check("Panel on Vercel: connected to Upstash%s" % (" · " + cfg["panel_url"] if cfg.get("panel_url") else ""),
                      True)
            except Exception as e:
                check("Panel on Vercel: connected to Upstash", False, "%s; check: sofia relay <.env file>" % e)
    else:
        check("Telegram is set up", bool(cfg["telegram_token"] and cfg["chat_id"]), "run: sofia setup")
    if config.channel(cfg) == "telegram" and cfg["telegram_token"] and cfg["chat_id"]:
        tg = Telegram(cfg["telegram_token"], cfg["api_base"])
        try:
            chat = tg.call("getChat", chat_id=cfg["chat_id"])
            check("The bot can reach the group", True)
            check("Topics are on in the group", bool(chat.get("is_forum")),
                  "without topics each ticket is a chain of replies")
        except TelegramError as e:
            check("The bot can reach the group", False, str(e))
    print("\nEverything is ready." if ok else "\nSomething needs fixing (see ❌).")
    return 0 if ok else 1


def single_instance():
    """Only one Sofia per computer: an exclusive lock on ~/.sofia/sofia.lock, held while she runs. Its text is her
    process id (`sofia restart` / `uninstall` on Windows stop her by it). -> the open lock file, or None."""
    os.makedirs(config.home(), exist_ok=True)
    lock = open(config.path("sofia.lock"), "a+")
    try:
        if WINDOWS:
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    if WINDOWS:   # the locked first byte cannot be rewritten: the pid goes in a file of its own
        with open(config.path("sofia.pid"), "w") as f:
            f.write(str(os.getpid()))
    return lock


def log_to_file():
    """Started without a console (pythonw.exe at login): print() would go nowhere — into the log instead."""
    if sys.stdout is None or sys.stderr is None:
        os.makedirs(config.path("logs"), exist_ok=True)
        out = open(config.path("logs", "sofia.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or out
        sys.stderr = sys.stderr or out


def cmd_run(_args):
    log_to_file()
    cfg = config.load_config()
    web_mode = config.channel(cfg) == "web"
    if not web_mode and not (cfg["telegram_token"] and cfg["chat_id"]):
        sys.exit("Set her up first: sofia setup")
    lock = single_instance()
    if not lock:
        sys.exit("Sofia is already running." + (" Panel: " + web_url(cfg) if web_mode else ""))
    lobby.start(cfg)   # the MRM Lobby's campaign chat, when `sofia lobby` turned it on
    if not web_mode:
        try:
            Sofia(cfg).run()
        except Exception as e:
            report_crash(cfg, e)
            raise
        return
    run_web(cfg)


def run_web(cfg):
    """Sofia with her web panel. The panel lives for the whole process; the dispatcher behind it is started
    again after a crash (there is no launchd on Windows to do it)."""
    import traceback
    from . import web
    chan = web.WebChannel(cfg["chat_id"])
    try:
        web.serve(chan, cfg["web_port"])
    except OSError as e:
        sys.exit("Port %d is taken (%s). Another port: sofia setup --web --port=8789" % (cfg["web_port"], e))
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "Sofia panel:", web_url(cfg), flush=True)
    relay.start(chan, cfg)   # the panel on Vercel, when `sofia relay` connected it
    while True:
        try:
            Sofia(config.load_config(), tg=chan).run()
        except KeyboardInterrupt:
            return
        except Exception as e:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), "Sofia crashed:", traceback.format_exc(), flush=True)
            chan.note("⚠️ Sofia stopped because of an error: %r\nStarting her again in 30 seconds. If this message "
                      "repeats, the details are in the log %s" % (e, config.path("logs", "sofia.log")))
            time.sleep(30)


def report_crash(cfg, error):
    """Sofia herself is going down: say so in the group (not more often than every 30 minutes)."""
    if config.channel(cfg) != "telegram":
        return
    mark = config.path("last_crash")
    try:
        if time.time() - os.path.getmtime(mark) < 1800:
            return
    except OSError:
        pass
    try:
        open(mark, "w").close()
        Telegram(cfg["telegram_token"], cfg["api_base"]).send(
            cfg["chat_id"], "⚠️ Sofia stopped because of an error: %r\nThe system will start her again by itself. "
            "If this message repeats, the details are in the log ~/.sofia/logs/sofia.log" % error)
    except (TelegramError, OSError):
        pass


def cmd_status(_args):
    state = config.load_state()
    counts = {}
    for t in state["tickets"].values():
        counts[t["state"]] = counts.get(t["state"], 0) + 1
    print("Paused" if state["paused"] else "Running (if started)")
    for key in ("running", "rework", "question", "review", "queued", "backlog", "failed", "approved"):
        print("  %-9s %d" % (key, counts.get(key, 0)))
    for t in state["tickets"].values():
        if t["state"] in ("running", "question", "review", "failed") and t.get("session_id"):
            print("\n%s [%s]\n  open the session: cd %s && claude --resume %s" % (
                t["title"], t["state"], config.load_config()["workspace"], t["session_id"]))


def plist_path():
    return os.path.expanduser("~/Library/LaunchAgents/%s.plist" % LABEL)


# ---------- Windows: a shortcut in the Startup folder + a detached pythonw.exe ----------

def pythonw():
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return w if os.path.isfile(w) else exe


def win_startup_link():
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                        "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "Sofia.lnk")


def win_shortcut(link, target, args, workdir, desktop_url=None):
    """A .lnk made by Windows itself (PowerShell + WScript.Shell): starts with no console window."""
    q = lambda v: "'" + v.replace("'", "''") + "'"
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut(%s);$s.TargetPath=%s;$s.Arguments=%s;"
              "$s.WorkingDirectory=%s;$s.WindowStyle=7;$s.Description='Sofia';$s.Save();" % (
                  q(link), q(target), q(args), q(workdir)))
    if desktop_url:   # a “Sofia” link on the desktop that opens the panel
        script += ("$d=[Environment]::GetFolderPath('Desktop');"
                   "Set-Content -Encoding ASCII -Path (Join-Path $d 'Sofia.url') -Value \"[InternetShortcut]`r`nURL=%s\";"
                   % desktop_url)
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                          capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if done.returncode:
        sys.exit("Could not create the startup shortcut: %s" % (done.stderr or done.stdout).strip()[:500])


def win_running_pid():
    try:
        with open(config.path("sofia.pid")) as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return None
    return pid if runner.pid_alive(pid) else None


def win_stop():
    """Stop Sofia herself (only her process: running builds go on, she picks them up again at start)."""
    pid = win_running_pid()
    if pid:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(50):
            if not runner.pid_alive(pid):
                break
            time.sleep(0.1)
    return pid


def win_start():
    os.makedirs(config.path("logs"), exist_ok=True)
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    # her print()s and tracebacks go to the log: with DEVNULL here log_to_file() saw a stdout and kept it, and
    # the log stayed empty after every `sofia restart` / `sofia install` (2026-12-09 07:15)
    log = open(config.path("logs", "sofia.log"), "ab")
    start = dict(cwd=ROOT, close_fds=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                 env=dict(os.environ, PYTHONUTF8="1"))
    cmd = [pythonw(), "-X", "utf8", "-m", "sofia", "run"]
    try:
        try:   # out of the job of the terminal / Claude Code that ran `sofia install`, so it outlives them
            subprocess.Popen(cmd, creationflags=flags | 0x01000000, **start)   # CREATE_BREAKAWAY_FROM_JOB
        except OSError:
            subprocess.Popen(cmd, creationflags=flags, **start)
    finally:
        log.close()   # the child keeps its own handle
    for _ in range(150):   # up to 15 s for her to take the lock and write her pid
        time.sleep(0.1)
        pid = win_running_pid()
        if pid:
            return pid
    return None


def win_install():
    cfg = config.load_config()
    win_shortcut(win_startup_link(), pythonw(), "-X utf8 -m sofia run", ROOT,
                 web_url(cfg) if config.channel(cfg) == "web" else None)
    win_stop()
    pid = win_start()
    if not pid:
        sys.exit("Sofia did not start; the details are in the log %s" % config.path("logs", "sofia.log"))
    print("Sofia is running and will start at every Windows login (a shortcut in the Startup folder).")
    if config.channel(cfg) == "web":
        print("Panel: %s (the “Sofia” shortcut on the desktop)." % web_url(cfg))
    print("Log: %s" % config.path("logs", "sofia.log"))


def cmd_open(_args):
    """Open the panel in the browser."""
    import webbrowser
    cfg = config.load_config()
    if config.channel(cfg) != "web":
        sys.exit("Sofia works through Telegram (channel = telegram): there is no panel.")
    webbrowser.open(web_url(cfg))
    print(web_url(cfg))


def cmd_install(_args):
    if WINDOWS:
        return win_install()
    if sys.platform != "darwin":
        sys.exit("Start at login works only on macOS and Windows so far. On other systems: sofia run")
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
    print("Sofia is running and will start at every login.\nLog: %s" % config.path("logs", "sofia.log"))


def cmd_uninstall(_args):
    if WINDOWS:
        if os.path.exists(win_startup_link()):
            os.remove(win_startup_link())
        stopped = win_stop()
        print("%sStart at login is off. Settings and the log stay in %s" % (
            "Sofia is stopped. " if stopped else "", config.home()))
        return
    subprocess.run(["launchctl", "unload", plist_path()], capture_output=True)
    if os.path.exists(plist_path()):
        os.remove(plist_path())
    print("Start at login is off. Settings and the log stay in %s" % config.home())


def cmd_restart(_args):
    if WINDOWS:
        win_stop()
        if not win_start():
            sys.exit("Sofia did not start; the details are in the log %s" % config.path("logs", "sofia.log"))
        print("Sofia is restarted. Builds in progress were not interrupted: she picks them up by herself.")
        return
    if not os.path.exists(plist_path()):
        sys.exit("Start at login is off. Turn it on: sofia install")
    subprocess.run(["launchctl", "unload", plist_path()], capture_output=True)
    done = subprocess.run(["launchctl", "load", plist_path()], capture_output=True, text=True)
    if done.returncode:
        sys.exit("launchctl: %s" % done.stderr.strip())
    print("Sofia is restarted. Builds in progress were not interrupted: she picks them up by herself.")


def cmd_relay(args):
    """Connect Sofia to her panel on Vercel: `sofia relay <.env from vercel env pull> [panel address]`,
    `sofia relay off` to disconnect. The Upstash keys are read from the file, never typed or shown."""
    cfg = config.load_config()
    if args[:1] == ["off"]:
        cfg["relay_url"] = cfg["relay_token"] = cfg["panel_url"] = None
        config.save_config(cfg)
        print("The panel on Vercel is disconnected. Restart Sofia: sofia restart")
        return 0
    if not args:
        print("sofia relay <.env file> [panel address]: connect the panel on Vercel; sofia relay off: disconnect it.\n"
              "Now: " + ("connected" + (" · " + cfg["panel_url"] if cfg.get("panel_url") else "")
                            if relay.configured(cfg) else "not connected"))
        return 0
    try:
        url, token = relay.credentials(relay.read_env(args[0]))
    except OSError as e:
        sys.exit("Can't read %s: %s" % (args[0], e))
    if not (url and token):
        sys.exit("%s has no KV_REST_API_URL / KV_REST_API_TOKEN: connect Upstash Redis to the project on Vercel "
                 "and run vercel env pull again." % args[0])
    try:
        relay.Redis(url, token).pipeline(["PING"])
    except Exception as e:
        sys.exit("Upstash does not answer: %s" % e)
    cfg["relay_url"], cfg["relay_token"] = url, token
    if len(args) > 1:
        cfg["panel_url"] = args[1]
    config.save_config(cfg)
    print("The panel on Vercel is connected%s. Restart Sofia: sofia restart" % (
        " (" + cfg["panel_url"] + ")" if cfg.get("panel_url") else ""))
    return 0


def cmd_lobby(args):
    """The MRM Lobby's campaign chat: `sofia lobby <secret file> [MRM API address]`, `sofia lobby off`. The secret
    (MRM's SOFIA_LOBBY_SECRET) is read from a file, never typed into the command line or shown."""
    cfg = config.load_config()
    if args[:1] == ["off"]:
        cfg["lobby_secret"] = None
        config.save_config(cfg)
        print("Lobby chat is off. Restart Sofia: sofia restart")
        return 0
    if not args:
        print("sofia lobby <file with the secret> [MRM API address] — turn on the Lobby campaign chat; "
              "sofia lobby off — turn it off.\nNow: " + ("on · " + cfg["lobby_api"] if lobby.configured(cfg)
                                                         else "off" + ("" if relay.configured(cfg)
                                                                       else " (connect the panel first: sofia relay)")))
        return 0
    try:
        with open(args[0], encoding="utf-8") as f:
            secret = f.read().strip()
    except OSError as e:
        sys.exit("Can't read %s: %s" % (args[0], e))
    if not secret:
        sys.exit("%s is empty" % args[0])
    cfg["lobby_secret"] = secret
    if len(args) > 1:
        cfg["lobby_api"] = args[1].rstrip("/")
    config.save_config(cfg)
    print("Lobby chat is on (%s)%s. Restart Sofia: sofia restart" % (
        cfg["lobby_api"], "" if relay.configured(cfg) else "; it also needs the panel's Redis: sofia relay"))
    return 0


COMMANDS = {"lobby": cmd_lobby, "relay": cmd_relay, "restart": cmd_restart, "setup": cmd_setup, "doctor": cmd_doctor, "run": cmd_run, "status": cmd_status,
            "install": cmd_install, "uninstall": cmd_uninstall, "showcase": showcase.main, "open": cmd_open}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in COMMANDS:
        print("sofia setup      set up (bot, group, folder); --web: the web panel instead of Telegram\n"
              "sofia doctor     check that everything is ready\n"
              "sofia run        run in this window\n"
              "sofia install    start now and at every login (macOS, Windows)\n"
              "sofia open       open the web panel in the browser\n"
              "sofia relay      connect the panel on Vercel (the .env file from vercel env pull)\n"
              "sofia lobby      campaign chat in the MRM Lobby (a file with the secret)\n"
              "sofia restart    restart (after an update)\n"
              "sofia uninstall  turn off start at login\n"
              "sofia status     what is in progress now\n"
              "sofia showcase   the Flow link and the client's revisions from a ticket's showcase")
        return 0
    return COMMANDS[argv[0]](argv[1:]) or 0

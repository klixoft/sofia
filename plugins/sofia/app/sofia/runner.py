"""Starts Claude Code in the background and reads what it answered."""
import glob
import json
import os
import re
import subprocess

from .config import board_of, boards, mrm_id

# Added to every build session. It changes nothing in banner-kit: it only tells the
# session how to talk to a person who is not at the computer.
PROTOCOL = """You are run by Sofia, an unattended dispatcher. Nobody is at this computer.
The user reads ONLY your final message of each turn, in Telegram, on a phone, and answers there.
- Never use AskUserQuestion or wait for a click. If you truly cannot continue without the user,
  end the turn with the question in your final message.
- A thin brief is not a reason to ask: research the brand's site and fill the gaps yourself.
- A gap is not a requirement. Everything the brief ASKS (a feature, a toggle, a DCO, a QR, a CTA, its pictures) is
  built as written. One you cannot build as written (a Flow limit, a kit rule against it, a picture you cannot
  get) is never replaced by something else on your own: build the rest, then end with SOFIA_STATUS: question naming
  it and the options (banner-kit contract.json `question`). Never ship a substitute and list it afterwards.
- You change ONLY the banners you built for this ticket — never the template they came from. Whatever needs to
  change (a bigger logo, a colour, a corner, a gap, a text, a picture), change it IN THAT BANNER: its own project
  files (flow-components/<slug>-*/ mockup / import JSON), the project's campaign.json (theme.extraCss / extraCssBy
  for engine and travel units), a script in flow-components/<slug>-brief/gen/ run after the generator (the way
  gen/routeb_post.py does it), the project's own template copy (brief.sh tpl-copy), or the live Flow mockup in place
  (banner-kit:banner-flow-publisher). The banner kit — its templates, tools, generators, kitlib, engine, rules,
  kit-local — is shared by every project and is NEVER yours to change: no edit, no kit publish, no plugin update, no
  banner-learner, even when "the kit would need a parameter" (a guard hook blocks it). Never ask the user to approve
  a kit change or a kit publish. Only if a change truly cannot be made in the banner, say so plainly.
- Final message: Russian, plain text, short, no markdown tables. List stand-ins and open gaps.
- Your turn ends ONLY when the work is finished or you truly need the user. While a subagent or a
  background task is still running, do not write a final message ("waiting for the publisher…"): wait
  for it in the same turn. Sofia reads the end of a turn as the end of your work.
- The link you give is the campaign's PREVIEW (demo) page that only shows the banners:
  get_campaign -> demoLink, https://flow.sofiapulse.com/demo/<company>/campaign/<id>. Never the
  editor address (/campaigns-v2/<id>, it opens the campaign for editing), never an /api/ address.
- done = you built or changed the campaign in this turn, OR it is the campaign you built for this ticket
  earlier and it needs no change now (the user approved it as it is, his answer changes nothing): give
  its link — Sofia shows it with the approve button and hands it in. `manual` ONLY when the user says he
  handles the ticket himself (by hand, outside Sofia), or the campaign is not one you built for this
  ticket and you changed NOTHING in Flow; then give no link: Sofia must not hand in to MRM, as her own
  delivery, a campaign she did not build or change.
- The very last lines of every final message must be exactly:
SOFIA_STATUS: done | question | failed | manual
SOFIA_LINK: <the campaign's PREVIEW link, when one exists>"""

POLL_SCHEMA = {
    "type": "object",
    "properties": {"tickets": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "ticket_id": {"type": "string"}, "title": {"type": "string"},
            "priority": {"type": "string"}, "due_date": {"type": ["string", "null"]},
            "reason": {"type": ["string", "null"]}, "am_brief_ready": {"type": "boolean"},
            "mrm_status": {"type": "string"}, "space": {"type": "string"},
            "assigned_to_id": {"type": ["string", "null"]}, "designer_id": {"type": ["string", "null"]}},
        "required": ["ticket_id", "title", "assigned_to_id", "designer_id"]}},
        "me": {"type": "string"}},
    "required": ["tickets", "me"],
}


def poll_prompt(cfg):
    calls = []
    for b in boards(cfg):
        for status in (b["new"], b["rework"]):
            calls.append("space='%s', status='%s', limit=100" % (b["space"], status))
    return (
        "1. Call mcp__%(server)s__whoami (load the tools with ToolSearch if they are deferred) and "
        "return your own user id in `me`.\n"
        "2. Call mcp__%(server)s__list_tickets %(n)d times, once with each of these (no `designer` "
        "argument):\n%(calls)s\n"
        "Return every ticket of every answer exactly as the tool gives it, nothing invented and "
        "nothing filtered out: ticket_id, title, priority, due_date, reason, am_brief_ready, "
        "`assigned_to_id` (the ticket's own field), `designer_id` (the user_id of the row's "
        "`space.designer`, null when that is null), and `space` and `mrm_status` = the space and "
        "status of the call that listed it. A ticket listed by two calls is returned twice. Call no "
        "other tools and change nothing."
        % {"server": cfg["mrm_server"], "n": len(calls), "calls": "\n".join("- " + c for c in calls)})


def mine(row, me):
    """A ticket is the user's on a board when he is its designer there, or when the board has no
    designer for it and the ticket itself is assigned to him (Design Production cards, 2026-11-23)."""
    designer = row.get("designer_id")
    return designer == me if designer else row.get("assigned_to_id") == me


# Put before the user's words when a delivered ticket gets revisions in Telegram.
SOFIA_BIN = os.path.expanduser("~/.sofia/app/bin/sofia")   # `sofia showcase <slug>`

REVISION_NOTE = (
    "REVISIONS to the campaign you already delivered for this ticket%(link)s. Apply them IN PLACE to "
    "that SAME Flow campaign (banner-kit:banner-flow-publisher, edits in place): never a new "
    "campaign, never a rebuild from scratch, change only what the revisions ask. If the message only says that revisions came, they are in the "
    "client's comments on the ticket's showcase (`" + SOFIA_BIN + " showcase <slug>`, the slug from "
    "presentation_summary) and/or the brief. End with what you changed, what you could not, and the "
    "SAME preview link.")


def project_slug(ticket, cfg):
    """The ticket's OWN project folder in the workspace (2026-11-23: two MRM tickets titled «McDonalds - Equativ - Nov 2026»
    were built in ONE folder and mixed): flow-components/<slug>-brief/ticket.txt holds its id (banner-kit `brief.sh new
    --ticket`), else the one folder whose flow-campaign.json holds the ticket's campaign (its link). None = not found."""
    fc = os.path.join(cfg.get("workspace") or "", "flow-components")
    try:
        names = [n for n in os.listdir(fc) if n.endswith("-brief")]
    except OSError:
        return None
    # rounds are forks (banner-kit `brief.sh fork`): several folders may hold the ticket / its campaign — the LATEST one
    # (its flow-campaign.json / ticket.txt written last) is the one the next round copies
    def latest(hits):
        return max(hits, key=lambda h: h[0])[1] if hits else None

    m = re.search(r"/campaign/([0-9a-f-]{36})", ticket.get("link") or "")
    by_camp, by_ticket = [], []
    for n in names:
        p = os.path.join(fc, n, "flow-campaign.json")
        try:
            with open(p) as fh:
                if m and m.group(1) in (json.load(fh).get("campaigns") or []):
                    by_camp.append((os.path.getmtime(p), n[:-6]))
        except (OSError, ValueError, AttributeError):
            pass
        p = os.path.join(fc, n, "ticket.txt")
        try:
            with open(p) as fh:
                if fh.read().strip() == ticket.get("id"):
                    by_ticket.append((os.path.getmtime(p), n[:-6]))
        except OSError:
            pass
    return latest(by_camp) or latest(by_ticket)


def project_note(ticket, cfg):
    slug = project_slug(ticket, cfg)
    if slug:
        return ("Project folder: this ticket's latest one is flow-components/%s-brief (slug %s). Never work INSIDE it "
                "(it may hold someone else's later work): copy it for this round — `brief.sh fork %s %s-r<N> --ticket %s "
                "--brief <the current brief file>` — and work only in the copy; it updates the same campaign in place. "
                "Another folder of the brand belongs to another ticket: never read, build or publish from it.\n"
                % (slug, slug, slug, slug, ticket.get("id")))
    return ("Project folder: find THIS ticket's latest one — flow-components/*-brief/ticket.txt = %s, or the one whose "
            "flow-campaign.json holds the campaign above — and copy it for this round (`brief.sh fork <it> <it>-r<N> "
            "--ticket %s`); never work inside it. Another folder of the brand belongs to another ticket: never read, "
            "build or publish from it.\n" % (ticket.get("id"), ticket.get("id")))


def revision_note(ticket):
    return REVISION_NOTE % {"link": (" (" + ticket["link"] + ")") if ticket.get("link") else ""}


def rework_prompt(ticket, cfg, fresh_session):
    """The ticket came back with revisions (Rework Needed / Sent but needs revision): they are in
    the client's comments on the showcase, in the brief, or both — check both, every time."""
    text = (
        "MRM ticket \"%(title)s\" (ticket_id %(id)s) is back in %(status)s: the client sent "
        "revisions to the campaign that was already delivered. They come in TWO places; check BOTH, "
        "always (load the MRM tools with ToolSearch).\n"
        "1. The client's COMMENTS on the showcase. mcp__%(server)s__presentation_summary gives the "
        "showcase slug; the showcase is https://mrm.sofiapulse.com/p/<slug>. Run "
        "`%(sofia)s showcase <slug> --since <time>` (Bash), where <time> is when the ticket last went "
        "to %(status)s (mcp__%(server)s__get_ticket_history, the newest status_changed to it). It "
        "prints the showcase's Flow demo link (`demo_url`) and, per unit (named as on the showcase, "
        "with its flow_mockup_id), the client's latest reaction and the comments still to do. "
        "Round \"this\" = the new revisions; \"earlier\" = the previous round, normally already "
        "in the campaign — check it against the live campaign and redo only what is missing. A later "
        "comment on the same unit overrides an earlier one. Approved units stay as they are. "
        "mcp__%(server)s__get_ticket_comments shows the same comments as text.\n"
        "2. The BRIEF. mcp__%(server)s__get_brief and mcp__%(server)s__ticket_attachments. The brief "
        "of an RFP is the Google Drive document or PDF linked in `source_brief` / `source_links` "
        "(get_brief already returns a Google Doc's current text in `source_docs`; a PDF: open the "
        "link AGAIN and download the CURRENT version). Revisions there are new pages or sections "
        "(Revision, Feedback, R1 / R2, a dated block). A picture pasted into the brief (`[image]` in "
        "`source_brief`: a screenshot of a unit, a crop, a circled logo) is part of the revision: "
        "mcp__%(server)s__get_ticket → `brief.sh mrm-images <slug> <its saved file> --expect <the [image] count>`; "
        "each picture goes, with the client's words, to the fix of the unit it names.\n"
        "List every revision from both places, unit by unit, and compare with what is built.\n"
        "3. The campaign to edit is%(link)s the showcase's `demo_url` "
        "(https://flow.sofiapulse.com/demo/...): the SAME Flow campaign. Find its local project "
        "(the brief.sh project whose flow-campaign.json holds it) or, if none, work on the campaign "
        "in Flow directly. Apply only the revisions, IN PLACE (banner-kit:banner-flow-publisher, "
        "edits in place): never a new campaign, never a rebuild from scratch. Every revision is made "
        "in THIS project's banners, never in a template or anywhere in the banner kit.\n"
        "4. No revisions in either place: change nothing and say so (SOFIA_STATUS: question). No "
        "showcase and no link anywhere: ask for the Flow link (SOFIA_STATUS: question).\n"
        "%(project)s"
        "End with the revisions done per unit, those you could not do, and the SAME demo link "
        "(SOFIA_LINK)."
        % {"title": ticket["title"], "id": mrm_id(ticket), "server": cfg["mrm_server"],
           "status": board_of(cfg, ticket)["rework"], "sofia": SOFIA_BIN,
           "project": project_note(ticket, cfg),
           "link": (" " + ticket["link"] + " — the same as") if ticket.get("link") else ""})
    if fresh_session:
        text = ("/banner-kit:banner-brief Revisions for an existing project (this is not a new "
                "build).\n" + text)
    return text


def build_prompt(ticket, cfg):
    return (
        "/banner-kit:banner-brief MRM ticket \"%(title)s\" (ticket_id %(id)s, priority %(priority)s, "
        "due %(due)s).\n"
        "Take the brief from the MRM connector (tools mcp__%(server)s__get_brief and "
        "mcp__%(server)s__ticket_attachments, load them with ToolSearch) for this ticket_id.\n"
        "The brief is the client's ORIGINAL one: the field `source_brief` of get_brief (the "
        "client's or seller's own words) together with every link in `source_links` and the "
        "ticket's attachments. The field `content` is an AI rewrite of it: do not build from it "
        "and take no copy, formats or features from it.\n"
        "Read `source_brief` whole, from its first line to its last, and open every link of "
        "`source_links` and every link written in the text itself. An RFP keeps the link to the "
        "Google document with the full brief at the very beginning or at the very end of "
        "`source_brief`: that document is the main brief, open it and build from it (get_brief "
        "already gives the text of linked Google documents in `source_docs`; a document it "
        "could not read has `readable` false: open the link yourself, and if that fails too, "
        "say so in your final message). A picture pasted INTO the brief shows in `source_brief` only as `[image]` "
        "(ticket_attachments lists it as image.png with no link): it is part of the brief — get it from the ticket: "
        "mcp__%(server)s__get_ticket (its result is saved to a file) → `brief.sh mrm-images <slug> <that file> --expect "
        "<the [image] count>`: every picture lands in the project with the client's words around it, and every builder "
        "gets the pictures of its units. A brief that is a FILE with pictures (a ticket attachment, else the Google "
        "document downloaded as PDF in Chrome, …/export?format=pdf) starts the project as that file — `brief.sh new "
        "<slug> <that file> --ticket <ticket_id>`; a picture that cannot be had = a question for the user, never "
        "skipped. If "
        "`source_brief_truncated` is true, say so in your final message. If there is no link at "
        "all, the `source_brief` text is all the information there is.\n"
        "This ticket is ONE project with its OWN folder: `brief.sh new <slug> <brief file> --ticket %(id)s`. Another "
        "MRM ticket of the same brand, even with the SAME title, is ANOTHER project: when the brand's slug is taken, add "
        "this project's own word from its brief (`mcdonalds-equativ-nov-2026-pm-snack`); never build in another "
        "ticket's folder, never push into its campaign.\n"
        "Build the campaign and put it into Flow."
        % {"title": ticket["title"], "id": mrm_id(ticket), "server": cfg["mrm_server"],
           "priority": ticket.get("priority") or "-", "due": ticket.get("due_date") or "-"}
        + proactive_note(ticket)
        + stage_note(ticket, cfg))


def proactive_note(ticket):
    """2026-11-25: four proactive night tickets were built 27–54 min — the prompt never said «proactive», so the sessions
    did not find the banner kit's fast route (two went to the researcher, one did not see the route in brief.sh help)."""
    if (ticket.get("reason") or "").lower() != "proactive":
        return ""
    return (
        "\n\nThis ticket is PROACTIVE (MRM reason «proactive»): a showcase of the brand for the seller. When get_brief has "
        "no brief (has_brief false, or no text that names units or features), build it with the banner kit's FAST ROUTE, "
        "as the first step after list_brands (create_brand when the brand is missing; its heading font goes to --font): "
        "`brief.sh proactive <slug> --brand <id> --company <company> --ticket %(id)s --title \"%(title)s\" --locations <file>` — the file = the answer of list_brand_location_endpoints(brandId) saved first (the brand's stores open the map, the best-performing "
        "mechanic; a brand with no stores: --no-stores). Its exit 4 "
        "(gaps in the Brand DNA) is still the fast route: the one Chrome look at the site takes the missing photos and "
        "the film, then `--add`; never the researcher, never the normal route. A seller's text that names units or "
        "features is a client brief: the normal route." % {"id": mrm_id(ticket), "title": ticket["title"]})


def stage_note(ticket, cfg):
    """A ticket on a board other than the first (Design Production): update the campaign whose demo
    link the ticket already has, unless the client asks for a new one; no link = a new campaign."""
    b = board_of(cfg, ticket)
    if b is boards(cfg)[0]:
        return ""
    return (
        "\n\nThis is the %(space)s stage of the ticket (the final build, after the mockup).\n"
        "First look for a Flow DEMO link the ticket already has: its deliverables / demo links "
        "(mcp__%(server)s__get_ticket), the brief, its attachments and comments "
        "(https://flow.sofiapulse.com/demo/...), and the ticket's showcase: its slug from "
        "mcp__%(server)s__presentation_summary, then `" + SOFIA_BIN + " showcase <slug>` prints its "
        "`demo_url` (the Flow campaign) and the client's comments per unit.\n"
        "- A demo link is there and the client does NOT ask for a new link or a new campaign: that "
        "campaign is THIS project. Find its local folder (the brief.sh project whose campaign it is) "
        "and bring that SAME campaign to the production brief IN PLACE "
        "(banner-kit:banner-flow-publisher, edits in place): the SAME link, no new campaign.\n"
        "- No demo link, or the client asks for a new link / new campaign: a NEW project and a NEW "
        "Flow campaign built from scratch by the brief. Its folder slug ends with `-%(word)s`; never "
        "build in the mockup's folder, never push into or edit the mockup's campaign; name the "
        "campaign with the brief's project name plus \"%(label)s\".\n"
        "Say in your final message which of the two you did and why."
        % {"space": b["space"], "server": cfg["mrm_server"], "label": b.get("label") or b["space"],
           "word": (b.get("label") or b["space"]).lower().replace(" ", "-")})


HANDIN_SCHEMA = {
    "type": "object",
    "properties": {"link_added": {"type": "boolean"}, "status_set": {"type": "boolean"},
                   "detail": {"type": "string"}},
    "required": ["link_added", "status_set"],
}


def status_only(ticket):
    """Revisions to the SAME campaign: its link is already on the ticket in MRM (handed in before,
    or the showcase's demo link) — only the status changes, the link is never added again."""
    if "status_only" in ticket:   # fixed at the approval, which ends the revision
        return ticket["status_only"]
    return bool(ticket.get("revision")) and ticket.get("link_in_mrm") in (None, ticket.get("link"))


def handin_prompt(ticket, cfg):
    args = {"id": mrm_id(ticket), "link": ticket["link"], "server": cfg["mrm_server"],
            "status": board_of(cfg, ticket)["done"], "space": board_of(cfg, ticket)["space"]}
    if status_only(ticket):
        return (
            "The approved MRM ticket %(id)s had revisions to the SAME campaign: its demo link is "
            "already on the ticket. Do NOT add or change any link. Load the tool with ToolSearch if it "
            "is deferred and call it once: mcp__%(server)s__set_status with ticket_id='%(id)s', "
            "status='%(status)s', space='%(space)s'.\n"
            "Call no other tools. Report link_added = true (nothing to add) and status_set as the tool "
            "answered, and in `detail` the tool's own words for anything refused or missing." % args)
    return (
        "Hand in the approved MRM ticket %(id)s. Load the two tools with ToolSearch if they are "
        "deferred and call them in this order, each once:\n"
        "1. mcp__%(server)s__add_demo_link with ticket_id='%(id)s', url='%(link)s'.\n"
        "2. Only when step 1 succeeded (a link that is already there counts as success): "
        "mcp__%(server)s__set_status with ticket_id='%(id)s', status='%(status)s', "
        "space='%(space)s'.\n"
        "Call no other tools. Report link_added and status_set as the tools answered, and in "
        "`detail` the tool's own words for anything refused or missing (e.g. a checklist)." % args)


def handin_cmd(cfg, ticket):
    tools = ["mcp__%s__set_status" % cfg["mrm_server"]]
    if not status_only(ticket):
        tools.insert(0, "mcp__%s__add_demo_link" % cfg["mrm_server"])
    cmd = [cfg["claude_bin"], "-p", handin_prompt(ticket, cfg), "--output-format", "json",
           "--json-schema", json.dumps(HANDIN_SCHEMA),
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--no-session-persistence", "--allowedTools"] + tools
    if cfg.get("poll_model"):
        cmd += ["--model", cfg["poll_model"]]
    return cmd + list(cfg.get("extra_poll_args") or [])


def poll_cmd(cfg):
    cmd = [cfg["claude_bin"], "-p", poll_prompt(cfg), "--output-format", "json",
           "--json-schema", json.dumps(POLL_SCHEMA),
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--no-session-persistence",
           "--allowedTools", "mcp__%s__list_tickets" % cfg["mrm_server"],
           "mcp__%s__whoami" % cfg["mrm_server"]]
    if cfg.get("poll_model"):
        cmd += ["--model", cfg["poll_model"]]
    return cmd + list(cfg.get("extra_poll_args") or [])


def build_cmd(cfg, ticket, prompt, resume):
    cmd = [cfg["claude_bin"], "-p", prompt, "--output-format", "json",
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--append-system-prompt", PROTOCOL]
    if resume:
        cmd += ["--resume", ticket["session_id"]]
    else:
        cmd += ["--session-id", ticket["session_id"], "--name", "Sofia · " + ticket["title"]]
    if cfg.get("chrome"):
        cmd.append("--chrome")
    if cfg.get("build_model"):
        cmd += ["--model", cfg["build_model"]]
    return cmd + list(cfg.get("extra_build_args") or [])


def start(cmd, cwd, out_path):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out = open(out_path, "wb")
    err = open(out_path + ".log", "wb")
    # `claude -p` stops background subagents 10 minutes after the session's last message and exits
    # (2026-11-21, Cars.com: the publisher was cut mid-check, no link was sent). 0 = wait for them.
    # SOFIA_RUN=1: banner-kit's hooks/sofia_guard.py denies every kit / plugin change in this session (2026-11-25).
    env = dict(os.environ, CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="0", SOFIA_RUN="1")
    try:
        return subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                start_new_session=True, env=env)
    finally:
        out.close()
        err.close()


def read_result(out_path):
    """The last JSON object Claude Code printed, or None."""
    try:
        with open(out_path, encoding="utf-8", errors="replace") as f:
            raw = f.read().strip()
    except OSError:
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
        for line in reversed(raw.splitlines()):
            try:
                data = json.loads(line)
                break
            except ValueError:
                continue
    if isinstance(data, list):
        results = [d for d in data if isinstance(d, dict) and d.get("type") == "result"]
        data = results[-1] if results else None
    return data if isinstance(data, dict) else None


def tail(file_path, limit=600):
    try:
        with open(file_path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()[-limit:]
    except OSError:
        return ""


LIMIT_RE = re.compile(r"hit your .{0,40}limit|usage limit|rate limit|limit reached|out of (extra )?usage",
                      re.I)


def is_limit(text):
    """Did Claude Code stop because the account ran out of its usage limit?"""
    return bool(LIMIT_RE.search(text or ""))


STATUS_RE = re.compile(r"^\s*SOFIA_STATUS:\s*(\w+)\s*$", re.M | re.I)
LINK_RE = re.compile(r"^\s*SOFIA_LINK:\s*(\S+)\s*$", re.M | re.I)


def parse_answer(result, exit_code):
    """-> (status, link, text). status: done | question | failed | unfinished | manual.

    unfinished = the session ended its turn WITHOUT the SOFIA_STATUS line and without a link: it
    stopped in the middle ("waiting for the publisher…"), it did not ask the user anything."""
    if not result:
        return "failed", None, ""
    text = result.get("result") or ""
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    status_m = STATUS_RE.search(text)
    link_m = LINK_RE.search(text)
    link = link_m.group(1) if link_m and link_m.group(1).startswith("http") else None
    clean = LINK_RE.sub("", STATUS_RE.sub("", text)).strip()
    if result.get("is_error") or exit_code not in (0, None):
        return "failed", link, clean
    status = status_m.group(1).lower() if status_m else ("done" if link else "unfinished")
    if status not in ("done", "question", "failed", "unfinished", "manual"):
        status = "question"
    return status, link, clean


def transcript_path(session_id):
    """Where Claude Code keeps this session's own record of its work."""
    base = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
    found = glob.glob(os.path.join(base, "projects", "*", session_id + ".jsonl"))
    return found[0] if found else None


ROLES = {"banner-kit-researcher": "исследование бренда", "banner-unit-builder": "сборщик",
         "banner-set-builder": "сборщик набора", "banner-qa-reviewer": "QA-проверка",
         "banner-art-director": "арт-директор", "banner-flow-publisher": "публикация во Flow",
         "banner-learner": "правило в кит"}


def agents(session_id):
    """-> the session's subagents, oldest first: [{role, what, done, started, last}].

    Read from the .meta.json files Claude Code writes beside each subagent's transcript."""
    main = transcript_path(session_id) if session_id else None
    if not main:
        return []
    found = []
    for meta_path in glob.glob(os.path.join(main[:-len(".jsonl")], "subagents", "*.meta.json")):
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        log_path = meta_path[:-len(".meta.json")] + ".jsonl"
        try:
            st = os.stat(log_path)
        except OSError:
            st = os.stat(meta_path)
        kind = (meta.get("agentType") or "агент").split(":")[-1]
        found.append({"role": ROLES.get(kind, kind), "what": (meta.get("description") or "").strip(),
                      "done": bool(meta.get("finished")),
                      "started": getattr(st, "st_birthtime", st.st_mtime), "last": st.st_mtime})
    return sorted(found, key=lambda a: a["started"])


def progress(session_id):
    """-> (time of the session's last sign of life, what it last said or did).

    Reads only files Claude Code already writes, so watching costs no tokens.
    """
    main = transcript_path(session_id) if session_id else None
    if not main:
        return None, None
    files = [main] + glob.glob(os.path.join(main[:-len(".jsonl")], "**", "*.jsonl"), recursive=True)
    last = max(os.path.getmtime(f) for f in files if os.path.exists(f))
    said = did = None
    try:
        with open(main, "rb") as f:
            f.seek(max(0, os.path.getsize(main) - 400000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return last, None
    for line in reversed(lines):
        try:
            msg = json.loads(line).get("message") or {}
        except (ValueError, AttributeError):
            continue
        if msg.get("role") != "assistant" or not isinstance(msg.get("content"), list):
            continue
        for block in reversed(msg["content"]):
            if block.get("type") == "text" and block.get("text", "").strip() and not said:
                said = block["text"].strip()
            elif block.get("type") == "tool_use" and not did:
                did = (block.get("input") or {}).get("description")
        if said:
            break
    text = said or did
    if text:
        text = STATUS_RE.sub("", LINK_RE.sub("", text)).strip()[:500]
    return last, text

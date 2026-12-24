#!/usr/bin/env python3
"""Pretends to be `claude -p`: records how it was called and prints a canned JSON result."""
import json, os, sys
args = sys.argv[1:]
prompt = args[args.index("-p") + 1]
if "get_brief once with" in prompt:   # the look for [ad audit] before a build: its own log, it is not a build
    with open(os.environ["FAKE_CLAUDE_LOG"] + ".briefs", "a") as f:
        f.write(prompt + "\n")
    if os.environ.get("FAKE_BRIEF") == "UNREAD":
        print(json.dumps([{"type": "result", "is_error": True, "result": "MRM is not connected"}]))
        sys.exit(1)
    text = json.dumps({"source_brief": os.environ.get("FAKE_BRIEF", "Three banners, please"), "content": ""})
    print(json.dumps([{"type": "user", "message": {"content": [
        {"type": "tool_result", "content": [{"type": "text", "text": text}]}]}},
        {"type": "result", "is_error": False, "result": "done"}]))
    sys.exit(0)
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as f:
    f.write(json.dumps({"args": args, "cwd": os.getcwd()}) + "\n")
if "--mcp-config" in args:   # the Lobby's campaign chat (sofia/lobby.py): say whose token the session got
    mcp = json.load(open(args[args.index("--mcp-config") + 1]))
    auth = mcp["mcpServers"]["mrm"]["headers"]["Authorization"]
    with open(os.environ["FAKE_CLAUDE_LOG"], "a") as f:
        f.write(json.dumps({"lobby_mcp": mcp}) + "\n")
    if "FAILS" in prompt:
        print(json.dumps({"type": "result", "is_error": True, "result": "MRM refused: not_permitted"}))
        sys.exit(1)
    print(json.dumps({"type": "result", "is_error": False,
                      "result": "Lobby answer with %s to: %s" % (auth, prompt.splitlines()[-1])}))
    sys.exit(0)
if "add_demo_link" in prompt or "set_status with" in prompt:
    mode = os.environ.get("FAKE_HANDIN", "")
    ok = not mode
    detail = ("" if ok else "set_status refused: error \"not_yours\", You aren't this ticket's designer "
              "in Design Production" if mode == "NOT_YOURS" else "checklist: add GIFs first")
    print(json.dumps({"type": "result", "is_error": False, "result": "ok", "structured_output": {
        "link_added": True, "status_set": ok, "detail": detail}}))
elif "presentation_summary once with that ticket_id" in prompt:   # the one-time showcase lookup
    ids = [line[2:] for line in prompt.splitlines() if line.startswith("- ")]
    print(json.dumps({"type": "result", "is_error": False, "result": "ok", "structured_output": {
        "showcases": [{"ticket_id": i, "slug": os.environ.get("FAKE_SHOWCASE") or None} for i in ids]}}))
elif "--json-schema" in args:
    tickets = json.load(open(os.environ["FAKE_TICKETS"]))
    for row in tickets:   # rows of the tests are the user's own unless they say otherwise
        if "designer_id" not in row and "assigned_to_id" not in row:
            row["designer_id"] = "c0ffee00-0000-4000-8000-00000000a11e"
    print(json.dumps({"type": "result", "is_error": False, "result": "ok",
                      "structured_output": {"tickets": tickets, "me": "c0ffee00-0000-4000-8000-00000000a11e"}}))
elif "LIMITED" in prompt and not os.path.exists(os.environ["FAKE_CLAUDE_LOG"] + ".limit-lifted"):
    print(json.dumps({"type": "result", "is_error": True,
                      "result": "You've hit your weekly limit · resets Nov 23 at 10pm"}))
    sys.exit(1)
elif "BROKEN" in prompt:
    print(json.dumps({"type": "result", "is_error": True,
                      "result": "Failed to authenticate: OAuth session expired"}))
    sys.exit(1)
elif "STALLS" in prompt and "--resume" not in args:
    print(json.dumps({"type": "result", "is_error": False,
                      "result": "Uploading to Flow: waiting for the publisher to report the link."}))
elif "--resume" in args and os.environ.get("FAKE_RESUME"):
    print(json.dumps({"type": "result", "is_error": False, "result": os.environ["FAKE_RESUME"]}))
elif "--resume" in args:
    print(json.dumps({"type": "result", "is_error": False, "session_id": args[args.index("--resume") + 1],
                      "result": "Fixed the headline.\nSOFIA_STATUS: done\nSOFIA_LINK: https://flow.example/c/1"}))
elif "ASKS" in prompt:
    print(json.dumps({"type": "result", "is_error": False,
                      "result": "Which video should I use?\nSOFIA_STATUS: question"}))
else:
    print(json.dumps({"type": "result", "is_error": False,
                      "result": "The campaign is ready. Stand-in: the video.\nSOFIA_STATUS: done\nSOFIA_LINK: https://flow.example/c/1"}))

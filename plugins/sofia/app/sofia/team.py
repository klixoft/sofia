"""Team mode (the user 2026-12-15): one Sofia works the tickets of every designer, not only her own MRM login's.

Off unless config `team` is true and `team_secret` is set. Then:

  - every MRM check keeps all tickets that have an owner: the board's designer, or, with no designer on the board,
    the ticket's own assignee (runner.owner). The people MRM ties to a ticket (designer, Account Manager, rep,
    contributors, assignee: MRM's own "my work" rule) come along in `people`, so the panel shows each person
    the tickets they are on;
  - a run on a ticket whose owner is not Sofia's own login acts in MRM AS THE OWNER: MRM gives Sofia a short-lived
    token for that person and that ticket (POST <lobby_api>/api/sofia/grant), written to a per-run MCP config that
    exists on disk only while the run goes. MRM checks each call against the owner's own permissions.

The token never passes through Redis or the panel. Standard library only.
"""
import json
import os
import urllib.error
import urllib.request

from . import config

SERVER = "mrm_owner"     # the per-run MRM server's name inside Claude Code
PURPOSES = ("build", "approve")


class NoAccess(Exception):
    """MRM did not give Sofia the owner's access: the run must not start as anyone else."""


def enabled(cfg):
    return bool(cfg.get("team") and cfg.get("team_secret") and cfg.get("lobby_api"))


def needs_owner(cfg, ticket, me):
    """The run must act as the ticket's owner: team mode, the ticket has an owner, and it is not Sofia's login."""
    owner = ticket.get("owner_id")
    return enabled(cfg) and bool(owner) and str(owner) != str(me or "")


def grant(cfg, ticket, purpose, minutes, opener=urllib.request.urlopen):
    """The owner's MRM token for this ticket, from MRM. Raises NoAccess with MRM's reason."""
    body = {"ticket_id": ticket.get("mrm_id") or ticket["id"], "user_id": ticket["owner_id"],
            "purpose": purpose, "minutes": int(minutes)}
    req = urllib.request.Request(
        cfg["lobby_api"].rstrip("/") + "/api/sofia/grant", data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Authorization": "Bearer " + cfg["team_secret"], "Content-Type": "application/json"})
    try:
        with opener(req, timeout=20) as r:
            g = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read().decode("utf-8")).get("detail") or ""
        except Exception:
            why = ""
        raise NoAccess("MRM said %d%s" % (e.code, (": " + str(why)[:200]) if why else ""))
    except (OSError, ValueError) as e:
        raise NoAccess("MRM did not answer (%s)" % e)
    if not g.get("token") or str((g.get("user") or {}).get("id")) != str(ticket["owner_id"]):
        raise NoAccess("MRM gave access for someone else")
    return g


def access(cfg, ticket, purpose, key, opener=urllib.request.urlopen):
    """A per-run MCP config acting as the ticket's owner: {"path", "server", "user"}. The caller deletes it
    (forget) when the run ends."""
    minutes = (cfg.get("run_timeout_minutes") or 240) + 15 if purpose == "build" else 30
    g = grant(cfg, ticket, purpose, minutes, opener)
    path = config.path("team", key.replace("/", "_").replace(":", "_"), "mcp.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    config.write_json(path, {"mcpServers": {SERVER: {
        "type": "http", "url": cfg["lobby_api"].rstrip("/") + "/mcp",
        "headers": {"Authorization": "Bearer " + g["token"]}}}}, private=True)
    return {"path": path, "server": SERVER, "user": g.get("user") or {}}


def forget(acc):
    """The token lives on disk only while its run goes."""
    path = acc.get("path") if isinstance(acc, dict) else acc
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def as_owner(cfg, acc):
    """The settings a run uses when it acts as the owner: every MRM tool name points at the per-run server."""
    return dict(cfg, mrm_server=acc["server"]) if acc else cfg


def mcp_args(cfg, acc):
    """Claude Code flags for a run acting as the owner: the per-run server on, Sofia's own MRM connector off."""
    if not acc:
        return []
    return ["--mcp-config", acc["path"], "--disallowedTools", "mcp__%s" % cfg["mrm_server"]]


def owner_note(acc):
    if not acc:
        return ""
    u = acc.get("user") or {}
    who = u.get("name") or u.get("email") or "the ticket's designer"
    return ("\n- MRM: use ONLY the `%s` MCP server. It acts as %s%s, this ticket's designer, with their own MRM "
            "permissions; if MRM refuses something, say so: it is their permission, not a fault to work around."
            % (SERVER, who, (" (%s)" % u["email"]) if u.get("email") and u.get("name") else ""))

"""Credits: what the campaigns cost, in our own unit (the user 2026-12-16: 1 credit = 15 cents of the API price).

Claude Code writes the API price of a session into every run's report (`total_cost_usd`, the whole session so far,
its subagents included), so a session costs its highest report and a ticket the sum of its sessions. The sum is kept
on the ticket (`spent`: session -> dollars). MRM checks and hand-ins are not counted: they build nothing.
"""
import glob

from . import config, runner


def collect(ticket):
    """Read the ticket's run reports into ticket["spent"]. What is already there never goes down."""
    spent = dict(ticket.get("spent") or {})
    for path in glob.glob(config.path("runs", glob.escape(ticket["id"]), "run-*.json")):
        result = runner.read_result(path) or {}
        cost, session = result.get("total_cost_usd"), result.get("session_id")
        if session and isinstance(cost, (int, float)) and cost > 0:
            spent[session] = max(spent.get(session, 0), round(cost, 4))
    ticket["spent"] = spent


def snapshot(cfg, state):
    """For the panel: credits used in all and per ticket owner (team mode), and the limits people have.
    Nobody in `limits` = unlimited."""
    total, owners = 0, {}
    for t in state["tickets"].values():
        usd = sum((t.get("spent") or {}).values())
        total += usd
        owner = (t.get("owner_email") or "").strip().lower()
        if owner and usd:
            owners[owner] = owners.get(owner, 0) + usd
    rate = cfg["credit_usd"]
    return {"used": round(total / rate), "owners": {k: round(v / rate) for k, v in owners.items()},
            "limits": {str(k).strip().lower(): v for k, v in (cfg.get("credit_limits") or {}).items()}}

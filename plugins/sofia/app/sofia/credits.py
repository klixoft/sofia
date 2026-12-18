"""Credits: what the campaigns cost, in our own unit (the user 2026-12-16: 1 credit = 15 cents of the API price).

Claude Code writes the API price of a session into every run's report (`total_cost_usd`, the whole session so far,
its subagents included), so a session costs its highest report and a ticket the sum of its sessions. The sum is kept
on the ticket (`spent`: session -> dollars).

The balance is monthly (the user 2026-12-18: the counter goes DOWN, 10,000 credits a month): `spent_month` on the
ticket keeps month -> dollars, each new dollar in the month its run ended; the panel shows the limit minus this month. MRM checks and hand-ins are not counted: they build nothing.
"""
import glob
import os
import time

from . import config, runner


def month_of(when=None):
    return time.strftime("%Y-%m", time.localtime(when))


def collect(ticket):
    """Read the ticket's run reports into ticket["spent"] and ["spent_month"]. What is already there never goes down."""
    old = ticket.get("spent") or {}
    spent, reports = dict(old), []
    for path in glob.glob(config.path("runs", glob.escape(ticket["id"]), "run-*.json")):
        result = runner.read_result(path) or {}
        cost, session = result.get("total_cost_usd"), result.get("session_id")
        if session and isinstance(cost, (int, float)) and cost > 0:
            spent[session] = max(spent.get(session, 0), round(cost, 4))
            reports.append((os.path.getmtime(path), session, cost))
    months = dict(ticket.get("spent_month") or {})
    if "spent_month" not in ticket:   # counted before months were kept: each report's own date says its month
        seen = {}
        for when, session, cost in sorted(reports):
            if cost > seen.get(session, 0):
                months[month_of(when)] = round(months.get(month_of(when), 0) + cost - seen.get(session, 0), 4)
                seen[session] = cost
    else:
        more = sum(spent.values()) - sum(old.values())
        if more > 0:
            months[month_of()] = round(months.get(month_of(), 0) + more, 4)
    ticket["spent"], ticket["spent_month"] = spent, months


def snapshot(cfg, state):
    """For the panel: credits used in all and this month, the monthly balance (`monthly`, None = unlimited) and the
    people who have their own (`limits`)."""
    tickets = state["tickets"].values()
    total = sum(usd for t in tickets for usd in (t.get("spent") or {}).values())
    month = sum((t.get("spent_month") or {}).get(month_of(), 0) for t in tickets)
    return {"used": round(total / cfg["credit_usd"]), "month": round(month / cfg["credit_usd"]),
            "monthly": cfg.get("credit_monthly"),
            "limits": {str(k).strip().lower(): v for k, v in (cfg.get("credit_limits") or {}).items()}}

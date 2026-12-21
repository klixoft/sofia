"""The MRM showcase of a ticket (https://mrm.sofiapulse.com/p/<slug>): its Flow demo link and the
client's comments per unit. MRM's connector gives the slug (presentation_summary) and the comments,
but not the demo link; the showcase's public API has both (2026-11-24, LinkedIn - Klever: Sofia had
no link and missed the client's copy changes)."""
import json
import re
import urllib.request

API = "https://mrm-api.sofiapulse.com/api/presentations/public/"   # MRM's new name (checked by MRM 2026-12-20)
SITE = "https://mrm.sofiapulse.com/p/"


def slug_of(text):
    """A slug, or a showcase URL -> the slug."""
    m = re.search(r"/p/([A-Za-z0-9_-]+)", text or "")
    return m.group(1) if m else (text or "").strip().strip("/")


def address(slug):
    """The showcase's page for a slug MRM gave, or "" for anything that is not a slug."""
    slug = slug_of(slug if isinstance(slug, str) else "")
    return SITE + slug if re.fullmatch(r"[A-Za-z0-9_-]{3,80}", slug) else ""


def get(url, opener=urllib.request.urlopen):
    with opener(urllib.request.Request(url, headers={"User-Agent": "sofia"}), timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def units(deck):
    """[(section, variant, name)] — a section with several variants numbers them like the showcase
    does («Display 300×250 #3»)."""
    out = []
    for i, s in enumerate(deck.get("sections") or []):
        variants = s.get("variants") or [{}]
        for j, v in enumerate(variants):
            name = s.get("label") or s.get("ad_size") or "Section %d" % (i + 1)
            if len(variants) > 1:
                name += " #%d" % (j + 1)
            out.append((i, j, name, v))
    return out


def revisions(deck, feedback, since=None):
    """Per unit: its state by the client's LATEST reaction, and the comments still to do — those
    after the unit's last approval that are not marked resolved. `since` (ISO time the ticket last
    went back to revision) splits them into this round and earlier ones."""
    rows = sorted(feedback or [], key=lambda r: r.get("created_at") or "")
    result = []
    for i, j, name, v in units(deck):
        mine = [r for r in rows if r.get("section_index") == i and (r.get("variant_index") or 0) == j]
        reactions = [r for r in mine if r.get("reaction")]
        latest = reactions[-1]["reaction"] if reactions else None
        last_ok = max([k for k, r in enumerate(mine) if r.get("reaction") == "approve"], default=-1)
        todo = []
        for r in mine[last_ok + 1:]:
            if r.get("resolved_at") or not (r.get("comment") or "").strip():
                continue
            todo.append({"at": r.get("created_at"), "reaction": r.get("reaction") or "comment",
                         "round": "this" if not since or (r.get("created_at") or "") >= since else "earlier",
                         "comment": r["comment"].strip()})
        result.append({"unit": name, "state": latest or "no reaction",
                       "flow_mockup_id": v.get("flow_mockup_id"), "flow_title": v.get("flow_title"),
                       "todo": todo if latest != "approve" else []})
    return result


def report(slug, since=None, opener=urllib.request.urlopen):
    slug = slug_of(slug)
    deck = get(API + slug, opener)
    feedback = get(API + slug + "/feedback", opener)
    return {"showcase": SITE + slug, "demo_url": deck.get("demo_url"), "title": deck.get("title"),
            "units": revisions(deck, feedback, since)}


def main(argv):
    """sofia showcase <slug|url> [--since ISO]"""
    if not argv:
        print("sofia showcase <slug|showcase url> [--since 2026-11-24T15:52]")
        return 2
    since = argv[argv.index("--since") + 1] if "--since" in argv[:-1] else None
    print(json.dumps(report(argv[0], since), ensure_ascii=False, indent=1))
    return 0

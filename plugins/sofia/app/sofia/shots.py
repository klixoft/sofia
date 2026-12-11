"""Banner pictures for the web panel (the user 2026-12-11: next to a ticket's chat, the banners that were built —
one at a time, arrows, thumbnails; not an embedded Flow page).

banner-kit leaves one screenshot per unit in the project folder: flow-components/<slug>-brief/shots/<unit>.png
(the `sheet-*` files there are contact sheets, the subfolders are drafts and earlier rounds). Once a minute this
module finds every ticket's latest project folder, sends the pictures it has not sent yet to the panel
(POST <panel>/api/shot, which puts them into Vercel Blob) and keeps the list the ticket card carries.

Sofia only connects out. The panel's address is `panel_url` of the config, else the one the panel itself wrote into
the shared Redis (sofia:panel). The upload is allowed by a key Sofia writes into that Redis (sofia:upkey): whoever
can read the Redis is already trusted with everything the panel shows. Standard library only.
"""
import glob
import hashlib
import json
import os
import re
import secrets
import struct
import threading
import time
import traceback
import urllib.request

from . import config, runner

EVERY = 60                      # seconds between looks at the project folders
MAX_SHOTS = 40                  # per ticket
MAX_BYTES = 4 * 1024 * 1024     # a Vercel function takes 4.5 MB at most
NOT_BUILT = ("backlog", "hold")
EXTENSIONS = (".png", ".jpg", ".jpeg")

BY_TICKET = {}                  # ticket id -> [{"name", "url", "w", "h"}], read by web.ticket_card


def log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "shots:", *parts, flush=True)


def files(folder):
    """The unit screenshots of a project folder, by name."""
    try:
        names = sorted(os.listdir(os.path.join(folder, "shots")))
    except OSError:
        return []
    out = [os.path.join(folder, "shots", n) for n in names
           if n.lower().endswith(EXTENSIONS) and not n.lower().startswith("sheet")]
    return [p for p in out if os.path.isfile(p)][:MAX_SHOTS]


def units(folder):
    """What the builders registered: [(unit folder name, unit name, [width, height])]."""
    out = []
    for p in glob.glob(os.path.join(folder, "register-*.json")):
        try:
            with open(p, encoding="utf-8") as fh:
                rows = json.load(fh)
        except (OSError, ValueError):
            continue
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and r.get("dir"):
                out.append((str(r["dir"]), str(r.get("name") or ""), r.get("size")))
    return sorted(out, key=lambda u: -len(u[0]))   # the longest folder name first: "300x600-video-showroom" before "showroom"


def picture_size(path):
    """A PNG's own width and height (the shots are PNGs); None for anything else."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return list(struct.unpack(">II", head[16:24]))
    except OSError:
        pass
    return None


def describe(path, registered):
    """The unit's name and the size it is shown at: from the register when the file is named after a unit, else the
    file's own name and pixels."""
    stem = os.path.splitext(os.path.basename(path))[0]
    for folder, name, size in registered:
        if stem == folder or stem.endswith("-" + folder):
            name = re.sub(r"\s*·\s*Flow components\s*$", "", name).strip() or stem
            if isinstance(size, list) and len(size) == 2 and all(isinstance(x, (int, float)) and x > 0 for x in size):
                return name, int(size[0]), int(size[1])
            break
    else:
        name = stem
    own = picture_size(path) or [0, 0]
    return name, own[0], own[1]


class Shots:
    def __init__(self, redis, cfg):
        self.redis, self.cfg = redis, cfg
        self.cache_path = config.path("shots.json")
        try:
            with open(self.cache_path, encoding="utf-8") as fh:
                self.sent = json.load(fh)          # "<path>|<mtime>|<size>" -> the picture's address
        except (OSError, ValueError):
            self.sent = {}
        self.key = None
        self.failing = False

    def panel(self):
        url = self.cfg.get("panel_url") or self.redis.pipeline(["GET", "sofia:panel"])[0]
        return str(url or "").rstrip("/")

    def upload(self, panel, path):
        with open(path, "rb") as fh:
            data = fh.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("picture over %d MB" % (MAX_BYTES // 1024 // 1024))
        if not self.key:
            self.key = secrets.token_urlsafe(32)
            self.redis.pipeline(["SET", "sofia:upkey", self.key])
        ext = ".png" if path.lower().endswith(".png") else ".jpg"
        req = urllib.request.Request(panel + "/api/shot", data=data, method="POST", headers={
            "Authorization": "Bearer " + self.key, "User-Agent": "sofia-relay",
            "Content-Type": "image/png" if ext == ".png" else "image/jpeg",
            "X-Name": hashlib.sha1(data).hexdigest() + ext})
        with urllib.request.urlopen(req, timeout=120) as r:
            url = json.loads(r.read().decode("utf-8")).get("url")
        if not (isinstance(url, str) and url.startswith("https://")):
            raise ValueError("the panel gave no address")
        return url

    def look(self):
        cfg, state = config.load_config(), config.load_state()
        fc = os.path.join(cfg.get("workspace") or "", "flow-components")
        panel, changed, seen = None, False, {}
        for t in list(state["tickets"].values()):
            if t.get("state") in NOT_BUILT:
                continue
            slug = runner.project_slug(t, cfg)
            if not slug:
                continue
            folder = os.path.join(fc, slug + "-brief")
            registered, rows = None, []
            for path in files(folder):
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                key = "%s|%d|%d" % (path, st.st_mtime, st.st_size)
                url = self.sent.get(key)
                if not url:
                    panel = panel or self.panel()
                    if not panel:
                        return   # nobody opened the panel yet, so its address is not known
                    try:
                        url = self.upload(panel, path)
                    except ValueError as e:
                        log("skipped", path, "-", e)
                        continue
                    self.sent[key], changed = url, True
                    log("sent", os.path.basename(folder), os.path.basename(path))
                if registered is None:
                    registered = units(folder)
                name, w, h = describe(path, registered)
                rows.append({"name": name, "url": url, "w": w, "h": h})
                seen[key] = url
            if rows:
                BY_TICKET[t["id"]] = rows
            else:
                BY_TICKET.pop(t["id"], None)
        if changed or set(seen) != set(self.sent):   # also forgets the pictures of folders that are gone
            self.sent = seen
            tmp = self.cache_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.sent, fh)
            os.replace(tmp, self.cache_path)

    def run(self):
        while True:
            try:
                self.look()
                self.failing = False
            except Exception as e:
                if not self.failing:
                    log("failed (will keep trying):", repr(e)[:300], traceback.format_exc()[-600:])
                self.failing = True
                self.key = None   # a rejected key is written again next time
            time.sleep(EVERY)


def start(redis, cfg):
    threading.Thread(target=Shots(redis, cfg).run, name="sofia-shots", daemon=True).start()

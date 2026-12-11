/* eslint-disable @typescript-eslint/no-explicit-any */
// The web panel's script: a board of project cards in four columns, and a drawer with one project's chat that
// opens when a card is clicked. There is no general channel: what Sofia says about no one ticket is under the bell.
// Files go to Vercel Blob first; the banners say when Sofia's computer is offline; a team member's messages show
// who wrote them; the signed-in address is in the header.
import { upload } from "@vercel/blob/client";

/** The floating "new request" orb, after React Bits' Crystalized Ball: a dark glass ball, a thin calm
 *  violet ring, and fine glowing dust that lies in the bottom of the ball and swirls with the cursor
 *  (canvas 2D, no library). Still when the tab is hidden or motion is reduced. */
function orb(canvas: HTMLCanvasElement): () => void {
  const g = canvas.getContext("2d");
  if (!g) return () => {};
  const size = canvas.width, c = size / 2, R = size * 0.34, px = size / 112;   // px: one CSS pixel
  let seed = 11;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  // dust: points inside the ball, far denser toward the bottom, each on its own circle around the vertical axis
  const dust = Array.from({ length: 1500 }, () => {
    const y = 1 - 1.9 * Math.pow(rnd(), 2.3);                 // 1 = bottom … -0.9 = near the top
    const reach = Math.sqrt(Math.max(0, 1 - y * y));
    return { y, r: reach * Math.sqrt(rnd()), a: rnd() * 6.283, v: 0.25 + rnd() * 0.6, tw: rnd() * 6.283, big: rnd() > 0.93, hot: rnd() > 0.75 };
  });
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let frame = 0, last = 0, turn = 0, spin = 0, lean = 0, leanTo = 0, mx = 0, boost = 1;

  function rim(width: number, color: string) {
    g!.beginPath(); g!.arc(c, c, R, 0, 6.283); g!.lineWidth = width * px; g!.strokeStyle = color; g!.stroke();
  }

  function draw(ms: number) {
    const t = ms / 1000, dt = Math.min(0.05, last ? t - last : 0.016); last = t;
    spin *= Math.pow(0.12, dt); turn += dt * (0.35 * boost + spin); lean += (leanTo - lean) * Math.min(1, dt * 4);

    g!.clearRect(0, 0, size, size);
    g!.shadowBlur = 0;
    const glass = g!.createRadialGradient(c, c + R * 0.55, R * 0.1, c, c, R);       // black glass, a faint glow from the dust below
    glass.addColorStop(0, "#241a45"); glass.addColorStop(0.55, "#110c22"); glass.addColorStop(1, "#0a0714");
    g!.fillStyle = glass; g!.beginPath(); g!.arc(c, c, R, 0, 6.283); g!.fill();

    g!.save(); g!.beginPath(); g!.arc(c, c, R - px, 0, 6.283); g!.clip();
    for (const p of dust) {
      const a = p.a + turn * p.v, depth = Math.sin(a);                              // depth: -1 far … 1 near
      const x = Math.cos(a) * p.r + lean * (0.25 + 0.2 * depth) * (0.4 + 0.6 * Math.max(0, p.y));
      if (x * x + p.y * p.y > 0.96) continue;
      const glow = (0.45 + 0.35 * depth) * (0.6 + 0.4 * Math.sin(t * 2.4 + p.tw));
      g!.globalAlpha = Math.max(0.08, Math.min(1, glow + (p.big ? 0.3 : 0)));
      g!.fillStyle = p.big ? "#ffffff" : p.hot ? "#cdb8ff" : "#8f63f4";
      const s = (p.big ? 1.25 : 0.7) * px * (0.8 + 0.25 * depth);
      g!.fillRect(c + x * R - s / 2, c + p.y * R * 0.97 - s / 2, s, s);
    }
    g!.restore(); g!.globalAlpha = 1;

    rim(2.6, "rgba(130,77,241,.35)");                                               // a calm ring in the brand violet
    rim(1.2, "#a882f5");
    g!.shadowBlur = 0;
    if (!still && !document.hidden) frame = requestAnimationFrame(draw);
  }

  const wake = () => { if (!still && !document.hidden) { cancelAnimationFrame(frame); last = 0; frame = requestAnimationFrame(draw); } };
  // the dust follows the cursor: moving it sideways stirs the ball, and the dust leans to the cursor's side
  const move = (e: PointerEvent) => {
    const box = canvas.getBoundingClientRect(), dx = e.clientX - mx; mx = e.clientX;
    const near = Math.max(0, 1 - Math.hypot(e.clientX - (box.left + box.width / 2), e.clientY - (box.top + box.height / 2)) / 420);
    spin = Math.max(-7, Math.min(7, spin + dx * 0.035 * near));
    leanTo = Math.max(-1, Math.min(1, (e.clientX - (box.left + box.width / 2)) / 260)) * near;
  };
  const host = canvas.parentElement!;
  host.onmouseenter = () => { boost = 2.4; }; host.onmouseleave = () => { boost = 1; };
  document.addEventListener("visibilitychange", wake);
  document.addEventListener("pointermove", move, { passive: true });
  draw(0); wake();
  return () => { cancelAnimationFrame(frame); document.removeEventListener("visibilitychange", wake); document.removeEventListener("pointermove", move); };
}

const FIND = `<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="9" cy="9" r="5.5"/><path d="M13.2 13.2 17 17"/></svg>`;
const ARROW = `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m8 4.5 5.5 5.5L8 15.5"/></svg>`;
const CLOSE = `<svg viewBox="0 0 20 20" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M5 5l10 10M15 5 5 15"/></svg>`;

type Column = { key: string; title: string; groups: string[]; empty: string };
const COLUMNS: Column[] = [
  { key: "todo", title: "To do", groups: ["new", "queue", "manual"], empty: "No tickets are waiting. Check MRM to look for new ones." },
  { key: "work", title: "Building", groups: ["work"], empty: "Sofia is not building anything right now." },
  { key: "you", title: "Needs you", groups: ["you"], empty: "Nothing is waiting for your answer or review." },
  { key: "done", title: "Done", groups: ["done"], empty: "Approved projects appear here." },
];
const SEEN_KEY = "sofia:notices-seen";
const DRAFTS_KEY = "sofia:request-drafts";

type Me = { email: string; name: string; image: string };

export function start(me: Me): () => void {
  const $ = (s: string) => document.querySelector(s) as any;
  let S: any = null, sel: string | null = decodeURIComponent(location.hash.slice(1)) || null, file: File | null = null;
  let lastFeed = "", lastBoard = "", lastNotices = "", lastModels = "", busy = false, noticesOpen = false, modelsOpen = false;
  // a placeholder stays on one line: cut to the field's width, with an ellipsis (CSS cannot do it in a textarea)
  let phText = "", phCtx: any = null;
  function fitPlaceholder() {
    const el = $("#text"), cs = getComputedStyle(el);
    const room = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 2;
    phCtx = phCtx || document.createElement("canvas").getContext("2d");
    phCtx.font = cs.font || (cs.fontSize + " " + cs.fontFamily);
    let text = phText, n = text.length;
    if (room > 0 && phCtx.measureText(text).width > room) {
      while (n > 1 && phCtx.measureText(text.slice(0, n).trimEnd() + "…").width > room) n--;
      text = text.slice(0, n).trimEnd() + "…";
    }
    el.placeholder = text;
  }
  window.addEventListener("resize", fitPlaceholder);
  const onResize = () => fit();
  window.addEventListener("resize", onResize);
  const esc = (s: any) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" } as any)[c]);
  const linkify = (s: any) => esc(s).replace(/https?:\/\/[^\s<]+[^\s<.,;:!?)\]]/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
  const plain = (s: any) => String(s ?? "").replace(/^[^\p{L}\p{N}]+/u, "");   // Sofia's button texts start with an emoji
  const hm = (t: number) => t ? new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "—";
  const when = (t: number) => { const d = new Date(t * 1000), now = new Date(); return d.toDateString() === now.toDateString() ? hm(t) : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + " " + hm(t); };
  const due = (d: string) => { const x = new Date(d); return isNaN(+x) ? d : x.toLocaleDateString("en-GB", { day: "numeric", month: "short" }); };
  function toast(t: string) { if (!t) return; const el = $("#toast"); el.textContent = t; el.classList.add("show"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("show"), 2600); }
  async function api(path: string, body?: any) {
    const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Sofia": "1" }, body: JSON.stringify(body) } : { cache: "no-store" });
    if (r.status === 401) { location.href = "/api/auth/signin"; throw new Error("signed out"); }
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.status);
    return r.json();
  }
  async function command(cmd: string) { try { await api("/api/command", { cmd }); soon(); } catch (e: any) { toast("Failed: " + e.message); } }
  async function press(data: string, message_id: number | null, confirmText?: string) {
    if (confirmText && !confirm(confirmText)) return;
    toast("Sent to Sofia…");
    try { const r = await api("/api/press", { data, message_id }); toast(r.note || "Done"); } catch (e: any) { toast("Failed: " + e.message); }
    soon();
  }
  function soon() { setTimeout(load, 1500); setTimeout(load, 4000); }
  function select(id: string | null) {
    sel = id; history.replaceState(null, "", id ? "#" + encodeURIComponent(id) : location.pathname + location.search);
    lastFeed = ""; lastBoard = "";
    if (id) { const t = S && S.tickets && S.tickets.find((x: any) => x.id === id); if (t) drawer(t, []); }
    else closeDrawer();
    load();
  }

  // ---------- new request (a preview: MRM cannot take the brand, agency and brief yet, so it stays a draft) ----------
  let req: string | null = null, reqFiles: string[] = [];
  const drafts = (): any[] => { try { return JSON.parse(localStorage.getItem(DRAFTS_KEY) || "[]"); } catch { return []; } };
  const saveDrafts = (list: any[]) => { localStorage.setItem(DRAFTS_KEY, JSON.stringify(list)); lastBoard = ""; if (S && !S.waiting) render(); };
  const picked = (box: string) => [...document.querySelectorAll<HTMLInputElement>(box + " input:checked")].map((el) => el.value);
  const pick = (box: string, values: string[]) => document.querySelectorAll<HTMLInputElement>(box + " input").forEach((el) => { el.checked = values.includes(el.value); });
  function fileList() {
    $("#rfilelist").innerHTML = reqFiles.map((n, i) => `<li>${esc(n)}<button type="button" class="btn icon quiet" data-unfile="${i}" aria-label="Remove ${esc(n)}">×</button></li>`).join("");
    $("#rfilelist").querySelectorAll("[data-unfile]").forEach((el: any) => el.onclick = () => { reqFiles.splice(+el.dataset.unfile, 1); fileList(); });
  }
  function openRequest(id: string | null) {
    if (sel) { sel = null; closeDrawer(); history.replaceState(null, "", location.pathname + location.search); }
    const d = id ? drafts().find((x) => x.id === id) : null;
    req = d ? d.id : "new";
    $("#reqtitle").textContent = d ? "Draft request" : "New request";
    $("#rbrand").value = d?.brand ?? ""; $("#ragency").value = d?.agency ?? ""; $("#rbrief").value = d?.brief ?? ""; $("#rdue").value = d?.due ?? "";
    pick("#rformats", d?.formats ?? ["Display", "OLV", "CTV"]); pick("#rreason", [d?.reason ?? "rfp"]); pick("#rpriority", [d?.priority ?? "medium"]);
    reqFiles = d?.files ? [...d.files] : []; fileList();
    $("#rdelete").hidden = !d;
    document.querySelectorAll("#reqform .bad").forEach((el) => el.classList.remove("bad"));
    const el = $("#reqdrawer"); el.classList.add("open"); el.setAttribute("aria-hidden", "false"); $("#scrim").classList.add("open");
    lastBoard = ""; if (S && !S.waiting) render();
    setTimeout(() => $("#rbrand").focus(), 60);
  }
  function closeRequest() {
    if (!req) return;
    req = null;
    const el = $("#reqdrawer"); el.classList.remove("open"); el.setAttribute("aria-hidden", "true");
    if (!sel) $("#scrim").classList.remove("open");
    lastBoard = ""; if (S && !S.waiting) render();
  }
  function submitRequest(e: Event) {
    e.preventDefault();
    const brand = $("#rbrand").value.trim(), brief = $("#rbrief").value.trim();
    $("#rbrand").classList.toggle("bad", !brand); $("#rbrief").classList.toggle("bad", !brief);
    if (!brand || !brief) { toast(!brand ? "Name the brand" : "Say what you need"); (!brand ? $("#rbrand") : $("#rbrief")).focus(); return; }
    const list = drafts(), id = req && req !== "new" ? req : "draft-" + Date.now();
    const draft = { id, brand, agency: $("#ragency").value.trim(), brief, formats: picked("#rformats"), reason: picked("#rreason")[0] || "rfp",
      priority: picked("#rpriority")[0] || "medium", due: $("#rdue").value, files: reqFiles, at: Date.now() / 1000 };
    const i = list.findIndex((x) => x.id === id);
    if (i >= 0) list[i] = draft; else list.unshift(draft);
    closeRequest(); saveDrafts(list);
    toast("Saved as a draft. It goes to MRM once this form is connected.");
  }
  const draftCard = (d: any) => `<article class="card draft ${req === d.id ? "sel" : ""}" data-draft="${esc(d.id)}" tabindex="0" role="button" aria-label="Open the draft request for ${esc(d.brand)}">
      <div class="tags"><span class="tag">Draft</span><span class="tag ${d.reason === "proactive" ? "proactive" : "ready"}">${d.reason === "proactive" ? "Proactive" : "RFP"}</span>${d.priority === "high" ? gauge("high") : ""}${d.due ? `<span class="due">Due ${esc(due(d.due))}</span>` : ""}</div>
      <h3>${esc(d.brand)}${d.agency ? " - " + esc(d.agency) : ""}</h3>
      <p class="brief">${esc(d.brief)}</p>
      <p class="state"><i></i>Not sent to MRM yet${d.formats.length ? " · " + esc(d.formats.join(", ")) : ""}</p>
    </article>`;

  // the priority as a small gauge: how far the arc is filled and where the needle points
  function gauge(priority: any) {
    const p = String(priority ?? "").toLowerCase();
    const level = /urgent|critical/.test(p) ? 3 : /high/.test(p) ? 2 : /medium|normal/.test(p) ? 1 : /low/.test(p) ? 0 : -1;
    if (level < 0) return "";
    const [name, fill, angle] = ([["low", 26, 152], ["medium", 55, 84], ["high", 82, 34], ["urgent", 100, 6]] as [string, number, number][])[level];
    const a = angle * Math.PI / 180, x = (12 + Math.cos(a) * 7.4).toFixed(2), y = (13 - Math.sin(a) * 7.4).toFixed(2);
    const label = name[0].toUpperCase() + name.slice(1) + " priority";
    return `<span class="gauge ${name}" title="${label}" role="img" aria-label="${label}"><svg viewBox="0 0 24 16" width="24" height="16" fill="none" stroke-linecap="round">
      <path class="track" d="M2.5 13A9.5 9.5 0 0 1 21.5 13" stroke-width="3.2"/>
      <path class="fill" d="M2.5 13A9.5 9.5 0 0 1 21.5 13" stroke-width="3.2" pathLength="100" stroke-dasharray="${fill} 100"/>
      <path class="needle" d="M12 13L${x} ${y}" stroke-width="1.7"/><circle class="hub" cx="12" cy="13" r="2"/></svg></span>`;
  }

  const tagsOf = (t: any) => [
    `<span class="tag ${t.brief}">${esc(t.brief_label)}</span>`,
    t.rework ? `<span class="tag rework">Rework</span>` : "",
    t.board ? `<span class="tag">${esc(t.board)}</span>` : "",
    gauge(t.priority),
  ].filter(Boolean).join("");
  const statusOf = (t: any) => t.state === "running"
    ? `Building for ${t.minutes ?? 0} min${t.quiet ? `, quiet for ${t.quiet} min` : ""}`
    : t.label;
  const tone = (t: any) => t.state === "failed" ? "failed" : t.group;

  // the two places a finished project can be opened: the campaign's preview in Flow, and its showcase in MRM
  const linksOf = (t: any) => (t.showcase ? `<a class="flow" href="${esc(t.showcase)}" target="_blank" rel="noopener">Open Showcase</a>` : "")
    + (t.link ? `<a class="flow" href="${esc(t.link)}" target="_blank" rel="noopener">Open in Flow</a>` : "");

  // the order inside a column: the nearest due date first (no date last), then the higher priority
  const rank = (p: any) => { const x = String(p ?? "").toLowerCase(); return /urgent|critical/.test(x) ? 0 : /high/.test(x) ? 1 : /low/.test(x) ? 3 : 2; };
  const dueAt = (d: any) => { const x = d ? +new Date(d) : NaN; return isNaN(x) ? Infinity : x; };
  const byDue = (a: any, b: any) => { const x = dueAt(a.due), y = dueAt(b.due); return (x === y ? 0 : x - y) || rank(a.priority) - rank(b.priority); };

  // the search of one column: its words are kept here while the column's search is open
  const finding: Record<string, string> = {};
  function filter(key: string) {
    const col = document.querySelector(`.col.${key}`) as any;
    if (!col) return;
    const words = (finding[key] ?? "").toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    const cards = [...col.querySelectorAll(".card")] as any[];
    for (const el of cards) {
      const text = el.textContent.toLowerCase(), hit = words.every((w) => text.includes(w));
      el.hidden = !hit; if (hit) shown++;
    }
    let none = col.querySelector(".nomatch");
    if (cards.length && !shown) {
      if (!none) { none = document.createElement("p"); none.className = "none nomatch"; none.textContent = "Nothing matches."; col.querySelector(".cards").append(none); }
    } else none?.remove();
    col.querySelector("[data-find]")?.classList.toggle("on", key in finding);
  }
  function find(key: string, open: boolean) {
    const box = document.querySelector(`.find[data-col=${key}]`) as any;
    if (open) finding[key] = finding[key] ?? ""; else delete finding[key];
    if (!box) return;
    box.hidden = !open;
    const input = box.querySelector("input");
    if (open) input.focus(); else input.value = "";
    filter(key);
  }

  function card(t: any) {
    const main = t.actions.filter((a: any) => a.style === "primary" || a.data.startsWith("mn:"));
    const acts = main.map((a: any) => `<button class="btn small ${a.style}" data-tid="${esc(t.id)}" data-act="${t.actions.indexOf(a)}">${esc(plain(a.text))}</button>`).join("");
    const step = t.state === "running" && t.progress ? `<p class="step">${esc(t.progress.split("\n")[0])}</p>` : "";
    return `<article class="card ${tone(t)} ${sel === t.id ? "sel" : ""}" data-id="${esc(t.id)}" tabindex="0" role="button" aria-label="Open the chat for ${esc(t.title)}">
      <div class="tags">${tagsOf(t)}${t.due ? `<span class="due">Due ${esc(due(t.due))}</span>` : ""}</div>
      <h3>${esc(t.title)}</h3>
      <p class="state"><i></i>${esc(statusOf(t))}</p>${step}
      ${acts || linksOf(t) ? `<div class="foot">${acts}<span class="links">${linksOf(t)}</span></div>` : ""}
    </article>`;
  }

  // The banners of the ticket's Flow campaign, left of the chat: one live banner at a time, arrows, thumbnails.
  // /api/banners reads Flow's own list of the campaign's units; each is shown from the address Flow serves it at.
  const banners: Record<string, { at: number; list: any[] | null }> = {};
  const shotAt: Record<string, number> = {};
  let stageKey = "", stageOf: any = null;
  const SANDBOX = "allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms";
  const listOf = (t: any) => (t?.link && banners[t.link]?.list) || [];
  function ask(t: any) {
    const link = t.link, had = banners[link];
    if (!link || (had && Date.now() - had.at < 30000)) return;
    banners[link] = { at: Date.now(), list: had ? had.list : null };
    api("/api/banners?link=" + encodeURIComponent(link)).then((r: any) => {
      banners[link] = { at: Date.now(), list: r.banners || [] };
      if (stageOf && stageOf.link === link && sel === stageOf.id) stage(stageOf);
    }).catch(() => {});
  }
  function fit() {
    const st = $("#stage"), box = st.querySelector(".pic"), fr = st.querySelector(".pic iframe") as HTMLElement | null;
    if (!box || !fr) return;
    const w = +fr.dataset.w!, h = +fr.dataset.h!;
    const k = Math.min(1, box.clientWidth / w, box.clientHeight / h) || 1;
    const hold = fr.parentElement as HTMLElement;
    hold.style.width = w * k + "px"; hold.style.height = h * k + "px"; fr.style.transform = `scale(${k})`;
    st.querySelector(".shead em").textContent = k < 0.995 ? Math.round(k * 100) + "%" : "";
  }
  function showShot(i: number) {
    const t = stageOf, list = listOf(t);
    if (!list.length) return;
    i = (i + list.length) % list.length; shotAt[t.id] = i;
    const b = list[i], st = $("#stage"), box = st.querySelector(".pic");
    if (box.dataset.url !== b.url) {   // a new banner only: the 3 s refresh must not reload a playing one
      box.dataset.url = b.url;
      box.innerHTML = `<div class="hold"><iframe src="${esc(b.url)}" width="${b.w}" height="${b.h}" data-w="${b.w}" data-h="${b.h}" sandbox="${SANDBOX}" allow="autoplay; fullscreen" title="${esc(b.name)}" scrolling="no"></iframe></div>`;
    }
    st.querySelector(".shead b").textContent = b.name;
    st.querySelector(".shead span").textContent = `${b.channel ? b.channel + " · " : ""}${b.w}×${b.h} · ${i + 1} of ${list.length}`;
    st.querySelectorAll(".thumbs button").forEach((el: any, n: number) => {
      el.classList.toggle("on", n === i); el.setAttribute("aria-current", n === i ? "true" : "false");
      if (n === i) el.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
    fit();
  }
  function stage(t: any) {
    stageOf = t; ask(t);
    const list = listOf(t), st = $("#stage");
    $("#drawer").classList.toggle("wide", list.length > 0); st.hidden = !list.length;
    if (!list.length) { if (stageKey) { stageKey = ""; st.innerHTML = ""; } return; }
    const key = t.id + "|" + list.map((x: any) => x.url).join("|");
    if (key === stageKey) return;
    stageKey = key;
    const many = list.length > 1;
    const tile = (x: any, n: number) => { const k = Math.min(64 / x.w, 40 / x.h); return `<button data-shot="${n}" title="${esc(x.name)}" aria-label="${esc(x.name)}"><i style="width:${Math.max(8, Math.round(x.w * k))}px;height:${Math.max(6, Math.round(x.h * k))}px"></i><span>${x.w}×${x.h}</span><small>${esc(x.name.replace(/^\s*\d+\s*[x×]\s*\d+\s*/i, "") || x.channel)}</small></button>`; };
    st.innerHTML = `<header class="shead"><b></b><em></em><span></span></header>
      <div class="view">${many ? `<button class="btn icon nav prev" aria-label="Previous banner">${ARROW}</button>` : ""}<div class="pic"></div>${many ? `<button class="btn icon nav next" aria-label="Next banner">${ARROW}</button>` : ""}</div>
      ${many ? `<div class="thumbs">${list.map(tile).join("")}</div>` : ""}`;
    st.querySelectorAll("[data-shot]").forEach((el: any) => el.onclick = () => showShot(+el.dataset.shot));
    if (many) { st.querySelector(".prev").onclick = () => showShot(shotAt[t.id] - 1); st.querySelector(".next").onclick = () => showShot(shotAt[t.id] + 1); }
    showShot(Math.min(shotAt[t.id] || 0, list.length - 1));
  }

  function drawer(t: any, feed: any[]) {
    const d = $("#drawer");
    stage(t);
    d.classList.add("open"); d.setAttribute("aria-hidden", "false"); $("#scrim").classList.add("open");
    d.dataset.tone = tone(t);
    $("#dtitle").textContent = t.title;
    $("#dtags").innerHTML = tagsOf(t) + (t.due ? `<span class="due">Due ${esc(due(t.due))}</span>` : "");
    $("#dstatus").innerHTML = `<i></i>${esc(statusOf(t))}${t.state === "running" && t.progress ? `<span>${esc(t.progress.split("\n")[0])}</span>` : ""}`;
    if ($("#dlink").innerHTML !== linksOf(t)) $("#dlink").innerHTML = linksOf(t);
    const acts = t.actions.map((a: any, i: number) => `<button class="btn small ${a.style}" data-act="${i}">${esc(plain(a.text))}</button>`).join("");
    if ($("#dacts").innerHTML !== acts) {
      $("#dacts").innerHTML = acts;
      $("#dacts").querySelectorAll("[data-act]").forEach((el: any) => el.onclick = () => { const a = t.actions[+el.dataset.act]; press(a.data, null, a.confirm); });
    }
    phText = "Revisions or an answer for “" + t.title + "”…";
    fitPlaceholder();
    const key = t.id + JSON.stringify(feed.map((m: any) => [m.id, m.buttons]));
    if (key !== lastFeed) {
      const f = $("#feed"), atBottom = f.scrollHeight - f.scrollTop - f.clientHeight < 60 || !lastFeed.startsWith(t.id);
      lastFeed = key;
      f.innerHTML = feed.length ? feed.map(message).join("")
        : `<div class="empty">No messages about this project yet.<br>Write your revisions or an answer below and Sofia passes them to its session.</div>`;
      f.querySelectorAll("[data-mid]").forEach((el: any) => el.onclick = () => press(el.dataset.data, +el.dataset.mid));
      if (atBottom) f.scrollTop = f.scrollHeight;
    }
  }
  function closeDrawer() {
    const d = $("#drawer"); d.classList.remove("open"); d.setAttribute("aria-hidden", "true"); $("#scrim").classList.remove("open");
    stageOf = null; stageKey = ""; $("#stage").innerHTML = "";   // a playing banner stops with the window
  }
  const message = (m: any) => `<div class="msg ${m.from === "user" ? "user" : ""}">${m.by ? `<b class="by">${esc(m.by)}</b>` : ""}${linkify(m.text)}${
    m.buttons && m.buttons.length ? `<div class="mbtns">${m.buttons.flat().map((b: any) => `<button class="btn small" data-mid="${m.id}" data-data="${esc(b.callback_data)}">${esc(plain(b.text))}</button>`).join("")}</div>` : ""
  }<span class="when">${when(m.time)}</span></div>`;

  function notices(list: any[]) {
    const seen = +(localStorage.getItem(SEEN_KEY) || 0);
    const fresh = list.filter((m) => m.time > seen).length;
    if (noticesOpen && list.length) localStorage.setItem(SEEN_KEY, String(list[list.length - 1].time));
    const n = $("#belln"); n.textContent = fresh && !noticesOpen ? String(fresh) : ""; n.hidden = !fresh || noticesOpen;
    const key = JSON.stringify(list.map((m) => [m.id, m.buttons]));
    if (key === lastNotices) return;
    lastNotices = key;
    const box = $("#noticelist");
    box.innerHTML = list.length ? list.slice().reverse().map(message).join("")
      : `<div class="empty">No problems. Sofia writes here only when something needs you and is not about one project: an error, a failed MRM check, a usage limit.</div>`;
    box.querySelectorAll("[data-mid]").forEach((el: any) => el.onclick = () => press(el.dataset.data, +el.dataset.mid));
  }
  function toggleNotices(open: boolean) {
    noticesOpen = open; $("#notices").hidden = !open; $("#bell").setAttribute("aria-expanded", String(open));
    if (S && !S.waiting) notices(S.notices || []);
  }

  // the signed-in person: their photo from the sign-in (Google, Microsoft), or their initials
  function avatar() {
    const el = $("#me"), who = me.name || me.email;
    const letters = (me.name ? me.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("") : me.email.slice(0, 1)).toUpperCase();
    el.title = me.name ? me.name + " · " + me.email : me.email;
    el.textContent = letters;
    if (!me.image) return;
    const img = new Image();
    img.alt = who; img.referrerPolicy = "no-referrer";
    img.onload = () => { el.textContent = ""; el.appendChild(img); };
    img.src = me.image;
  }
  avatar();
  function toggleModels(open: boolean) {
    modelsOpen = open; $("#modelmenu").hidden = !open; $("#model").setAttribute("aria-expanded", String(open));
  }

  function render() {
    const s = S;
    if (s.waiting) {
      $("#alive").className = "down"; $("#status").textContent = "Not connected";
      $("#banners").innerHTML = `<div class="banner warn">Sofia has not connected to this panel yet. On her computer: <code>sofia relay &lt;.env file&gt;</code>, then <code>sofia restart</code>.</div>`;
      $("#board").innerHTML = `<div class="empty wide">Waiting for Sofia…</div>`;
      return;
    }
    $("#alive").className = !s.alive ? "down" : s.paused ? "paused" : "";
    $("#status").textContent = !s.connected ? "Offline" : !s.alive ? "Not responding" : s.paused ? "Paused" : "";   // online: the green dot on the logo says it
    const why = ({ limit: "Claude usage limit reached", user: "by you", sofia: "stopped after a failure" } as any)[s.paused_by] || "";
    const pb = $("#pause");
    pb.textContent = s.paused ? "Resume" : "Pause";
    pb.title = s.paused ? "Take new tickets again" : "Take no new tickets: Sofia finishes what she started and still applies your revisions";
    pb.onclick = () => command(s.paused ? "/ready" : "/pause");
    document.querySelectorAll<HTMLButtonElement>(".seg button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === s.mode); b.onclick = () => { if (b.dataset.mode !== s.mode) command("/" + b.dataset.mode); }; });
    const current = s.model || "default";
    const picked = s.models.find((x: any) => x.value === current);
    $("#modelname").textContent = "Coordinator: " + (picked ? picked.label : current);
    const options = s.models.map((x: any) => `<button role="option" aria-selected="${x.value === current}" data-model="${esc(x.value)}">${esc(x.label)}</button>`).join("");
    if (options !== lastModels) {
      lastModels = options; $("#modelmenu").innerHTML = options;
      $("#modelmenu").querySelectorAll("[data-model]").forEach((el: any) => el.onclick = () => { toggleModels(false); if (el.dataset.model !== current) press("md:" + el.dataset.model, null); });
    }
    let b = "";
    if (!s.connected) b += `<div class="banner bad">Sofia is offline${s.seen ? " since " + esc(when(s.seen)) : ""}: her computer is off or asleep, or Sofia is stopped. What you send now waits until she is back.</div>`;
    else if (!s.alive) b += `<div class="banner bad">Sofia's computer is online but her dispatcher is not responding. On that computer: <code>sofia restart</code></div>`;
    if (s.paused) b += `<div class="banner warn">Paused (${esc(why)}): no new tickets${s.paused_by === "user" ? "; started work is finished and your revisions are applied" : ""}. Press “Resume” to go on.</div>`;
    if (s.poll_error) b += `<div class="banner bad">MRM did not answer: ${esc(s.poll_error)}</div>`;
    if ($("#banners").innerHTML !== b) $("#banners").innerHTML = b;

    const running = s.tickets.filter((t: any) => t.state === "running").length;
    const html = COLUMNS.map((col) => {
      const ts = s.tickets.filter((t: any) => col.groups.includes(t.group)).sort(byDue);
      const mine = (col.key === "todo" ? drafts() : []).sort(byDue);
      const untaken = ts.filter((t: any) => t.group === "new").length;
      const count = col.key === "work" ? `${running} of ${s.max_parallel}` : String(ts.length + mine.length);
      const tools = `<span class="tools">${col.key === "todo" && untaken > 1 ? `<button class="btn small" data-press="takeall">Take all</button>` : ""}<button class="btn small quiet icon" data-find="${col.key}" aria-label="Search in ${col.title}" title="Search">${FIND}</button></span>`;
      return `<section class="col ${col.key}${ts.length ? " has" : ""}" aria-label="${col.title}">
        <header><h2>${col.title}</h2><span class="n">${count}</span>${tools}</header>
        <label class="find" data-col="${col.key}"${col.key in finding ? "" : " hidden"}>${FIND}<input type="search" placeholder="Search ${col.title}" aria-label="Search in ${col.title}" autocomplete="off" spellcheck="false"><button type="button" class="x" aria-label="Close the search">${CLOSE}</button></label>
        <div class="cards">${ts.length + mine.length ? mine.map(draftCard).join("") + ts.map(card).join("") : `<p class="none">${col.empty}</p>`}</div>
      </section>`;
    }).join("");
    if (html !== lastBoard) {
      lastBoard = html;
      const board = $("#board"), tops = [...board.querySelectorAll(".cards")].map((el: any) => el.scrollTop);
      const typing = (document.activeElement as any)?.closest?.(".find")?.dataset.col, caret = (document.activeElement as any)?.selectionStart;
      const ball = $("#orb"); ball.remove();   // it lives at the bottom of To do: taken out while the board is redrawn
      board.innerHTML = html;
      board.querySelector(".col.todo").append(ball);
      board.querySelectorAll(".find").forEach((box: any) => {
        const key = box.dataset.col, input = box.querySelector("input");
        input.value = finding[key] ?? "";
        input.oninput = () => { finding[key] = input.value; filter(key); };
        input.onkeydown = (e: any) => { if (e.key === "Escape") { e.stopPropagation(); find(key, false); } };
        box.querySelector(".x").onclick = (e: any) => { e.preventDefault(); find(key, false); };
        filter(key);
        if (typing === key) { input.focus(); try { input.setSelectionRange(caret, caret); } catch {} }
      });
      board.querySelectorAll("[data-find]").forEach((el: any) => el.onclick = () => find(el.dataset.find, !(el.dataset.find in finding)));
      board.querySelectorAll(".cards").forEach((el: any, i: number) => { el.scrollTop = tops[i] || 0; });
      board.querySelectorAll(".card").forEach((el: any) => {
        const open = () => { if (el.dataset.draft) openRequest(el.dataset.draft); else { closeRequest(); select(el.dataset.id); } };
        el.onclick = (e: any) => { if (e.target.closest("button,a")) return; open(); };
        el.onkeydown = (e: any) => { if ((e.key === "Enter" || e.key === " ") && e.target === el) { e.preventDefault(); open(); } };
      });
      board.querySelectorAll("[data-act]").forEach((el: any) => el.onclick = () => { const t = s.tickets.find((x: any) => x.id === el.dataset.tid); const a = t.actions[+el.dataset.act]; press(a.data, null, a.confirm); });
      board.querySelectorAll("[data-press]").forEach((el: any) => el.onclick = () => press(el.dataset.press, null, "Take every ticket that is not taken yet?"));
    }
    notices(s.notices || []);
    if (sel && s.selected) drawer(s.selected, s.feed || []);
    else if (sel && !s.selected) { sel = null; closeDrawer(); }   // the ticket is gone
  }

  async function load() {
    if (busy) return; busy = true;
    try { S = await api("/api/state" + (sel ? "?ticket=" + encodeURIComponent(sel) : ""));
      // A Sofia older than 0.1.58 does not offer "I'll handle it" on a ticket she has not taken; she accepts the press anyway.
      for (const t of [...(S.tickets || []), S.selected]) if (t?.actions && ["backlog", "hold"].includes(t.state) && !t.actions.some((a: any) => a.data.startsWith("mn:")))
        t.actions.push({ text: "✋ I'll handle it", data: "mn:" + t.id, style: "", confirm: null });
      render(); }
    catch (e: any) { $("#alive").className = "down"; $("#status").textContent = "No connection"; $("#banners").innerHTML = `<div class="banner bad">No connection to the panel (${esc(e.message)}). Check your internet connection.</div>`; }
    finally { busy = false; }
  }

  $("#check").onclick = () => { command("/list"); toast("Checking MRM… new tickets appear in To do"); };
  $("#model").onclick = (e: any) => { e.stopPropagation(); toggleModels(!modelsOpen); };
  $("#close").onclick = () => select(null);
  $("#scrim").onclick = () => { if (req) closeRequest(); else select(null); };
  $("#reqclose").onclick = closeRequest;
  $("#orb").onclick = () => openRequest(null);
  const stopOrb = orb($("#orb canvas"));
  $("#reqform").onsubmit = submitRequest;
  $("#rattach").onclick = () => $("#rfiles").click();
  $("#rfiles").onchange = (e: any) => { reqFiles.push(...[...e.target.files].map((f: File) => f.name)); e.target.value = ""; fileList(); };
  $("#rdelete").onclick = () => { const id = req; closeRequest(); saveDrafts(drafts().filter((x) => x.id !== id)); toast("Draft deleted"); };
  $("#bell").onclick = (e: any) => { e.stopPropagation(); toggleNotices(!noticesOpen); };
  const onDocClick = (e: any) => {
    if (noticesOpen && !e.target.closest("#notices")) toggleNotices(false);
    if (modelsOpen && !e.target.closest("#modelmenu")) toggleModels(false);
  };
  const onKey = (e: KeyboardEvent) => {
    if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && sel && !req && stageOf?.id === sel && listOf(stageOf).length > 1 && !(e.target as any)?.closest?.("textarea,input,select")) {
      e.preventDefault(); showShot(shotAt[sel] + (e.key === "ArrowLeft" ? -1 : 1)); return;
    }
    if (e.key !== "Escape") return;
    if (modelsOpen) { toggleModels(false); $("#model").focus(); } else if (noticesOpen) toggleNotices(false); else if (req) closeRequest(); else if (sel) select(null);
  };
  document.addEventListener("click", onDocClick);
  document.addEventListener("keydown", onKey);
  $("#attach").onclick = () => $("#fileinput").click();
  const attach = (f: File | null) => {
    file = f; const fb = $("#filebox"); fb.style.display = f ? "block" : "none";
    const old = fb.querySelector("img"); if (old) URL.revokeObjectURL(old.src);
    fb.innerHTML = f ? (f.type.startsWith("image/") ? `<img src="${URL.createObjectURL(f)}" alt="">` : "") + "Attached: " + esc(f.name) + ' <a href="#" id="unfile">remove</a>' : "";
    if (f) $("#unfile").onclick = (ev: any) => { ev.preventDefault(); $("#fileinput").value = ""; attach(null); };
  };
  $("#fileinput").onchange = (e: any) => attach(e.target.files[0] || null);
  const ta = $("#text");
  ta.oninput = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 180) + "px"; };
  ta.onkeydown = (e: any) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } };
  // A screenshot or a copied picture pasted into the message field becomes the attachment; pasted text stays text.
  ta.onpaste = (e: ClipboardEvent) => {
    const item = [...(e.clipboardData?.items || [])].find(i => i.kind === "file" && i.type.startsWith("image/"));
    const f = item?.getAsFile();
    if (!f) return;
    e.preventDefault();
    const d = new Date(), two = (n: number) => String(n).padStart(2, "0");
    const plain = !f.name || /^image\.\w+$/i.test(f.name);
    const name = plain ? `screenshot-${d.getFullYear()}${two(d.getMonth() + 1)}${two(d.getDate())}-${two(d.getHours())}${two(d.getMinutes())}${two(d.getSeconds())}.${(f.type.split("/")[1] || "png").replace("jpeg", "jpg")}` : f.name;
    $("#fileinput").value = ""; attach(new File([f], name, { type: f.type }));
    toast("Picture attached");
  };
  $("#send").onclick = send;
  async function send() {
    const text = ta.value.trim();
    if (!sel || (!text && !file)) return;
    const body: any = { text, ticket: sel, thread: S && S.selected ? S.selected.thread : null };
    $("#send").disabled = true;
    try {
      if (file) {
        toast("Uploading " + file.name + "…");
        const blob = await upload("sofia/" + file.name, file, { access: "public", handleUploadUrl: "/api/upload" });
        body.file = { url: blob.url, name: file.name };
      }
      await api("/api/send", body);
      ta.value = ""; ta.oninput(); $("#fileinput").value = ""; attach(null); lastFeed = "";
      toast("Sent to Sofia"); soon();
    } catch (e: any) { toast("Not sent: " + e.message); }
    finally { $("#send").disabled = false; }
  }
  load();
  const timer = setInterval(load, 3000);
  return () => {
    clearInterval(timer); stopOrb(); window.removeEventListener("resize", fitPlaceholder); window.removeEventListener("resize", onResize);
    document.removeEventListener("click", onDocClick); document.removeEventListener("keydown", onKey);
  };
}

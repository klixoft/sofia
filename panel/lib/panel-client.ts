/* eslint-disable @typescript-eslint/no-explicit-any */
// The web panel's script: the "Ask Sofia" field on top (it starts a new request), under it a board of project
// cards in four columns that "My campaigns" raises to the top, and a drawer that opens when a card is clicked:
// the project's header, then the tabs Details, Brief and Creatives (its banners next to the chat with Sofia). There is no general channel: what Sofia says about no one ticket is under the bell.
// Files go to Vercel Blob first; the banners say when Sofia's computer is offline; a team member's messages show
// who wrote them; the signed-in address is in the header.
import { upload } from "@vercel/blob/client";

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
const VIEW_KEY = "sofia:view";
const TAB_KEY = "sofia:tab";   // the drawer's tab last opened: details, brief or creatives
const WHO_KEY = "sofia:who";   // whose tickets the board shows: "all", "me" or a designer's e-mail
// Until Sofia has sent MRM's designers (0.1.64 and later do, once a day) the menu shows these; then hers replace them.
const DESIGNERS = ["Andrea", "Darlene Yanga", "Emman", "Pavel", "Shayne"];

type Me = { email: string; name: string; image: string };

export function start(me: Me): () => void {
  const $ = (s: string) => document.querySelector(s) as any;
  let S: any = null, sel: string | null = decodeURIComponent(location.hash.slice(1)) || null, file: File | null = null;
  let lastFeed = "", lastBoard = "", lastNotices = "", lastModels = "", busy = false, noticesOpen = false;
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
    if (t.view) return `<article class="card look" data-id="${esc(t.id)}">
      <div class="tags">${tagsOf(t)}${t.due ? `<span class="due">Due ${esc(due(t.due))}</span>` : ""}</div>
      <h3>${esc(t.title)}</h3>
      <p class="state"><i></i>${esc(statusOf(t))} · ${esc(people().find((d) => d.email === t.owner)?.name || t.owner)}<span class="lookonly">View only</span></p>
    </article>`;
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
    const me = st.querySelector("#manualedit") as HTMLElement | null;
    if (me) Object.assign(me.dataset, { ticket: t.id, url: b.url, name: b.name, size: b.w + "x" + b.h });
    st.querySelector(".shead b").textContent = b.name;
    st.querySelector(".shead span").textContent = `${b.channel ? b.channel + " · " : ""}${b.w}×${b.h} · ${i + 1} of ${list.length}`;
    st.querySelectorAll(".thumbs button").forEach((el: any, n: number) => {
      el.classList.toggle("on", n === i); el.setAttribute("aria-current", n === i ? "true" : "false");
      if (n === i) el.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
    fit();
  }
  // Comments on single banners: written under a banner, they wait above the message field and go to Sofia
  // with "Send" as one message that says which banner each comment is for.
  const notes: Record<string, { url: string; name: string; w: number; h: number; channel: string; text: string }[]> = {};
  const notesOf = () => (sel && notes[sel]) || [];
  function noteList() {
    const mine = notesOf(), box = $("#notebox");
    box.innerHTML = mine.map((n, i) => { const k = Math.min(34 / n.w, 26 / n.h); return `<li><button type="button" class="pin" data-goto="${i}" title="Show this banner"><i style="width:${Math.max(6, Math.round(n.w * k))}px;height:${Math.max(5, Math.round(n.h * k))}px"></i></button><div><b>${esc(n.name)}</b><span>${esc(n.text)}</span></div><button type="button" class="btn icon quiet" data-unnote="${i}" aria-label="Remove the comment">×</button></li>`; }).join("");
    box.querySelectorAll("[data-unnote]").forEach((el: any) => el.onclick = () => { mine.splice(+el.dataset.unnote, 1); noteList(); });
    box.querySelectorAll("[data-goto]").forEach((el: any) => el.onclick = () => { const i = listOf(stageOf).findIndex((x: any) => x.url === mine[+el.dataset.goto].url); if (i >= 0) showShot(i); });
    box.scrollTop = box.scrollHeight;
    $("#send").textContent = mine.length ? `Send (${mine.length})` : "Send";
    document.querySelectorAll<HTMLElement>("#stage .thumbs button").forEach((el, n) => {
      const b = listOf(stageOf)[n], count = b ? mine.filter((x) => x.url === b.url).length : 0;
      el.classList.toggle("noted", count > 0); if (count) el.dataset.n = String(count); else delete el.dataset.n;
    });
  }
  function notesText() {
    const mine = notesOf(), order: string[] = [];
    for (const n of mine) if (!order.includes(n.url)) order.push(n.url);
    const blocks = order.map((url, i) => {
      const of = mine.filter((n) => n.url === url), b = of[0];
      return `${i + 1}. ${b.name} (${b.channel ? b.channel + ", " : ""}${b.w}x${b.h})\n` + of.map((n) => "   - " + n.text.replace(/\n/g, "\n     ")).join("\n");
    });
    return `Comments on single banners (${mine.length}). Each comment is only for the banner named above it:\n\n` + blocks.join("\n\n");
  }

  function stage(t: any) {
    stageOf = t; ask(t);
    const list = listOf(t), st = $("#stage");
    st.hidden = false;
    $("#dcount").textContent = list.length ? String(list.length) : "";
    if (!list.length) {
      // nothing built yet: say so where the banners will be, the chat stays on the right
      const loading = t.link && banners[t.link]?.list === null;
      const key = t.id + "|empty|" + (t.link ? (loading ? "loading" : "none") : "nolink");
      if (key !== stageKey) {
        stageKey = key;
        st.innerHTML = `<div class="nobanners"><i></i><b>${loading ? "Loading the banners…" : "No banners yet"}</b><p>${
          loading ? "Asking Flow for this campaign's banners." : t.link
            ? "Flow has no banners in this campaign yet."
            : "They appear here once Sofia has put the campaign into Flow. Ask her about it in the chat."}</p></div>`;
      }
      return;
    }
    const key = t.id + "|" + list.map((x: any) => x.url).join("|");
    if (key === stageKey) return;
    stageKey = key;
    const many = list.length > 1;
    const tile = (x: any, n: number) => { const k = Math.min(64 / x.w, 40 / x.h); return `<button data-shot="${n}" title="${esc(x.name)}" aria-label="${esc(x.name)}"><i style="width:${Math.max(8, Math.round(x.w * k))}px;height:${Math.max(6, Math.round(x.h * k))}px"></i><span>${x.w}×${x.h}</span><small>${esc(x.name.replace(/^\s*\d+\s*[x×]\s*\d+\s*/i, "") || x.channel)}</small></button>`; };
    st.innerHTML = `<header class="shead"><b></b><em></em><span></span></header>
      <div class="view">${many ? `<button class="btn icon nav prev" aria-label="Previous banner">${ARROW}</button>` : ""}<div class="pic"></div>${many ? `<button class="btn icon nav next" aria-label="Next banner">${ARROW}</button>` : ""}</div>
      <form class="note" id="noteform"><textarea id="notetext" rows="1" placeholder="Comment on this banner: what to change…" aria-label="Comment on this banner"></textarea><button class="btn">Add comment</button><button type="button" class="btn" id="manualedit" title="Edit this banner by hand">Manual Edit</button></form>
      ${many ? `<div class="thumbs">${list.map(tile).join("")}</div>` : ""}`;
    const nt = st.querySelector("#notetext") as any;
    nt.oninput = () => { nt.style.height = "auto"; nt.style.height = Math.min(nt.scrollHeight, 120) + "px"; };
    nt.onkeydown = (e: any) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); st.querySelector("#noteform").requestSubmit(); } };
    // "Manual Edit" is the developer's hook: the panel itself does nothing with it. It carries the ticket and the
    // banner in view (data-ticket, data-url, data-name, data-size) and fires "sofia:manual-edit" with the same.
    st.querySelector("#manualedit").onclick = (e: any) => {
      const b = listOf(t)[shotAt[t.id] || 0];
      if (b) e.currentTarget.dispatchEvent(new CustomEvent("sofia:manual-edit", { bubbles: true, detail: { ticket: t.id, link: t.link, banner: b } }));
    };
    st.querySelector("#noteform").onsubmit = (e: Event) => {
      e.preventDefault();
      const text = nt.value.trim(), b = listOf(t)[shotAt[t.id] || 0];
      if (!text || !b) { nt.focus(); return; }
      (notes[t.id] = notes[t.id] || []).push({ url: b.url, name: b.name, w: b.w, h: b.h, channel: b.channel || "", text });
      nt.value = ""; nt.oninput(); noteList(); nt.focus();
    };
    st.querySelectorAll("[data-shot]").forEach((el: any) => el.onclick = () => showShot(+el.dataset.shot));
    if (many) { st.querySelector(".prev").onclick = () => showShot(shotAt[t.id] - 1); st.querySelector(".next").onclick = () => showShot(shotAt[t.id] + 1); }
    showShot(Math.min(shotAt[t.id] || 0, list.length - 1));
    noteList();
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
    if ($("#notebox").dataset.of !== t.id) { $("#notebox").dataset.of = t.id; noteList(); }
    const det = detailsOf(t);
    if ($("#pane-details").innerHTML !== det) $("#pane-details").innerHTML = det;
    const bri = briefOf(t);
    if ($("#pane-brief").innerHTML !== bri) $("#pane-brief").innerHTML = bri;
    if (d.dataset.tab !== tab) showTab(tab);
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
  // ---------- the drawer's tabs: Details, Brief, Creatives (the banners and the chat) ----------
  let tab: string = localStorage.getItem(TAB_KEY) || "details";
  if (!["details", "brief", "creatives"].includes(tab)) tab = "details";
  function showTab(name: string) {
    tab = name; localStorage.setItem(TAB_KEY, name);
    const d = $("#drawer"); d.dataset.tab = name;
    document.querySelectorAll<HTMLElement>("#dtabs [data-tab]").forEach((b) => {
      const on = b.dataset.tab === name;
      b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1;
    });
    document.querySelectorAll<HTMLElement>("#drawer .dpane").forEach((p) => { p.hidden = p.id !== "pane-" + name; });
    if (name === "creatives") {   // sizes are 0 while hidden: measure again now
      fit(); fitPlaceholder();
      const f = $("#feed"); f.scrollTop = f.scrollHeight;
    }
  }
  document.querySelectorAll<HTMLElement>("#dtabs [data-tab]").forEach((b) => {
    b.onclick = () => showTab(b.dataset.tab!);
    b.onkeydown = (e: KeyboardEvent) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const all = [...document.querySelectorAll<HTMLElement>("#dtabs [data-tab]")], i = all.indexOf(b);
      const next = all[(i + (e.key === "ArrowRight" ? 1 : all.length - 1)) % all.length];
      showTab(next.dataset.tab!); next.focus();
    };
  });
  const field = (label: string, value: string) => `<div class="fld"><dt>${esc(label)}</dt><dd>${value || `<span class="nil">—</span>`}</dd></div>`;
  const longDate = (d: string) => { const x = new Date(d); return isNaN(+x) ? esc(d) : esc(x.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "long", year: "numeric" })); };
  const typeOf = (t: any) => (t.brief === "proactive" ? "Proactive" : /rfp/i.test(t.kind || "") ? "RFP" : "Not set");
  const mrmId = (t: any) => String(t.id || "").split("@")[0];
  function detailsOf(t: any) {
    const owner = t.owner ? people().find((x) => x.email === t.owner)?.name || t.owner : "";
    const progress = t.state === "running" && t.progress
      ? `<section class="block"><h3>What Sofia is doing</h3><p class="pre">${linkify(t.progress)}</p></section>` : "";
    const links = linksOf(t);
    return `<section class="block"><h3>Ticket</h3><dl class="grid">
        ${field("Status", esc(statusOf(t)))}
        ${field("Type", esc(typeOf(t)))}
        ${field("Brief", `<span class="tag ${t.brief}">${esc(t.brief_label)}</span>`)}
        ${field("Priority", t.priority ? `<span class="pri">${gauge(t.priority)}${esc(t.priority[0].toUpperCase() + t.priority.slice(1))}</span>` : "")}
        ${field("Due", t.due ? longDate(t.due) : "")}
        ${field("Designer", esc(owner))}
        ${field("Board", esc(t.board || "Design"))}
        ${field("Revisions", t.rework ? `<span class="tag rework">Rework needed</span>` : "None asked")}
        ${field("MRM ticket", `<code>${esc(mrmId(t))}</code>`)}
        ${field("Last change", t.at ? esc(when(t.at)) : "")}
      </dl></section>${progress}
      <section class="block"><h3>Links</h3>${links ? `<div class="links big">${links}</div>` : `<p class="muted">No Flow campaign or showcase yet: they appear once Sofia has built the banners.</p>`}</section>`;
  }
  // The brief: its text when Sofia sends it (brief_text), else what MRM says about it.
  function briefOf(t: any) {
    const text = String(t.brief_text || "").trim();
    const head = `<section class="block"><h3>Brief</h3><dl class="grid">
        ${field("State", `<span class="tag ${t.brief}">${esc(t.brief_label)}</span>`)}
        ${field("Type", esc(typeOf(t)))}
        ${field("Due", t.due ? longDate(t.due) : "")}
        ${field("MRM ticket", `<code>${esc(mrmId(t))}</code>`)}
      </dl></section>`;
    if (text) return head + `<section class="block doc">${briefText(text)}</section>`;
    const why = t.brief === "notready"
      ? "The account manager has not marked the brief ready in MRM yet. Sofia starts an RFP only once it is ready."
      : t.brief === "proactive"
        ? "A proactive ticket has no client brief: Sofia builds from the brand and the ticket itself."
        : "The brief is ready in MRM. Sofia reads it there when she starts building.";
    return head + `<section class="block"><p class="muted">${esc(why)} The brief's text itself is not sent to this panel yet.</p></section>`;
  }
  // a brief in plain text or light Markdown: "# Title", "## Section", "- point"; colours as small swatches
  function briefText(text: string) {
    let out = "", list = false;
    const close = () => { if (list) { out += "</ul>"; list = false; } };
    for (const raw of text.split(/\r?\n/)) {
      const line = raw.trim();
      const sw = (l: string) => linkify(l).replace(/#[0-9a-f]{6}\b/gi, (c) => `<i class="sw" style="background:${c}" title="${c}"></i>${c}`);
      if (!line) { close(); continue; }
      if (line.startsWith("## ")) { close(); out += `<h4>${sw(line.slice(3))}</h4>`; }
      else if (line.startsWith("# ")) { close(); out += `<h3>${sw(line.slice(2))}</h3>`; }
      else if (/^[-*•] /.test(line)) { if (!list) { out += "<ul>"; list = true; } out += `<li>${sw(line.slice(2))}</li>`; }
      else { close(); out += `<p>${sw(line)}</p>`; }
    }
    close();
    return out;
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

  // ---------- whose tickets: every designer MRM knows (Sofia lists them once a day), the signed-in person, everyone ----------
  // A view, not a permission: whoever is signed in may pick anyone.
  const myself = me.email.trim().toLowerCase();
  const mineToo = (t: any) => t.owner === myself;
  let lastWho = "";
  /** MRM's designers, and anyone else who has a ticket here (a new designer). */
  function people(): { name: string; email: string }[] {
    const list = S.designers?.length ? [...S.designers] : DESIGNERS.map((name) => ({ name, email: "name:" + name }));
    for (const t of S.tickets || []) if (t.owner && !list.some((d) => d.email === t.owner)) list.push({ name: t.owner.split("@")[0], email: t.owner });
    return list.sort((a, b) => a.name.localeCompare(b.name));
  }
  function who(): string {
    const designers = people(), known = designers.some((d) => d.email === myself) || (S.tickets || []).some(mineToo);
    let saved = localStorage.getItem(WHO_KEY);
    if (saved?.startsWith("name:") && S.designers?.length) saved = designers.find((d) => d.name === saved!.slice(5))?.email || null;   // picked before her list came
    if (saved === "all" || (saved === "me" && known) || designers.some((d) => d.email === saved)) return saved!;
    return known ? "me" : "all";
  }
  function whoPicker(now: string) {
    const designers = people(), known = designers.some((d) => d.email === myself) || (S.tickets || []).some(mineToo);
    $("#who").hidden = false;
    const option = (value: string, label: string) => `<option value="${esc(value)}">${esc(label)}</option>`;
    const html = option("all", "Everyone") + (known ? option("me", "My tickets") : "")
      + `<optgroup label="Designers">${designers.map((d) => option(d.email, d.name)).join("")}</optgroup>`;
    const el = $("#whosel");
    if (html !== lastWho) { lastWho = html; el.innerHTML = html; }
    if (el.value !== now) el.value = now;
    $("#who").classList.toggle("on", now !== "all");
  }
  $("#whosel").onchange = (e: any) => { localStorage.setItem(WHO_KEY, e.target.value); lastBoard = ""; if (S && !S.waiting) render(); };

  function render() {
    const s = S;
    if (s.waiting) {
      $("#alive").className = "down"; $("#status").textContent = "Not connected";
      $("#banners").innerHTML = `<div class="banner warn">Sofia has not connected to this panel yet. On her computer: <code>sofia relay &lt;.env file&gt;</code>, then <code>sofia restart</code>.</div>`;
      $("#board").innerHTML = `<div class="empty wide">Waiting for Sofia…</div>`;
      return;
    }
    const cr = s.credits, el = $("#credits");
    el.hidden = !cr;
    if (cr) {
      // a balance counts DOWN (the user 2026-12-18): what is left of the limit; with no limit there is nothing to count from
      const n = (x: number) => x.toLocaleString("en-US"), spent = cr.month ?? cr.used, left = cr.limit == null ? null : Math.max(0, cr.limit - spent);
      el.innerHTML = left == null ? `<b>${n(cr.used)}</b><span>/ Unlimited credits</span>` : `<b>${n(left)}</b><span>/ ${n(cr.limit)} credits left</span>`;
      el.title = left == null ? `Credits: ${n(cr.used)} used, no limit` : `Credits: ${n(left)} left of ${n(cr.limit)}${cr.month == null ? "" : " this month"} (${n(spent)} used)${cr.month == null ? "" : ". A new balance on the 1st."}`;
      el.classList.toggle("over", cr.limit != null && spent >= cr.limit);
    }
    $("#alive").className = !s.alive ? "down" : s.paused ? "paused" : "";
    $("#status").textContent = !s.connected ? "Offline" : !s.alive ? "Not responding" : s.paused ? "Paused" : "";   // online: the green dot on the logo says it
    const why = ({ limit: "Claude usage limit reached", user: "by you", sofia: "stopped after a failure" } as any)[s.paused_by] || "";
    const pb = $("#pause");
    pb.textContent = s.paused ? "Resume" : "Pause";
    pb.title = s.paused ? "Take new tickets again" : "Take no new tickets: Sofia finishes what she started and still applies your revisions";
    pb.onclick = () => command(s.paused ? "/ready" : "/pause");
    document.querySelectorAll<HTMLButtonElement>(".seg button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === s.mode); b.onclick = () => { if (b.dataset.mode !== s.mode) command("/" + b.dataset.mode); }; });
    $(".seg").title = (s.mode_own ? "For your tickets only. " : "") + "Auto: Sofia takes new tickets and Rework Needed herself. Manual: she only lists them and starts what you pick.";
    const current = s.model || "default";
    const options = s.models.map((x: any) => `<button type="button" role="radio" aria-checked="${x.value === current}" class="${x.value === current ? "on" : ""}" data-model="${esc(x.value)}">${esc(x.label)}</button>`).join("");
    if (options !== lastModels) {
      lastModels = options; $("#modelopts").innerHTML = options;
      $("#modelopts").querySelectorAll("[data-model]").forEach((el: any) => el.onclick = () => { if (el.dataset.model !== current) press("md:" + el.dataset.model, null); });
    }
    $("#sofiaver").textContent = s.version ? "Version " + s.version : "Older than 0.1.66";
    let b = "";
    if (!s.connected) b += `<div class="banner bad">Sofia is offline${s.seen ? " since " + esc(when(s.seen)) : ""}: her computer is off or asleep, or Sofia is stopped. What you send now waits until she is back.</div>`;
    else if (!s.alive) b += `<div class="banner bad">Sofia's computer is online but her dispatcher is not responding. On that computer: <code>sofia restart</code></div>`;
    if (s.paused) b += `<div class="banner warn">Paused (${esc(why)}): no new tickets${s.paused_by === "user" ? "; started work is finished and your revisions are applied" : ""}. Press “Resume” to go on.</div>`;
    if (s.poll_error) b += `<div class="banner bad">MRM did not answer: ${esc(s.poll_error)}</div>`;

    const whose = who();
    whoPicker(whose);
    const shown = s.tickets.filter((t: any) => whose === "all" || (whose === "me" ? mineToo(t) : t.owner === whose));
    const person = whose === "all" ? "" : whose === "me" ? "you" : people().find((d) => d.email === whose)?.name || whose;
    const asked = S.others && (S.others.length || S.version);   // 0.1.65 sent an empty list before her first check
    const alone = !person || whose === "me" || asked ? "" : S.others !== undefined
      ? `<div class="banner warn">Sofia is asking MRM for the other designers' tickets: they appear here in a minute or two. If they do not, press “Check MRM”.</div>`
      : `<div class="banner warn">Other designers' tickets are not here yet: the Sofia connected to this site is ${S.version ? "version " + esc(S.version) : "older than 0.1.65"} and sends only her own. Update and restart her on her computer.</div>`;
    b += alone;
    if ($("#banners").innerHTML !== b) $("#banners").innerHTML = b;
    const running = shown.filter((t: any) => t.state === "running").length;
    const html = COLUMNS.map((col) => {
      // Done: by when the ticket was created, the newest on top (the user 2026-12-23); the others by due date
      const ts = shown.filter((t: any) => col.groups.includes(t.group)).sort(col.key === "done" ? (a: any, b: any) => (b.created || b.at || 0) - (a.created || a.at || 0) : byDue);
      const mine = (col.key === "todo" && (whose === "all" || whose === "me") ? drafts() : []).sort(byDue);
      const untaken = ts.filter((t: any) => t.group === "new" && !t.view).length;
      const count = col.key === "work" && !person ? `${running} of ${s.max_parallel}` : String(ts.length + mine.length);
      const tools = `<span class="tools">${col.key === "todo" && untaken > 1 ? `<button class="btn small" data-press="takeall">Take all</button>` : ""}<button class="btn small quiet icon" data-find="${col.key}" aria-label="Search in ${col.title}" title="Search">${FIND}</button></span>`;
      return `<section class="col ${col.key}${ts.length ? " has" : ""}" aria-label="${col.title}">
        <header><h2>${col.title}</h2><span class="n">${count}</span>${tools}</header>
        <label class="find" data-col="${col.key}"${col.key in finding ? "" : " hidden"}>${FIND}<input type="search" placeholder="Search ${col.title}" aria-label="Search in ${col.title}" autocomplete="off" spellcheck="false"><button type="button" class="x" aria-label="Close the search">${CLOSE}</button></label>
        <div class="cards">${ts.length + mine.length ? mine.map(draftCard).join("") + ts.map(card).join("") : `<p class="none">${person ? `Nothing here for ${esc(person)}.` : col.empty}</p>`}</div>
      </section>`;
    }).join("");
    if (html !== lastBoard) {
      lastBoard = html;
      const board = $("#board"), tops = [...board.querySelectorAll(".cards")].map((el: any) => el.scrollTop);
      const typing = (document.activeElement as any)?.closest?.(".find")?.dataset.col, caret = (document.activeElement as any)?.selectionStart;
      board.innerHTML = html;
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
      board.querySelectorAll(".card:not(.look)").forEach((el: any) => {
        const open = () => { if (el.dataset.draft) openRequest(el.dataset.draft); else { closeRequest(); select(el.dataset.id); } };
        el.onclick = (e: any) => { if (e.target.closest("button,a")) return; open(); };
        el.onkeydown = (e: any) => { if ((e.key === "Enter" || e.key === " ") && e.target === el) { e.preventDefault(); open(); } };
      });
      board.querySelectorAll("[data-act]").forEach((el: any) => el.onclick = () => { const t = s.tickets.find((x: any) => x.id === el.dataset.tid); const a = t.actions[+el.dataset.act]; press(a.data, null, a.confirm); });
      board.querySelectorAll("[data-press]").forEach((el: any) => el.onclick = async () => {
        if (!person) return press(el.dataset.press, null, "Take every ticket that is not taken yet?");
        // one person's board: only the tickets on it, never everyone's
        const ids = shown.filter((t: any) => t.group === "new" && !t.view).map((t: any) => t.id);
        if (!confirm(`Take the ${ids.length} tickets shown here for ${person}?`)) return;
        for (const id of ids) await press("take:" + id, null);
      });
    }
    notices(s.notices || []);
    if (sel && s.selected) drawer(s.selected, s.feed || []);
    else if (sel && !s.selected) { sel = null; closeDrawer(); }   // the ticket is gone
  }

  async function load() {
    if (busy) return; busy = true;
    try { S = await api("/api/state" + (sel ? "?ticket=" + encodeURIComponent(sel) : ""));
      if (S.others) S.tickets = [...S.tickets, ...S.others];   // other designers' tickets: to look at, nothing to press
      // A Sofia older than 0.1.58 does not offer "I'll handle it" on a ticket she has not taken; she accepts the press anyway.
      for (const t of [...(S.tickets || []), S.selected]) if (t?.actions && ["backlog", "hold"].includes(t.state) && !t.actions.some((a: any) => a.data.startsWith("mn:")))
        t.actions.push({ text: "✋ I'll handle it", data: "mn:" + t.id, style: "", confirm: null });
      render(); }
    catch (e: any) { $("#alive").className = "down"; $("#status").textContent = "No connection"; $("#banners").innerHTML = `<div class="banner bad">No connection to the panel (${esc(e.message)}). Check your internet connection.</div>`; }
    finally { busy = false; }
  }

  $("#check").onclick = () => { command("/list"); toast("Checking MRM… new tickets appear in To do"); };
  $("#close").onclick = () => select(null);
  $("#scrim").onclick = () => { if (req) closeRequest(); else select(null); };
  $("#reqclose").onclick = closeRequest;
  // ---------- the page's two states: the "Ask Sofia" field with the board low under it, or the board on top ----------
  let home = !sel && sessionStorage.getItem(VIEW_KEY) !== "board";
  let settings = false;
  function view(toHome: boolean, focus = true, toSettings = false) {
    settings = toSettings;
    if (!settings) { home = toHome; sessionStorage.setItem(VIEW_KEY, home ? "home" : "board"); }
    const app = $(".app");
    app.classList.toggle("set", settings); app.classList.toggle("home", home && !settings);
    const page = settings ? "settings" : home ? "home" : "campaigns";
    document.querySelectorAll<HTMLElement>("#side [data-nav]").forEach((el) => {
      const on = el.dataset.nav === page;
      el.classList.toggle("on", on); if (on) el.setAttribute("aria-current", "page"); else el.removeAttribute("aria-current");
      if (on) el.scrollIntoView({ block: "nearest", inline: "nearest" });   // the phone's menu is a row that scrolls
    });
    if (home && !settings && focus) setTimeout(() => $("#asktext").focus({ preventScroll: true }), 320);
  }
  view(home, false);
  $("#tocamp").onclick = () => view(false);
  document.querySelectorAll<HTMLElement>("#side [data-nav]").forEach((el) => el.onclick = () => {
    const key = el.dataset.nav;
    if (key === "home" || key === "campaigns") view(key === "home");
    else if (key === "settings") view(home, false, true);
    else toast(el.textContent + " is not connected yet");
  });
  $("#tipcampaigns").onclick = () => view(false);
  $("#tiprequest").onclick = () => openRequest(null);
  // The same by scrolling, anywhere on the page (the menu and the margins too): down on the Ask Sofia page raises
  // the board; up on the board brings the field back. A column that is scrolling itself never switches the page:
  // the stream of wheel events that moved it is spent, and only the next one (after a short pause) switches.
  let wheelAt = 0, spent = false, pulled = 0, touchY: number | null = null;
  const roomFor = (target: any, down: boolean) => {   // may what is under the pointer still scroll that way itself?
    for (let el = target as HTMLElement | null; el && el !== document.body; el = el.parentElement) {
      const oy = getComputedStyle(el).overflowY;
      if ((oy === "auto" || oy === "scroll") && el.scrollHeight > el.clientHeight + 1
        && (down ? el.scrollTop + el.clientHeight < el.scrollHeight - 1 : el.scrollTop > 0)) return true;
    }
    return false;
  };
  const outside = (target: any) => sel || req || settings || target?.closest?.(".drawer,.modal,.pop,.menu,.scrim");
  let wasDown = false;
  function pull(dy: number, target: any) {
    if (!dy) return;
    if ((dy > 0) !== wasDown) { wasDown = dy > 0; spent = false; pulled = 0; }   // turned back: inertia never does
    if (spent) return;
    if (roomFor(target, dy > 0)) { spent = true; pulled = 0; return; }
    if ((dy > 0) !== home) { pulled = 0; return; }   // only down from the field, only up from the board
    pulled += Math.abs(dy);
    if (pulled > 24) { spent = true; pulled = 0; view(!home, false); }
  }
  const onWheel = (e: WheelEvent) => {
    if (e.ctrlKey || outside(e.target) || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    const now = Date.now();
    if (now - wheelAt > 160) { spent = false; pulled = 0; }   // a new turn of the wheel or a new swipe on the trackpad
    wheelAt = now;
    pull(e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * 400 : e.deltaY, e.target);
  };
  let touchX = 0, sideways = false;
  const onTouchStart = (e: TouchEvent) => { touchY = outside(e.target) || e.touches.length > 1 ? null : e.touches[0].clientY; touchX = e.touches[0].clientX; sideways = false; spent = false; pulled = 0; };
  const onTouchMove = (e: TouchEvent) => {
    if (touchY === null) return;
    const x = e.touches[0].clientX, y = e.touches[0].clientY, dx = touchX - x, dy = touchY - y;
    touchX = x; touchY = y;
    if (Math.abs(dx) > Math.abs(dy)) sideways = true;   // a swipe between the columns is not a page switch
    if (!sideways) pull(dy, e.target);
  };
  document.addEventListener("wheel", onWheel, { passive: true });
  document.addEventListener("touchstart", onTouchStart, { passive: true });
  document.addEventListener("touchmove", onTouchMove, { passive: true });
  // What is written here opens the new-request form with it as the brief (and its files): MRM takes no request yet.
  let askFiles: string[] = [];
  const at = $("#asktext");
  function askList() {
    $("#askfilelist").innerHTML = askFiles.map((n, i) => `<li>${esc(n)}<button type="button" class="btn icon quiet" data-unask="${i}" aria-label="Remove ${esc(n)}">×</button></li>`).join("");
    $("#askfilelist").querySelectorAll("[data-unask]").forEach((el: any) => el.onclick = () => { askFiles.splice(+el.dataset.unask, 1); askList(); });
  }
  at.oninput = () => { at.style.height = "auto"; at.style.height = Math.min(at.scrollHeight, 220) + "px"; };
  at.onkeydown = (e: any) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#askform").requestSubmit(); } };
  $("#askattach").onclick = () => $("#askfiles").click();
  $("#askfiles").onchange = (e: any) => { askFiles.push(...[...e.target.files].map((f: File) => f.name)); e.target.value = ""; askList(); };
  $("#askform").onsubmit = (e: Event) => {
    e.preventDefault();
    const text = at.value.trim();
    if (!text && !askFiles.length) { at.focus(); return; }
    openRequest(null);
    $("#rbrief").value = text; reqFiles = askFiles; fileList();
    at.value = ""; at.oninput(); askFiles = []; askList();
  };
  // the same field in small, above the board when the board is on top
  // Typing in it opens the full field with what was typed, the caret after it (the user 2026-12-14).
  const grow = (e: any) => {
    const box = $("#minitext");
    if (e.isComposing || !box.value) return;
    const text = box.value; box.value = "";
    view(true, false);
    at.value = text; at.oninput(); at.focus({ preventScroll: true }); at.setSelectionRange(text.length, text.length);
  };
  $("#minitext").oninput = grow;
  $("#minitext").addEventListener("compositionend", grow);
  $("#askmini").onsubmit = (e: Event) => {
    e.preventDefault();
    const box = $("#minitext"), text = box.value.trim();
    if (!text) { box.focus(); return; }
    openRequest(null);
    $("#rbrief").value = text; box.value = "";
  };
  $("#reqform").onsubmit = submitRequest;
  $("#rattach").onclick = () => $("#rfiles").click();
  $("#rfiles").onchange = (e: any) => { reqFiles.push(...[...e.target.files].map((f: File) => f.name)); e.target.value = ""; fileList(); };
  $("#rdelete").onclick = () => { const id = req; closeRequest(); saveDrafts(drafts().filter((x) => x.id !== id)); toast("Draft deleted"); };
  $("#bell").onclick = (e: any) => { e.stopPropagation(); toggleNotices(!noticesOpen); };
  const onDocClick = (e: any) => {
    if (noticesOpen && !e.target.closest("#notices")) toggleNotices(false);
  };
  const onKey = (e: KeyboardEvent) => {
    if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && sel && !req && stageOf?.id === sel && listOf(stageOf).length > 1 && !(e.target as any)?.closest?.("textarea,input,select")) {
      e.preventDefault(); showShot(shotAt[sel] + (e.key === "ArrowLeft" ? -1 : 1)); return;
    }
    if (e.key !== "Escape") return;
    if (noticesOpen) toggleNotices(false); else if (req) closeRequest(); else if (sel) select(null);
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
    const own = ta.value.trim(), mine = notesOf();
    if (!sel || (!own && !file && !mine.length)) return;
    const text = mine.length ? notesText() + (own ? "\n\nFor the whole campaign:\n" + own : "") : own;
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
      if (mine.length) { delete notes[body.ticket]; noteList(); }
      toast("Sent to Sofia"); soon();
    } catch (e: any) { toast("Not sent: " + e.message); }
    finally { $("#send").disabled = false; }
  }
  load();
  const timer = setInterval(load, 3000);
  return () => {
    clearInterval(timer); document.removeEventListener("wheel", onWheel); document.removeEventListener("touchstart", onTouchStart); document.removeEventListener("touchmove", onTouchMove); window.removeEventListener("resize", fitPlaceholder); window.removeEventListener("resize", onResize);
    document.removeEventListener("click", onDocClick); document.removeEventListener("keydown", onKey);
  };
}

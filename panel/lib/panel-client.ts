/* eslint-disable @typescript-eslint/no-explicit-any */
// The local panel's script (plugins/sofia/app/sofia/web.py, PAGE), ported for the panel on Vercel. Differences:
// files go to Vercel Blob first; the banners say when Sofia's computer is offline; a team member's messages
// show who wrote them; the signed-in address is in the header.
import { upload } from "@vercel/blob/client";

export function start(me: string): () => void {
  const $ = (s: string) => document.querySelector(s) as any;
  let S: any = null, sel: string | null = decodeURIComponent(location.hash.slice(1)) || null, file: File | null = null;
  let lastFeed = "", lastList = "", busy = false;
  const GROUPS = [["work", "🔨 Building"], ["you", "👀 Waiting for you"], ["queue", "⏳ Queued"], ["new", "📥 Not taken yet"],
    ["manual", "✋ You handle them"], ["done", "✅ Approved and closed"]];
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
  const esc = (s: any) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" } as any)[c]);
  const linkify = (s: any) => esc(s).replace(/https?:\/\/[^\s<]+[^\s<.,;:!?)\]]/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
  const hm = (t: number) => t ? new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "—";
  const when = (t: number) => { const d = new Date(t * 1000), now = new Date(); return d.toDateString() === now.toDateString() ? hm(t) : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + " " + hm(t); };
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
  function select(id: string | null) { sel = id; history.replaceState(null, "", id ? "#" + encodeURIComponent(id) : location.pathname); lastFeed = ""; load(); }

  function render() {
    const s = S;
    $("#me").textContent = me;
    if (s.waiting) {
      $("#alive").className = "down";
      $("#banners").innerHTML = `<div class="banner warn">Sofia has not connected to this panel yet. On her computer: <code>sofia relay &lt;.env file&gt;</code>, then <code>sofia restart</code>.</div>`;
      $("#list").innerHTML = `<div class="empty">Waiting for Sofia…</div>`;
      return;
    }
    const dot = $("#alive"); dot.className = !s.alive ? "down" : s.paused ? "paused" : "";
    const why = ({ limit: "Claude usage limit reached", user: "by you", sofia: "stopped after a failure" } as any)[s.paused_by] || "";
    const pb = $("#pause");
    pb.innerHTML = s.paused ? "▶️ Resume" : "⏸ Pause";
    pb.title = s.paused ? "Take new tickets again" : "Take no new tickets: Sofia finishes what she started and still applies your revisions";
    pb.onclick = () => command(s.paused ? "/ready" : "/pause");
    document.querySelectorAll<HTMLButtonElement>(".seg button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === s.mode); b.onclick = () => { if (b.dataset.mode !== s.mode) command("/" + b.dataset.mode); }; });
    const m = $("#model");
    if (document.activeElement !== m) {
      m.innerHTML = s.models.map((x: any) => `<option value="${esc(x.value)}">Coordinator: ${esc(x.label)}</option>`).join("");
      m.value = s.model || "default";
    }
    let b = "";
    if (!s.connected) b += `<div class="banner bad">⚠️ Sofia is offline${s.seen ? " since " + esc(when(s.seen)) : ""}: her computer is off or asleep, or Sofia is stopped. What you send now waits until she is back.</div>`;
    else if (!s.alive) b += `<div class="banner bad">⚠️ Sofia's computer is online but her dispatcher is not responding. On that computer: <code>sofia restart</code></div>`;
    if (s.paused) b += `<div class="banner warn">⏸ Paused (${esc(why)}): no new tickets${s.paused_by === "user" ? "; started work is finished and your revisions are applied" : ""}. Press “Resume” to go on.</div>`;
    if (s.poll_error) b += `<div class="banner bad">MRM did not answer: ${esc(s.poll_error)}</div>`;
    if ($("#banners").innerHTML !== b) $("#banners").innerHTML = b;
    const c = (g: string) => s.tickets.filter((t: any) => t.group === g).length;
    const running = s.tickets.filter((t: any) => t.state === "running").length;
    $("#strip").innerHTML = [
      [s.paused ? "⏸ Paused" : "▶ Running", s.mode === "manual" ? "✋ manual mode" : "🤖 auto mode"],
      [running + " / " + s.max_parallel, "building (limit for auto starts)"],
      [c("you"), "waiting for your answer or review"],
      [c("queue"), "queued"],
      [c("new"), "not taken yet"],
    ].map(([v, l]) => `<div class="stat"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("")
      + `<div class="stat wide"><b style="font-size:15px">MRM checked at ${hm(s.last_poll)}</b><span>${s.next_poll ? "next check ≈ " + hm(s.next_poll) : "no scheduled checks while paused"}</span></div>`;

    const showDone = $("#showdone").checked;
    let html = "";
    for (const [g, label] of GROUPS) {
      if (g === "done" && !showDone) continue;
      const ts = s.tickets.filter((t: any) => t.group === g);
      if (!ts.length) continue;
      html += `<div class="group">${label} <span class="n">${ts.length}</span>${g === "new" && ts.length > 1 ? `<button class="btn small" data-press="takeall">Take all</button>` : ""}</div>`;
      for (const t of ts) {
        const st = t.state === "failed" ? "failed" : g;
        const tags = [`<span class="tag state-${st}">${esc(t.label)}</span>`,
          `<span class="tag ${t.brief}">${esc(t.brief_label)}</span>`,
          t.rework ? `<span class="tag rework">Rework Needed</span>` : "",
          t.board ? `<span class="tag">${esc(t.board)}</span>` : "",
          t.priority ? `<span>${esc(t.priority)}</span>` : "",
          t.due ? `<span>due ${esc(t.due)}</span>` : ""].filter(Boolean).join("");
        const prog = t.state === "running" ? `⏳ ${t.minutes} min${t.quiet ? " · quiet " + t.quiet + " min" : ""}${t.progress ? " · " + esc(t.progress.split("\n")[0]) : ""}` : "";
        const acts = t.actions.map((a: any, i: number) => `<button class="btn small ${a.style}" data-tid="${esc(t.id)}" data-act="${i}">${esc(a.text)}</button>`).join("");
        html += `<div class="card ${sel === t.id ? "sel" : ""}" data-id="${esc(t.id)}">
          <div class="dot ${st}"></div><div class="title">${esc(t.title)}</div>
          <div>${t.link ? `<a class="flow" href="${esc(t.link)}" target="_blank" rel="noopener">Flow ↗</a>` : ""}</div>
          <div class="meta">${tags}</div>${prog ? `<div class="prog">${prog}</div>` : ""}
          ${acts ? `<div class="acts">${acts}</div>` : ""}</div>`;
      }
    }
    html = html || `<div class="empty">No active projects.<br>Press “Check MRM now” to look for new tickets.</div>`;
    if (html !== lastList) { lastList = html; $("#list").innerHTML = html; }
    $("#list").querySelectorAll(".card").forEach((el: any) => el.onclick = (e: any) => { if (e.target.closest("button,a")) return; select(el.dataset.id === sel ? null : el.dataset.id); });
    $("#list").querySelectorAll("[data-act]").forEach((el: any) => el.onclick = () => { const t = s.tickets.find((x: any) => x.id === el.dataset.tid) || s.selected; const a = t.actions[+el.dataset.act]; press(a.data, null, a.confirm); });
    $("#list").querySelectorAll("[data-press]").forEach((el: any) => el.onclick = () => press(el.dataset.press, null, "Take every ticket that is not taken yet?"));

    const t = s.selected;
    $("#feedtitle").textContent = t ? t.title : "General";
    $("#back").style.display = t ? "inline-flex" : "none";
    const fl = $("#feedlink"); fl.textContent = t && t.link ? "Flow ↗" : ""; fl.href = t && t.link ? t.link : "#";
    $("#feedhint").textContent = t ? `${t.label} · ${t.brief_label}. A message here goes to this ticket's session (revisions, answers, “continue”).`
      : "Sofia's messages that are not about one ticket. Pick a project on the left to see its progress.";
    phText = t ? "Revisions or an answer for “" + t.title + "”…" : "Message to Sofia (she will ask which ticket it is for)…";
    fitPlaceholder();
    const key = JSON.stringify(s.feed.map((m: any) => [m.id, m.buttons]));
    if (key !== lastFeed) {
      const f = $("#feed"), atBottom = f.scrollHeight - f.scrollTop - f.clientHeight < 60 || !lastFeed;
      lastFeed = key;
      f.innerHTML = s.feed.length ? s.feed.map((m: any) => `<div class="msg ${m.from === "user" ? "user" : ""}">${m.by ? `<b class="by">${esc(m.by)}</b>` : ""}${linkify(m.text)}${
        m.buttons && m.buttons.length ? `<div class="mbtns">${m.buttons.flat().map((b: any) => `<button class="btn small" data-mid="${m.id}" data-data="${esc(b.callback_data)}">${esc(b.text)}</button>`).join("")}</div>` : ""
      }<span class="when">${when(m.time)}</span></div>`).join("") : `<div class="empty">Nothing here yet.</div>`;
      f.querySelectorAll("[data-mid]").forEach((el: any) => el.onclick = () => press(el.dataset.data, +el.dataset.mid));
      if (atBottom) f.scrollTop = f.scrollHeight;
    }
  }

  async function load() {
    if (busy) return; busy = true;
    try { S = await api("/api/state" + (sel ? "?ticket=" + encodeURIComponent(sel) : "")); render(); }
    catch (e: any) { $("#alive").className = "down"; $("#banners").innerHTML = `<div class="banner bad">⚠️ No connection to the panel (${esc(e.message)}). Check your internet connection.</div>`; }
    finally { busy = false; }
  }

  $("#check").onclick = () => { command("/list"); toast("Checking MRM… the result will appear in General"); };
  $("#model").onchange = (e: any) => press("md:" + e.target.value, null);
  $("#showdone").onchange = render;
  $("#back").onclick = () => select(null);
  $("#attach").onclick = () => $("#fileinput").click();
  $("#fileinput").onchange = (e: any) => {
    file = e.target.files[0] || null; const fb = $("#filebox"); fb.style.display = file ? "block" : "none";
    fb.innerHTML = file ? "📎 " + esc(file.name) + ' <a href="#" id="unfile">remove</a>' : "";
    if (file) $("#unfile").onclick = (ev: any) => { ev.preventDefault(); file = null; $("#fileinput").value = ""; fb.style.display = "none"; };
  };
  const ta = $("#text");
  ta.oninput = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 180) + "px"; };
  ta.onkeydown = (e: any) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } };
  $("#send").onclick = send;
  async function send() {
    const text = ta.value.trim();
    if (!text && !file) return;
    const body: any = { text, ticket: sel, thread: S && S.selected ? S.selected.thread : null };
    if (text.startsWith("/") && !file) { await command(text.split(/\s+/).slice(0, 2).join(" ")); ta.value = ""; return; }
    $("#send").disabled = true;
    try {
      if (file) {
        toast("Uploading " + file.name + "…");
        const blob = await upload("sofia/" + file.name, file, { access: "public", handleUploadUrl: "/api/upload" });
        body.file = { url: blob.url, name: file.name };
      }
      await api("/api/send", body);
      ta.value = ""; ta.oninput(); file = null; $("#fileinput").value = ""; $("#filebox").style.display = "none"; lastFeed = "";
      toast("Sent to Sofia"); soon();
    } catch (e: any) { toast("Not sent: " + e.message); }
    finally { $("#send").disabled = false; }
  }
  load();
  const timer = setInterval(load, 3000);
  return () => { clearInterval(timer); window.removeEventListener("resize", fitPlaceholder); };
}

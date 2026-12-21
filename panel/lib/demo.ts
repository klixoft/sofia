// Demo mode, for trying the panel on a computer with no Redis and no sign-in: `SOFIA_DEMO=1 npm run dev`.
// Never in production (`next build` / Vercel): there DEMO is always false. An in-memory stand-in for the Redis
// Sofia shares with the panel, filled with a few sample tickets; what you write in a chat gets a short canned
// answer, so the chat can be tried without a Sofia behind it.

export const DEMO = process.env.NODE_ENV !== "production" && process.env.SOFIA_DEMO === "1";
export const DEMO_USER = { email: "demo@sofiapulse.local", name: "Demo Designer", image: "" };

// a sample campaign link: /api/banners answers it with the sample banners of /api/demo-creative
export const DEMO_LINK = "https://flow.sofiapulse.com/demo/demo/campaign/00000000-0000-4000-8000-000000000001";
export const DEMO_SIZES: [number, number, string][] = [
  [300, 250, "Display"], [728, 90, "Display"], [300, 600, "Display"], [970, 250, "Display"], [320, 480, "Display"], [1920, 1080, "CTV"],
];

const now = () => Date.now() / 1000;
const day = (n: number) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const act = (text: string, data: string, style = "", confirm: string | null = null) => ({ text, data, style, confirm });

function card(id: string, title: string, extra: Record<string, unknown>) {
  return {
    id, title, state: "queued", label: "Queued", group: "queue", kind: "📄 RFP · brief ready", brief: "ready", brief_label: "Brief ready",
    rework: false, board: "", priority: "medium", due: day(5), link: "", showcase: "", thread: null, minutes: null, quiet: null,
    progress: "", listed: true, owner: DEMO_USER.email, at: now() - 3600, actions: [], ...extra,
  };
}

function seed() {
  const t = now();
  const tickets = [
    card("DEMO-101", "Etihad Airways - Equativ - Summer Sale", {
      state: "review", label: "Ready for your review", group: "you", priority: "high", due: day(2), link: DEMO_LINK, thread: 11,
      brief_text: "# Etihad Airways - Summer Sale\n## Objective\n- Drive bookings for the summer sale, 15 June to 31 July\n## Audience\n- Leisure travellers 25-54, UAE, KSA and UK\n## Message\n- Up to 30% off Economy and Business\n- Book by 31 July\n## Brand\n- Colours #bd8b13, #3a3a3a, #ffffff\n- Logo top left, CTA \"Book now\"\n## Formats\n- Display 300x250, 728x90, 300x600, 970x250, 320x480\n- CTV 1920x1080",
      actions: [act("✅ Approve and hand in to MRM", "ap:DEMO-101", "primary"), act("✋ I'll handle it", "mn:DEMO-101")],
    }),
    card("DEMO-102", "McDonald's - Equativ - Dec 2026", {
      state: "running", label: "Building", group: "work", minutes: 12, thread: 12, progress: "Building the 300x600 and 970x250\nTemplates picked, copy written",
      actions: [act("✋ I'll handle it", "mn:DEMO-102")],
    }),
    card("DEMO-103", "Mazda CX-60 - Proactive", {
      state: "backlog", label: "Not taken yet", group: "new", kind: "🟢 proactive", brief: "proactive", brief_label: "Proactive", priority: "low", due: "",
      actions: [act("Take it", "take:DEMO-103", "primary"), act("✋ I'll handle it", "mn:DEMO-103")],
    }),
    card("DEMO-104", "Nike Air Max - RFP", {
      state: "hold", label: "Waiting for the brief", group: "new", kind: "⏳ RFP · brief not ready", brief: "notready", brief_label: "Brief not ready",
      actions: [act("Take it", "take:DEMO-104", "primary"), act("✋ I'll handle it", "mn:DEMO-104")],
    }),
  ];
  const messages = [
    { id: 1, thread: 11, ticket: "DEMO-101", from: "sofia", time: t - 5400, text: "Started on “Etihad Airways - Equativ - Summer Sale”. Reading the brief in MRM.", buttons: [] },
    { id: 2, thread: 11, ticket: "DEMO-101", from: "sofia", time: t - 1800, text: "Done: 6 banners in Flow, Display and CTV. Have a look and write your revisions here, or approve.", buttons: [[{ text: "✅ Approve and hand in to MRM", callback_data: "ap:DEMO-101" }]] },
    { id: 3, thread: 12, ticket: "DEMO-102", from: "sofia", time: t - 720, text: "Started on “McDonald's - Equativ - Dec 2026”.", buttons: [] },
  ];
  const state = {
    alive: true, paused: false, paused_by: null, mode: "auto", model: "default", model_label: "Claude Code default",
    models: [{ value: "default", label: "Claude Code default" }], last_poll: t - 300, next_poll: t + 300, poll_error: "", max_parallel: 2,
    designers: [{ name: DEMO_USER.name, email: DEMO_USER.email }], credits: null, workspace: "", tickets, others: [], version: "demo",
  };
  return new Map<string, unknown>([["sofia:state", state], ["sofia:messages", messages], ["sofia:seen", String(t)]]);
}

type Store = Map<string, unknown>;
const g = globalThis as unknown as { __sofiaDemo?: Store };
const store = (): Store => (g.__sofiaDemo ??= seed());

/** The Redis calls the panel's routes make, kept in memory. */
export const demoRedis = {
  async mget<T>(...keys: string[]): Promise<T> {
    const s = store();
    s.set("sofia:seen", String(now()));   // the demo Sofia is always online
    return keys.map((k) => s.get(k) ?? null) as T;
  },
  async get<T>(key: string): Promise<T | null> { return (store().get(key) as T) ?? null; },
  async set(key: string, value: unknown): Promise<"OK"> { store().set(key, value); return "OK"; },
  async rpush(_key: string, raw: string): Promise<number> {
    const s = store(), a = JSON.parse(raw);
    const messages = s.get("sofia:messages") as Record<string, unknown>[];
    const nextId = () => Math.max(0, ...messages.map((m) => Number(m.id))) + 1;
    if (a.kind === "send") {
      messages.push({ id: nextId(), thread: a.thread, ticket: a.ticket, from: "user", by: a.by, time: now(), text: a.text || "(a file)", buttons: [] });
      setTimeout(() => messages.push({
        id: nextId(), thread: a.thread, ticket: a.ticket, from: "sofia", time: now(), buttons: [],
        text: "(Demo) Got it. The real Sofia would pass this to the project's session and answer here.",
      }), 1500);
    }
    if (a.kind === "press") s.set("sofia:ans:" + a.id, "(Demo) Pressed: nothing is sent to MRM");
    return 1;
  },
};

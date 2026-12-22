import { NextRequest } from "next/server";
import { caller, reply } from "@/lib/api";
import { KEYS, redis } from "@/lib/redis";

export const dynamic = "force-dynamic";

const OFFLINE_SECONDS = 60;   // Sofia writes sofia:seen at least every ~25 s
const FEED = 150;
const NOTICES = 30;
// Only what needs a person goes under the bell: Sofia's alerts (they start with the warning sign), a usage
// limit, a stopped queue, a failed MRM check. Her lists, statuses and command answers are on the board already.
const IMPORTANT = /^\s*(⚠️|⛔|❌|Stopping the queue|Could not check MRM)/u;

type Message = { id: number; thread: number | null; ticket?: string | null; [k: string]: unknown };
type Card = { id: string; thread: number | null; [k: string]: unknown };
type Credits = { used: number; month?: number; monthly?: number | null; limits: Record<string, number> };
type State = { alive?: boolean; credits?: Credits; tickets?: Card[]; others?: Card[]; mode?: string; modes?: Record<string, string>; [k: string]: unknown };

/** Everything this Sofia built, this month's part, and the caller's own monthly balance only (a Sofia older than 0.1.68 sends no month). */
function mine(state: State, who: string) {
  const c = state.credits, me = who.trim().toLowerCase();
  if (!c) return null;
  return { used: c.used, month: c.month ?? null, limit: c.limits?.[me] ?? c.monthly ?? null };
}

function parse<T>(v: unknown): T | null {
  if (v == null) return null;
  if (typeof v !== "string") return v as T;
  try { return JSON.parse(v) as T; } catch { return null; }
}

/** The snapshot Sofia last sent, in the shape the local panel's /api/state gives. */
export async function GET(req: NextRequest) {
  const who = await caller(req);
  if (typeof who !== "string") return who;
  const ticket = req.nextUrl.searchParams.get("ticket");
  const [rawState, rawMessages, rawSeen] = await redis.mget<unknown[]>(KEYS.state, KEYS.messages, KEYS.seen);
  await redis.set(KEYS.viewer, String(Date.now() / 1000), { ex: 120 });
  const now = Date.now() / 1000;
  const state = parse<State>(rawState);
  const seen = Number(rawSeen) || 0;
  if (!state) return reply({ waiting: true, me: who, now, seen });
  const messages = parse<Message[]>(rawMessages) ?? [];
  const connected = now - seen < OFFLINE_SECONDS;
  const selected = ticket ? (state.tickets ?? []).find((t) => t.id === ticket) ?? null : null;
  // the board shows no feed until a card is opened; what Sofia says about no one ticket goes to the notices
  const feed = ticket
    ? messages.filter((m) => m.ticket === ticket || (selected?.thread && m.thread === selected.thread)).slice(-FEED)
    : [];
  const notices = messages.filter((m) => !m.thread && !m.ticket && m.from !== "user" && IMPORTANT.test(String(m.text ?? ""))).slice(-NOTICES);
  // a designer Sofia also works for has a mode of their own (Sofia 0.1.70): the switch shows and sets that one
  const { modes, ...shared } = state, own = modes?.[who.trim().toLowerCase()];
  return reply({ ...shared, mode: own ?? state.mode, mode_own: own != null, now, seen, connected, alive: Boolean(state.alive) && connected, me: who, credits: mine(state, who), selected, feed, notices });
}

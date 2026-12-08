import { body, caller, enqueue, num, reply, str } from "@/lib/api";
import { KEYS, redis } from "@/lib/redis";

export const dynamic = "force-dynamic";
export const maxDuration = 20;

const WAIT_MS = 10_000;

/** A button (Approve, Take it, Apply revisions …): handed to Sofia, then her short note when it comes. */
export async function POST(req: Request) {
  const who = await caller(req);
  if (typeof who !== "string") return who;
  const b = await body(req);
  const data = str(b.data, 200);
  if (!data) return reply({ error: "no button" }, 400);
  const id = await enqueue({ kind: "press", by: who, data, message_id: num(b.message_id) });
  const end = Date.now() + WAIT_MS;
  while (Date.now() < end) {
    await new Promise((r) => setTimeout(r, 700));
    const note = await redis.get<unknown>(KEYS.answer(id));
    if (note != null) return reply({ ok: true, note: String(note) });
  }
  return reply({ ok: true, note: "Sent to Sofia" });
}

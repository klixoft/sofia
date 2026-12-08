import { body, caller, enqueue, num, reply, str } from "@/lib/api";

export const dynamic = "force-dynamic";

/** A control (pause, mode, Check MRM …) = one of Sofia's /commands. */
export async function POST(req: Request) {
  const who = await caller(req);
  if (typeof who !== "string") return who;
  const b = await body(req);
  const cmd = str(b.cmd, 80);
  if (!/^\/[a-z]+( [\w.-]+)?$/.test(cmd)) return reply({ error: "bad command" }, 400);
  await enqueue({ kind: "command", by: who, cmd, ticket: str(b.ticket, 200) || null, thread: num(b.thread) });
  return reply({ ok: true });
}

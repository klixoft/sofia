import { NextResponse } from "next/server";
import { member } from "@/auth";
import { KEYS, redis } from "@/lib/redis";

export function reply(body: unknown, status = 200) {
  return NextResponse.json(body, { status, headers: { "Cache-Control": "no-store" } });
}

/** A POST from the panel's own page: signed in, on the list, and carrying the header only our script sends. */
export async function caller(req: Request): Promise<string | NextResponse> {
  if (req.method === "POST" && req.headers.get("x-sofia") !== "1") return reply({ error: "forbidden" }, 403);
  const email = await member();
  return email ?? reply({ error: "not signed in" }, 401);
}

export async function body(req: Request): Promise<Record<string, unknown>> {
  try {
    const data = await req.json();
    return data && typeof data === "object" ? (data as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

export type Action = {
  id: string;
  kind: "command" | "press" | "send";
  by: string;
  at: number;
  cmd?: string;
  data?: string;
  message_id?: number | null;
  text?: string;
  ticket?: string | null;
  thread?: number | null;
  file?: { url: string; name: string } | null;
};

/** Hand something to Sofia: she picks it up on her next sync (2 s while someone has the panel open). */
export async function enqueue(action: Omit<Action, "id" | "at">): Promise<string> {
  const id = crypto.randomUUID();
  await redis.rpush(KEYS.actions, JSON.stringify({ ...action, id, at: Date.now() / 1000 }));
  return id;
}

export const str = (v: unknown, max = 4000) => (typeof v === "string" ? v.slice(0, max) : "");
export const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);

import { timingSafeEqual } from "node:crypto";
import { put } from "@vercel/blob";
import { reply } from "@/lib/api";
import { KEYS, redis } from "@/lib/redis";

export const dynamic = "force-dynamic";

const MAX_BYTES = 4 * 1024 * 1024;
const NAME = /^[0-9a-f]{40}\.(png|jpg)$/;   // the picture's own SHA-1: the same picture is stored once

/** A banner screenshot from Sofia's computer, for the preview next to a ticket's chat
 * (plugins/sofia/app/sofia/shots.py). No session: Sofia proves herself with the key she wrote into the Redis
 * she shares with this panel. */
export async function POST(req: Request) {
  const sent = Buffer.from((req.headers.get("authorization") ?? "").replace(/^Bearer /, ""));
  const key = Buffer.from(String((await redis.get(KEYS.upkey)) ?? ""));
  if (key.length < 20 || sent.length !== key.length || !timingSafeEqual(sent, key)) return reply({ error: "forbidden" }, 403);
  const name = req.headers.get("x-name") ?? "";
  if (!NAME.test(name)) return reply({ error: "bad name" }, 400);
  const data = await req.arrayBuffer();
  if (!data.byteLength || data.byteLength > MAX_BYTES) return reply({ error: "bad size" }, 400);
  const blob = await put("sofia/shots/" + name, data, {
    access: "public", addRandomSuffix: false, allowOverwrite: true,
    contentType: name.endsWith(".png") ? "image/png" : "image/jpeg",
  });
  return reply({ url: blob.url });
}

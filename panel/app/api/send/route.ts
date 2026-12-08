import { body, caller, enqueue, num, reply, str } from "@/lib/api";

export const dynamic = "force-dynamic";

/** A message (revisions, an answer to Sofia's question), with a file the page already put into Vercel Blob. */
export async function POST(req: Request) {
  const who = await caller(req);
  if (typeof who !== "string") return who;
  const b = await body(req);
  const text = str(b.text, 20000);
  let file: { url: string; name: string } | null = null;
  if (b.file && typeof b.file === "object") {
    const f = b.file as Record<string, unknown>;
    const url = str(f.url, 2000);
    let host = "";
    try { host = new URL(url).hostname; } catch { /* not an address */ }
    if (!url.startsWith("https://") || !host.endsWith(".blob.vercel-storage.com")) {
      return reply({ error: "bad file" }, 400);
    }
    file = { url, name: str(f.name, 200) || "file" };
  }
  if (!text.trim() && !file) return reply({ error: "empty" }, 400);
  await enqueue({ kind: "send", by: who, text, file, ticket: str(b.ticket, 200) || null, thread: num(b.thread) });
  return reply({ ok: true });
}

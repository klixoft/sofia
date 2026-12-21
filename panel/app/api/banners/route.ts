import { NextRequest } from "next/server";
import { caller, reply } from "@/lib/api";
import { DEMO, DEMO_LINK, DEMO_SIZES } from "@/lib/demo";

export const dynamic = "force-dynamic";

// A ticket's "Open in Flow" link: https://flow.sofiapulse.com/demo/<company>/campaign/<id>
const LINK = /^https:\/\/flow\.sofiapulse\.com\/demo\/([\w-]{1,80})\/campaign\/([0-9a-f-]{36})(?:[/?#].*)?$/i;
const KEEP_MS = 30_000;
const MAX = 80;

type Mockup = {
  id?: string; name?: string; width?: number; height?: number; channelName?: string; revision?: string;
  variations?: { id?: string; language?: string; isBase?: boolean }[];
};
type Banner = { name: string; w: number; h: number; channel: string; url: string };

const kept = new Map<string, { at: number; banners: Banner[] }>();

/** The banners of a ticket's Flow campaign, for the viewer next to its chat: Flow's own public list of the
 * campaign's units (the one its demo page reads), each with the address Flow serves that one live banner at. */
export async function GET(req: NextRequest) {
  const who = await caller(req);
  if (typeof who !== "string") return who;
  if (DEMO && req.nextUrl.searchParams.get("link") === DEMO_LINK) {
    return reply({ banners: DEMO_SIZES.map(([w, h, channel]) => ({ name: `${w}x${h} Summer Sale`, w, h, channel, url: `/api/demo-creative?w=${w}&h=${h}` })) });
  }
  const m = LINK.exec(req.nextUrl.searchParams.get("link") ?? "");
  if (!m) return reply({ banners: [] });
  const base = `https://flow.sofiapulse.com/api/public/campaign-v2-demo/${m[1]}/${m[2]}`;
  const hit = kept.get(base);
  if (hit && Date.now() - hit.at < KEEP_MS) return reply({ banners: hit.banners });
  try {
    const r = await fetch(base + "/manifest", { cache: "no-store", signal: AbortSignal.timeout(15_000) });
    if (!r.ok) return reply({ banners: [], error: "Flow answered " + r.status });
    const data = (await r.json()) as { mockups?: Mockup[]; defaultLanguage?: string };
    const banners: Banner[] = [];
    for (const u of (data.mockups ?? []).slice(0, MAX)) {
      if (!u.id || !/^[\w-]{1,80}$/.test(u.id) || !(Number(u.width) > 0) || !(Number(u.height) > 0)) continue;
      const v = u.variations?.find((x) => x.isBase) ?? u.variations?.[0];
      const q = new URLSearchParams({ muted: "1" });
      if (u.revision) q.set("revision", u.revision);
      if (v?.id) q.set("variation_id", v.id);
      q.set("language", v?.language || data.defaultLanguage || "en");
      banners.push({
        name: String(u.name ?? "").slice(0, 200) || `${u.width}x${u.height}`, w: Number(u.width), h: Number(u.height),
        channel: String(u.channelName ?? "").slice(0, 40), url: `${base}/render/${u.id}?${q}`,
      });
    }
    kept.set(base, { at: Date.now(), banners });
    if (kept.size > 200) kept.delete(kept.keys().next().value as string);
    return reply({ banners });
  } catch (e) {
    return reply({ banners: [], error: e instanceof Error ? e.message : String(e) });
  }
}

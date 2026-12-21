import { NextRequest, NextResponse } from "next/server";
import { DEMO } from "@/lib/demo";

export const dynamic = "force-dynamic";

/** A sample creative for demo mode (lib/demo.ts): a plain animated page of the size asked for. */
export async function GET(req: NextRequest) {
  if (!DEMO) return new NextResponse("Not found", { status: 404 });
  const w = Math.min(4000, Math.max(10, Number(req.nextUrl.searchParams.get("w")) || 300));
  const h = Math.min(4000, Math.max(10, Number(req.nextUrl.searchParams.get("h")) || 250));
  const big = Math.max(14, Math.round(Math.min(w, h * 2.4) / 9));
  const html = `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:${w}px;height:${h}px;overflow:hidden;font-family:Georgia,serif}
.ad{width:100%;height:100%;box-sizing:border-box;padding:${Math.round(big / 2)}px;display:flex;flex-direction:${w / h > 2.2 ? "row" : "column"};align-items:center;justify-content:space-between;gap:10px;background:linear-gradient(135deg,#3a3a3a,#1b1b1b);color:#fff}
h1{margin:0;font-size:${big}px;line-height:1.05;color:#bd8b13;animation:in 1s ease-out both}
p{margin:4px 0 0;font:${Math.round(big / 2.4)}px system-ui,sans-serif;opacity:.85}
a{flex:none;font:600 ${Math.round(big / 2.2)}px system-ui,sans-serif;background:#bd8b13;color:#fff;padding:.5em 1.1em;border-radius:99px;text-decoration:none;animation:in 1s .5s ease-out both}
@keyframes in{from{opacity:0;transform:translateY(12px)}}
</style></head><body><div class="ad"><div><h1>Summer Sale</h1><p>Up to 30% off · ${w}×${h}</p></div><a href="#">Book now</a></div></body></html>`;
  return new NextResponse(html, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
}

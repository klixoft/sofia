// Every page needs a signed-in team member; the API routes check again themselves.
// Left out: the sign-in pages, and /api/upload (Vercel Blob calls it back without a session; the route
// itself checks the member before it lets a file in).
import { NextResponse } from "next/server";
import { auth } from "@/auth";
import { DEMO } from "@/lib/demo";

// demo mode (lib/demo.ts, never in production) has no sign-in
export const proxy = DEMO ? () => NextResponse.next() : auth;

export const config = {
  matcher: ["/((?!api/auth|api/upload|_next/static|_next/image|favicon.ico).*)"],
};

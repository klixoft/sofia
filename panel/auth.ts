import NextAuth from "next-auth";
import type { Provider } from "next-auth/providers";
import Google from "next-auth/providers/google";
import MicrosoftEntraID from "next-auth/providers/microsoft-entra-id";
import Resend from "next-auth/providers/resend";
import { UpstashRedisAdapter } from "@auth/upstash-redis-adapter";
import { redis } from "@/lib/redis";
import { allowed } from "@/lib/allow";
import { DEMO, DEMO_USER } from "@/lib/demo";

// Sign-in methods turn on by their variables in Vercel (see README.md):
//   Google           AUTH_GOOGLE_ID, AUTH_GOOGLE_SECRET
//   Microsoft        AUTH_MICROSOFT_ENTRA_ID_ID, AUTH_MICROSOFT_ENTRA_ID_SECRET, AUTH_MICROSOFT_ENTRA_ID_ISSUER
//   e-mail link      AUTH_RESEND_KEY (+ AUTH_EMAIL_FROM)
// Whoever signs in must be on SOFIA_ALLOWED_EMAILS.
const providers: Provider[] = [];
if (process.env.AUTH_GOOGLE_ID) providers.push(Google);
if (process.env.AUTH_MICROSOFT_ENTRA_ID_ID) providers.push(MicrosoftEntraID);
const email = Boolean(process.env.AUTH_RESEND_KEY);
if (email) providers.push(Resend({ from: process.env.AUTH_EMAIL_FROM ?? "Sofia <onboarding@resend.dev>" }));

export const { handlers, auth, signIn, signOut } = NextAuth({
  // the e-mail link keeps its one-time tokens in the same Redis; sessions themselves are signed cookies
  adapter: email ? UpstashRedisAdapter(redis, { baseKeyPrefix: "auth:" }) : undefined,
  session: { strategy: "jwt", maxAge: 30 * 24 * 3600 },
  providers,
  trustHost: true,
  callbacks: {
    signIn: ({ user }) => allowed(user.email),
    authorized: ({ auth: session }) => allowed(session?.user?.email),
  },
});

export type Member = { email: string; name: string; image: string };

/** The signed-in team member with the name and photo their sign-in gave (Google, Microsoft), for the header. */
export async function profile(): Promise<Member | null> {
  if (DEMO) return DEMO_USER;
  const session = await auth();
  const address = session?.user?.email ?? null;
  if (!address || !allowed(address)) return null;
  return { email: address, name: session?.user?.name ?? "", image: session?.user?.image ?? "" };
}

/** The signed-in team member's address, or null when the request may not use the panel. */
export async function member(): Promise<string | null> {
  if (DEMO) return DEMO_USER.email;
  const session = await auth();
  const address = session?.user?.email ?? null;
  return allowed(address) ? address : null;
}

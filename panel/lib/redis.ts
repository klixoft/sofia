import { Redis } from "@upstash/redis";
import { DEMO, demoRedis } from "@/lib/demo";

// The Upstash Redis Sofia shares with this panel (plugins/sofia/app/sofia/relay.py has the key map).
// The Vercel Marketplace integration names its variables KV_REST_API_*; a direct Upstash setup, UPSTASH_REDIS_REST_*.
// In demo mode (lib/demo.ts, never in production) an in-memory stand-in with sample tickets.
export const redis: Redis = DEMO ? (demoRedis as unknown as Redis) : new Redis({
  url: process.env.KV_REST_API_URL ?? process.env.UPSTASH_REDIS_REST_URL ?? "https://not-configured.invalid",
  token: process.env.KV_REST_API_TOKEN ?? process.env.UPSTASH_REDIS_REST_TOKEN ?? "not-configured",
});

export const KEYS = {
  state: "sofia:state",
  messages: "sofia:messages",
  seen: "sofia:seen",
  actions: "sofia:actions",
  viewer: "sofia:viewer",
  answer: (id: string) => `sofia:ans:${id}`,
};

import { Redis } from "@upstash/redis";

// The Upstash Redis Sofia shares with this panel (plugins/sofia/app/sofia/relay.py has the key map).
// The Vercel Marketplace integration names its variables KV_REST_API_*; a direct Upstash setup, UPSTASH_REDIS_REST_*.
export const redis = new Redis({
  url: process.env.KV_REST_API_URL ?? process.env.UPSTASH_REDIS_REST_URL ?? "https://not-configured.invalid",
  token: process.env.KV_REST_API_TOKEN ?? process.env.UPSTASH_REDIS_REST_TOKEN ?? "not-configured",
});

export const KEYS = {
  state: "sofia:state",
  messages: "sofia:messages",
  seen: "sofia:seen",
  actions: "sofia:actions",
  viewer: "sofia:viewer",
  panel: "sofia:panel",   // this site's address, so Sofia knows where to send the banner pictures
  upkey: "sofia:upkey",   // the key Sofia sends them with
  answer: (id: string) => `sofia:ans:${id}`,
};

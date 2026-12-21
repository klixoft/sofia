# Sofia's panel on Vercel

The same panel as `http://localhost:8788`, reachable from anywhere by the team. Sofia keeps running on the
studio computer; she and this site share one Upstash Redis, and Sofia only connects **out** to it
(`plugins/sofia/app/sofia/relay.py` has the key map). If that computer is off or asleep, the panel opens but shows
Sofia as offline, and what the team sends waits until she is back.

## Deploy

1. **Vercel → Add New → Project →** import `ppavlushka/sofia`. **Root Directory: `panel`.** Framework: Next.js.
2. **Storage** (project → Storage, from the Marketplace):
   - **Upstash for Redis** → connect to the project. It adds `KV_REST_API_URL` and `KV_REST_API_TOKEN`.
   - **Blob** → connect to the project. It adds `BLOB_READ_WRITE_TOKEN` (files the team attaches).
3. **Environment variables** (project → Settings → Environment Variables):

   | Variable | Value |
   | --- | --- |
   | `AUTH_SECRET` | a random string: `npx auth secret` or any 32+ random characters |
   | `SOFIA_ALLOWED_EMAILS` | who may sign in: `anna@studio.com, bob@studio.com` or a whole domain `@studio.com` |
   | `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET` | Google sign-in (Google Cloud → Credentials → OAuth client, redirect URI `https://<panel>/api/auth/callback/google`) |
   | `AUTH_MICROSOFT_ENTRA_ID_ID`, `AUTH_MICROSOFT_ENTRA_ID_SECRET`, `AUTH_MICROSOFT_ENTRA_ID_ISSUER` | Microsoft sign-in (Entra ID app, redirect URI `https://<panel>/api/auth/callback/microsoft-entra-id`; issuer `https://login.microsoftonline.com/<tenant id>/v2.0/`) |
   | `AUTH_RESEND_KEY`, `AUTH_EMAIL_FROM` | sign-in by an e-mail link (Resend) |

   At least one sign-in method is needed. Redeploy after changing variables.
4. **Connect Sofia** on the studio computer:
   ```
   npx vercel link          # in this folder, pick the project
   npx vercel env pull .env.sofia
   sofia relay .env.sofia https://<panel address>
   sofia restart
   ```
   then delete `.env.sofia` (it holds the Redis key). `sofia doctor` shows the connection; `sofia relay off`
   disconnects.

## How it works

| Key | Who writes | What |
| --- | --- | --- |
| `sofia:state` | Sofia | the projects list, mode, pause … (the local panel's snapshot) |
| `sofia:messages` | Sofia | the last 600 messages of every feed |
| `sofia:seen` | Sofia | last sync; older than 60 s = offline |
| `sofia:actions` | panel | commands, button presses and messages from the team, with who sent them |
| `sofia:viewer` | panel | someone has the panel open: Sofia syncs every 2 s (else every 10 s) |
| `sofia:ans:<id>` | Sofia | her short note for a pressed button |

Everyone on the list acts with the studio computer's accounts: hand-ins to MRM and changes in Flow go out under
the Claude account signed in there.

## Local check

**Demo mode**, to try the page on any computer with no Redis and no sign-in: `npm install`, then
`SOFIA_DEMO=1 npm run dev` and open `http://localhost:3000`. It shows a few sample tickets in the light theme,
with sample banners, and the chat answers with a canned reply: nothing reaches Sofia or MRM. It never runs in production
(`next build`, Vercel), and attaching a file does not work in it (no Vercel Blob).


`npm install && npm run build`. The page script (`lib/panel-client.ts`), its CSS (`app/panel.css`) and markup
(`lib/markup.ts`) are copied from the local panel (`plugins/sofia/app/sofia/web.py`): keep them in step.

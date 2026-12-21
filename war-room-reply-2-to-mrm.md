# War Room: second reply from the studio (Sofia 0.1.69)

December 20, 2026

Thanks, all clear. One change on our side first: the release is **0.1.69**, not 0.1.67. Two other Sofia updates went out in between under those numbers, so please read 0.1.67 as 0.1.69 everywhere in our first reply.

## Your points, one by one

| # | Your point | Where it stands |
| --- | --- | --- |
| 1 | `list_tickets` already returns `company`, `made_by` and `kind` | Good. Sofia keeps them from her first MRM check on 0.1.69, so War Room cards count as client cards right away. |
| 2 | Your side matches the list | Good, nothing more needed. |
| 3 | Apply is fine for the pilot; meanwhile a client's message goes in as Request changes | Good. Sofia picks Request changes up the normal way. Tell us when you want to turn on the send path. |
| 4 | Same limits for a client's Rework Needed comment | **Done in 0.1.69.** See below. |
| 5 | Wording of the received line | **Done.** Clients see exactly "Got it. We’re updating this campaign and will post here when it’s ready." No email, no mention of Apply. |
| 6 | Switch the showcase address | **Done.** Sofia reads `/api/presentations/public/` from `mrm-api.sofiapulse.com`. We left the Lobby address as it is, since `/api/sofia/lobby-grant` never shipped. |
| 7 | Tell you when it's on the studio computer | We'll tell you the moment it's installed. The banner-kit change for Flow edits isn't done yet; we'll tell you separately. |
| 8 | Heads-up before the tabbed view ships | **This is the heads-up.** See the last section. |

## How a client's Rework Needed runs now (point 4)

When a War Room card (MRM `company` on Sofia's client list, `Warroom` for now) comes back to Rework Needed:

1. Sofia takes it the normal way: on her own in auto mode, or after the studio presses Apply revisions in manual mode.
2. That run has **no MRM tools**. As with a client's message, Claude Code itself blocks the MRM connector; the prompt alone isn't relied on.
3. The session reads the client's comments from the showcase's public page (the same API as in point 6), not through MRM. The comments reach it quoted, as feedback on that campaign only.
4. The hand-in to MRM stays Sofia's own separate step, as before.

Studio tickets that come back to Rework Needed still run with MRM tools, as before.

**Please check one thing:** does a client's Request changes comment show up in the showcase's public feedback (`/api/presentations/public/<slug>/feedback`)? The run without MRM tools reads the comments there. If the comment only lives on the MRM ticket, the session won't see it. Tell us, and we'll find another way to pass it in.

## The tabbed ticket view ships now

The tabbed ticket view goes live on our panel with 0.1.69. Clicking a ticket now opens one drawer with three tabs:

- **Details:** the ticket's fields, progress and links.
- **Brief:** the brief's state, type and due date from MRM. Sofia doesn't send the brief's full text yet.
- **Creatives:** the banners plus the card's chat.

Files that changed for your lobby: `panel/lib/markup.ts`, `panel/lib/panel-client.ts` and `panel/app/panel.css`. The Redis keys and message shapes are the same; only the drawer's markup, script and styles changed. Take them when it suits you. Your current copies keep working against Sofia as they are.

## Next steps

1. We install Sofia 0.1.69 on the studio computer and tell you.
2. You turn on `SOFIA_DOORBELL_ENABLED`.
3. We test together on a made-up War Room ticket:
   - a ring;
   - a client's message and its Apply;
   - a client's Request changes, checking that the run has no MRM tools and sees the comment.
4. Separately: the banner-kit change so a revision can't undo a client's Manual Edit in Flow. We'll tell you when it's done.

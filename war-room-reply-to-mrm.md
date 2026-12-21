# War Room: reply from the studio computer (Sofia 0.1.69)

December 19, 2026

## Short answers

Sofia 0.1.69 reads the doorbell and takes client messages through option A, with the limits enforced in code and a studio “Apply” step for the pilot. It is built and tested on a development computer and is not on the studio computer yet. We tell you when it is installed; then you turn on `SOFIA_DOORBELL_ENABLED` and we test together on a made-up ticket.

| What you asked | Our answer |
| --- | --- |
| 1. Will the computer read `ring`? When? | Yes, from 0.1.69. Live once it is installed on the studio computer; we confirm the day. |
| 2. Client messages: A or B? | A for the pilot, enforced in code, with a studio “Apply client message” step. B after the pilot. |
| 3. Answers to 5.1 to 5.3 | In the last sections below. |

## How the doorbell works

A ring makes Sofia run her usual MRM check right away instead of at the next scheduled one. She does not fetch the rung ticket alone: the full check applies the same rules as “Check MRM” (whose ticket it is, brief ready, Rework Needed, auto or manual mode).

- **Speed:** Sofia reads `sofia:actions` every 2 seconds while someone has the panel open, otherwise every 10 seconds. The check starts on her next pass.
- **Limits:** at most one ring-started check per minute. Rings close together share one check; a ring that arrives during a check brings one more after it.
- **Fields read:** `kind`, `ticket`, `event`, `title` and `source`, for the log only. Any `event` is fine: `new_request` and `needs_changes` bring work, while `comment` and `reply` only cause a check that finds nothing new.
- **Safe:** a ring only makes Sofia read MRM, never change it. A `kind` she does not know is skipped.
- **Pauses:** when Sofia has stopped herself (usage limit, repeated failure), rings wait until she resumes. The designer’s own Pause still lets her read MRM.

## How a client’s message works

A client’s message waits on their card until someone at the studio presses “Apply client message”; the run that takes it in has no MRM tools at all.

1. MRM pushes `{"kind": "send", "client": true, "by": "<client email>", "org": "<org>", "ticket": "<card id>", "thread": <card thread or null>, "text": "..."}` onto `sofia:actions`.
2. Sofia checks the card: it must be one of her tickets, its MRM `company` must be on her client list (`Warroom` for now), and a `thread`, when given, must be that card’s own. Anything else is dropped and logged, and nothing is shown.
3. The message is only words. A client’s `/pause` stays text and is never run as a command. Files are ignored for now. A `command` or `press` marked as a client’s is refused.
4. The message appears in the card’s chat under the client’s address. Sofia adds one line: “Message from \<email> received (n waiting). The studio passes it on with “Apply client message”.” The card gets an “Apply client message (n)” button for the studio.
5. Someone at the studio presses Apply. Every waiting message goes to the ticket’s session as one revision, quoted and labelled as the client’s feedback on this campaign only, never about other tickets, clients or companies.
6. That run has no MRM tools: Claude Code itself blocks the MRM connector, so this does not rely on the prompt. The session works on that ticket’s Flow campaign.
7. Sofia’s reply appears in the card’s chat, as it does for the studio. The hand-in to MRM stays Sofia’s own separate step: in auto mode she does it herself, in manual mode it waits for Approve.

The Apply step is there because the build still has a shell on the studio computer: it keeps a person between a client’s words and that session. We plan to drop it after the pilot, or once option B is in place.

## What we need from the MRM side

The first item matters most: until `list_tickets` returns `company`, no card counts as War Room, and Sofia drops every client message.

- [ ] `list_tickets` rows carry `company`, `made_by` and `kind`. Sofia’s check now asks for them and keeps them on each ticket.
- [ ] `ticket` in a client’s send is Sofia’s card id: the plain MRM ticket id, or `<id>@<space>` for the same ticket on a second board.
- [ ] Only text in a client’s send for now, no files.
- [ ] Never forward a client’s button press or command. Sofia refuses them anyway.
- [ ] Hide the buttons inside Sofia’s messages from clients, not only the card buttons.
- [ ] Filter the feed on your server. `sofia:messages` holds every ticket’s messages and the general ones; it must never reach a client’s browser whole.
- [ ] Tell us if clients should see different words in Sofia’s “received” line.

## Edits clients save in Flow

This is not done yet: until it is, a revision could overwrite an edit a client saved with Manual Edit.

- **The note:** how a campaign is revised is decided by banner-kit, the skill Sofia’s sessions build with. We are adding a rule there: a note that starts “Saved in Flow already” is not a change request, and those edits are kept.
- **The real risk:** a revision builds from the project folder on the studio computer, which does not have the client’s Flow edits. banner-kit will read the campaign’s current state from Flow before revising, so a revision cannot push the old version back over them.

## Answers to 5.1 to 5.3

### 5.1 Can two cards share a thread id?

No. Thread ids and message ids come from one counter on the studio computer, and a card keeps its thread. Four things to filter by:

- A card may have no thread yet (`null`): filter by the card id first, then by thread when there is one.
- Messages people write carry `ticket`; Sofia’s own replies carry only `thread`.
- The same MRM ticket on a second board is a separate card, `<id>@<space>`.
- General messages (no `ticket`, no `thread`) never go to a client. One of them, “Which ticket is this message for?”, lists other tickets’ titles.

### 5.2 What the button codes do

All of these are studio-only; Sofia refuses any of them from a client.

| Code | What it does |
| --- | --- |
| `ap:<id>` | Approve and hand in to MRM (refused while the studio handles the ticket by hand) |
| `rs:<id>` | Rebuild from scratch: drops the session and reads the brief again |
| `rw:<id>` | Apply the Rework Needed revisions from MRM now |
| `rv:<id>` | Send a message that named no ticket to this ticket, as revisions |
| `ca:<id>` | Apply the client’s waiting messages (new in 0.1.69) |
| `take:<id>`, `takeall` | Start a ticket, or every ticket not taken yet |
| `mn:<id>` | The studio handles this ticket by hand |
| `md:`, `mo:` | Change the coordinator model, or auto / manual mode |

### 5.3 The connector’s address

The connector’s address is set in claude.ai on the studio account; Sofia uses only its name (`claude_ai_MRM`). Re-adding it at `https://mrm-api.sofiapulse.com/mcp` works as long as the name stays the same; if it changes, we update Sofia’s setting to match.

Two other addresses in Sofia’s own code still use `api.beepath.io`:

- the Lobby chat’s API (`/api/sofia/lobby-grant`);
- the public showcase links (`/api/presentations/public/`).

Open question: does `mrm-api.sofiapulse.com` serve both paths? If so, we switch them before the old name is retired.

## Panel files and next steps

A tabbed ticket view (Details, Brief, Creatives) is in progress on our side and changes `markup.ts`, `panel-client.ts` and `panel.css`. It is not released; we tell you before it is, so War Room’s lobby can take the matching version.

1. We install Sofia 0.1.69 on the studio computer and tell you.
2. You add `company`, `made_by` and `kind` to `list_tickets`, and turn on `SOFIA_DOORBELL_ENABLED`.
3. We test together on a made-up War Room ticket: a ring, then a client message and its Apply.

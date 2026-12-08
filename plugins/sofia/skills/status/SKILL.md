---
name: status
description: Shows what Sofia is doing: tickets in work, waiting for an answer, on review, in the queue. Use when the user says "/sofia:status", "что делает София", "статус Софии".
---

# Sofia status

Talk to the user in Russian, short.

Run `~/.sofia/app/bin/sofia status` and report it in plain words. For a ticket in work it prints the command that opens its session; give it only when the user asks to look inside. To see whether Sofia herself is alive, read the last lines of `~/.sofia/logs/sofia.log`. When Sofia talks through the web panel (Windows), the same picture is at http://localhost:8788.

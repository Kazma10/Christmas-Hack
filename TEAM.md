# Team split (4 people)

Each person owns one module, so you rarely edit the same file. Work on a branch named `<name>/<feature>` and open small PRs to `main`.

| Person | Owns | First tasks |
| --- | --- | --- |
| A: 1soul integration | `soulbook/onesoul.py`, `soulbook/fixtures/` | Log in via OTP and capture the session cookie; try `ONESOUL_MOCK=0`; add richer fixtures (more matches, all 3 intents); ask the 1soul team at the event if matchmaking can be enabled for hackers. |
| B: Agent | `soulbook/agent.py` | Tune the system prompt for the "reason to meet" (track 03); stream steps to the UI; pick the model; handle errors and retries. |
| C: Booking tools | `soulbook/tools.py` | Replace the hard-coded `VENUES` with a real search (Google Places / OpenTable); send the invite (email or WhatsApp link); add availability/time-slot picking. |
| D: Modal + UI + demo | `modal_app.py`, `soulbook/web.py` | Get `modal deploy` live early and share the URL; polish the UI (match cards, step-by-step agent trace, download .ics); record the 2-min demo and submit by 16:00. |

## Timeline (Dec 16)

- **12:30** everyone runs Quick start from the README.
- **13:00** first deploy on Modal (D); agent books a mock match end to end (B + C).
- **14:30** feature freeze; only fixes and polish after this.
- **15:30** record demo (D) and write the submission blurb.
- **16:00** submit: GitHub repo + 2-min video at https://www.aiagentslab.uk/events/christmas#tracks. For track 04, also post a Christmas video tagging @1soul_ai with #1soulcore.

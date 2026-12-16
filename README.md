# Christmas-Hack: SoulBook

A Claude agent on [Modal](https://modal.com) that turns a [1soul](https://1soul.ai) match into a real meetup: it explains why the two people should meet, picks a plan (a 1soul event or a venue that fits their shared interests), books it and accepts the match.

Hackathon tracks: **01** (best agent on Modal), **02** (1soul match → real booking), **03** (matchmaker: a reason two people should meet). See [TEAM.md](TEAM.md) for who owns what.

## Quick start

```bash
pip install -r requirements-dev.txt
cp .env.example .env            # add ANTHROPIC_API_KEY
python -m pytest -q             # smoke tests, no keys needed
set -a; . ./.env; set +a
python -m soulbook.agent        # run the agent on a mock match
fastapi dev soulbook/web.py     # local UI at http://localhost:8000
```

## Modal

```bash
modal setup                                                     # once, log in
modal secret create anthropic ANTHROPIC_API_KEY=sk-ant-...      # once per workspace
modal run modal_app.py                                          # run the agent remotely
modal serve modal_app.py                                        # dev URL with hot reload
modal deploy modal_app.py                                       # public URL for the demo
```

## 1soul API

- Base URL `https://api.1soul.ai`; interactive docs at [/docs](https://api.1soul.ai/docs).
- Auth: phone OTP (`POST /auth/send-otp`, `POST /auth/verify-otp`) sets a session cookie. Put the `Cookie` header in `ONESOUL_SESSION_COOKIE`.
- `GET /matches/` currently returns `503 Matchmaking is coming very soon`, so `ONESOUL_MOCK=1` (default) serves matches from `soulbook/fixtures/matches.json`.
- `GET /events/public` is live and needs no auth; the agent uses it for real events.

## Layout

| Path | What |
| --- | --- |
| `soulbook/onesoul.py` | 1soul API client + mock mode |
| `soulbook/tools.py` | Tools the agent can call (events, venues, invites, booking) |
| `soulbook/agent.py` | Claude tool-use loop |
| `soulbook/web.py` | FastAPI app + UI |
| `modal_app.py` | Modal deployment |

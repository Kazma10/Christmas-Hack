# Greenlight

**Green power deals, greenlit by both sides.** AI agents that match renewable power buyers with generators and negotiate the deal (formerly "PPA Matchmaker").

Matches synthetic renewable generators with commercial buyers looking for a power purchase agreement (PPA). A buyer brief is screened against every provider offer in parallel on [Modal](https://modal.com), Anthropic-powered buyer and provider agents exchange one proposal and at most one counteroffer, a deterministic validator enforces the commercial limits, and a simulated term sheet unlocks only after both sides approve the same terms.

**Live demo:** https://kazma10--ppa-matchmaker-web.us-east.modal.run

| Track | What to look at |
| --- | --- |
| 01 Best agent on Modal | Screening runs 16 `screen_offer` Modal calls in parallel (each also asks Claude for a match reason); **Negotiate all in parallel** runs one `negotiate_offer` Modal call per eligible offer, each a Claude buyer/provider negotiation. Call ids are shown in the UI. |
| 01 Strategy tournament | **Strategy tournament** runs 3 buyer strategies (aggressive, balanced, cooperative) against every eligible offer, one `negotiate_offer` Modal call per pairing. The cheapest agreed deal wins by rule and a Claude judge explains the price-versus-risk trade-off. |
| 03 Matchmaker agent | Every eligible offer gets a Claude-written **"Why you should meet"** reason, grounded in the explainable score factors. |
| 02 1soul match → booking | After both parties approve, **Book intro call** runs a Claude booking agent that picks the call slot, the best live 1soul public event to meet at, and a deal-specific agenda, then writes the calendar invite (`.ics`). The agent message transport is still a labelled 1soul simulation (see below). |

**Demo prototype only.** All projects, prices and outcomes are synthetic. Not an energy broker, legal adviser or contracting service.

## Rate limit

Every endpoint that can call Claude (`/api/screen`, `/api/negotiate`, `/api/negotiate_all`, `/api/tournament`, `/api/deals/{id}/book`, `/api/parse_brief`) is limited in memory to 30 requests per IP per hour and 500 per day across everyone. A full demo run is about 3 such requests. Change the limits with `PPA_LIMIT_PER_IP_HOUR` and `PPA_LIMIT_PER_DAY`.

## Plain-English brief and 1soul events

- **Fill brief with Claude** (`POST /api/parse_brief`): type your needs in a sentence and Claude fills the form through a tool call validated against `BuyerBrief`.
- **Meet in person at a 1soul event** (`GET /api/onesoul/events`): once a deal is approved, the page lists real 1soul public events from `https://api.1soul.ai/events/public`, which needs no auth. Agent messaging still goes through the labelled local adapter.

## Customise agents, create buyers and providers

Click **Customise** under the brief (or **+ New buyer** next to the demo buyers):

- **Agents:** buyer style (aggressive, balanced, cooperative) and provider style (firm: declines counters more than 4% below the ask; balanced; flexible: opens 3% lower), plus up to 300 characters of instructions for each agent. The validator enforces the styles' numbers, and a provider floor quoted in a message is redacted.
- **Create a buyer:** name, sector and brief, saved in the browser next to the demo buyers. Its name is passed to the buyer agent.
- **Create a provider:** up to 5 synthetic projects with a confidential floor, saved in the browser and sent with each live request as `custom_offers` (validated by `CustomOffer`). They are screened, negotiated and entered in the tournament alongside the catalogue. The guided demo ignores them and replays the recorded run.

## 2-minute demo script

A word-for-word version with timings is in [DEMO_SCRIPT.md](DEMO_SCRIPT.md).

1. **0:00 Problem (15s).** Corporate buyers want renewable PPAs; matching them with generators is slow and opaque.
2. **0:15 Brief + screening (30s).** (Shortcut: **Watch the guided demo** on the landing page, or **Guided demo** in the app header, plays this whole flow by itself with captions.) Open the live URL (landing page), click **Launch the demo**, type "London data centre, about 5 GWh a year, wind or solar, max £80/MWh, 10 years from 2027" and click **Fill brief with Claude**, then **Screen offers**. Point at the status chips (Modal, Claude), the 16 Modal call ids, the parallel speedup, the explainable score bars and the 14 rejected offers with reasons.
3. **0:45 Matchmaker (15s).** Read one Claude **"Why you should meet"** line.
4. **1:00 Agents negotiate (30s).** Click **Negotiate all in parallel**: one Modal job per offer, each a Claude buyer vs provider negotiation. Open Fenland: £82 ask → buyer counter → accepted, with every validator check green. Mention the provider's floor never reaches the browser.
5. **1:30 Approval + booking (20s).** Approve as buyer (still locked), approve as provider (term sheet unlocks), click **Book intro call** and show the live 1soul events card.
6. **1:50 Close (10s).** Synthetic data, simulated term sheet, 1soul transport simulated; real Modal + Claude.

## Quick start (no keys needed)

```bash
pip install -r requirements-dev.txt
python -m pytest -q                         # rules engine, negotiation, approval gate, API
PPA_SCREENING=local fastapi dev ppa/web.py  # http://localhost:8000
```

Without keys every external integration falls back to a labelled local path; the status bar in the UI says which one is live.

## Live path

```bash
export ANTHROPIC_API_KEY=sk-ant-...          # local agents use Claude
modal setup                                   # once, log in (or set MODAL_TOKEN_ID / MODAL_TOKEN_SECRET)
modal secret create anthropic ANTHROPIC_API_KEY=sk-ant-...
modal run modal_app.py                        # screen the demo brief: 16 parallel Modal calls, prints call ids
modal deploy modal_app.py                     # public demo URL; the web app calls screen_offer on Modal
```

After `modal deploy`, a local `fastapi dev ppa/web.py` (with `PPA_SCREENING=auto`) also screens on the deployed Modal function.

| Env var | Meaning |
| --- | --- |
| `ANTHROPIC_API_KEY` | Enables Claude for agent messages. Unset → deterministic fallback, labelled. |
| `ANTHROPIC_MODEL` | Default `claude-haiku-5-5`, the cheapest model that kept to the negotiation rules in testing. |
| `PPA_SCREENING` | `auto` (Modal if deployed, else local), `local`, or `modal` (fail instead of falling back). |
| `PPA_NO_ANTHROPIC` | Set at `modal deploy` time to skip the `anthropic` Modal secret. |

## How it decides

- **Screening** (`ppa/matching.py`): reject on volume, region (GB = England/Scotland/Wales), technology, term overlap or start date; **direct fit** if asking ≤ ceiling; **negotiable** if asking > ceiling ≥ floor; reject if floor > ceiling. Score /100 = price 40 + volume fit 20 + term overlap 15 + region 10 + technology 15, all shown in the UI.
- **Negotiation** (`ppa/negotiation.py`): provider proposes at its asking price; buyer accepts or makes one counteroffer; provider accepts or declines. Claude writes the messages and suggests prices; the validator caps counters at the ceiling, blocks acceptance below the floor, and checks price, volume, term and start date before any terms reach approval.
- **Approval** (`ppa/deals.py`): buyer and provider each approve a hash of the terms; the term sheet appears only when both hashes match. `GET /api/deals/{id}/invite.ics` then returns the intro-call invite (409 before both approve).
- **Confidential floor**: never sent to the browser or the buyer agent.

## 1soul

The PRD routes the agent exchange through 1soul. Its public API (`https://api.1soul.ai/docs`) has no documented agent-to-agent interface for third parties yet, so messages go through a local adapter labelled "simulation, not 1soul" (`ppa/onesoul.py`). Add the real transport there once the 1soul team confirms the supported interface.

## Layout

| Path | What |
| --- | --- |
| `ppa/models.py` | Buyer brief, provider offer, screening result, terms; demo brief |
| `ppa/data/offers.json` | 16 synthetic GB offers (wind, solar, hydro, tidal), each with a different outcome |
| `ppa/data/buyers.json` | 5 synthetic demo buyers, one click each on the landing page and in the app |
| `ppa/static/landing.html` | Landing page at `/`; the app is at `/app` |
| `ppa/matching.py` | Screening rules + explainable score + ranking |
| `ppa/screening.py` | Fan-out: one screening or negotiation job per offer on Modal, or labelled local fallback |
| `ppa/agents.py` | Claude buyer/provider agents (structured tool output), matchmaker reason, fallbacks |
| `ppa/negotiation.py` | Proposal → counteroffer → decision, plus validator |
| `ppa/deals.py` | Dual-approval gate and simulated term sheet |
| `ppa/onesoul.py` | Agent message transport (local adapter today) |
| `ppa/web.py`, `ppa/static/index.html` | FastAPI API + single-page UI |
| `modal_app.py` | Modal app: `screen_offer` + `negotiate_offer` functions + web endpoint |

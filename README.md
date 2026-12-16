# PPA Matchmaker

Matches synthetic renewable generators with commercial buyers looking for a power purchase agreement (PPA). A buyer brief is screened against every provider offer in parallel on [Modal](https://modal.com), Anthropic-powered buyer and provider agents exchange one proposal and at most one counteroffer, a deterministic validator enforces the commercial limits, and a simulated term sheet unlocks only after both sides approve the same terms.

**Demo prototype only.** All projects, prices and outcomes are synthetic. Not an energy broker, legal adviser or contracting service.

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
modal run modal_app.py                        # screen the demo brief: 8 parallel Modal calls, prints call ids
modal deploy modal_app.py                     # public demo URL; the web app calls screen_offer on Modal
```

After `modal deploy`, a local `fastapi dev ppa/web.py` (with `PPA_SCREENING=auto`) also screens on the deployed Modal function.

| Env var | Meaning |
| --- | --- |
| `ANTHROPIC_API_KEY` | Enables Claude for agent messages. Unset → deterministic fallback, labelled. |
| `ANTHROPIC_MODEL` | Default `claude-sonnet-5-5`. |
| `PPA_SCREENING` | `auto` (Modal if deployed, else local), `local`, or `modal` (fail instead of falling back). |
| `PPA_NO_ANTHROPIC` | Set at `modal deploy` time to skip the `anthropic` Modal secret. |

## How it decides

- **Screening** (`ppa/matching.py`): reject on volume, region (GB = England/Scotland/Wales), technology, term overlap or start date; **direct fit** if asking ≤ ceiling; **negotiable** if asking > ceiling ≥ floor; reject if floor > ceiling. Score /100 = price 40 + volume fit 20 + term overlap 15 + region 10 + technology 15, all shown in the UI.
- **Negotiation** (`ppa/negotiation.py`): provider proposes at its asking price; buyer accepts or makes one counteroffer; provider accepts or declines. Claude writes the messages and suggests prices; the validator caps counters at the ceiling, blocks acceptance below the floor, and checks price, volume, term and start date before any terms reach approval.
- **Approval** (`ppa/deals.py`): buyer and provider each approve a hash of the terms; the term sheet appears only when both hashes match.
- **Confidential floor**: never sent to the browser or the buyer agent.

## 1soul

The PRD routes the agent exchange through 1soul. Its public API (`https://api.1soul.ai/docs`) has no documented agent-to-agent interface for third parties yet, so messages go through a local adapter labelled "simulation, not 1soul" (`ppa/onesoul.py`). Add the real transport there once the 1soul team confirms the supported interface.

## Layout

| Path | What |
| --- | --- |
| `ppa/models.py` | Buyer brief, provider offer, screening result, terms; demo brief |
| `ppa/data/offers.json` | 8 synthetic GB offers, each with a different outcome |
| `ppa/matching.py` | Screening rules + explainable score + ranking |
| `ppa/screening.py` | One job per offer on Modal, or labelled local fallback |
| `ppa/agents.py` | Claude buyer/provider agents (structured tool output) + fallbacks |
| `ppa/negotiation.py` | Proposal → counteroffer → decision, plus validator |
| `ppa/deals.py` | Dual-approval gate and simulated term sheet |
| `ppa/onesoul.py` | Agent message transport (local adapter today) |
| `ppa/web.py`, `ppa/static/index.html` | FastAPI API + single-page UI |
| `modal_app.py` | Modal app: `screen_offer` function + web endpoint |

# Team plan

The vertical slice is built and tested; split only where work can run in parallel.

| Owner | Area | Parallel tasks |
| --- | --- | --- |
| Modal | `modal_app.py` | `modal deploy` early, share the URL, run `modal run modal_app.py` for the demo terminal shot. |
| Agents + 1soul | `ppa/agents.py`, `ppa/onesoul.py` | Add the Anthropic key, tune prompts; ask the 1soul team for the supported agent interface and add it as a transport. |
| UI | `ppa/static/index.html` | Polish only; keep every "synthetic / fallback" label visible. |
| Data + demo | `ppa/data/offers.json`, demo script | Keep the 8 outcomes covered (tests check them); rehearse match → counteroffer → dual approval; record the 2-min video. |

Run `python -m pytest -q` before pushing.

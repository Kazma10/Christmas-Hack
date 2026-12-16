"""Modal deployment.

  modal run modal_app.py      # screen the demo brief: one Modal call per offer, in parallel
  modal serve modal_app.py    # dev URL with hot reload
  modal deploy modal_app.py   # public URL for the demo

The web app reads ANTHROPIC_API_KEY from a Modal secret named "anthropic":
  modal secret create anthropic ANTHROPIC_API_KEY=sk-ant-...
Set PPA_NO_ANTHROPIC=1 when deploying to skip it (agents then use labelled fallback messages).
"""
import os

import modal

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    .add_local_python_source("ppa", ignore=["**/__pycache__/**"])
)
app = modal.App("ppa-matchmaker", image=image)
web_secrets = [] if os.environ.get("PPA_NO_ANTHROPIC") else [modal.Secret.from_name("anthropic")]


@app.function(secrets=web_secrets, timeout=90, scaledown_window=900)
def screen_offer(brief: dict, offer: dict) -> dict:
    from ppa.screening import screen_job

    return screen_job(brief, offer)


@app.function(secrets=web_secrets, timeout=180, scaledown_window=900)
def negotiate_offer(brief: dict, offer: dict) -> dict:
    from ppa.screening import negotiate_job

    return negotiate_job(brief, offer)


# One long-lived container: deal approvals live in memory, so keep it warm between steps of a demo.
@app.function(secrets=web_secrets, timeout=300, max_containers=1, scaledown_window=1800)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def web():
    from ppa import screening
    from ppa.web import app as fastapi_app

    screening.MODAL_FN = screen_offer
    screening.NEGOTIATE_FN = negotiate_offer
    return fastapi_app


@app.local_entrypoint()
def main():
    from ppa.matching import load_offers
    from ppa.models import DEMO_BRIEF

    brief = DEMO_BRIEF.model_dump(mode="json")
    offers = [o.model_dump(mode="json") for o in load_offers()]
    calls = [(o, screen_offer.spawn(brief, o)) for o in offers]
    for o, call in calls:
        r = call.get()["result"]
        print(f"{call.object_id}  {o['id']:<15} {r['status']:<11} score={r['score']:>5}  {r['reasons'][0]}")

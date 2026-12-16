"""Run one independent screening job per offer: on Modal when deployed, otherwise locally (labelled)."""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor

from .matching import screen_offer
from .models import BuyerBrief, ProviderOffer, ScreeningResult

MODAL_APP = "ppa-matchmaker"
MODAL_FUNCTION = "screen_offer"
MODAL_FN = None  # set by modal_app.web() so the deployed web app calls its own function


def screen_job(brief: dict, offer: dict) -> dict:
    """The unit of work Modal runs once per offer. Plain dicts in and out so it serialises cleanly."""
    t0 = time.perf_counter()
    result = screen_offer(BuyerBrief(**brief), ProviderOffer(**offer))
    return {
        "result": result.model_dump(mode="json"),
        "task_id": os.environ.get("MODAL_TASK_ID"),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


def _run_modal(brief: dict, offers: list[dict]) -> list[dict]:
    fn = MODAL_FN
    if fn is None:
        import modal

        fn = modal.Function.from_name(MODAL_APP, MODAL_FUNCTION)
    calls = [(o, fn.spawn(brief, o)) for o in offers]
    jobs = []
    for offer, call in calls:
        out = call.get(timeout=60)
        jobs.append({"offer_id": offer["id"], "call_id": call.object_id, **out})
    return jobs


def _run_local(brief: dict, offers: list[dict]) -> list[dict]:
    with ThreadPoolExecutor(max_workers=len(offers) or 1) as pool:
        outs = list(pool.map(lambda o: screen_job(brief, o), offers))
    return [{"offer_id": o["id"], "call_id": None, **out} for o, out in zip(offers, outs)]


def screen_all(brief: BuyerBrief, offers: list[ProviderOffer]) -> dict:
    b = brief.model_dump(mode="json")
    os_ = [o.model_dump(mode="json") for o in offers]
    mode = os.environ.get("PPA_SCREENING", "auto")
    if mode != "local":
        try:
            return {"executor": "modal", "note": f"{len(os_)} parallel Modal function calls",
                    "jobs": _run_modal(b, os_)}
        except Exception as e:  # not deployed, no token, network
            if mode == "modal":
                raise
            note = f"Local fallback (simulation, not Modal): {type(e).__name__}: {str(e)[:160]}"
    else:
        note = "Local fallback (simulation, not Modal): PPA_SCREENING=local"
    return {"executor": "local", "note": note, "jobs": _run_local(b, os_)}


def results_from(run: dict) -> list[ScreeningResult]:
    return [ScreeningResult(**j["result"]) for j in run["jobs"]]

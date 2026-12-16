"""Fan out one independent job per offer: on Modal when deployed, otherwise locally (labelled).

Used for screening (rules + a Claude "why meet" line per eligible offer) and for running every
eligible negotiation in parallel.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor

from . import agents
from .matching import screen_offer
from .models import AgentSettings, BuyerBrief, ProviderOffer, ScreeningResult

MODAL_APP = "ppa-matchmaker"
MODAL_FUNCTION = "screen_offer"
NEGOTIATE_FUNCTION = "negotiate_offer"
MODAL_FN = None  # set by modal_app.web() so the deployed web app calls its own functions
NEGOTIATE_FN = None


def _timed(fn):
    t0 = time.perf_counter()
    out = fn()
    return {**out, "task_id": os.environ.get("MODAL_TASK_ID"),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2)}


def _warm_imports() -> dict:
    from . import negotiation, onesoul  # noqa: F401

    if agents.anthropic_enabled():
        import anthropic  # noqa: F401
    time.sleep(1)  # hold the container so the other warm-up calls each start their own
    return {}


def screen_job(brief: dict | None, offer: dict | None) -> dict:
    """The unit of work Modal runs once per offer. Plain dicts in and out so it serialises cleanly."""
    if brief is None:  # warm-up call: start the container and pay the import cost now
        return _warm_imports()
    def run():
        result = screen_offer(BuyerBrief(**brief), ProviderOffer(**offer)).model_dump(mode="json")
        meet = agents.meet_reason(brief, offer, result) if result["status"] != "rejected" else None
        return {"result": result, "meet": meet}
    return _timed(run)


def negotiate_job(brief: dict | None, offer: dict | None) -> dict:
    if brief is None:
        return _warm_imports()
    from .negotiation import negotiate
    from .onesoul import get_transport

    offer = dict(offer)
    strategy = offer.pop("strategy", None)  # the tournament runs one job per (offer, strategy)
    settings = AgentSettings(**offer.pop("agents", {}))
    return _timed(lambda: negotiate(BuyerBrief(**brief), ProviderOffer(**offer), get_transport(), strategy,
                                    settings))


def _fan_out(name: str, override, job, brief: BuyerBrief, offers: list[ProviderOffer], timeout: int) -> dict:
    t0 = time.perf_counter()
    run = _fan_out_inner(name, override, job, brief, offers, timeout)
    run["wall_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return run


def _fan_out_inner(name: str, override, job, brief: BuyerBrief, offers: list[ProviderOffer], timeout: int) -> dict:
    b = brief.model_dump(mode="json")
    os_ = [o if isinstance(o, dict) else o.model_dump(mode="json") for o in offers]
    mode = os.environ.get("PPA_SCREENING", "auto")
    if mode != "local":
        try:
            fn = override
            if fn is None:
                import modal

                fn = modal.Function.from_name(MODAL_APP, name)
            calls = [(o, fn.spawn(b, o)) for o in os_]
            jobs = [{**c.get(timeout=timeout), "offer_id": o["id"], "call_id": c.object_id} for o, c in calls]
            return {"executor": "modal", "note": f"{len(os_)} parallel Modal function calls", "jobs": jobs}
        except Exception as e:  # not deployed, no token, network
            if mode == "modal":
                raise
            note = f"Local fallback (simulation, not Modal): {type(e).__name__}: {str(e)[:160]}"
    else:
        note = "Local fallback (simulation, not Modal): PPA_SCREENING=local"
    with ThreadPoolExecutor(max_workers=len(os_) or 1) as pool:
        outs = list(pool.map(lambda o: job(b, o), os_))
    return {"executor": "local", "note": note,
            "jobs": [{**out, "offer_id": o["id"], "call_id": None} for o, out in zip(os_, outs)]}


_warmed = 0.0


def warm(n_screen: int, n_negotiate: int = 3) -> bool:
    """Start Modal worker containers ahead of the first click. No Claude calls; at most once a minute."""
    global _warmed
    if (os.environ.get("PPA_SCREENING") == "local" or MODAL_FN is None or NEGOTIATE_FN is None
            or time.time() - _warmed < 60):
        return False
    _warmed = time.time()
    for fn, n in ((MODAL_FN, n_screen), (NEGOTIATE_FN, n_negotiate)):
        for _ in range(n):
            fn.spawn(None, None)
    return True


def screen_all(brief: BuyerBrief, offers: list[ProviderOffer]) -> dict:
    return _fan_out(MODAL_FUNCTION, MODAL_FN, screen_job, brief, offers, 90)


def _with(o: ProviderOffer, settings: AgentSettings | None, **extra) -> dict:
    return {**ProviderOffer.model_dump(o, mode="json"), **extra,
            **({"agents": settings.model_dump()} if settings else {})}


def negotiate_all(brief: BuyerBrief, offers: list[ProviderOffer], settings: AgentSettings | None = None) -> dict:
    jobs = [_with(o, settings) for o in offers]
    return _fan_out(NEGOTIATE_FUNCTION, NEGOTIATE_FN, negotiate_job, brief, jobs, 180)


def tournament(brief: BuyerBrief, offers: list[ProviderOffer], settings: AgentSettings | None = None) -> dict:
    """Every buyer strategy against every eligible offer, one Modal job per pairing."""
    pairs = [_with(o, settings, strategy=s) for o in offers for s in agents.STRATEGIES]
    run = _fan_out(NEGOTIATE_FUNCTION, NEGOTIATE_FN, negotiate_job, brief, pairs, 180)
    for job in run["jobs"]:  # a worker from before strategies existed ran the default strategy
        job.setdefault("strategy", "balanced")
    return run


def results_from(run: dict) -> list[ScreeningResult]:
    return [ScreeningResult(**j["result"]) for j in run["jobs"]]

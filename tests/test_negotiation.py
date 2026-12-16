import pytest

from ppa import agents, deals
from ppa.matching import load_offers
from ppa.models import DEMO_BRIEF
from ppa.negotiation import negotiate
from ppa.onesoul import LocalAdapter

OFFERS = {o.id: o for o in load_offers()}


@pytest.fixture(autouse=True)
def no_anthropic(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_prd_example_counteroffer():
    out = negotiate(DEMO_BRIEF, OFFERS["fenland-solar"], LocalAdapter())
    assert out["deal"] and out["counteroffers"] == 1
    assert out["terms"]["price"] == 78 and out["terms"]["term_years"] == 10
    assert [m["kind"] for m in out["transcript"]] == ["proposal", "counteroffer", "accept"]
    assert all(m["channel"] == "local" for m in out["transcript"])


def test_direct_fit_no_counter():
    out = negotiate(DEMO_BRIEF, OFFERS["moray-wind"], LocalAdapter())
    assert out["deal"] and out["counteroffers"] == 0 and out["terms"]["price"] == 76


def test_rejected_offer_reports_no_deal():
    out = negotiate(DEMO_BRIEF, OFFERS["cambrian-wind"], LocalAdapter())
    assert not out["deal"] and "No deal" in out["reason"] and not out["transcript"]


def test_counter_below_floor_is_declined():
    brief = DEMO_BRIEF.model_copy(update={"max_price": 75})  # counter 73.12 < floor 74
    out = negotiate(brief, OFFERS["fenland-solar"], LocalAdapter())
    assert not out["deal"] and out["transcript"][-1]["kind"] == "decline"


def test_validator_overrides_rogue_agents(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    replies = iter([
        {"price": 90, "accept": False, "message": "open"},
        {"price": 85, "accept": False, "message": "counter above ceiling"},
        {"price": 85, "accept": True, "message": "ok"},
    ])
    monkeypatch.setattr(agents, "_ask", lambda s, p: next(replies))
    out = negotiate(DEMO_BRIEF, OFFERS["fenland-solar"], LocalAdapter())
    assert out["deal"] and out["terms"]["price"] == 80
    assert any("capped" in n for n in out["notes"])
    assert "Validator override: counteroffer is £80/MWh" in out["transcript"][1]["message"]
    assert all(c["ok"] for c in out["checks"])
    assert out["transcript"][0]["author"].startswith("anthropic:")


def test_provider_cannot_accept_below_floor(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    replies = iter([
        {"price": 82, "accept": False, "message": "open"},
        {"price": 60, "accept": False, "message": "lowball"},
        {"price": 60, "accept": True, "message": "sure"},
    ])
    monkeypatch.setattr(agents, "_ask", lambda s, p: next(replies))
    out = negotiate(DEMO_BRIEF, OFFERS["fenland-solar"], LocalAdapter())
    assert not out["deal"] and any("below its floor" in n for n in out["notes"])
    assert "Validator override: declined" in out["transcript"][-1]["message"]


def test_dual_approval_gate():
    terms = negotiate(DEMO_BRIEF, OFFERS["fenland-solar"], LocalAdapter())["terms"]
    d = deals.create(terms)
    assert d["term_sheet"] is None
    d = deals.approve(d["id"], "buyer", d["terms_hash"])
    assert d["term_sheet"] is None
    with pytest.raises(deals.ApprovalError):
        deals.approve(d["id"], "provider", "different-terms")
    d = deals.approve(d["id"], "provider", d["terms_hash"])
    assert "NON-BINDING" in d["term_sheet"] and "£78/MWh" in d["term_sheet"]

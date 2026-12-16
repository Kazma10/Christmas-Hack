from fastapi.testclient import TestClient

from ppa.models import DEMO_BRIEF
from ppa.web import app


def test_end_to_end(monkeypatch):
    monkeypatch.setenv("PPA_SCREENING", "local")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = TestClient(app)
    assert c.get("/").status_code == 200
    assert "price_floor" not in c.get("/api/offers").text
    brief = DEMO_BRIEF.model_dump(mode="json")
    s = c.post("/api/screen", json=brief).json()
    assert s["executor"] == "local" and len(s["results"]) == 8
    assert "price_floor" not in str(s)
    n = c.post("/api/negotiate", json={"brief": brief, "offer_id": "fenland-solar"}).json()
    d = n["deal_state"]
    assert d["term_sheet"] is None
    c.post(f"/api/deals/{d['id']}/approve", json={"party": "buyer", "terms_hash": d["terms_hash"]})
    assert c.get(f"/api/deals/{d['id']}").json()["term_sheet"] is None
    r = c.post(f"/api/deals/{d['id']}/approve", json={"party": "provider", "terms_hash": d["terms_hash"]})
    assert "SIMULATED" in r.json()["term_sheet"]
    assert c.post("/api/negotiate", json={"brief": brief, "offer_id": "nope"}).status_code == 404

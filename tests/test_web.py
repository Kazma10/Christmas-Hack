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


def test_meet_reason_parallel_negotiations_and_invite(monkeypatch):
    monkeypatch.setenv("PPA_SCREENING", "local")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = TestClient(app)
    brief = DEMO_BRIEF.model_dump(mode="json")
    s = c.post("/api/screen", json=brief).json()
    eligible = [r for r in s["results"] if r["status"] != "rejected"]
    assert eligible and all(r["meet"]["text"] for r in eligible)
    assert all(r["meet"] is None for r in s["results"] if r["status"] == "rejected")

    r = c.post("/api/negotiate_all", json={"brief": brief}).json()
    assert r["executor"] == "local"
    assert {o["offer_id"] for o in r["outcomes"]} == {e["offer_id"] for e in eligible}
    assert "price_floor" not in str(r)
    d = next(o for o in r["outcomes"] if o["offer_id"] == "fenland-solar")["deal_state"]

    assert c.get(f"/api/deals/{d['id']}/invite.ics").status_code == 409
    for party in ("buyer", "provider"):
        c.post(f"/api/deals/{d['id']}/approve", json={"party": party, "terms_hash": d["terms_hash"]})
    ics = c.get(f"/api/deals/{d['id']}/invite.ics")
    assert ics.status_code == 200 and ics.headers["content-type"].startswith("text/calendar")
    body = ics.text.replace("\r\n ", "")
    assert "BEGIN:VEVENT" in body and "ORGANIZER" in body and "T100000Z" in body and "Fenland" in body

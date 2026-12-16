from fastapi.testclient import TestClient

from ppa.models import DEMO_BRIEF
from ppa.web import app


def test_end_to_end(monkeypatch):
    monkeypatch.setenv("PPA_SCREENING", "local")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = TestClient(app)
    assert c.get("/").status_code == 200 and "Launch" in c.get("/").text
    assert c.get("/app").status_code == 200 and len(c.get("/api/buyers").json()) == 5
    assert "price_floor" not in c.get("/api/offers").text
    brief = DEMO_BRIEF.model_dump(mode="json")
    s = c.post("/api/screen", json=brief).json()
    assert s["executor"] == "local" and len(s["results"]) == 16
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


def test_parse_brief_needs_claude(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert TestClient(app).post("/api/parse_brief", json={"text": "5 GWh of wind"}).status_code == 503


def test_onesoul_events(monkeypatch):
    from ppa import onesoul

    ev = lambda t, s: {"title": t, "starts_at": s, "status": "active", "location_label": "London", "secret": 1}
    monkeypatch.setattr(onesoul, "_fetch_events", lambda: [ev("Old", "2020-01-01T10:00:00+00:00"),
                                                         ev("New", "2099-01-01T10:00:00+00:00")])
    onesoul._cache.clear()
    r = TestClient(app).get("/api/onesoul/events").json()
    assert [e["title"] for e in r["upcoming"]] == ["New"] and [e["title"] for e in r["recent"]] == ["Old"]
    assert "secret" not in str(r)
    onesoul._cache.clear()


def test_claude_endpoints_are_rate_limited(monkeypatch):
    from ppa import limits

    monkeypatch.setenv("PPA_SCREENING", "local")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(limits, "PER_IP_PER_HOUR", 2)
    c = TestClient(app)
    brief = DEMO_BRIEF.model_dump(mode="json")
    assert [c.post("/api/screen", json=brief).status_code for _ in range(3)] == [200, 200, 429]
    assert c.post("/api/screen", json=brief, headers={"x-forwarded-for": "203.0.113.9"}).status_code == 429
    monkeypatch.setattr(limits, "_client_ip", lambda request: "203.0.113.9")
    assert c.post("/api/screen", json=brief).status_code == 200
    assert c.get("/api/status").status_code == 200

    limits.reset()
    monkeypatch.setattr(limits, "GLOBAL_PER_DAY", 1)
    assert c.post("/api/screen", json=brief).status_code == 200
    monkeypatch.setattr(limits, "_client_ip", lambda request: "198.51.100.1")
    r = c.post("/api/screen", json=brief)
    assert r.status_code == 429 and "Daily" in r.json()["detail"]


def test_zero_hourly_quota_returns_429(monkeypatch):
    from ppa import limits

    monkeypatch.setenv("PPA_SCREENING", "local")
    monkeypatch.setattr(limits, "PER_IP_PER_HOUR", 0)
    assert TestClient(app).post("/api/screen", json=DEMO_BRIEF.model_dump(mode="json")).status_code == 429


def test_warm_is_a_no_op_without_modal():
    assert TestClient(app).post("/api/warm").json() == {"warmed": False}


def test_guided_demo_replays_a_recorded_run_without_claude(monkeypatch):
    monkeypatch.setattr("ppa.limits.PER_IP_PER_HOUR", 0)  # replay must not touch the Claude budget
    c = TestClient(app)
    s = c.post("/api/demo/screen").json()
    assert s["recorded"] and len(s["results"]) == 16
    assert "price_floor" not in str(s)
    n = c.post("/api/demo/negotiate_all").json()
    deal = next(o["deal_state"] for o in n["outcomes"] if o["deal"])
    assert c.post(f"/api/deals/{deal['id']}/approve",
                  json={"party": "buyer", "terms_hash": deal["terms_hash"]}).json()["term_sheet"] is None


def test_tournament_and_booking_agent(monkeypatch):
    from ppa import onesoul

    monkeypatch.setenv("PPA_SCREENING", "local")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(onesoul, "_cache", {"at": 1e12, "events": [{
        "title": "Winter Social", "status": "active", "starts_at": "2099-01-05T19:00:00+00:00",
        "location_label": "London", "external_url": "https://example.com"}]})
    c = TestClient(app)
    r = c.post("/api/tournament", json={"brief": DEMO_BRIEF.model_dump(mode="json")}).json()
    assert {o["strategy"] for o in r["outcomes"]} == {"aggressive", "balanced", "cooperative"}
    assert "price_floor" not in str(r)
    deals_ = [o for o in r["outcomes"] if o["deal"]]
    w = r["outcomes"][r["winner"]]
    assert w["terms"]["price"] == min(o["terms"]["price"] for o in deals_) and r["verdict"]["text"]

    d = w["deal_state"]
    assert c.post(f"/api/deals/{d['id']}/book").status_code == 409
    for party in ("buyer", "provider"):
        c.post(f"/api/deals/{d['id']}/approve", json={"party": party, "terms_hash": d["terms_hash"]})
    k = c.post(f"/api/deals/{d['id']}/book").json()["booking"]
    assert len(k["agenda"]) == 3 and k["event"]["title"] == "Winter Social"
    body = c.get(f"/api/deals/{d['id']}/invite.ics").text.replace("\r\n ", "")
    assert "Agenda:" in body and "Winter Social" in body


def test_demo_replay_tournament_and_booking():
    c = TestClient(app)
    r = c.post("/api/demo/tournament").json()
    assert r["recorded"] and "price_floor" not in str(r)
    d = r["outcomes"][r["winner"]]["deal_state"]
    for party in ("buyer", "provider"):
        c.post(f"/api/deals/{d['id']}/approve", json={"party": party, "terms_hash": d["terms_hash"]})
    assert c.post(f"/api/demo/book/{d['id']}").json()["booking"]["agenda"]


MINE = {"id": "custom-hilltop", "project": "Hilltop Solar", "technology": "solar", "region": "England",
        "available_mwh": 9000, "asking_price": 90, "price_floor": 70, "min_term_years": 5, "max_term_years": 15,
        "earliest_start": "2027-01-01"}


def test_custom_provider_and_agent_settings(monkeypatch):
    monkeypatch.setenv("PPA_SCREENING", "local")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = TestClient(app)
    brief = DEMO_BRIEF.model_dump(mode="json")
    s = c.post("/api/screen", json={"brief": brief, "custom_offers": [MINE]}).json()
    assert len(s["results"]) == 17 and "price_floor" not in str(s)
    assert next(r for r in s["results"] if r["offer_id"] == MINE["id"])["status"] == "negotiable"

    def run(**agents):
        return c.post("/api/negotiate", json={"brief": brief, "offer_id": MINE["id"], "custom_offers": [MINE],
                                              "agents": agents}).json()
    balanced = run()  # buyer counters £78, above the £70 floor
    assert balanced["deal"] and balanced["terms"]["price"] == 78 and balanced["deal_state"]["region"] == "England"
    firm = run(provider_style="firm")  # firm holds out for 96% of the £90 ask
    assert not firm["deal"] and firm["provider_style"] == "firm"
    flexible = run(provider_style="flexible", buyer_style="cooperative", buyer_name="Acme Ltd",
                   buyer_notes="Mention our net-zero target.")
    assert flexible["transcript"][0]["price"] == 87.3 and flexible["strategy"] == "cooperative"
    assert flexible["deal"] and flexible["terms"]["price"] == 79.2

    r = c.post("/api/negotiate_all", json={"brief": brief, "custom_offers": [MINE],
                                           "agents": {"provider_style": "firm"}}).json()
    assert MINE["id"] in {o["offer_id"] for o in r["outcomes"]}
    assert all(o["provider_style"] == "firm" for o in r["outcomes"])
    t = c.post("/api/tournament", json={"brief": brief, "custom_offers": [MINE]}).json()
    assert sum(o["offer_id"] == MINE["id"] for o in t["outcomes"]) == 3

    bad = [{**MINE, "price_floor": 95}, {**MINE, "id": "fenland-solar"}, {**MINE, "technology": "coal"}]
    for b in bad:
        assert c.post("/api/screen", json={"brief": brief, "custom_offers": [b]}).status_code == 422
    assert c.post("/api/negotiate", json={"brief": brief, "offer_id": "custom-hilltop"}).status_code == 404
    assert c.post("/api/screen", json={"brief": brief, "custom_offers": [MINE] * 6}).status_code == 422


def test_custom_instructions_cannot_leak_provider_floor():
    from ppa.models import ProviderOffer
    from ppa.negotiation import _redact_floor

    o = ProviderOffer(**MINE)
    assert _redact_floor(o, "We can't go below 70.00 per MWh, or £ 70, but 70.5, 170 or 70,000 MWh at Site 70 is fine.", 78) == \
        "We can't go below £[confidential] per MWh, or £[confidential], but 70.5, 170 or 70,000 MWh at Site 70 is fine."
    from ppa.agents import opening_price
    assert opening_price(o, "flexible") == 87.3
    assert opening_price(ProviderOffer(**{**MINE, "price_floor": 89}), "flexible") == 90
    assert _redact_floor(o, "Our floor is £70 so £78 works.", 78) == "Our floor is £[confidential] so £78 works."

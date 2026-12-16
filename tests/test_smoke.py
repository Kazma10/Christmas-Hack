from soulbook.onesoul import OneSoulClient
from soulbook.tools import TOOLS, FUNCTIONS, run_tool

MATCH = "0b6f3c2e-1111-4a4a-9a9a-000000000001"


def test_tools_have_functions():
    assert {t["name"] for t in TOOLS} == set(FUNCTIONS)


def test_mock_match_and_venues():
    c = OneSoulClient(mock=True)
    m = run_tool(c, "get_match", {"match_id": MATCH})
    shared = set(m["me"]["interests"]) & set(m["other_user_profile"]["interests"])
    assert run_tool(c, "search_venues", {"interests": list(shared)})


def test_invite():
    inv = run_tool(OneSoulClient(mock=True), "create_invite", {
        "title": "Coffee", "start_iso": "2026-12-18T10:00:00", "duration_minutes": 60,
        "location": "Monmouth", "description": "hi"})
    assert "BEGIN:VEVENT" in inv["ics"]


def test_invite_is_utc():
    inv = run_tool(OneSoulClient(mock=True), "create_invite", {
        "title": "Coffee", "start_iso": "2026-07-01T10:00:00", "duration_minutes": 30,
        "location": "x", "description": "y"})
    assert "DTSTART:20260701T090000Z" in inv["ics"]

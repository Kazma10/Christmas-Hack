"""1soul API client (owner: Person A).

Live API: https://api.1soul.ai (FastAPI, docs at /docs). Auth is a session
cookie obtained via phone OTP (/auth/send-otp then /auth/verify-otp).
Matchmaking endpoints currently return 503 "coming very soon", so
ONESOUL_MOCK=1 (default) serves matches from fixtures/matches.json.
Public events (/events/public) need no auth and are always live.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

BASE_URL = os.environ.get("ONESOUL_BASE_URL", "https://api.1soul.ai")
FIXTURES = Path(__file__).parent / "fixtures" / "matches.json"


class OneSoulClient:
    def __init__(self, mock: bool | None = None, session_cookie: str | None = None):
        self.mock = os.environ.get("ONESOUL_MOCK", "1") == "1" if mock is None else mock
        cookie = session_cookie or os.environ.get("ONESOUL_SESSION_COOKIE")
        headers = {"Cookie": cookie} if cookie else {}
        self.http = httpx.Client(base_url=BASE_URL, headers=headers, timeout=20)

    def send_otp(self, phone_number: str, channel: str = "whatsapp") -> dict:
        return self._req("POST", "/auth/send-otp", json={"phone_number": phone_number, "channel": channel})

    def verify_otp(self, phone_number: str, code: str) -> dict:
        return self._req("POST", "/auth/verify-otp", json={"phone_number": phone_number, "code": code})

    def list_matches(self, intent: str | None = None, limit: int = 20) -> list[dict]:
        if self.mock:
            matches = json.loads(FIXTURES.read_text())
            return [m for m in matches if intent in (None, m["intent"])][:limit]
        params = {"limit": limit, **({"intent": intent} if intent else {})}
        return self._req("GET", "/matches/", params=params)

    def get_match(self, match_id: str) -> dict:
        if self.mock:
            for m in json.loads(FIXTURES.read_text()):
                if m["id"] == match_id:
                    return m
            raise KeyError(f"No mock match {match_id}")
        return self._req("GET", f"/matches/{match_id}")

    def accept_match(self, match_id: str) -> dict:
        if self.mock:
            return {"status": "ok", "message": "mock: match accepted"}
        return self._req("POST", f"/matches/{match_id}/accept", json={"create_whatsapp_group_if_mutual": True})

    def public_events(self) -> list[dict]:
        return self._req("GET", "/events/public")

    def signup_event(self, event_id: str) -> dict:
        if self.mock:
            return {"status": "ok", "message": f"mock: signed up to {event_id}"}
        return self._req("POST", f"/events/{event_id}/signup")

    def _req(self, method: str, path: str, **kw):
        r = self.http.request(method, path, **kw)
        r.raise_for_status()
        return r.json()

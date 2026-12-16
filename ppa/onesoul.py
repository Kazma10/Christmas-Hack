"""Agent-to-agent message transport.

1soul's public API (https://api.1soul.ai/docs) has no documented agent-to-agent interface for
third parties yet, so the only transport here is a local in-process adapter, always labelled as a
simulation. Add a real 1soul transport here once the 1soul team confirms the supported interface.
"""
from __future__ import annotations

import json
import time
import urllib.request
import uuid
from datetime import datetime, timezone

EVENTS_URL = "https://api.1soul.ai/events/public"
_cache: dict = {}


class LocalAdapter:
    channel = "local"
    label = "Local test adapter (simulation, not 1soul)"

    def __init__(self):
        self.log: list[dict] = []

    def send(self, sender: str, recipient: str, kind: str, body: dict) -> dict:
        msg = {
            "id": str(uuid.uuid4()),
            "channel": self.channel,
            "from": sender,
            "to": recipient,
            "kind": kind,
            "sent_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **body,
        }
        self.log.append(msg)
        return msg


def get_transport():
    return LocalAdapter()


def _fetch_events() -> list[dict]:
    with urllib.request.urlopen(EVENTS_URL, timeout=8) as r:
        return json.load(r)


def public_events(now: datetime | None = None) -> dict:
    """Live 1soul public events (no auth), split into upcoming and most recent. Cached for 10 minutes."""
    if not _cache or time.time() - _cache["at"] > 600:
        _cache.update(at=time.time(), events=_fetch_events())
    now = now or datetime.now(timezone.utc)
    keep = ("title", "tagline", "event_type", "starts_at", "timezone", "location_label", "external_url")
    events = sorted((e for e in _cache["events"] if e.get("status") == "active"), key=lambda e: e["starts_at"])
    upcoming = [e for e in events if datetime.fromisoformat(e["starts_at"]) > now]
    past = [e for e in events if datetime.fromisoformat(e["starts_at"]) <= now]
    trim = lambda es: [{k: e.get(k) for k in keep} for e in es]
    return {"source": EVENTS_URL, "upcoming": trim(upcoming[:3]), "recent": trim(past[-3:][::-1])}

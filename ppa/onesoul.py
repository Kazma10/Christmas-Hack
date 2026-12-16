"""Agent-to-agent message transport.

1soul's public API (https://api.1soul.ai/docs) has no documented agent-to-agent interface for
third parties yet, so the only transport here is a local in-process adapter, always labelled as a
simulation. Add a real 1soul transport here once the 1soul team confirms the supported interface.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone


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

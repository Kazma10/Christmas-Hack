"""In-memory rate limit for endpoints that spend Claude credit. The web app runs as one Modal container."""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

PER_IP_PER_HOUR = int(os.environ.get("PPA_LIMIT_PER_IP_HOUR", "30"))
GLOBAL_PER_DAY = int(os.environ.get("PPA_LIMIT_PER_DAY", "500"))

_lock = threading.Lock()
_by_ip: dict[str, deque] = defaultdict(deque)
_all: deque = deque()


def _client_ip(request: Request) -> str:
    # Modal's proxy sets the peer address to the real client and drops X-Forwarded-For, so it can't be spoofed.
    return request.client.host if request.client else "unknown"


def reset() -> None:
    with _lock:
        _by_ip.clear()
        _all.clear()


def claude_budget(request: Request) -> None:
    """FastAPI dependency: 429 once a caller or the whole demo exceeds its Claude budget."""
    now, ip = time.time(), _client_ip(request)
    with _lock:
        hits = _by_ip[ip]
        while hits and hits[0] < now - 3600:
            hits.popleft()
        while _all and _all[0] < now - 86400:
            _all.popleft()
        if len(_all) >= GLOBAL_PER_DAY:
            raise HTTPException(429, "Daily demo budget reached. Please try again tomorrow.")
        if len(hits) >= PER_IP_PER_HOUR:
            wait = int(hits[0] + 3600 - now) // 60 + 1 if hits else 60
            raise HTTPException(429, f"Rate limit: {PER_IP_PER_HOUR} AI runs per hour. Try again in {wait} min.")
        hits.append(now)
        _all.append(now)

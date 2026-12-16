"""Booking tools the agent can call (owner: Person C).

Each tool is a plain function plus a JSON schema in TOOLS. Add new tools
(venue search, restaurant booking, Google Calendar, WhatsApp message) here.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .onesoul import OneSoulClient

VENUES = [
    {"name": "Monmouth Coffee, Borough", "tags": ["coffee", "startups", "fintech"], "area": "London Bridge"},
    {"name": "The Castle Climbing Centre", "tags": ["climbing"], "area": "Stoke Newington"},
    {"name": "Daunt Books + Marylebone café", "tags": ["books", "art", "brunch"], "area": "Marylebone"},
    {"name": "Rocket Padel, Wandsworth", "tags": ["padel"], "area": "Wandsworth"},
    {"name": "Draughts Board Game Café", "tags": ["board games"], "area": "Waterloo"},
    {"name": "Hyde Park parkrun + brunch", "tags": ["running", "brunch"], "area": "Hyde Park"},
]


def get_match(client: OneSoulClient, match_id: str) -> dict:
    return client.get_match(match_id)


def list_events(client: OneSoulClient, upcoming_only: bool = True) -> list[dict]:
    now = datetime.now(timezone.utc)
    out = []
    for e in client.public_events():
        if upcoming_only and datetime.fromisoformat(e["starts_at"]) < now:
            continue
        out.append({k: e.get(k) for k in ("id", "title", "event_type", "tagline", "starts_at", "location_label", "external_url")})
    return out


def search_venues(client: OneSoulClient, interests: list[str]) -> list[dict]:
    wanted = {i.lower() for i in interests}
    scored = sorted(VENUES, key=lambda v: -len(wanted & set(v["tags"])))
    return [v for v in scored if wanted & set(v["tags"])] or VENUES[:3]


def book_event(client: OneSoulClient, event_id: str) -> dict:
    return client.signup_event(event_id)


def create_invite(client: OneSoulClient, title: str, start_iso: str, duration_minutes: int, location: str, description: str) -> dict:
    start = datetime.fromisoformat(start_iso)
    if start.tzinfo is None:
        start = start.replace(tzinfo=ZoneInfo("Europe/London"))
    end = start + timedelta(minutes=duration_minutes)
    fmt = "%Y%m%dT%H%M%S"
    utc = lambda d: d.astimezone(timezone.utc).strftime(fmt) + "Z"
    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SoulBook//EN", "BEGIN:VEVENT",
        f"UID:{uuid.uuid4()}@soulbook", f"DTSTAMP:{utc(datetime.now(timezone.utc))}",
        f"DTSTART:{utc(start)}", f"DTEND:{utc(end)}",
        f"SUMMARY:{title}", f"LOCATION:{location}", f"DESCRIPTION:{description}",
        "END:VEVENT", "END:VCALENDAR",
    ])
    return {"title": title, "start": start.isoformat(), "end": end.isoformat(), "location": location, "ics": ics}


def accept_match(client: OneSoulClient, match_id: str) -> dict:
    return client.accept_match(match_id)


FUNCTIONS = {f.__name__: f for f in (get_match, list_events, search_venues, book_event, create_invite, accept_match)}

TOOLS = [
    {"name": "get_match", "description": "Fetch a 1soul match: both profiles, intent, compatibility and review summary.",
     "input_schema": {"type": "object", "properties": {"match_id": {"type": "string"}}, "required": ["match_id"]}},
    {"name": "list_events", "description": "List upcoming public 1soul social events in London that the pair could attend together.",
     "input_schema": {"type": "object", "properties": {"upcoming_only": {"type": "boolean"}}}},
    {"name": "search_venues", "description": "Find London venues matching shared interests.",
     "input_schema": {"type": "object", "properties": {"interests": {"type": "array", "items": {"type": "string"}}}, "required": ["interests"]}},
    {"name": "book_event", "description": "Sign the user up to a 1soul event by id.",
     "input_schema": {"type": "object", "properties": {"event_id": {"type": "string"}}, "required": ["event_id"]}},
    {"name": "create_invite", "description": "Create a calendar invite (.ics) for the meetup. start_iso is ISO 8601; without an offset it is London time.",
     "input_schema": {"type": "object", "properties": {
         "title": {"type": "string"}, "start_iso": {"type": "string"}, "duration_minutes": {"type": "integer"},
         "location": {"type": "string"}, "description": {"type": "string"}},
         "required": ["title", "start_iso", "duration_minutes", "location", "description"]}},
    {"name": "accept_match", "description": "Accept the 1soul match on the user's behalf once a plan is booked.",
     "input_schema": {"type": "object", "properties": {"match_id": {"type": "string"}}, "required": ["match_id"]}},
]


def run_tool(client: OneSoulClient, name: str, args: dict):
    return FUNCTIONS[name](client, **args)

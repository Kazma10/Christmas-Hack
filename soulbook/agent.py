"""Claude tool-use agent loop (owner: Person B)."""
from __future__ import annotations

import json
import os
from datetime import datetime

import anthropic

from .onesoul import OneSoulClient
from .tools import TOOLS, run_tool

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")

SYSTEM = """You are SoulBook, a matchmaker agent for 1soul.
Given a 1soul match id:
1. Fetch the match and explain in 1-2 sentences the single best reason these two should meet.
2. Pick one concrete plan: an upcoming 1soul event if it fits, otherwise a venue from shared interests.
3. Book it: sign up to the event or create a calendar invite at a sensible London time this week.
4. Accept the match.
Finish with a short summary: reason to meet, the plan (what/where/when), and what was booked.
Today is {today}."""


def run(match_id: str, client: OneSoulClient | None = None, max_turns: int = 10) -> dict:
    client = client or OneSoulClient()
    llm = anthropic.Anthropic()
    messages = [{"role": "user", "content": f"Book a meetup for 1soul match {match_id}."}]
    trace = []
    for _ in range(max_turns):
        resp = llm.messages.create(
            model=MODEL, max_tokens=2048, tools=TOOLS, messages=messages,
            system=SYSTEM.format(today=datetime.now().strftime("%A %d %B %Y")),
        )
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text")
            return {"summary": text, "trace": trace}
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            try:
                out = run_tool(client, block.name, block.input)
            except Exception as e:  # surface tool errors to the model
                out = {"error": str(e)}
            trace.append({"tool": block.name, "input": block.input, "output": out})
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out, default=str)})
        messages.append({"role": "user", "content": results})
    return {"summary": "Stopped: too many turns.", "trace": trace}


if __name__ == "__main__":
    import sys
    print(json.dumps(run(sys.argv[1] if len(sys.argv) > 1 else "0b6f3c2e-1111-4a4a-9a9a-000000000001"), indent=2, default=str))

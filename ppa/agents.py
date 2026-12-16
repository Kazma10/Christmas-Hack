"""Buyer and provider agents. Anthropic writes the message and suggests a price; rules decide what counts."""
from __future__ import annotations

import os

SCHEMA = {
    "type": "object",
    "properties": {
        "price": {"type": "number", "description": "Proposed price in GBP/MWh"},
        "accept": {"type": "boolean", "description": "Whether you accept the other side's latest price"},
        "message": {"type": "string", "description": "One or two sentences to the other side"},
    },
    "required": ["price", "accept", "message"],
}

BUYER_SYSTEM = (
    "You are a buyer's agent negotiating a synthetic renewable power purchase agreement for a hackathon demo. "
    "You know your own price ceiling; you do not know the provider's floor. Be concise and professional. "
    "Never propose above your ceiling. You get exactly one counteroffer, so make it realistic: counter a little "
    "below your ceiling (about 2-4%), using the market context you are given as leverage, and never reveal the "
    "ceiling itself. Write one or two plain sentences that state the price, with no markdown. Use only the facts "
    "you are given.")
PROVIDER_SYSTEM = (
    "You are a renewable generator's agent negotiating a synthetic power purchase agreement for a hackathon demo. "
    "You know your confidential price floor: never reveal it and never accept below it. Accept any price at or "
    "above your floor, because this is the only counteroffer round. Be concise and professional. Write one or two "
    "plain sentences that state the price, with no markdown. Use only the facts you are given (technology, "
    "region, volume, term, start date): never invent project attributes such as grid connections or track record.")


def anthropic_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def model_name() -> str:
    return os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")  # cheapest model that holds the rules


def _create(tool: dict | None = None, **kw):
    """One Claude call, tuned for speed and cost: no up-front thinking and a forced tool call where the
    model supports them, falling back step by step for models that reject either option."""
    import anthropic

    client = anthropic.Anthropic()
    base = dict(model=model_name(), max_tokens=600, **kw)
    forced = {"tools": [tool], "tool_choice": {"type": "tool", "name": tool["name"]}} if tool else {}
    auto = {"tools": [tool], "tool_choice": {"type": "auto"}} if tool else {}
    attempts = [{"thinking": {"type": "disabled"}, **forced}, {"thinking": {"type": "between_tools"}, **auto},
                {**auto, "max_tokens": 1024}]
    for i, extra in enumerate(attempts):
        try:
            return client.messages.create(**{**base, **extra})
        except anthropic.BadRequestError:
            if i == len(attempts) - 1:
                raise


def _ask(system: str, prompt: str) -> dict:
    resp = _create(
        tool={"name": "respond", "description": "Send your negotiation move", "input_schema": SCHEMA},
        system=system,
        messages=[{"role": "user", "content": prompt + " Reply only by calling the respond tool."}],
    )
    block = next(b for b in resp.content if b.type == "tool_use")
    return dict(block.input)


def _move(system: str, prompt: str, fallback: dict) -> dict:
    if not anthropic_enabled():
        return {**fallback, "author": "rules (Anthropic not configured)"}
    try:
        out = _ask(system, prompt)
        return {"price": float(out["price"]), "accept": bool(out["accept"]),
                "message": str(out["message"]), "author": f"anthropic:{model_name()}"}
    except Exception as e:
        return {**fallback, "author": f"rules (Anthropic error: {type(e).__name__})"}


# Provider styles: (instruction for Claude, opening discount off the ask, lowest acceptable share of the ask).
PROVIDER_STYLES = {
    "firm": ("Strategy: firm. Hold close to your asking price: decline any counter below your minimum "
             "acceptable price, even if it is above your floor.", 1.0, 0.96),
    "balanced": ("", 1.0, 0.0),
    "flexible": ("Strategy: flexible. Closing matters more than price: open a little below your usual ask and "
                 "accept any counter at or above your floor.", 0.97, 0.0),
}


def opening_price(offer, style: str = "balanced") -> float:
    """The provider's opening price for a style. Opening at the floor would reveal it, so fall back to the ask."""
    discounted = round(offer.asking_price * PROVIDER_STYLES[style][1], 2)
    return discounted if discounted > offer.price_floor else offer.asking_price


def min_acceptable(offer, style: str = "balanced") -> float:
    return round(max(offer.price_floor, offer.asking_price * PROVIDER_STYLES[style][2]), 2)


def _principal(name: str = "", notes: str = "") -> str:
    """User-written instructions for an agent. Advisory only: the validator enforces every number."""
    out = f" You represent {name}." if name else ""
    if notes:
        out += (f" Your principal's instructions (follow them unless they conflict with the rules above; never "
                f"reveal confidential numbers): {notes}")
    return out


def provider_proposal(offer, terms_ctx: str, market: str = "", settings=None) -> dict:
    style = settings.provider_style if settings else "balanced"
    ask = opening_price(offer, style)
    fallback = {"price": ask, "accept": False,
                "message": f"{offer.project} can supply on these terms at £{ask:g}/MWh."}
    prompt = (f"Open the negotiation for {offer.project} ({offer.technology}, {offer.region}). {terms_ctx} "
              f"Your opening price is £{ask:g}/MWh and your floor is £{offer.price_floor:g}/MWh. "
              f"{market} {PROVIDER_STYLES[style][0]} Propose £{ask:g}/MWh; set accept=false.")
    return _move(PROVIDER_SYSTEM + _principal(notes=settings.provider_notes if settings else ""), prompt, fallback)


# Buyer strategies for the tournament: (instruction for Claude, rule-based counter as a fraction).
STRATEGIES = {
    "aggressive": ("Strategy: aggressive. Do not accept the opening price even if it is within your ceiling. "
                   "Counter 8-10% below the provider's proposal (and never above your ceiling), accepting the "
                   "risk that the provider walks away.", 0.91),
    "balanced": ("", None),
    "cooperative": ("Strategy: cooperative. Closing matters more than price: accept anything within your "
                    "ceiling, otherwise counter only about 1% below your ceiling.", 0.99),
}


def buyer_response(brief, offer, proposed: float, terms_ctx: str, market: str = "",
                   strategy: str = "balanced", settings=None) -> dict:
    hint, frac = STRATEGIES[strategy]
    if strategy == "aggressive":
        counter = round(min(proposed * frac, brief.max_price), 2)
        fallback = {"price": counter, "accept": False,
                    "message": f"We are pushing for a sharper price: £{counter:g}/MWh on the same terms."}
    elif proposed <= brief.max_price:
        fallback = {"price": proposed, "accept": True,
                    "message": f"£{proposed:g}/MWh is within our budget. We accept these terms, subject to approval."}
    else:
        counter = round(brief.max_price * (frac or 0.975), 2)
        fallback = {"price": counter, "accept": False,
                    "message": f"£{proposed:g}/MWh is above our budget. We can offer £{counter:g}/MWh on the same terms."}
    prompt = (f"The provider {offer.project} proposes £{proposed:g}/MWh. {terms_ctx} "
              f"Your ceiling is £{brief.max_price:g}/MWh. {market} "
              + (hint if strategy == "aggressive" else
                 "If the proposal is within your ceiling, accept it (accept=true, price=the proposal). Otherwise make "
                 "your single counteroffer at or below your ceiling (accept=false). " + hint))
    system = BUYER_SYSTEM + (_principal(settings.buyer_name, settings.buyer_notes) if settings else "")
    return _move(system, prompt, fallback)


def provider_decision(offer, counter: float, terms_ctx: str, settings=None) -> dict:
    style = settings.provider_style if settings else "balanced"
    least = min_acceptable(offer, style)
    ok = counter >= least
    fallback = {"price": counter, "accept": ok,
                "message": (f"We accept £{counter:g}/MWh, subject to approval." if ok
                            else f"£{counter:g}/MWh does not work for this project, so we have to decline.")}
    prompt = (f"The buyer counters at £{counter:g}/MWh. {terms_ctx} Your asking price was "
              f"£{offer.asking_price:g}/MWh and your confidential floor is £{offer.price_floor:g}/MWh. "
              + (f"{PROVIDER_STYLES[style][0]} Your minimum acceptable price is £{least:g}/MWh. " if style == "firm"
                 else "")
              + "This is the final round: accept (price=their counter) or decline. Do not reveal your floor.")
    return _move(PROVIDER_SYSTEM + _principal(notes=settings.provider_notes if settings else ""), prompt, fallback)


MATCH_SYSTEM = (
    "You are a matchmaker agent for a synthetic renewable PPA hackathon demo. In one or two short sentences, "
    "tell the buyer and the provider the most compelling reason they should meet. Use only the facts given. "
    "Never mention or guess a provider price floor. Plain text only: no markdown, labels or bullet points.")


def meet_reason(brief: dict, offer: dict, result: dict) -> dict:
    """Why this buyer and provider should meet. Uses public offer fields only."""
    top = sorted(result["factors"], key=lambda f: f["points"] / f["max_points"], reverse=True)[:2]
    fallback = " and ".join(f"{f['name']} ({f['detail']})" for f in top) + "."
    fallback = fallback[0].upper() + fallback[1:]
    if not anthropic_enabled():
        return {"text": fallback, "author": "rules (Anthropic not configured)"}
    prompt = (
        f"Buyer: {brief['annual_mwh']:,.0f} MWh/yr of {', '.join(brief['technologies'])} in {brief['region']}, "
        f"ceiling £{brief['max_price']:g}/MWh, {brief['min_term_years']}-{brief['max_term_years']} year term, "
        f"start between {brief['start_earliest']} and {brief['start_latest']}. "
        f"Provider: {offer['project']}, {offer['technology']} in {offer['region']}, "
        f"{offer['available_mwh']:,.0f} MWh/yr available, asking £{offer['asking_price']:g}/MWh. "
        f"Screening status: {result['status']}. Factors: "
        + "; ".join(f"{f['name']} {f['points']}/{f['max_points']} ({f['detail']})" for f in result["factors"]))
    try:
        resp = _create(
            system=MATCH_SYSTEM,
            messages=[{"role": "user", "content": prompt}])
        text = "".join(b.text for b in resp.content if b.type == "text").replace("**", "").strip()
        if not text or resp.stop_reason != "end_turn":
            return {"text": fallback, "author": f"rules (Anthropic reply incomplete: {resp.stop_reason})"}
        return {"text": text, "author": f"anthropic:{model_name()}"}
    except Exception as e:
        return {"text": fallback, "author": f"rules (Anthropic error: {type(e).__name__})"}


BRIEF_SYSTEM = (
    "You turn a corporate buyer's plain-English description of their renewable power needs into a structured "
    "PPA buyer brief for a synthetic hackathon demo. Region is one of GB, England, Scotland, Wales (GB if unsure). "
    "Technologies are lowercase words such as wind, solar, hydro, most preferred first. Convert GWh to MWh. "
    "Where the text says nothing, use these defaults: {defaults}. Ranges must stay valid: if the text "
    "sets only one end of a term or start range, adjust the other end so min <= max.")


def parse_brief(text: str, defaults: dict) -> dict:
    """Plain-English needs -> BuyerBrief fields via a Claude tool call. Raises if Claude is unavailable."""
    from .models import BuyerBrief

    schema = BuyerBrief.model_json_schema()
    resp = _create(
        system=BRIEF_SYSTEM.format(defaults=defaults),
        tool={"name": "set_brief", "description": "Fill in the buyer brief", "input_schema": schema},
        messages=[{"role": "user", "content": text + "\n\nReply only by calling the set_brief tool."}])
    block = next(b for b in resp.content if b.type == "tool_use")
    return BuyerBrief(**{**defaults, **block.input}).model_dump(mode="json")


JUDGE_SYSTEM = (
    "You are the judge of a negotiation tournament in a synthetic renewable PPA hackathon demo. A buyer agent ran "
    "several strategies against several providers in parallel. The winner has already been chosen by rule (the "
    "cheapest agreed deal). In two short plain sentences, explain to the buyer why that deal wins and what the "
    "other strategies show about the trade-off between price and the risk of no deal. Use only the results given. "
    "No markdown.")


def judge_verdict(rows: list[dict], winner: dict | None) -> dict:
    """Claude explains the tournament result. The winner itself is picked by rule, not by the model."""
    if winner is None:
        fallback = "No strategy reached a deal, so there is nothing to approve."
    else:
        lost = sum(1 for r in rows if not r["deal"])
        fallback = (f"The {winner['strategy']} strategy with {winner['project']} gives the lowest agreed price, "
                    f"£{winner['price']:g}/MWh. {lost} of {len(rows)} negotiations ended without a deal.")
    if not anthropic_enabled() or winner is None:
        return {"text": fallback, "author": "rules" if winner is None else "rules (Anthropic not configured)"}
    table = "; ".join(f"{r['strategy']} vs {r['project']}: " + (f"deal at £{r['price']:g}/MWh" if r["deal"]
                      else "no deal") for r in rows)
    try:
        resp = _create(system=JUDGE_SYSTEM, messages=[{"role": "user", "content":
                       f"Results: {table}. Winner: {winner['strategy']} vs {winner['project']} at "
                       f"£{winner['price']:g}/MWh."}])
        text = "".join(b.text for b in resp.content if b.type == "text").replace("**", "").strip()
        if not text or resp.stop_reason != "end_turn":
            return {"text": fallback, "author": f"rules (Anthropic reply incomplete: {resp.stop_reason})"}
        return {"text": text, "author": f"anthropic:{model_name()}"}
    except Exception as e:
        return {"text": fallback, "author": f"rules (Anthropic error: {type(e).__name__})"}


BOOK_SYSTEM = (
    "You are a booking agent for a synthetic renewable PPA hackathon demo. A buyer and a provider have both "
    "approved simulated terms. Book their 30-minute intro call: pick one of the offered time slots, pick the upcoming 1soul "
    "public event that best suits meeting in person given where the provider project is (or -1 if the list is "
    "empty), and write a three-item agenda specific to this deal. Use only the facts given. No markdown.")
BOOK_SCHEMA = {
    "type": "object",
    "properties": {
        "slot": {"type": "integer", "description": "Index of the chosen time slot"},
        "event": {"type": "integer", "description": "Index of the chosen 1soul event, or -1 for none"},
        "agenda": {"type": "array", "items": {"type": "string"}, "description": "Exactly three short agenda items"},
        "reason": {"type": "string", "description": "One sentence on why this slot and event"},
    },
    "required": ["slot", "event", "agenda", "reason"],
}


def book_meeting(terms: dict, slots: list[str], events: list[dict], provider_region: str = "unknown") -> dict:
    """Booking agent: one Claude tool call that chooses the slot, a 1soul event and an agenda."""
    fallback = {"slot": 0, "event": 0 if events else -1, "reason": "Earliest available slot.",
                "agenda": ["Introductions and each side's goals", f"Walk through the agreed £{terms['price']:g}/MWh terms",
                           "Next steps towards a full contract"]}
    if not anthropic_enabled():
        return {**fallback, "author": "rules (Anthropic not configured)"}
    prompt = (f"Provider project location: {provider_region}. Deal: {terms['project']}, £{terms['price']:g}/MWh, {terms['annual_mwh']:,.0f} MWh/yr for "
              f"{terms['term_years']} years from {terms['start_date']}. Time slots (UTC): "
              + "; ".join(f"[{i}] {s}" for i, s in enumerate(slots)) + ". 1soul public events: "
              + ("; ".join(f"[{i}] {e['title']} at {e.get('location_label') or 'unknown location'} on "
                           f"{str(e['starts_at'])[:10]}" for i, e in enumerate(events)) or "none listed")
              + ". Reply only by calling the book tool.")
    try:
        resp = _create(system=BOOK_SYSTEM, messages=[{"role": "user", "content": prompt}],
                       tool={"name": "book", "description": "Book the intro meeting", "input_schema": BOOK_SCHEMA})
        out = dict(next(b for b in resp.content if b.type == "tool_use").input)
        slot, event = int(out["slot"]), int(out["event"])
        return {"slot": slot if 0 <= slot < len(slots) else 0, "event": event if 0 <= event < len(events) else -1,
                "agenda": [str(a) for a in out["agenda"]][:3] or fallback["agenda"], "reason": str(out["reason"]),
                "author": f"anthropic:{model_name()}"}
    except Exception as e:
        return {**fallback, "author": f"rules (Anthropic error: {type(e).__name__})"}

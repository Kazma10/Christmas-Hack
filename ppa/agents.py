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


def provider_proposal(offer, terms_ctx: str, market: str = "") -> dict:
    fallback = {"price": offer.asking_price, "accept": False,
                "message": f"{offer.project} can supply on these terms at £{offer.asking_price:g}/MWh."}
    prompt = (f"Open the negotiation for {offer.project} ({offer.technology}, {offer.region}). {terms_ctx} "
              f"Your asking price is £{offer.asking_price:g}/MWh and your floor is £{offer.price_floor:g}/MWh. "
              f"{market} Propose your asking price; set accept=false.")
    return _move(PROVIDER_SYSTEM, prompt, fallback)


def buyer_response(brief, offer, proposed: float, terms_ctx: str, market: str = "") -> dict:
    if proposed <= brief.max_price:
        fallback = {"price": proposed, "accept": True,
                    "message": f"£{proposed:g}/MWh is within our budget. We accept these terms, subject to approval."}
    else:
        counter = round(brief.max_price * 0.975, 2)
        fallback = {"price": counter, "accept": False,
                    "message": f"£{proposed:g}/MWh is above our budget. We can offer £{counter:g}/MWh on the same terms."}
    prompt = (f"The provider {offer.project} proposes £{proposed:g}/MWh. {terms_ctx} "
              f"Your ceiling is £{brief.max_price:g}/MWh. {market} If the proposal is within your ceiling, accept it "
              "(accept=true, price=the proposal). Otherwise make your single counteroffer at or below your ceiling "
              "(accept=false).")
    return _move(BUYER_SYSTEM, prompt, fallback)


def provider_decision(offer, counter: float, terms_ctx: str) -> dict:
    ok = counter >= offer.price_floor
    fallback = {"price": counter, "accept": ok,
                "message": (f"We accept £{counter:g}/MWh, subject to approval." if ok
                            else f"£{counter:g}/MWh does not work for this project, so we have to decline.")}
    prompt = (f"The buyer counters at £{counter:g}/MWh. {terms_ctx} Your asking price was "
              f"£{offer.asking_price:g}/MWh and your confidential floor is £{offer.price_floor:g}/MWh. "
              "This is the final round: accept (price=their counter) or decline. Do not reveal your floor.")
    return _move(PROVIDER_SYSTEM, prompt, fallback)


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

"""One proposal and at most one counteroffer. Agents suggest; the validator decides what is allowed."""
from __future__ import annotations

from datetime import date

from . import agents
from .matching import load_offers, screen_offer, term_overlap
from .models import BuyerBrief, ProviderOffer, Terms


def validate_terms(brief: BuyerBrief, offer: ProviderOffer, terms: Terms) -> list[dict]:
    overlap = term_overlap(brief, offer)
    checks = [
        ("price within buyer ceiling", terms.price <= brief.max_price,
         f"£{terms.price:g} ≤ £{brief.max_price:g}"),
        ("price at or above provider floor", terms.price >= offer.price_floor,
         "floor is confidential; checked by the rules engine"),
        ("volume available", terms.annual_mwh <= offer.available_mwh,
         f"{terms.annual_mwh:,.0f} ≤ {offer.available_mwh:,.0f} MWh/yr"),
        ("term acceptable to both", overlap is not None and overlap[0] <= terms.term_years <= overlap[1],
         f"{terms.term_years} yrs"),
        ("start date acceptable to both",
         max(brief.start_earliest, offer.earliest_start) <= terms.start_date <= brief.start_latest,
         str(terms.start_date)),
    ]
    return [{"name": n, "ok": bool(ok), "detail": d} for n, ok, d in checks]


def negotiate(brief: BuyerBrief, offer: ProviderOffer, transport, strategy: str = "balanced") -> dict:
    screening = screen_offer(brief, offer)
    out = {"offer_id": offer.id, "project": offer.project, "transport": transport.label,
           "transcript": [], "notes": [], "checks": [], "counteroffers": 0, "deal": False,
           "terms": None, "reason": None, "strategy": strategy}
    if screening.status == "rejected":
        out["reason"] = "No deal possible: " + " ".join(r for r in screening.reasons if "within" not in r)
        return out

    overlap = term_overlap(brief, offer)
    term_years = overlap[1]
    start: date = max(brief.start_earliest, offer.earliest_start)
    ctx = f"Terms: {brief.annual_mwh:,.0f} MWh/yr for {term_years} years starting {start}."

    def say(sender, recipient, kind, move, price, override=None):
        message = move["message"] + (f" [Validator override: {override}]" if override else "")
        out["transcript"].append(transport.send(sender, recipient, kind, {
            "price": price, "message": message, "author": move["author"]}))

    # Context injection: each agent sees only public market facts for its own side.
    others = [o for o in load_offers()
              if o.id != offer.id and screen_offer(brief, o).status != "rejected"]
    buyer_market = ("Market context: " + ("other eligible projects publicly ask "
                    + ", ".join(f"£{o.asking_price:g} ({o.technology}, {o.region})" for o in others[:4]) + "."
                    if others else "no other project in the catalogue fits this brief."))
    peers = sorted(o.asking_price for o in load_offers() if o.technology == offer.technology)
    provider_market = (f"Market context: public asking prices for {offer.technology} in the catalogue run "
                       f"from £{peers[0]:g} to £{peers[-1]:g}/MWh.")

    p = agents.provider_proposal(offer, ctx, provider_market)
    fix = None
    if p["price"] != offer.asking_price:
        fix = f"opening price fixed at the asking price £{offer.asking_price:g}/MWh."
        out["notes"].append("Validator " + fix)
    say("provider", "buyer", "proposal", p, offer.asking_price, fix)

    b = agents.buyer_response(brief, offer, offer.asking_price, ctx, buyer_market, strategy)
    final = None
    if strategy == "aggressive" and b["accept"]:
        out["notes"].append("Validator: the aggressive strategy always counters, so the acceptance became a counteroffer.")
        price = round(min(offer.asking_price * 0.91, brief.max_price), 2)
        b = {**b, "accept": False, "price": price, "author": "rules (validator)",
             "message": f"We are pushing for a sharper price: £{price:g}/MWh on the same terms."}
    if b["accept"] and offer.asking_price <= brief.max_price:
        say("buyer", "provider", "accept", b, offer.asking_price)
        final = offer.asking_price
    else:
        counter = b["price"]
        if b["accept"]:
            out["notes"].append("Validator blocked the buyer agent accepting above the ceiling.")
            counter = round(brief.max_price * 0.975, 2)
        if counter > brief.max_price:
            out["notes"].append(f"Validator capped the counteroffer at the £{brief.max_price:g} ceiling.")
            counter = brief.max_price
        counter = round(min(counter, offer.asking_price), 2)
        fix = f"counteroffer is £{counter:g}/MWh." if counter != b["price"] or b["accept"] else None
        say("buyer", "provider", "counteroffer", b, counter, fix)
        out["counteroffers"] = 1

        d = agents.provider_decision(offer, counter, ctx)
        fix = None
        if d["accept"] and counter < offer.price_floor:
            out["notes"].append("Validator blocked the provider agent accepting below its floor.")
            d = {**d, "accept": False}
            fix = "declined, the price is below the provider's floor."
        say("provider", "buyer", "accept" if d["accept"] else "decline", d, counter, fix)
        if d["accept"]:
            final = counter

    if final is None:
        out["reason"] = "No deal: the single counteroffer was declined."
        return out

    terms = Terms(offer_id=offer.id, project=offer.project, price=final, annual_mwh=brief.annual_mwh,
                  term_years=term_years, start_date=start)
    out["checks"] = validate_terms(brief, offer, terms)
    if all(c["ok"] for c in out["checks"]):
        out["deal"] = True
        out["terms"] = terms.model_dump(mode="json")
    else:
        out["reason"] = "No deal: the agreed terms failed validation."
    return out

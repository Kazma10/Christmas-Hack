from datetime import date

from ppa.matching import load_offers, rank, screen_offer
from ppa.models import DEMO_BRIEF

EXPECTED = {
    "moray-wind": "direct_fit",
    "fenland-solar": "negotiable",
    "cambrian-wind": "rejected",   # floor above ceiling
    "kent-solar": "rejected",      # volume
    "severn-tidal": "rejected",    # technology
    "humber-wind": "rejected",     # term
    "orkney-wind": "rejected",     # start date
    "antrim-wind": "rejected",     # region (NI is not GB)
    "solway-solar": "rejected",    # volume
    "dogger-wind": "rejected",     # term
    "snowdonia-hydro": "rejected", # technology
    "lincs-solar": "rejected",     # start date
    "shetland-wind": "rejected",   # floor above ceiling
    "cornwall-solar": "rejected",  # floor above ceiling
    "glen-hydro": "rejected",      # technology + volume
    "yorkshire-wind": "rejected",  # term
}


def test_demo_outcomes():
    got = {o.id: screen_offer(DEMO_BRIEF, o).status for o in load_offers()}
    assert got == EXPECTED


def test_rejections_explain_why():
    by_id = {o.id: screen_offer(DEMO_BRIEF, o) for o in load_offers()}
    assert any("floor is above" in r for r in by_id["cambrian-wind"].reasons)
    assert any("Insufficient volume" in r for r in by_id["kent-solar"].reasons)
    assert any("Technology tidal" in r for r in by_id["severn-tidal"].reasons)
    assert any("No overlapping term" in r for r in by_id["humber-wind"].reasons)
    assert any("Earliest start" in r for r in by_id["orkney-wind"].reasons)
    assert any("Northern Ireland" in r for r in by_id["antrim-wind"].reasons)


def test_factors_and_rank():
    results = rank([screen_offer(DEMO_BRIEF, o) for o in load_offers()])
    assert [r.offer_id for r in results[:2]] == ["moray-wind", "fenland-solar"]
    top = results[0]
    assert {f.name for f in top.factors} == {"price", "volume fit", "term overlap", "region", "technology"}
    assert top.score == round(sum(f.points for f in top.factors), 1) <= 100
    assert all(r.score == 0 for r in results if r.status == "rejected")


def test_floor_never_public():
    assert all("price_floor" not in o.public() for o in load_offers())


def test_start_window_boundary():
    brief = DEMO_BRIEF.model_copy(update={"start_latest": date(2027, 3, 31)})
    fenland = next(o for o in load_offers() if o.id == "fenland-solar")
    assert screen_offer(brief, fenland).status == "rejected"


def test_demo_buyers_cover_different_outcomes():
    import json

    from ppa.matching import OFFERS_PATH
    from ppa.models import BuyerBrief

    buyers = json.loads((OFFERS_PATH.parent / "buyers.json").read_text())
    eligible = {b["id"]: sorted(o.id for o in load_offers()
                                if screen_offer(BuyerBrief(**b["brief"]), o).status != "rejected") for b in buyers}
    assert eligible == {
        "datacentre": ["fenland-solar", "moray-wind"],
        "distillery": ["glen-hydro", "moray-wind"],
        "retailer": ["dogger-wind", "humber-wind", "lincs-solar"],
        "university": ["cambrian-wind", "severn-tidal", "snowdonia-hydro"],
        "tight": [],
    }

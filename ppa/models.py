from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

GB_NATIONS = {"England", "Scotland", "Wales"}


class BuyerBrief(BaseModel):
    annual_mwh: float = Field(gt=0)
    region: str = "GB"
    technologies: list[str] = Field(min_length=1, description="Accepted technologies, most preferred first")
    max_price: float = Field(gt=0, description="GBP/MWh ceiling")
    min_term_years: int = Field(ge=1)
    max_term_years: int = Field(ge=1)
    start_earliest: date
    start_latest: date

    @model_validator(mode="after")
    def _ranges(self):
        if self.min_term_years > self.max_term_years:
            raise ValueError("min_term_years must be <= max_term_years")
        if self.start_earliest > self.start_latest:
            raise ValueError("start_earliest must be <= start_latest")
        return self

    def accepted_regions(self) -> set[str]:
        return GB_NATIONS if self.region == "GB" else {self.region}


class ProviderOffer(BaseModel):
    id: str
    project: str
    technology: str
    region: str
    available_mwh: float
    asking_price: float
    price_floor: float
    min_term_years: int
    max_term_years: int
    earliest_start: date

    def public(self) -> dict:
        """Offer as shown to the buyer side: the floor stays inside the matching engine."""
        return self.model_dump(mode="json", exclude={"price_floor"})


class CustomOffer(ProviderOffer):
    """A provider project created in the browser. Bounded so it cannot be used to blow up a run."""
    id: str = Field(pattern=r"^custom-[a-z0-9-]{1,40}$")
    project: str = Field(min_length=2, max_length=60)
    technology: Literal["wind", "solar", "hydro", "tidal"]
    region: Literal["England", "Scotland", "Wales", "Northern Ireland"]
    available_mwh: float = Field(gt=0, le=1_000_000)
    asking_price: float = Field(gt=0, le=500)
    price_floor: float = Field(gt=0, le=500)
    min_term_years: int = Field(ge=1, le=30)
    max_term_years: int = Field(ge=1, le=30)

    @model_validator(mode="after")
    def _consistent(self):
        if self.price_floor > self.asking_price:
            raise ValueError("price_floor must be <= asking_price")
        if self.min_term_years > self.max_term_years:
            raise ValueError("min_term_years must be <= max_term_years")
        return self


class AgentSettings(BaseModel):
    """How each side's agent behaves. Styles change the agent's brief; the validator still enforces every rule."""
    buyer_name: str = Field("", max_length=60)
    buyer_style: Literal["aggressive", "balanced", "cooperative"] = "balanced"
    buyer_notes: str = Field("", max_length=300)
    provider_style: Literal["firm", "balanced", "flexible"] = "balanced"
    provider_notes: str = Field("", max_length=300)

    @field_validator("buyer_name", "buyer_notes", "provider_notes")
    @classmethod
    def _clean(cls, v: str) -> str:
        return " ".join(v.split())


Status = Literal["direct_fit", "negotiable", "rejected"]


class Factor(BaseModel):
    name: str
    points: float
    max_points: float
    detail: str


class ScreeningResult(BaseModel):
    offer_id: str
    project: str
    status: Status
    score: float
    factors: list[Factor]
    reasons: list[str]


class Terms(BaseModel):
    offer_id: str
    project: str
    price: float
    annual_mwh: float
    term_years: int
    start_date: date


DEMO_BRIEF = BuyerBrief(
    annual_mwh=5000, region="GB", technologies=["wind", "solar"], max_price=80,
    min_term_years=10, max_term_years=10, start_earliest=date(2027, 1, 1), start_latest=date(2027, 12, 31),
)

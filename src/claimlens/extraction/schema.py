"""The extraction contract shared by every extractor (regex, LLM) and by the policy engine."""

from __future__ import annotations

from datetime import date, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["meal", "cab", "hotel", "train"]
TRAIN_CLASSES = ("SL", "3E", "3A", "2A", "CC", "1A", "EC")


class BillFields(BaseModel):
    """What the policy needs to know about one bill. None = not found on the bill."""

    category: Category | None = None
    vendor: str | None = None
    bill_no: str | None = None
    bill_date: date | None = None  # invoice date; hotel = check-out date; train = date of journey
    start_time: time | None = None  # cab: ride start / pickup time
    total: Decimal | None = None  # final amount payable (incl. taxes), not subtotal / tip
    conflicting_totals: bool = False  # bill shows two different final totals
    gstin: str | None = None
    alcohol_items: list[str] = Field(default_factory=list)
    airport_or_station: bool = False  # cab pickup or drop is an airport / railway station
    room_tariff_per_night: Decimal | None = None  # hotel, excluding taxes
    nights: int | None = None
    travel_class: str | None = None  # train class code
    pnr: str | None = None


class Extraction(BaseModel):
    fields: BillFields
    evidence: dict[str, str] = Field(default_factory=dict)  # field -> verbatim quote from the bill
    flags: list[str] = Field(default_factory=list)  # verification issues (drive human-review routing)
    gstin_valid: bool = False
    source: str = "regex"  # "regex" | "llm:<model>" | "llm:<model>+verified"

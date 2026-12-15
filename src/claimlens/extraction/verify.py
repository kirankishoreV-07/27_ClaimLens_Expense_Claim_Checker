"""Verify LLM output against the bill text (grounding) and the regex reading (agreement).

Research basis (docs/planning/03_RESEARCH_AND_DESIGN.md):
  * LMDX (arXiv 2309.10952): ground every extracted value in the source to catch hallucinations.
  * arXiv 2611.30119: a model's verbalised confidence barely predicts its errors (AUROC ~0.55),
    so we never ask the LLM how sure it is. Uncertainty comes from checks we can verify.

Rules:
  * A value that cannot be found in the bill text is not trusted. Use the regex reading if that is
    grounded; otherwise drop it (None). The policy then asks for more information instead of deciding
    on an invented value.
  * Where both readings exist and disagree, keep the LLM's (it repairs OCR noise better) and raise a
    review flag, so a human confirms before the decision is final.
"""

from __future__ import annotations

import re
from datetime import date, time
from decimal import Decimal

from claimlens.extraction.gstin import find_gstins, is_valid_gstin
from claimlens.extraction.regex_parser import mentions_station_word
from claimlens.extraction.schema import TRAIN_CLASSES, BillFields, Extraction
from claimlens.extraction.text import (
    _NUMERIC_TOKEN,
    _TIME_PATTERN,
    amounts_in,
    dates_in,
    normalize_ws,
    parse_amount,
    parse_date,
    parse_time,
)

# flags that send a decision to a human reviewer (the rest are informational)
REVIEW_FLAGS = {
    "llm_unavailable",
    "vendor_ungrounded",
    "bill_no_ungrounded",
    "bill_date_ungrounded",
    "total_ungrounded",
    "start_time_ungrounded",
    "total_disagreement",
    "bill_date_disagreement",
    "category_disagreement",
    "conflict_seen_by_one_reader",
    # added after the sealed test run (docs/evaluation.md, "post-test changes"); validated on dev only
    "airport_readers_disagree",
    "total_only_llm",
    "bill_no_only_llm",
}


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _times_in(text: str) -> set[time]:
    out = set()
    for m in _TIME_PATTERN.finditer(text):
        t = parse_time(m.group(0))
        if t:
            out.add(t)
    return out


_WRONG_DATE_LABEL = re.compile(r"(?i)arriv|check[\s-]*in|booked|booking|issued on|reservation date")


def _date_in_quote(value: date, quote: str | None, text: str) -> bool:
    """Grounding for dates that broken OCR spacing hides from the date finder ('202 6-11-07', 'N ov 23').
    The quote must be on the bill, and its characters (spaces removed, OCR digits repaired) must contain
    the day, the month (number or name) and the year of the value."""
    if not quote or _alnum(quote) not in _alnum(text):
        return False
    compact = re.sub(r"\s+", "", quote).lower()
    digits = re.sub(r"[^0-9]", "", compact.translate(_OCR_DIGITS))
    month_ok = f"{value.month:02d}" in digits or value.strftime("%b").lower() in compact
    day_ok = str(value.day) in digits
    return month_ok and day_ok and str(value.year) in digits


_OCR_DIGITS = str.maketrans({"o": "0", "l": "1", "i": "1", "|": "1", "s": "5", "b": "8"})


def _amount_from_quote(quote: str | None) -> Decimal | None:
    """The LLM sometimes quotes the total line but leaves the number null (e.g. 'NET AMOUNT 63O/-')."""
    vals = [parse_amount(m.group(0)) for m in _NUMERIC_TOKEN.finditer(quote or "")]
    vals = [v for v in vals if v is not None and v > 0]
    return vals[-1] if vals else None


def coerce_llm(raw: dict) -> tuple[BillFields, dict[str, str], list[str]]:
    """Turn the LLM's JSON into typed fields with our own parsers. Unparseable values -> None + flag."""
    flags: list[str] = []

    def num(key) -> Decimal | None:
        v = raw.get(key)
        if v is None:
            return None
        d = parse_amount(str(v))
        if d is None:
            flags.append(f"unparseable_{key}")
        return d

    bill_date = parse_date(raw.get("bill_date")) if raw.get("bill_date") else None
    if raw.get("bill_date") and bill_date is None:
        try:
            bill_date = date.fromisoformat(str(raw["bill_date"])[:10])
        except ValueError:
            flags.append("unparseable_bill_date")
    cls = (raw.get("travel_class") or "").upper().strip() or None
    nights = raw.get("nights")
    fields = BillFields(
        category=raw.get("category") if raw.get("category") in ("meal", "cab", "hotel", "train") else None,
        vendor=(raw.get("vendor") or "").strip() or None,
        bill_no=(raw.get("bill_no") or "").strip() or None,
        bill_date=bill_date,
        start_time=parse_time(raw.get("start_time")),
        total=num("total") if raw.get("total") is not None else _amount_from_quote(raw.get("total_quote")),
        conflicting_totals=bool(raw.get("conflicting_totals")),
        gstin=(raw.get("gstin") or "").strip().upper() or None,
        alcohol_items=[a for a in (raw.get("alcohol_items") or []) if isinstance(a, str) and a.strip()],
        airport_or_station=bool(raw.get("airport_or_station")),
        room_tariff_per_night=num("room_tariff_per_night"),
        nights=int(nights) if isinstance(nights, int | float) and nights > 0 else None,
        travel_class=cls if cls in TRAIN_CLASSES else None,
        pnr=(re.sub(r"\D", "", str(raw.get("pnr"))) or None) if raw.get("pnr") else None,
    )
    quotes = {k[:-6]: v for k, v in raw.items() if k.endswith("_quote") and isinstance(v, str) and v.strip()}
    return fields, quotes, flags


def verify(llm: BillFields, quotes: dict[str, str], rx: BillFields, text: str, source: str) -> Extraction:
    flags: list[str] = []
    f = llm.model_copy(deep=True)
    text_ws, text_an = normalize_ws(text), _alnum(text)
    amounts, dates, times = amounts_in(text), set(dates_in(text)), _times_in(text)

    # category
    if f.category is None:
        f.category = rx.category
    elif rx.category and rx.category != f.category:
        flags.append("category_disagreement")

    # vendor: must appear in the bill (punctuation/space-insensitive)
    if f.vendor and _alnum(f.vendor) not in text_an:
        if rx.vendor and _alnum(rx.vendor) in text_an:
            f.vendor = rx.vendor
            flags.append("vendor_from_regex")
        else:
            f.vendor = None
            flags.append("vendor_ungrounded")

    # bill number: exact identifier, must be printed
    if f.bill_no and f.bill_no.lower() not in text_ws:
        if rx.bill_no:
            f.bill_no = rx.bill_no
            flags.append("bill_no_from_regex")
        else:
            f.bill_no = None
            flags.append("bill_no_ungrounded")

    # bill date: POLICY section 7 - hotel = check-out date, train = date of journey. A date the LLM read
    # off an arrival / check-in / booking line is the wrong date even though it is printed.
    q = quotes.get("bill_date", "")
    if f.bill_date and _WRONG_DATE_LABEL.search(q):
        f.bill_date = rx.bill_date
        flags.append("bill_date_from_regex" if rx.bill_date else "bill_date_ungrounded")
    if f.bill_date and f.category == "hotel" and rx.bill_date and f.bill_date != rx.bill_date:
        f.bill_date = rx.bill_date  # the regex reader anchors hotel dates to Departure / Check-out labels
        flags.append("bill_date_disagreement")
    if f.bill_date and f.bill_date not in dates and not _date_in_quote(f.bill_date, q, text):
        if rx.bill_date:
            f.bill_date = rx.bill_date
            flags.append("bill_date_from_regex")
        else:
            f.bill_date = None
            flags.append("bill_date_ungrounded")
    if f.bill_date and rx.bill_date and f.bill_date != rx.bill_date:
        flags.append("bill_date_disagreement")

    # totals. "Two different totals" is a counting question (how many distinct values sit on final-total
    # lines), which the deterministic reader answers; if the LLM disagrees, a reviewer confirms.
    if f.conflicting_totals != rx.conflicting_totals:
        flags.append("conflict_seen_by_one_reader")
        if not rx.conflicting_totals and f.total is None:
            f.total = rx.total
    f.conflicting_totals = rx.conflicting_totals
    if f.conflicting_totals:
        f.total = None
    elif f.total is not None and f.total not in amounts:
        if rx.total is not None:
            f.total = rx.total
            flags.append("total_from_regex")
        else:
            f.total = None
            flags.append("total_ungrounded")
    if f.total is not None and rx.total is None:
        flags.append("total_only_llm")  # e.g. a torn bill where the LLM took the subtotal as the total
    if f.bill_no and rx.bill_no is None:
        flags.append("bill_no_only_llm")  # e.g. a train number read as a bill number
    if f.total is not None and rx.total is not None and f.total != rx.total:
        flags.append("total_disagreement")

    # airport / railway station (R4.1) is a fact about the words on the bill, so it is decided by the
    # keyword check (OCR-tolerant, excludes "Station Rd" and metro); the LLM's reading is a cross-check.
    if f.category == "cab" or rx.category == "cab":
        if f.airport_or_station != rx.airport_or_station:
            flags.append("airport_readers_disagree")
        llm_yes = f.airport_or_station
        f.airport_or_station = rx.airport_or_station or (llm_yes and mentions_station_word(text))

    # cab start time must be printed; if the LLM missed it, the regex reading (printed by construction) fills it
    if f.start_time and f.start_time not in times:
        f.start_time = rx.start_time
        flags.append("start_time_ungrounded" if rx.start_time is None else "start_time_from_regex")
    elif f.start_time is None and rx.start_time is not None and (f.category == "cab"):
        f.start_time = rx.start_time
        flags.append("start_time_from_regex")

    # GSTIN: take what is printed; validity is checked by checksum, never by the LLM
    printed = find_gstins(text)
    if f.gstin and f.gstin not in printed:
        f.gstin = printed[0] if printed else None
        flags.append("gstin_from_text")
    elif not f.gstin and printed:
        f.gstin = printed[0]

    for k in ("pnr",):
        v = getattr(f, k)
        if v and v not in text:
            setattr(f, k, rx.pnr)
            flags.append(f"{k}_from_regex")

    return Extraction(
        fields=f, evidence=quotes, flags=flags, gstin_valid=is_valid_gstin(f.gstin), source=f"{source}+verified"
    )

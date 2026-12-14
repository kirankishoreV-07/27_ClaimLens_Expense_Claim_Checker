"""Deterministic extractor: labelled-line patterns + keyword rules.

Two jobs:
  1. Baseline B1 ("regex + the same policy engine"): shows what the LLM adds.
  2. Cross-check for the LLM: an independent reading of the total, date and identifiers.
It is honest-simple: it knows common labels, not the specific templates.
"""

from __future__ import annotations

import re
from decimal import Decimal

from claimlens.extraction.gstin import find_gstins
from claimlens.extraction.schema import TRAIN_CLASSES, BillFields
from claimlens.extraction.text import dates_in, parse_amount, parse_date, parse_time

TOTAL_LABELS = re.compile(
    r"(?i)^\s*(grand\s*tota[l1]|tota[l1](?:\s*(?:amount|fare))?|net\s*(?:amount|payable)|amount\s*(?:payable|charged|paid|debited)"
    r"|trip\s*tota[l1]|balance\s*due)\b[^0-9₹A-Za-z]*(.+)$"
)
EXCLUDE_TOTAL = re.compile(r"(?i)sub\s*tota[l1]|tip|savings|room\s*charges")
BILL_NO = re.compile(
    r"(?i)(?:bill\s*no|bill#|invoice\s*no|receipt\s*no|folio\s*no|ride\s*id|trip\s*id|crn/slip|transaction\s*id|txn)"
    r"\s*[:#.]?\s*([A-Z0-9][A-Z0-9/\-]{3,})"
)
VENDOR_LABELS = [
    re.compile(r"(?i)^\s*(?:outlet|operator|issuer)\s*:\s*([^,\n]+)"),
    re.compile(r"(?i)^\s*tax invoice\s*\|\s*(.+)$"),
    re.compile(r"(?i)^\s*(.+?)\s*-\s*(?:tax invoice|electronic reservation slip)"),
    re.compile(r"(?i)^\s*guest ledger\s*::\s*(.+)$"),
    re.compile(r"(?i)^subject:.*\bfrom\s+(.+)$"),
]
ALCOHOL = re.compile(
    r"(?i)\b(beer|lager|ale|wine|whisk(?:e)?y|scotch|rum|vodka|gin|cocktail|brandy|tequila|sangria|ipa)\b"
)
# POLICY R4.1: an airport or a railway station. A bare "Junction" or "Station Rd" is a road, and metro
# stations / bus stands do not count. Matched on OCR-normalised text so 'Alrport' still counts.
AIRPORT = re.compile(r"\b(airport|air\s*port|railway\s+station|rly\.?\s+stn|rly\.?\s+station|terminus)\b")
_OCR_LETTERS = str.maketrans({"1": "i", "l": "i", "0": "o", "|": "i"})


# A weaker signal: some station/airport word that is not a road name or a metro/bus stop. Used only to
# confirm an LLM "yes" (e.g. "Mumbai CSMT Station"), never on its own.
STATION_WORD = re.compile(
    r"(?<!metro )(?<!bus )\b(station|stn|airport|terminus|terminal)\b(?!\s*(rd|road|st\b|street))"
)


def mentions_station_word(text: str) -> bool:
    t = text.lower().translate(_OCR_LETTERS)
    return bool(STATION_WORD.search(t))


def mentions_airport_or_station(text: str) -> bool:
    t = text.lower()
    return bool(AIRPORT.search(t) or AIRPORT.search(t.translate(_OCR_LETTERS).replace("raiiway", "railway")))


PNR = re.compile(r"(?i)pnr\s*(?:no)?\s*[:.]?\s*(\d{10})\b")
CLASS = re.compile(r"(?i)(?:class|cls)\s*:\s*(?:[A-Za-z0-9 .]*\()?\s*(SL|3E|3A|2A|CC|1A|EC)\b")
NIGHTS = re.compile(r"(?i)(?:nights\s*:\s*(\d+)|\((\d+)\s*nights?\)|\bx\s*(\d+)\s*=)")
TARIFF = re.compile(r"(?im)(?:room\s*tariff\s*/\s*night|accommodation\s*@)\s*([^\n]*?)(?:per night|$)")
LEDGER_RENT = re.compile(r"(?im)room\s*rent\s+(.+)$")
TIME_CTX = re.compile(
    r"(?i)(?:pickup[^\n]*?\(|started\s+|start\s*:\s*|time\s*:\s*)([0-9OolI]{1,2}[:.][0-9OolIS] ?[0-9OolIS]\s*(?:AM|PM|hrs)?)"
)
DATE_LABELS = {
    "hotel": re.compile(r"(?i)(?:departure|checked out|invoice date)\s*:?\s*(.+)$"),
    "train": re.compile(r"(?i)(?:date of journey|doj)\s*:\s*([^,\n]+?)(?:\s{2,}|,|$|\s+departure)"),
    "any": re.compile(r"(?i)(?:^|\b)(?:date|invoice date|dt|trip on)\s*[:]?\s*(.+)$"),
}


def guess_category(text: str) -> str:
    t = text.lower()
    if re.search(r"\bpnr\b|reservation|\bdoj\b|date of journey|e-ticket|railconnect", t):
        return "train"
    if re.search(r"folio|guest ledger|room (?:tariff|rent|type)|accommodation|nights", t):
        return "hotel"
    if re.search(r"\bride\b|\btrip\b|pickup|taxi|meter slip|\bkm\b|fare", t):
        return "cab"
    return "meal"


def _first_date_in(s: str):
    found = dates_in(s)
    return found[0] if found else parse_date(s.strip())


def extract(text: str) -> BillFields:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    cat = guess_category(text)
    f = BillFields(category=cat)

    for ln in lines:
        for pat in VENDOR_LABELS:
            m = pat.search(ln)
            if m:
                f.vendor = m.group(1).strip(" .|")
                break
        if f.vendor:
            break
    if not f.vendor and lines:
        first = lines[0].strip()
        f.vendor = first if not first.startswith(("*", "=", "From:")) else None

    m = BILL_NO.search(text)
    f.bill_no = m.group(1).strip() if m else None

    # date: category-specific label first, then any labelled date, then the first date on the bill
    for key in (cat, "any"):
        pat = DATE_LABELS.get(key)
        if not pat:
            continue
        for ln in lines:
            m = pat.search(ln)
            if m and not re.search(r"(?i)booked on", ln):
                d = _first_date_in(m.group(1))
                if d:
                    f.bill_date = d
                    break
        if f.bill_date:
            break
    if f.bill_date is None:  # fall back to the first date printed (never a booking date)
        for ln in lines:
            if not re.search(r"(?i)booked on", ln):
                found = dates_in(ln)
                if found:
                    f.bill_date = found[0]
                    break

    totals: list[Decimal] = []
    for ln in lines:
        if EXCLUDE_TOTAL.search(ln):
            continue
        m = TOTAL_LABELS.search(ln)
        if m:
            amt = parse_amount(m.group(2))
            if amt is not None and amt not in totals:
                totals.append(amt)
    if len(totals) == 1:
        f.total = totals[0]
    elif len(totals) > 1:
        f.conflicting_totals = True

    gst = find_gstins(text)
    f.gstin = gst[0] if gst else None

    f.alcohol_items = sorted({m.group(0) for m in ALCOHOL.finditer(text)}) if cat == "meal" else []

    if cat == "cab":
        m = TIME_CTX.search(text)
        f.start_time = parse_time(m.group(1)) if m else None
        f.airport_or_station = mentions_airport_or_station(text)
    if cat == "hotel":
        m = NIGHTS.search(text)
        if m:
            f.nights = int(next(g for g in m.groups() if g))
        m = TARIFF.search(text)
        rent = LEDGER_RENT.findall(text)
        if m:
            f.room_tariff_per_night = parse_amount(m.group(1))
        elif rent:
            f.room_tariff_per_night = parse_amount(rent[0])
            f.nights = f.nights or len(rent)
    if cat == "train":
        m = PNR.search(text)
        f.pnr = m.group(1) if m else None
        m = CLASS.search(text)
        f.travel_class = m.group(1).upper() if m and m.group(1).upper() in TRAIN_CLASSES else None
    return f

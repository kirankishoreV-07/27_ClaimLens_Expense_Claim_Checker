"""Document loading and robust parsing of the values bills are messy about: amounts, dates, times.

Real bills write the same total as '₹1,240.00', 'Rs. 1240', 'INR 1240.00', '1,240/-' or (after OCR)
'1,24O.OO'. These helpers turn such strings into typed values and are shared by the regex
extractor and by the verification step that checks LLM output against the bill text.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from difflib import get_close_matches
from pathlib import Path

from pypdf import PdfReader

# OCR confusions inside numbers: letter -> digit
_OCR_DIGIT = str.maketrans({"O": "0", "o": "0", "D": "0", "l": "1", "I": "1", "|": "1", "S": "5", "B": "8"})
_NUMERIC_TOKEN = re.compile(r"(?<![A-Za-z])[0-9OolISB|][0-9OolISB|,]*(?:\.[0-9OolISB|]{1,2})?(?![A-Za-z])")


def read_bill(path: Path) -> str:
    """Text of a bill: .txt as-is, .pdf via its text layer (scanned/image PDFs are out of scope)."""
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    return path.read_text(encoding="utf-8").strip()


def fix_ocr_number(token: str) -> str:
    return token.translate(_OCR_DIGIT)


def parse_amount(raw: str | None) -> Decimal | None:
    """'Rs. 1,02,500.00' / 'INR 286.00' / '28O/-' / '₹1,240' -> Decimal. None if not a clean amount."""
    if raw is None:
        return None
    s = str(raw).strip()
    s = re.sub(r"(?i)(rs\.?|inr|₹|/-)", " ", s).strip()
    m = re.search(r"[0-9OolISB|][0-9OolISB|, ]*(?:\.[0-9OolISB|]{1,2})?", s)
    if not m:
        return None
    num = fix_ocr_number(m.group(0)).replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", num):
        return None
    try:
        return Decimal(num).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def amounts_in(text: str) -> set[Decimal]:
    """Every amount-like number in a text (after OCR digit repair), for grounding checks."""
    out = set()
    for m in _NUMERIC_TOKEN.finditer(text):
        val = parse_amount(m.group(0))
        if val is not None:
            out.add(val)
    return out


_DATE_FORMATS = [
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%b %d, %Y",
    "%b %d %Y",
    "%Y-%m-%d",
    "%d.%m.%y",
    "%d.%m.%Y",
    "%d %B %Y",
    "%d %b %Y",
    "%d/%m/%y",
    "%B %d, %Y",
]
_D = r"[0-9OolI]"  # a digit, or a letter OCR often prints instead of one
_DATE_PATTERN = re.compile(
    rf"\b(?:\d{{1,2}}\s*[/.-]\s*\d{{1,2}}\s*[/.-]\s*(?:20 \d{{2}}|\d{{2,4}})"  # 14/11/2026, 14.11.26, 14/11/20 26
    rf"|{_D}{{4}}-{_D}{{2}}-{_D}{{2}}"  # 2026-11-14, 2O26-11-14
    rf"|{_D}{{1,2}}[- ][A-Za-z]{{3,9}}[- ]{_D}{{2,4}}"  # 14-Nov-2026, 14 November 2026, l0-Nov-2O26
    rf"|[A-Za-z]{{3,9}}\.? {_D}{{1,2}},? {_D}{{4}})\b"  # Nov 14, 2026
)


def _repair_date_token(s: str) -> str:
    """OCR-repair only alphanumeric runs that contain a digit ('1O' -> '10'; 'Nov' stays), then drop
    stray spaces around separators ('26 /11/2026' -> '26/11/2026')."""
    s = re.sub(
        r"[A-Za-z0-9|]+",
        lambda m: fix_ocr_number(m.group(0)) if re.search(r"\d", m.group(0)) else m.group(0),
        s.strip(),
    )
    return re.sub(r"\s*([/.-])\s*", r"\1", s)


_MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
_MONTH_ABBR = [m[:3] for m in _MONTHS]


def _repair_month(s: str) -> str:
    """OCR-damaged month names ('Octobcr', 'Ncv') -> the closest real month, only when unambiguous."""

    def fix(m: re.Match) -> str:
        w = m.group(0).lower()
        if w in _MONTHS or w in _MONTH_ABBR:
            return m.group(0)
        pool = _MONTHS if len(w) > 3 else _MONTH_ABBR
        best = get_close_matches(w, pool, n=2, cutoff=0.75)
        if len(best) == 1 or (best and len(w) > 3):
            return best[0].capitalize()
        return m.group(0)

    return re.sub(r"[A-Za-z]{3,9}", fix, s)


def parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    s = _repair_month(_repair_date_token(str(raw)))
    s = re.sub(r"(?<=[/.-])(20) (\d{2})\b", r"\1\2", s)  # year split by OCR spacing: '01/11/20 26'
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def dates_in(text: str) -> list[date]:
    out = []
    for m in _DATE_PATTERN.finditer(text):
        d = parse_date(m.group(0))
        if d:
            out.append(d)
    # also try OCR-damaged numeric dates like '1O/11/2026'
    for m in re.finditer(r"\b[0-9OolI]{1,2}\s*/\s*[0-9OolI]{1,2}\s*/\s*[0-9OolI]{2,4}\b", text):
        d = parse_date(m.group(0))
        if d and d not in out:
            out.append(d)
    return out


_TIME_PATTERN = re.compile(r"\b([0-9OolI]{1,2})[:.]([0-9OolIS] ?[0-9OolIS])\s*(AM|PM|am|pm|hrs)?")


def parse_time(raw: str | None) -> time | None:
    if not raw:
        return None
    m = _TIME_PATTERN.search(str(raw))
    if not m:
        return None
    try:
        h, mi = int(fix_ocr_number(m.group(1))), int(fix_ocr_number(m.group(2).replace(" ", "")))
    except ValueError:
        return None
    suffix = (m.group(3) or "").lower()
    if suffix == "pm" and h != 12:
        h += 12
    elif suffix == "am" and h == 12:
        h = 0
    if 0 <= h <= 23 and 0 <= mi <= 59:
        return time(h, mi)
    return None


def normalize_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()

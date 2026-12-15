"""Parsers, GSTIN validation, regex extraction and LLM-output verification (no network: fake provider)."""

from datetime import date, time
from decimal import Decimal

import pytest

from claimlens.extraction import llm
from claimlens.extraction.gstin import is_valid_gstin
from claimlens.extraction.pipeline import extract_bill
from claimlens.extraction.regex_parser import extract as regex_extract
from claimlens.extraction.text import parse_amount, parse_date, parse_time

BILL = """SAFFRON LEAF KITCHEN
GSTIN: 27AAPFU0939F1ZV
Bill No: INV-55123
Date: 14-Nov-2026  Time: 9:15 PM
Veg Thali 1                         280.00
Sub Total                        Rs. 280.00
CGST @2.5%                       Rs. 7.00
SGST @2.5%                       Rs. 7.00
GRAND TOTAL                      Rs. 294.00"""


@pytest.mark.parametrize(
    "raw,val",
    [
        ("Rs. 1,02,500.00", "102500.00"),
        ("INR 286.00", "286.00"),
        ("28O/-", "280.00"),
        ("₹1,240.00", "1240.00"),
        ("2B6.00", "286.00"),
        ("1,24O.OO", "1240.00"),
    ],
)
def test_parse_amount_handles_formats_and_ocr(raw, val):
    assert parse_amount(raw) == Decimal(val)


@pytest.mark.parametrize(
    "raw",
    [
        "14/11/2026",
        "14-Nov-2026",
        "Nov 14, 2026",
        "2026-11-14",
        "14.11.26",
        "14 November 2026",
        "14 /11/2026",
        "l4/11/2026",
    ],
)
def test_parse_date_formats(raw):
    assert parse_date(raw) == date(2026, 11, 14)


@pytest.mark.parametrize(
    "raw,val",
    [
        ("22:14", time(22, 14)),
        ("10:14 PM", time(22, 14)),
        ("22.14 hrs", time(22, 14)),
        ("12:30 AM", time(0, 30)),
        ("9:O6 PM", time(21, 6)),
    ],
)
def test_parse_time(raw, val):
    assert parse_time(raw) == val


def test_gstin_checksum():
    assert is_valid_gstin("27AAPFU0939F1ZV")
    assert not is_valid_gstin("27AAPFU0939F1ZX")  # wrong check character
    assert not is_valid_gstin("99AAPFU0939F1ZV")  # no such state code


def test_regex_extract_meal():
    f = regex_extract(BILL)
    assert (f.category, f.bill_no, f.bill_date, f.total, f.gstin) == (
        "meal",
        "INV-55123",
        date(2026, 11, 14),
        Decimal("294.00"),
        "27AAPFU0939F1ZV",
    )


def test_regex_sees_conflicting_totals():
    f = regex_extract(BILL + "\nAMOUNT PAYABLE                   Rs. 394.00")
    assert f.conflicting_totals and f.total is None


GOOD = {
    "category": "meal",
    "vendor": "Saffron Leaf Kitchen",
    "vendor_quote": "SAFFRON LEAF KITCHEN",
    "bill_no": "INV-55123",
    "bill_no_quote": "Bill No: INV-55123",
    "bill_date": "2026-11-14",
    "bill_date_quote": "Date: 14-Nov-2026",
    "start_time": None,
    "start_time_quote": None,
    "total": 294,
    "total_quote": "GRAND TOTAL Rs. 294.00",
    "conflicting_totals": False,
    "gstin": "27AAPFU0939F1ZV",
    "alcohol_items": [],
    "airport_or_station": False,
    "room_tariff_per_night": None,
    "nights": None,
    "travel_class": None,
    "pnr": None,
}


@pytest.fixture
def fake(monkeypatch):
    def use(answer):
        llm.set_provider(llm.FakeProvider({"SAFFRON": answer}))

    yield use
    llm.set_provider(None)


def test_llm_path_grounded_values_pass(fake):
    fake(GOOD)
    e = extract_bill(BILL, mode="llm")
    assert e.fields.total == Decimal("294") and e.gstin_valid and not e.flags


def test_hallucinated_total_is_replaced_by_grounded_regex_value(fake):
    fake({**GOOD, "total": 249})  # 249 does not appear on the bill
    e = extract_bill(BILL, mode="llm")
    assert e.fields.total == Decimal("294.00") and "total_from_regex" in e.flags


def test_hallucinated_bill_no_without_regex_backup_is_dropped(fake):
    bill = BILL.replace("Bill No: INV-55123\n", "")
    fake({**GOOD, "bill_no": "INV-99999"})
    e = extract_bill(bill, mode="llm")
    assert e.fields.bill_no is None and "bill_no_ungrounded" in e.flags


def test_date_not_printed_is_not_trusted(fake):
    fake({**GOOD, "bill_date": "2026-11-15"})
    e = extract_bill(BILL, mode="llm")
    assert e.fields.bill_date == date(2026, 11, 14) and "bill_date_from_regex" in e.flags


def test_llm_failure_falls_back_to_regex_and_flags_review(fake):
    llm.set_provider(llm.FakeProvider({}))  # no canned answer -> LLMError
    e = extract_bill(BILL, mode="llm")
    assert e.source == "regex(fallback)" and e.flags == ["llm_unavailable"]


# ---- OCR robustness and verification rules added during dev error analysis (docs/evaluation.md)
@pytest.mark.parametrize(
    "raw,val",
    [
        ("01 Octobcr 2026", date(2026, 10, 1)),
        ("l0-Nov-2026", date(2026, 11, 10)),
        ("01/11/20 26", date(2026, 11, 1)),
        ("2O26-11-07", date(2026, 11, 7)),
    ],
)
def test_ocr_damaged_dates(raw, val):
    assert parse_date(raw) == val


def test_spaced_minutes():
    assert parse_time("(10:0 3 PM)") == time(22, 3)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Kempegowda Intl Airport T2", True),
        ("Lower Parel Station Rd", False),
        ("Edappally Junction", False),
        ("Ernakulam Junctlon Railway Station", True),
        ("Rajiv Chowk Metro Station", False),
        ("Kempegowda Intl Alrport", True),
    ],
)
def test_airport_or_station_keyword(text, expected):
    from claimlens.extraction.regex_parser import mentions_airport_or_station

    assert mentions_airport_or_station(text) is expected


HOTEL = """GRAND TEST INN
Folio No: F-100
Arrival: 27 October 2026   Departure: 28 October 2026
Room Tariff / night   2150.00
TOTAL   2408.00"""


def test_hotel_arrival_date_is_replaced_by_checkout(fake):
    llm.set_provider(
        llm.FakeProvider(
            {
                "GRAND TEST INN": {
                    **GOOD,
                    "category": "hotel",
                    "vendor": "Grand Test Inn",
                    "bill_no": "F-100",
                    "bill_date": "2026-10-27",
                    "bill_date_quote": "Arrival: 27 October 2026",
                    "total": 2408,
                    "gstin": None,
                    "room_tariff_per_night": 2150,
                    "nights": 1,
                }
            }
        )
    )
    e = extract_bill(HOTEL, mode="llm")
    assert e.fields.bill_date == date(2026, 10, 28)


def test_total_recovered_from_quote_when_number_left_null(fake):
    fake({**GOOD, "total": None, "total_quote": "GRAND TOTAL Rs. 294.00"})
    assert extract_bill(BILL, mode="llm").fields.total == Decimal("294.00")


def test_llm_airport_claim_on_a_road_name_is_rejected(fake):
    bill = BILL.replace("Veg Thali", "Lower Parel Station Rd --> Powai\nVeg Thali")
    fake({**GOOD, "category": "cab", "airport_or_station": True})
    assert extract_bill(bill, mode="llm").fields.airport_or_station is False


def test_value_found_by_only_one_reader_routes_to_review(fake):
    """Post-test lesson (docs/evaluation.md): a printed value can still be the wrong field."""
    from claimlens.extraction.verify import REVIEW_FLAGS

    torn = BILL.replace("GRAND TOTAL                      Rs. 294.00", "~~ bill torn below this line ~~")
    fake({**GOOD, "total": 280, "total_quote": "Sub Total Rs. 280.00"})  # LLM takes the subtotal
    e = extract_bill(torn, mode="llm")
    assert "total_only_llm" in e.flags and "total_only_llm" in REVIEW_FLAGS

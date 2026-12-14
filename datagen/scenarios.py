"""Scenario builders. Each returns a ClaimSpec whose *intended* label is stated up front.

The intended label is then double-checked by datagen.oracle (an independent implementation of the
policy over the clean ground truth). Generation aborts if they disagree, so every label is
justified twice and never comes from the product under test.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from datagen import world
from datagen.gstin import corrupt_gstin, random_gstin

GST_MEAL = 0.05
TRAIN_ISSUER_GSTIN = random_gstin(random.Random(7), "07")  # one fixed, valid issuer GSTIN
MEAL_CAP = {"E1": 800, "E2": 800, "E3": 800, "M1": 1500, "M2": 1500}


@dataclass
class ClaimSpec:
    scenario: str
    expected_decision: str
    expected_rule: str
    form: dict
    truth: dict
    history_rows: list[dict] = field(default_factory=list)
    claim_id: str = ""


# ---------------------------------------------------------------- helpers
def _trip(rng: random.Random, min_len: int = 1, max_len: int = 5) -> tuple[date, date]:
    start = date(2026, 10, 1) + timedelta(days=rng.randint(0, 60))
    return start, start + timedelta(days=rng.randint(min_len - 1, max_len - 1))


def _day_in(rng, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def _form(
    emp: world.Employee,
    start: date,
    end: date,
    submitted: date,
    amount: float,
    category: str,
    purpose: str,
    approval: str | None = None,
) -> dict:
    return {
        "employee_id": emp.employee_id,
        "employee_name": emp.name,
        "grade": emp.grade,
        "trip_purpose": purpose,
        "trip_start": start.isoformat(),
        "trip_end": end.isoformat(),
        "submitted_on": submitted.isoformat(),
        "category": category,
        "amount_claimed": round(amount, 2),
        "prior_approval_ref": approval,
    }


PURPOSES = [
    "Client onboarding workshop",
    "Payer integration review",
    "Hub team offsite",
    "Pharmacy partner audit",
    "Quarterly business review",
    "Data platform go-live support",
    "Field visit: specialty clinic",
    "Annual reverification training",
]


def _dest(rng, emp: world.Employee) -> str:
    """Business travel goes to a city other than the employee's home city."""
    return rng.choice([c for c in world.CITIES if c != emp.home_city])


def _bill_no(rng, prefix: str) -> str:
    return f"{prefix}{rng.randint(10000, 999999)}"


def _employee(rng, emps: list[world.Employee], grades: tuple[str, ...]) -> world.Employee:
    return rng.choice([e for e in emps if e.grade in grades])


E_GRADES = ("E1", "E2", "E3")
M_GRADES = ("M1", "M2")
ALL_GRADES = E_GRADES + M_GRADES


# ---------------------------------------------------------------- category truths
def meal_truth(
    rng,
    city: str,
    bill_date: date,
    target: float,
    alcohol: bool = False,
    with_gstin: bool | None = None,
    service_charge: bool | None = None,
) -> dict:
    """Build a restaurant bill whose grand total lands near `target`."""
    items, subtotal = [], 0.0
    if alcohol:
        name, lo, hi = rng.choice(world.ALCOHOL)
        price = float(rng.randint(lo, hi))
        items.append({"name": name, "qty": 1, "price": price, "alcohol": True})
        subtotal += price
    sc = rng.random() < 0.3 if service_charge is None else service_charge
    # grand total ~= subtotal * (1 + gst + sc)
    goal_sub = target / (1 + GST_MEAL + (0.05 if sc else 0))
    tries = 0
    while subtotal < goal_sub * 0.9 and tries < 40:
        tries += 1
        name, lo, hi = rng.choice(world.DISHES)
        price = float(rng.randint(lo, hi))
        qty = 1 if rng.random() < 0.8 else 2
        if subtotal + price * qty > goal_sub * 1.08:
            continue
        items.append({"name": name, "qty": qty, "price": price, "alcohol": False})
        subtotal += price * qty
    if not items:
        items.append({"name": "Veg Thali", "qty": 1, "price": round(goal_sub), "alcohol": False})
        subtotal = float(round(goal_sub))
    service = round(subtotal * 0.05, 2) if sc else 0.0
    cgst = sgst = round((subtotal + service) * GST_MEAL / 2, 2)
    raw = subtotal + service + cgst + sgst
    total = float(round(raw))
    has_gstin = rng.random() < 0.6 if with_gstin is None else with_gstin
    state = world.STATE_CODES[world.CITIES[city]]
    return {
        "category": "meal",
        "vendor": rng.choice(world.RESTAURANTS),
        "bill_no": _bill_no(rng, rng.choice(["INV-", "B", "TKN"])),
        "bill_date": bill_date.isoformat(),
        "bill_time": f"{rng.randint(12, 22):02d}:{rng.randint(0, 59):02d}",
        "total": total,
        "total_ambiguous": False,
        "city": city,
        "gstin": random_gstin(rng, state) if has_gstin else None,
        "gstin_valid": has_gstin,
        "items": items,
        "subtotal": round(subtotal, 2),
        "service_charge": service,
        "cgst": cgst,
        "sgst": sgst,
        "round_off": round(total - raw, 2),
        "has_alcohol": alcohol,
    }


def cab_truth(rng, city: str, bill_date: date, mode: str) -> dict:
    """mode: night | day | airport | airport_notime | notime"""
    vendor = rng.choice(world.CAB_VENDORS)
    spots = world.LOCAL_SPOTS[city]
    if mode == "night":
        hh = rng.choice([21, 22, 23, 0, 1, 2, 4, 5])
        pickup, drop, special = rng.choice(spots), rng.choice(spots), False
    elif mode == "day":
        hh = rng.randint(8, 20)
        pickup, drop, special = rng.choice(spots), rng.choice(spots), False
    elif mode in ("airport", "airport_notime"):
        hh = rng.randint(7, 19)
        place = world.AIRPORTS[city] if rng.random() < 0.7 else world.STATIONS[city]
        a, b = place, rng.choice(spots)
        pickup, drop = (a, b) if rng.random() < 0.5 else (b, a)
        special = True
    else:  # notime, local
        hh = rng.randint(8, 23)
        pickup, drop, special = rng.choice(spots), rng.choice(spots), False
    while drop == pickup:
        drop = rng.choice(spots)
    mm = rng.randint(0, 59)
    if mode == "night" and hh == 5:
        mm = rng.randint(0, 50)
    km = round(rng.uniform(4, 14) if not special else rng.uniform(14, 38), 1)
    base = 60.0
    dist = round(km * rng.choice([14, 16, 18]), 2)
    tfare = round(rng.uniform(20, 120), 2)
    taxes = round((base + dist + tfare) * 0.05, 2)
    total = float(round(base + dist + tfare + taxes))
    has_time = mode not in ("airport_notime", "notime")
    state = world.STATE_CODES[world.CITIES[city]]
    show_gstin = rng.random() < 0.5
    return {
        "category": "cab",
        "vendor": vendor,
        "bill_no": _bill_no(rng, rng.choice(["CRN", "RID-", "TRP"])),
        "bill_date": bill_date.isoformat(),
        "bill_time": f"{hh:02d}:{mm:02d}" if has_time else None,
        "total": total,
        "total_ambiguous": False,
        "city": city,
        "gstin": random_gstin(rng, state) if show_gstin else None,
        "gstin_valid": show_gstin,
        "pickup": pickup,
        "drop": drop,
        "airport_or_station": special,
        "km": km,
        "base_fare": base,
        "distance_fare": dist,
        "time_fare": tfare,
        "taxes": taxes,
    }


def hotel_truth(rng, city: str, checkin: date, nights: int, tariff: float, gstin_mode: str = "valid") -> dict:
    checkout = checkin + timedelta(days=nights)
    room = tariff * nights
    rate = 0.12 if tariff <= 7500 else 0.18
    cgst = sgst = round(room * rate / 2, 2)
    total = round(room + cgst + sgst, 2)
    state = world.STATE_CODES[world.CITIES[city]]
    g = random_gstin(rng, state)
    gstin, valid = {"valid": (g, True), "missing": (None, False), "invalid": (corrupt_gstin(rng, g), False)}[gstin_mode]
    return {
        "category": "hotel",
        "vendor": rng.choice(world.HOTELS),
        "bill_no": _bill_no(rng, rng.choice(["FOL/", "HTL-", "INV/26/"])),
        "bill_date": checkout.isoformat(),
        "bill_time": None,
        "total": total,
        "total_ambiguous": False,
        "city": city,
        "gstin": gstin,
        "gstin_valid": valid,
        "checkin": checkin.isoformat(),
        "checkout": checkout.isoformat(),
        "nights": nights,
        "tariff_per_night": float(tariff),
        "room_total": float(room),
        "cgst": cgst,
        "sgst": sgst,
        "gst_rate": rate,
    }


def train_truth(rng, journey: date, cls: str, with_pnr: bool = True) -> dict:
    lo, hi = world.TRAIN_FARE[cls]
    fare = float(rng.randint(lo, hi))
    conv = 17.7 if rng.random() < 0.5 else 35.4
    total = round(fare + conv, 2)
    tno, tname = rng.choice(world.TRAINS)
    frm, to = rng.sample(list(world.STATIONS.values()), 2)
    return {
        "category": "train",
        "vendor": world.TRAIN_ISSUER,
        "bill_no": f"TXN{rng.randint(10**9, 10**10 - 1)}",
        "bill_date": journey.isoformat(),
        "bill_time": f"{rng.randint(5, 23):02d}:{rng.choice([0, 15, 20, 30, 45, 50]):02d}",
        "total": total,
        "total_ambiguous": False,
        "city": None,
        "gstin": TRAIN_ISSUER_GSTIN,
        "gstin_valid": True,
        "pnr": f"{rng.randint(1, 9)}{rng.randint(10**8, 10**9 - 1)}" if with_pnr else None,
        "travel_class": cls,
        "train_no": tno,
        "train_name": tname,
        "from": frm,
        "to": to,
        "base_fare": fare,
        "convenience_fee": conv,
    }


# ---------------------------------------------------------------- generic valid claim (for R1.x scenarios)
def _valid_claim(rng, emps, category: str | None = None) -> tuple[world.Employee, dict, date, date]:
    category = category or rng.choice(["meal", "cab", "cab", "hotel", "train"])
    if category == "meal":
        emp = _employee(rng, emps, ALL_GRADES)
        s, e = _trip(rng)
        t = meal_truth(rng, _dest(rng, emp), _day_in(rng, s, e), rng.uniform(250, MEAL_CAP[emp.grade] * 0.9))
    elif category == "cab":
        emp = _employee(rng, emps, ALL_GRADES)
        s, e = _trip(rng)
        t = cab_truth(rng, _dest(rng, emp), _day_in(rng, s, e), rng.choice(["night", "airport"]))
    elif category == "hotel":
        emp = _employee(rng, emps, ALL_GRADES)
        s, e = _trip(rng, 2, 5)
        nights = rng.randint(1, (e - s).days)
        t = hotel_truth(rng, _dest(rng, emp), s, nights, float(rng.randrange(2000, 4000, 50)))
    else:
        emp = _employee(rng, emps, E_GRADES)
        s, e = _trip(rng)
        t = train_truth(rng, _day_in(rng, s, e), rng.choice(["SL", "3A", "2A", "CC"]))
    return emp, t, s, e


def _submit_after(rng, bill_date: str, trip_end: date) -> date:
    d = max(date.fromisoformat(bill_date), trip_end)
    return d + timedelta(days=rng.randint(1, 12))


def _spec(scn, dec, rule, emp, t, s, e, rng, amount=None, approval=None, submitted=None, hist=None):
    submitted = submitted or _submit_after(rng, t["bill_date"] or s.isoformat(), e)
    amt = t["total"] if amount is None else amount
    if amt is None:
        amt = float(rng.randint(300, 3000))
    form = _form(emp, s, e, submitted, amt, t["category"], rng.choice(PURPOSES), approval)
    return ClaimSpec(scn, dec, rule, form, t, hist or [])


def _hist_row(emp_id: str, t: dict, amount: float | None = None) -> dict:
    return {
        "employee_id": emp_id,
        "expense_date": t["bill_date"],
        "vendor": t["vendor"],
        "bill_no": t["bill_no"],
        "amount": t["total"] if amount is None else amount,
        "category": t["category"],
    }


# ---------------------------------------------------------------- scenarios
def s_meal_ok(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    t = meal_truth(rng, _dest(rng, emp), _day_in(rng, s, e), rng.uniform(220, MEAL_CAP[emp.grade] * 0.92))
    return _spec("meal_ok", "approve", "R3.1", emp, t, s, e, rng)


def s_meal_cross_ok(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    d = _day_in(rng, s, e)
    cap = MEAL_CAP[emp.grade]
    city = _dest(rng, emp)
    t = meal_truth(rng, city, d, rng.uniform(200, cap * 0.45))
    prior = meal_truth(rng, city, d, rng.uniform(120, cap - t["total"] - 30))
    hist = [_hist_row(emp.employee_id, prior)]
    return _spec("meal_cross_ok", "approve", "R3.1", emp, t, s, e, rng, hist=hist)


def s_meal_over_single(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    cap = MEAL_CAP[emp.grade]
    t = meal_truth(rng, _dest(rng, emp), _day_in(rng, s, e), rng.uniform(cap * 1.12, cap * 1.7))
    return _spec("meal_over_single", "reject", "R3.1", emp, t, s, e, rng)


def s_meal_over_cross(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    d = _day_in(rng, s, e)
    cap = MEAL_CAP[emp.grade]
    city = _dest(rng, emp)
    t = meal_truth(rng, city, d, rng.uniform(cap * 0.35, cap * 0.7))
    prior = meal_truth(rng, city, d, rng.uniform(cap - t["total"] + 60, cap * 0.85))
    hist = [_hist_row(emp.employee_id, prior)]
    return _spec("meal_over_cross", "reject", "R3.1", emp, t, s, e, rng, hist=hist)


def s_meal_alcohol(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    t = meal_truth(rng, _dest(rng, emp), _day_in(rng, s, e), rng.uniform(450, MEAL_CAP[emp.grade] * 0.95), alcohol=True)
    return _spec("meal_alcohol", "reject", "R3.2", emp, t, s, e, rng)


def s_cab_night(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    return _spec(
        "cab_night", "approve", "R4.1", emp, cab_truth(rng, _dest(rng, emp), _day_in(rng, s, e), "night"), s, e, rng
    )


def s_cab_airport(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    mode = "airport_notime" if rng.random() < 0.25 else "airport"
    return _spec(
        "cab_airport", "approve", "R4.1", emp, cab_truth(rng, _dest(rng, emp), _day_in(rng, s, e), mode), s, e, rng
    )


def s_cab_day(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    return _spec(
        "cab_day", "reject", "R4.1", emp, cab_truth(rng, _dest(rng, emp), _day_in(rng, s, e), "day"), s, e, rng
    )


def s_cab_no_time(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng)
    return _spec(
        "cab_no_time",
        "needs_more_info",
        "R4.2",
        emp,
        cab_truth(rng, _dest(rng, emp), _day_in(rng, s, e), "notime"),
        s,
        e,
        rng,
    )


def _hotel_dates(rng):
    s, e = _trip(rng, 2, 5)
    nights = rng.randint(1, (e - s).days)
    return s, e, nights


def s_hotel_ok(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e, n = _hotel_dates(rng)
    t = hotel_truth(rng, _dest(rng, emp), s, n, float(rng.randrange(1800, 4001, 50)))
    return _spec("hotel_ok", "approve", "R5.1", emp, t, s, e, rng)


def s_hotel_approved(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e, n = _hotel_dates(rng)
    t = hotel_truth(rng, _dest(rng, emp), s, n, float(rng.randrange(4100, 9001, 50)))
    return _spec("hotel_approved", "approve", "R5.1", emp, t, s, e, rng, approval=f"PA-2026-{rng.randint(1000, 9999)}")


def s_hotel_no_approval(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e, n = _hotel_dates(rng)
    t = hotel_truth(rng, _dest(rng, emp), s, n, float(rng.randrange(4200, 8900, 50)))
    return _spec("hotel_no_approval", "needs_more_info", "R5.1", emp, t, s, e, rng)


def s_hotel_hard_cap(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e, n = _hotel_dates(rng)
    t = hotel_truth(rng, _dest(rng, emp), s, n, float(rng.randrange(9200, 14500, 100)))
    approval = f"PA-2026-{rng.randint(1000, 9999)}" if rng.random() < 0.5 else None
    return _spec("hotel_hard_cap", "reject", "R5.2", emp, t, s, e, rng, approval=approval)


def s_gstin_missing(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng, 3, 5)
    n = max(2, rng.randint(2, (e - s).days))
    t = hotel_truth(rng, _dest(rng, emp), s, n, float(rng.randrange(2800, 4001, 50)), gstin_mode="missing")
    return _spec("gstin_missing", "needs_more_info", "R2.1", emp, t, s, e, rng)


def s_gstin_invalid(rng, emps):
    emp = _employee(rng, emps, ALL_GRADES)
    s, e = _trip(rng, 3, 5)
    n = max(2, rng.randint(2, (e - s).days))
    t = hotel_truth(rng, _dest(rng, emp), s, n, float(rng.randrange(2800, 4001, 50)), gstin_mode="invalid")
    return _spec("gstin_invalid", "needs_more_info", "R2.1", emp, t, s, e, rng)


def s_train_ok(rng, emps):
    emp = _employee(rng, emps, E_GRADES)
    s, e = _trip(rng)
    t = train_truth(rng, _day_in(rng, s, e), rng.choice(["SL", "3E", "3A", "2A", "CC"]))
    return _spec("train_ok", "approve", "R6.1", emp, t, s, e, rng)


def s_train_manager_1a(rng, emps):
    emp = _employee(rng, emps, M_GRADES)
    s, e = _trip(rng)
    t = train_truth(rng, _day_in(rng, s, e), rng.choice(["1A", "EC"]))
    return _spec("train_manager_1a", "approve", "R6.1", emp, t, s, e, rng)


def s_train_class(rng, emps):
    emp = _employee(rng, emps, E_GRADES)
    s, e = _trip(rng)
    t = train_truth(rng, _day_in(rng, s, e), rng.choice(["1A", "EC"]))
    return _spec("train_class", "reject", "R6.1", emp, t, s, e, rng)


def s_train_no_pnr(rng, emps):
    emp = _employee(rng, emps, E_GRADES)
    s, e = _trip(rng)
    t = train_truth(rng, _day_in(rng, s, e), rng.choice(["SL", "3A", "2A"]), with_pnr=False)
    return _spec("train_no_pnr", "needs_more_info", "R6.2", emp, t, s, e, rng)


def s_duplicate(rng, emps):
    emp, t, s, e = _valid_claim(rng, emps)
    other = emp.employee_id if rng.random() < 0.6 else rng.choice(emps).employee_id
    return _spec("duplicate", "reject", "R1.4", emp, t, s, e, rng, hist=[_hist_row(other, t)])


def s_late(rng, emps):
    emp, t, s, e = _valid_claim(rng, emps)
    late = date.fromisoformat(t["bill_date"]) + timedelta(days=rng.randint(32, 70))
    return _spec("late", "reject", "R1.1", emp, t, s, e, rng, submitted=late)


def s_outside_trip(rng, emps):
    emp, t, s, e = _valid_claim(rng, emps, rng.choice(["meal", "cab", "train"]))
    # move the *trip* so the bill falls outside it (the bill itself stays realistic)
    bd = date.fromisoformat(t["bill_date"])
    if rng.random() < 0.5:
        s2 = bd + timedelta(days=rng.randint(2, 6))
        e2 = s2 + timedelta(days=rng.randint(0, 3))
    else:
        e2 = bd - timedelta(days=rng.randint(2, 6))
        s2 = e2 - timedelta(days=rng.randint(0, 3))
    submitted = max(e2, bd) + timedelta(days=rng.randint(1, 8))
    return _spec("outside_trip", "reject", "R1.3", emp, t, s2, e2, rng, submitted=submitted)


def s_claim_exceeds(rng, emps):
    emp, t, s, e = _valid_claim(rng, emps)
    return _spec(
        "claim_exceeds", "reject", "R1.5", emp, t, s, e, rng, amount=round(t["total"] + rng.randint(50, 600), 2)
    )


def _incomplete(rng, emps, what: str):
    # Only categories where the field is unambiguously absent (a hotel's check-out date can be
    # inferred from check-in + nights; a train ticket's PNR could pass for a bill number).
    cats = {"bill_date": ["meal", "cab", "train"], "bill_no": ["meal", "cab", "hotel"]}.get(
        what, ["meal", "cab", "hotel", "train"]
    )
    emp, t, s, e = _valid_claim(rng, emps, rng.choice(cats))
    t = dict(t)
    t["missing"] = what
    if what == "total":
        t["total"] = None
    elif what == "ambiguous_total":
        t["total_ambiguous"] = True
        t["total_shown_a"] = t["total"]
        t["total_shown_b"] = round(t["total"] * rng.choice([1.18, 1.35, 0.82, 1.5]) + rng.randint(5, 60))
        t["total"] = None
    elif what == "bill_no":
        t["bill_no"] = None
    elif what == "bill_date":
        t["bill_date_hidden"] = t["bill_date"]
        t["bill_date"] = None
    return emp, t, s, e


def s_missing_total(rng, emps):
    emp, t, s, e = _incomplete(rng, emps, "total")
    return _spec("missing_total", "needs_more_info", "R1.2", emp, t, s, e, rng, amount=float(rng.randint(300, 2500)))


def s_ambiguous_total(rng, emps):
    emp, t, s, e = _incomplete(rng, emps, "ambiguous_total")
    return _spec("ambiguous_total", "needs_more_info", "R1.2", emp, t, s, e, rng, amount=t["total_shown_b"])


def s_missing_bill_no(rng, emps):
    emp, t, s, e = _incomplete(rng, emps, "bill_no")
    return _spec("missing_bill_no", "needs_more_info", "R1.2", emp, t, s, e, rng)


def s_missing_date(rng, emps):
    emp, t, s, e = _incomplete(rng, emps, "bill_date")
    submitted = e + timedelta(days=rng.randint(1, 10))
    return _spec("missing_date", "needs_more_info", "R1.2", emp, t, s, e, rng, submitted=submitted)


# scenario -> how many claims (total 124)
SCENARIOS = {
    s_meal_ok: 10,
    s_meal_cross_ok: 4,
    s_cab_night: 6,
    s_cab_airport: 7,
    s_hotel_ok: 6,
    s_hotel_approved: 5,
    s_train_ok: 7,
    s_train_manager_1a: 4,
    s_duplicate: 6,
    s_late: 4,
    s_outside_trip: 4,
    s_claim_exceeds: 4,
    s_meal_alcohol: 4,
    s_meal_over_single: 4,
    s_meal_over_cross: 4,
    s_cab_day: 6,
    s_hotel_hard_cap: 3,
    s_train_class: 4,
    s_missing_total: 3,
    s_ambiguous_total: 3,
    s_missing_bill_no: 3,
    s_missing_date: 2,
    s_cab_no_time: 4,
    s_hotel_no_approval: 5,
    s_train_no_pnr: 4,
    s_gstin_missing: 4,
    s_gstin_invalid: 4,
}

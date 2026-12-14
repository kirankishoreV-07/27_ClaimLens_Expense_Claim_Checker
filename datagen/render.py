"""Render a claim's clean truth into a messy bill (text, optionally PDF).

Messiness is deliberate and documented in DATA.md: varied layouts (some only in the sealed test set),
amount formats (Rs./INR/₹/'/-'/lakh grouping), date formats, 12h/24h times, OCR-style character noise,
multiple amount lines (subtotal, taxes, service charge, round-off, tips) and missing/contradictory fields.
"""

from __future__ import annotations

import random
from datetime import date

# Layouts per category. The LAST one in each list is reserved for the sealed test set ("unseen layout").
LAYOUTS = {
    "meal": ["thermal", "a4_invoice", "compact", "test_kot_slip"],
    "cab": ["app_receipt", "email_receipt", "test_meter_slip"],
    "hotel": ["folio", "tax_invoice", "test_ledger"],
    "train": ["eticket", "eticket_compact", "test_sms"],
}


def choose_layout(rng: random.Random, category: str, split: str) -> str:
    pool = LAYOUTS[category]
    if split == "test" and rng.random() < 0.45:
        return pool[-1]
    return rng.choice(pool[:-1])


# ------------------------------------------------------------------ formatting
def _group_indian(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def money(x: float, style: str) -> str:
    whole = int(round(x * 100)) // 100
    paise = int(round(x * 100)) % 100
    if style == "rs":
        return f"Rs. {_group_indian(whole)}.{paise:02d}"
    if style == "inr":
        return f"INR {whole}.{paise:02d}"
    if style == "rupee":
        return f"₹{_group_indian(whole)}.{paise:02d}"
    if style == "slash":
        return f"{_group_indian(whole)}/-" if paise == 0 else f"{_group_indian(whole)}.{paise:02d}/-"
    if style == "plain":
        return f"{whole}.{paise:02d}"
    return f"{whole:,}.{paise:02d}"  # western grouping


MONEY_STYLES = ["rs", "inr", "rupee", "slash", "plain", "western"]


def fdate(iso: str, style: str) -> str:
    d = date.fromisoformat(iso)
    return {
        "dmy_slash": d.strftime("%d/%m/%Y"),
        "dmy_dash_mon": d.strftime("%d-%b-%Y"),
        "mon_d_y": d.strftime("%b %d, %Y"),
        "iso": d.isoformat(),
        "dmy_dot_short": d.strftime("%d.%m.%y"),
        "long": d.strftime("%d %B %Y"),
    }[style]


DATE_STYLES = ["dmy_slash", "dmy_dash_mon", "mon_d_y", "iso", "dmy_dot_short", "long"]


def ftime(hhmm: str, style: str) -> str:
    h, m = map(int, hhmm.split(":"))
    if style == "12h":
        suffix = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {suffix}"
    if style == "hrs":
        return f"{h:02d}.{m:02d} hrs"
    return f"{h:02d}:{m:02d}"


# ------------------------------------------------------------------ noise
_LETTER_SWAPS = [("rn", "m"), ("e", "c"), ("i", "l"), ("o", "0"), ("a", "e"), ("t", "f")]
_DIGIT_SWAPS = {"0": "O", "1": "l", "5": "S", "8": "B"}
_PROTECTED = (
    "GSTIN",
    "GST No",
    "PNR",
    "Bill No",
    "Invoice No",
    "INVOICE",
    "Folio No",
    "Ride ID",
    "CRN",
    "Txn",
    "TXN",
    "Trip ID",
    "Bill#",
    "Receipt No",
)


def add_noise(text: str, level: int, rng: random.Random) -> str:
    """OCR-style noise. Identifier lines (GSTIN, PNR, bill numbers) are left intact: see DATA.md."""
    if level == 0:
        return text
    out = []
    for line in text.split("\n"):
        if any(p in line for p in _PROTECTED) or not line.strip():
            out.append(line)
            continue
        chars = list(line)
        if rng.random() < 0.35 * level:  # letter confusions inside words
            a, b = rng.choice(_LETTER_SWAPS)
            idx = line.find(a)
            if idx > 0 and line[idx - 1].isalpha():
                line = line[:idx] + b + line[idx + len(a) :]
                chars = list(line)
        if level >= 2 and rng.random() < 0.45:  # digit/letter confusion in numbers
            digit_pos = [i for i, c in enumerate(chars) if c in _DIGIT_SWAPS]
            if digit_pos:
                i = rng.choice(digit_pos)
                chars[i] = _DIGIT_SWAPS[chars[i]]
        if rng.random() < 0.15 * level:  # broken spacing
            pos = rng.randint(0, max(0, len(chars) - 1))
            chars.insert(pos, " ")
        out.append("".join(chars))
    return "\n".join(out)


# ------------------------------------------------------------------ layouts
def _line(label: str, value: str, width: int = 40) -> str:
    return f"{label}{' ' * max(1, width - len(label) - len(value))}{value}"


def render_meal(t: dict, layout: str, rng: random.Random, ms: str, ds: str) -> str:
    L = []
    date_s = fdate(t["bill_date"], ds) if t.get("bill_date") else None
    missing = t.get("missing")
    if layout == "thermal":
        L += [t["vendor"].upper().center(40), f"{t['city']}".center(40)]
        if t.get("gstin"):
            L.append(f"GSTIN: {t['gstin']}".center(40))
        L.append("-" * 40)
        if t.get("bill_no"):
            L.append(f"Bill No: {t['bill_no']}")
        if date_s:
            L.append(f"Date: {date_s}  Time: {ftime(t['bill_time'], rng.choice(['24h', '12h']))}")
        L.append(f"Table: {rng.randint(1, 30)}   Cover: {rng.randint(1, 3)}")
        L.append("-" * 40)
        L.append(_line("Item           Qty", "Amount"))
        for it in t["items"]:
            L.append(_line(f"{it['name'][:24]:<24} {it['qty']}", money(it["price"] * it["qty"], "plain")))
    elif layout == "a4_invoice":
        L += [f"TAX INVOICE  |  {t['vendor']}", f"{t['city']}, India"]
        if t.get("gstin"):
            L.append(f"GST No: {t['gstin']}")
        hdr = []
        if t.get("bill_no"):
            hdr.append(f"Invoice No: {t['bill_no']}")
        if date_s:
            hdr.append(f"Invoice Date: {date_s}")
        L.append("   ".join(hdr))
        L.append("")
        L.append("S.No  Description                  Qty   Rate     Amount")
        for i, it in enumerate(t["items"], 1):
            L.append(f"{i:<5} {it['name'][:27]:<27} {it['qty']:<5} {it['price']:<8.2f} {it['price'] * it['qty']:.2f}")
    elif layout == "compact":
        head = t["vendor"]
        if t.get("bill_no"):
            head += f" | Bill#{t['bill_no']}"
        L.append(head)
        if date_s:
            L.append(f"{date_s} {ftime(t['bill_time'], 'hrs')}")
        L.append("; ".join(f"{it['name']} x{it['qty']} {it['price'] * it['qty']:.0f}" for it in t["items"]))
        if t.get("gstin"):
            L.append(f"GSTIN {t['gstin']}")
    else:  # test_kot_slip (sealed-test-only layout)
        L += ["*** KOT / GUEST CHECK ***", f"Outlet : {t['vendor']}"]
        if t.get("bill_no"):
            L.append(f"Receipt No : {t['bill_no']}")
        if date_s:
            L.append(f"Dt {date_s} @ {ftime(t['bill_time'], '12h')}")
        for it in t["items"]:
            L.append(f" - {it['qty']} x {it['name']} .... {it['price'] * it['qty']:.0f}")
        if t.get("gstin"):
            L.append(f"(GSTIN {t['gstin']})")
    # amounts block
    if missing == "total":
        L += ["-" * 40, _line("Sub Total", money(t["subtotal"], ms)), "~~~~~~~~ [bill torn below this line] ~~~~~~~~"]
        return "\n".join(L)
    L.append("-" * 40)
    L.append(_line("Sub Total", money(t["subtotal"], ms)))
    if t.get("service_charge"):
        L.append(_line("Service Charge @5%", money(t["service_charge"], ms)))
    L.append(_line("CGST @2.5%", money(t["cgst"], ms)))
    L.append(_line("SGST @2.5%", money(t["sgst"], ms)))
    if t.get("round_off"):
        L.append(_line("Round Off", f"{t['round_off']:+.2f}"))
    if missing == "ambiguous_total":
        L.append(_line("TOTAL", money(t["total_shown_a"], ms)))
        L.append(_line("AMOUNT PAYABLE", money(t["total_shown_b"], ms)))
    else:
        L.append(_line(rng.choice(["GRAND TOTAL", "TOTAL", "NET AMOUNT", "Amount Payable"]), money(t["total"], ms)))
        if rng.random() < 0.25:
            L.append(_line("Suggested tip (not incl.)", money(round(t["total"] * 0.1), ms)))
    L.append(rng.choice(["Thank you! Visit again", "** Thank You **", "E&OE. Thank you for dining with us"]))
    return "\n".join(L)


def render_cab(t: dict, layout: str, rng: random.Random, ms: str, ds: str) -> str:
    L = []
    date_s = fdate(t["bill_date"], ds) if t.get("bill_date") else None
    ts = ftime(t["bill_time"], rng.choice(["24h", "12h"])) if t.get("bill_time") else None
    missing = t.get("missing")
    if layout == "app_receipt":
        L += [f"{t['vendor']}", "Thanks for riding with us!"]
        if t.get("bill_no"):
            L.append(f"Ride ID: {t['bill_no']}")
        if date_s:
            L.append(f"Date: {date_s}")
        L.append(f"Pickup : {t['pickup']}" + (f"  ({ts})" if ts else ""))
        L.append(f"Drop   : {t['drop']}")
        L.append(f"Distance: {t['km']} km")
    elif layout == "email_receipt":
        L += [
            f"From: receipts@{t['vendor'].split()[0].lower()}.example",
            f"Subject: Your trip receipt from {t['vendor']}",
            "",
        ]
        if date_s:
            L.append(f"Trip on {date_s}" + (f", started {ts}" if ts else ""))
        if t.get("bill_no"):
            L.append(f"Trip ID {t['bill_no']}")
        L.append(f"{t['pickup']}  -->  {t['drop']}")
    else:  # test_meter_slip (sealed-test-only layout)
        L += ["== TAXI METER SLIP ==", f"Operator: {t['vendor']}"]
        if t.get("bill_no"):
            L.append(f"CRN/Slip: {t['bill_no']}")
        if date_s:
            L.append(f"DT:{date_s}" + (f" START:{ts}" if ts else ""))
        L.append(f"FROM {t['pickup']} TO {t['drop']} KM {t['km']}")
    if t.get("gstin"):
        L.append(f"GSTIN {t['gstin']}")
    L.append(_line("Base fare", money(t["base_fare"], ms)))
    L.append(_line("Distance fare", money(t["distance_fare"], ms)))
    L.append(_line("Ride time fare", money(t["time_fare"], ms)))
    L.append(_line("Taxes (5%)", money(t["taxes"], ms)))
    if missing == "total":
        L.append("[receipt image cropped]")
    elif missing == "ambiguous_total":
        L.append(_line("Total", money(t["total_shown_a"], ms)))
        L.append(_line("Amount charged", money(t["total_shown_b"], ms)))
    else:
        L.append(_line(rng.choice(["Total", "Trip total", "Amount charged", "TOTAL FARE"]), money(t["total"], ms)))
    L.append("Paid via UPI")
    return "\n".join(L)


def render_hotel(t: dict, layout: str, rng: random.Random, ms: str, ds: str) -> str:
    L = []
    co = fdate(t["bill_date"], ds) if t.get("bill_date") else None
    ci = fdate(t["checkin"], ds)
    missing = t.get("missing")
    rate_pct = int(t["gst_rate"] * 100)
    if layout == "folio":
        L += [t["vendor"].upper(), f"{t['city']}"]
        if t.get("gstin"):
            L.append(f"GSTIN: {t['gstin']}")
        if t.get("bill_no"):
            L.append(f"Folio No: {t['bill_no']}")
        L.append(f"Arrival: {ci}" + (f"   Departure: {co}" if co else ""))
        L.append(
            f"Room Type: {rng.choice(['Deluxe King', 'Executive Twin', 'Standard Queen'])}   Nights: {t['nights']}"
        )
        L.append(_line("Room Tariff / night", money(t["tariff_per_night"], ms), 46))
        L.append(_line(f"Room Charges ({t['nights']} N)", money(t["room_total"], ms), 46))
    elif layout == "tax_invoice":
        L += [f"{t['vendor']} - TAX INVOICE"]
        if t.get("bill_no"):
            L.append(f"Invoice No {t['bill_no']}")
        if co:
            L.append(f"Invoice Date {co}")
        if t.get("gstin"):
            L.append(f"GST No {t['gstin']}")
        L.append(f"Stay {ci} to {co or '(see folio)'} ({t['nights']} nights)")
        L.append(
            f"Accommodation @ {money(t['tariff_per_night'], ms)} per night x {t['nights']} = {money(t['room_total'], ms)}"
        )
    else:  # test_ledger (sealed-test-only layout)
        L += [f"Guest Ledger :: {t['vendor']}"]
        if t.get("bill_no"):
            L.append(f"Bill No {t['bill_no']}")
        if t.get("gstin"):
            L.append(f"Hotel GSTIN {t['gstin']}")
        d0 = date.fromisoformat(t["checkin"])
        for n in range(t["nights"]):
            L.append(
                f"{fdate((d0.fromordinal(d0.toordinal() + n)).isoformat(), ds)}  Room rent  {money(t['tariff_per_night'], ms)}"
            )
        if co:
            L.append(f"Checked out {co}")
    L.append(_line(f"CGST @{rate_pct / 2:g}%", money(t["cgst"], ms), 46))
    L.append(_line(f"SGST @{rate_pct / 2:g}%", money(t["sgst"], ms), 46))
    if missing == "total":
        L.append("... page 2 of 2 not attached ...")
    elif missing == "ambiguous_total":
        L.append(_line("Total", money(t["total_shown_a"], ms), 46))
        L.append(_line("Balance Due", money(t["total_shown_b"], ms), 46))
    else:
        L.append(_line(rng.choice(["Grand Total", "Total Amount", "Net Payable", "TOTAL"]), money(t["total"], ms), 46))
    L.append("Thank you for staying with us.")
    return "\n".join(L)


def render_train(t: dict, layout: str, rng: random.Random, ms: str, ds: str) -> str:
    L = []
    doj = fdate(t["bill_date"], ds) if t.get("bill_date") else None
    from datagen.world import TRAIN_CLASSES

    cls = TRAIN_CLASSES[t["travel_class"]]
    missing = t.get("missing")
    if layout in ("eticket", "eticket_compact"):
        L += [f"{t['vendor']} - Electronic Reservation Slip"]
        if t.get("pnr"):
            L.append(f"PNR No: {t['pnr']}")
        if t.get("bill_no"):
            L.append(f"Transaction ID: {t['bill_no']}" if layout == "eticket" else f"Txn: {t['bill_no']}")
        L.append(f"Train: {t['train_no']}/{t['train_name']}   Class: {cls}")
        L.append(f"From: {t['from']}  To: {t['to']}")
        if doj:
            L.append(f"Date of Journey: {doj}   Departure: {ftime(t['bill_time'], '24h')}")
        L.append(f"Booked on: {fdate(_booked(t, rng), 'dmy_slash')}")
        L.append(f"GSTIN of service provider: {t['gstin']}")
        L.append(_line("Ticket Fare", money(t["base_fare"], ms)))
        L.append(_line("Convenience Fee (incl. GST)", money(t["convenience_fee"], ms)))
    else:  # test_sms (sealed-test-only layout)
        parts = []
        if t.get("pnr"):
            parts.append(f"PNR:{t['pnr']}")
        parts.append(f"TRN:{t['train_no']}")
        if doj:
            parts.append(f"DOJ:{doj}")
        parts += [
            f"CLS:{t['travel_class']}",
            f"{t['from'].split()[0]}-{t['to'].split()[0]}",
            f"Dep:{ftime(t['bill_time'], '24h')}",
        ]
        if t.get("bill_no"):
            parts.append(f"TXN {t['bill_no']}")
        L.append("Booking confirmed via RailConnect. " + ",".join(parts))
        L.append(f"Issuer: {t['vendor']}, GSTIN {t['gstin']}")
        L.append(f"Fare {money(t['base_fare'], ms)} + Conv {money(t['convenience_fee'], ms)}")
    if missing == "total":
        L.append("(fare summary not printed)")
    elif missing == "ambiguous_total":
        L.append(_line("Total Fare", money(t["total_shown_a"], ms)))
        L.append(_line("Amount Debited", money(t["total_shown_b"], ms)))
    else:
        L.append(_line(rng.choice(["Total Fare", "Total Amount", "Amount Paid"]), money(t["total"], ms)))
    return "\n".join(L)


def _booked(t: dict, rng: random.Random) -> str:
    d = date.fromisoformat(t.get("bill_date") or t["bill_date_hidden"])
    return d.fromordinal(d.toordinal() - rng.randint(3, 40)).isoformat()


RENDERERS = {"meal": render_meal, "cab": render_cab, "hotel": render_hotel, "train": render_train}


def render(truth: dict, layout: str, noise: int, rng: random.Random) -> str:
    ms = rng.choice(MONEY_STYLES)
    ds = rng.choice(DATE_STYLES)
    text = RENDERERS[truth["category"]](truth, layout, rng, ms, ds)
    return add_noise(text, noise, rng)


def write_pdf(text: str, path: str) -> None:
    from reportlab.lib.pagesizes import A5
    from reportlab.pdfgen import canvas

    # invariant=1: no timestamp / random document id, so the same seed gives byte-identical PDFs
    c = canvas.Canvas(path, pagesize=A5, invariant=1)
    c.setTitle("Synthetic bill (ClaimLens test data)")
    _, height = A5
    y = height - 36
    c.setFont("Courier", 8)
    for raw in text.split("\n"):
        line = raw.replace("\u20b9", "Rs.")  # core PDF fonts lack the rupee glyph, like many real PDFs
        c.drawString(24, y, line[:90])
        y -= 11
        if y < 30:
            c.showPage()
            c.setFont("Courier", 8)
            y = height - 36
    c.save()

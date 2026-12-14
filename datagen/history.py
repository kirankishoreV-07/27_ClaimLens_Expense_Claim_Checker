"""~50,000-row synthetic claims history (past reimbursed bills), seeded.

Random history covers 2025-01-01 .. 2026-09-30. The evaluation claims are dated Oct-Dec 2026, so the
only history rows that can interact with them are the explicit *anchors* each scenario declares
(a past duplicate, an earlier meal the same day). That keeps every label traceable.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

from datagen import world

N_RANDOM = 50_000
START, END = date(2025, 1, 1), date(2026, 9, 30)
CATS = ["meal", "cab", "hotel", "train"]
CAT_W = [45, 30, 12, 13]
AMOUNT = {"meal": (120, 780), "cab": (90, 1400), "hotel": (2200, 26000), "train": (420, 5600)}

_EXTRA_PREFIX = ["Cafe", "Hotel", "Sri", "New", "Royal", "Green", "Spice", "Urban", "Classic", "Grand"]
_EXTRA_SUFFIX = ["Bhavan", "Kitchen", "Residency", "Inn", "Corner", "Point", "Plaza", "Express", "Treats", "Stay"]


def _vendor_pool(rng: random.Random) -> dict[str, list[str]]:
    extra = sorted(
        {f"{rng.choice(_EXTRA_PREFIX)} {rng.choice(_EXTRA_SUFFIX)} {rng.randint(1, 99)}" for _ in range(300)}
    )
    return {
        "meal": world.RESTAURANTS + extra[:180],
        "cab": world.CAB_VENDORS,
        "hotel": world.HOTELS + extra[180:],
        "train": [world.TRAIN_ISSUER],
    }


def generate_history(rng: random.Random, employees: list[world.Employee], anchors: list[dict]) -> list[dict]:
    vendors = _vendor_pool(rng)
    days = (END - START).days
    rows = []
    for i in range(N_RANDOM):
        cat = rng.choices(CATS, CAT_W)[0]
        lo, hi = AMOUNT[cat]
        rows.append(
            {
                "employee_id": rng.choice(employees).employee_id,
                "expense_date": (START + timedelta(days=rng.randint(0, days))).isoformat(),
                "vendor": rng.choice(vendors[cat]),
                "bill_no": f"H{i:07d}",
                "amount": round(rng.uniform(lo, hi), 2),
                "category": cat,
            }
        )
    return rows + anchors


def write_history(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["employee_id", "expense_date", "vendor", "bill_no", "amount", "category"])
        w.writeheader()
        w.writerows(rows)

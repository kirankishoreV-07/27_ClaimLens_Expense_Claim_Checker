"""Load claim inputs (claim form + bill text) from the data folder. No labels are read here."""

from __future__ import annotations

import json
from collections.abc import Iterator

from claimlens.config import get_settings
from claimlens.extraction.text import read_bill


def load_claim_inputs(split: str) -> Iterator[tuple[dict, str]]:
    base = get_settings().data_dir / "claims" / split
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        form = json.loads((d / "claim.json").read_text(encoding="utf-8"))
        yield form, read_bill(d / form["bill_file"])

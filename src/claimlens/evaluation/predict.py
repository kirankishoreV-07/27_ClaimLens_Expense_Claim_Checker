"""Run a system over a split and write predictions/<system>_<split>.csv.

    uv run claimlens predict --split dev  --system claimlens
    uv run claimlens predict --split test --system regex

Systems:
  claimlens  LLM extraction + verification + policy engine + SQL facts (the product)
  regex      B1: regex extraction + the same engine + SQL facts (isolates what the LLM adds)
  llm_judge  B2: LLM reads the retrieved policy rules + claim and decides on its own (no rules-as-code)
  majority   B0: always the most common dev label
Each run starts from a clean live state (history stays), and claims are processed in id order.
"""

from __future__ import annotations

import csv
import logging
import time
from pathlib import Path

from claimlens import db
from claimlens import repository as repo
from claimlens.config import ROOT
from claimlens.extraction.repository_free import load_claim_inputs

log = logging.getLogger(__name__)
PRED_DIR = ROOT / "predictions"
FIELDS = ["claim_id", "decision", "rule", "route", "reason"]


def predict(split: str, system: str, limit: int | None = None) -> Path:
    from claimlens.service import process_claim

    with db.connection() as conn:
        repo.reset_live(conn)
    rows = []
    t0 = time.perf_counter()
    inputs = list(load_claim_inputs(split))[:limit]
    if system == "llm_judge":
        from claimlens.evaluation.baselines import llm_judge

        for form, text in inputs:
            rows.append(llm_judge(form, text))
    elif system == "majority":
        from claimlens.evaluation.baselines import majority

        rows = [majority(form) for form, _ in inputs]
    else:
        mode = "llm" if system == "claimlens" else "regex"
        for i, (form, text) in enumerate(inputs, 1):
            r = process_claim(form, text, mode=mode)
            rows.append(
                {
                    "claim_id": r["claim_id"],
                    "decision": r["decision"],
                    "rule": r["rule_id"],
                    "route": r["route"],
                    "reason": r["reason"],
                }
            )
            if i % 10 == 0:
                log.info("%s/%s: %d/%d claims", system, split, i, len(inputs))
    PRED_DIR.mkdir(exist_ok=True)
    out = PRED_DIR / f"{system}_{split}.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    log.info("wrote %s (%d claims, %.1fs)", out.relative_to(ROOT), len(rows), time.perf_counter() - t0)
    return out

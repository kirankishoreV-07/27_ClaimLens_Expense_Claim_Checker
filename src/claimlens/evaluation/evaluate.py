"""Score predictions against labels. Pure file comparison: judges can re-run it without a database or LLM.

    uv run claimlens evaluate --split dev
    uv run claimlens evaluate --split test       # only after the final system is frozen

Metrics
  decision accuracy (official)   decision matches the label
  decision+rule accuracy         decision AND cited rule match
  false approvals                approved, but the label is reject / needs_more_info (the costliest error)
  auto rate / auto accuracy      share decided without a human, and accuracy on exactly those claims
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from claimlens.config import ROOT, get_settings

SYSTEMS = ["majority", "regex", "llm_judge", "claimlens"]
DECISIONS = ["approve", "reject", "needs_more_info"]


def _read(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8") as fh:
        return {r["claim_id"]: r for r in csv.DictReader(fh)}


def labels(split: str) -> dict[str, dict]:
    folder = "labels" if split == "dev" else "sealed"
    return _read(get_settings().data_dir / folder / f"{split}_labels.csv")


def score(preds: dict[str, dict], gold: dict[str, dict]) -> dict:
    n = len(gold)
    missing = [c for c in gold if c not in preds]
    dec = sum(preds.get(c, {}).get("decision") == g["decision"] for c, g in gold.items())
    both = sum(
        preds.get(c, {}).get("decision") == g["decision"] and preds.get(c, {}).get("rule") == g["rule"]
        for c, g in gold.items()
    )
    false_appr = sum(
        preds.get(c, {}).get("decision") == "approve" and g["decision"] != "approve" for c, g in gold.items()
    )
    auto = [c for c in gold if preds.get(c, {}).get("route", "auto") == "auto"]
    auto_ok = sum(preds[c]["decision"] == gold[c]["decision"] for c in auto)
    confusion = Counter((g["decision"], preds.get(c, {}).get("decision", "missing")) for c, g in gold.items())
    return {
        "n": n,
        "missing": len(missing),
        "decision_accuracy": dec / n,
        "decision_rule_accuracy": both / n,
        "false_approvals": false_appr,
        "auto_rate": len(auto) / n,
        "auto_accuracy": (auto_ok / len(auto)) if auto else None,
        "confusion": {f"{a}->{b}": v for (a, b), v in sorted(confusion.items())},
    }


def evaluate(split: str) -> dict:
    gold = labels(split)
    results = {}
    for system in SYSTEMS:
        path = ROOT / "predictions" / f"{system}_{split}.csv"
        if path.exists():
            results[system] = score(_read(path), gold)
    lines = [
        f"## Results on {split} ({len(gold)} claims)",
        "",
        "| System | Decision acc. | Decision+rule acc. | False approvals | Auto-decided | Acc. on auto |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for system, r in results.items():
        auto_acc = f"{r['auto_accuracy']:.1%}" if r["auto_accuracy"] is not None else "-"
        lines.append(
            f"| {system} | {r['decision_accuracy']:.1%} | {r['decision_rule_accuracy']:.1%} | "
            f"{r['false_approvals']} | {r['auto_rate']:.0%} | {auto_acc} |"
        )
    print("\n".join(lines))
    out = ROOT / "predictions" / f"metrics_{split}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return results

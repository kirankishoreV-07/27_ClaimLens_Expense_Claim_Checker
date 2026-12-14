"""Generate the ClaimLens dataset: claims (bill + form), labels, sealed test set, 50k history.

    uv run python -m datagen.generate            # writes data/ (deterministic for a given seed)

Outputs
  data/claims/{dev,test}/<claim_id>/claim.json + bill.txt|bill.pdf   <- what the product sees
  data/labels/dev_labels.csv, dev_truth.jsonl                          <- dev labels (for tuning)
  data/sealed/test_labels.csv, test_truth.jsonl, SEAL.json             <- sealed, never used to tune
  data/generated/history/claims_history.csv                            <- 50k+ rows, committed (4 MB) so setup needs no generator run
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
from pathlib import Path

from datagen import history, oracle, render, world
from datagen.scenarios import SCENARIOS, ClaimSpec
from datagen.split import SPLIT_SEED, assign_splits

SEED = 20261215
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
MAX_RETRIES = 200


def _bill_key(t: dict) -> tuple | None:
    if not (t.get("vendor") and t.get("bill_no") and t.get("bill_date") and t.get("total") is not None):
        return None
    return (t["vendor"].lower(), t["bill_no"], t["bill_date"], round(float(t["total"]), 2))


def _conflicts(spec: ClaimSpec, accepted: list[ClaimSpec]) -> bool:
    """Keep evaluation claims independent of each other (order-free evaluation)."""
    t = spec.truth
    for other in accepted:
        o = other.truth
        if t.get("bill_no") and t.get("bill_no") == o.get("bill_no"):
            return True
        same_emp = spec.form["employee_id"] == other.form["employee_id"]
        if (
            same_emp
            and t["category"] == "meal"
            and o["category"] == "meal"
            and t.get("bill_date") == o.get("bill_date")
        ):
            return True
        # an anchor of one scenario must not touch another claim's employee-day
        for h in other.history_rows:
            if h["employee_id"] == spec.form["employee_id"] and h["expense_date"] == t.get("bill_date"):
                return True
        for h in spec.history_rows:
            if h["employee_id"] == other.form["employee_id"] and h["expense_date"] == o.get("bill_date"):
                return True
    return False


def build_specs(rng: random.Random, employees: list[world.Employee], params: dict) -> list[ClaimSpec]:
    accepted: list[ClaimSpec] = []
    stats: dict[str, int] = {}
    for builder, n in SCENARIOS.items():
        for _ in range(n):
            for attempt in range(MAX_RETRIES):
                spec = builder(rng, employees)
                anchors = [h for s in accepted for h in s.history_rows] + spec.history_rows
                got = oracle.label(spec.form, spec.truth, anchors, params)
                if got == (spec.expected_decision, spec.expected_rule) and not _conflicts(spec, accepted):
                    accepted.append(spec)
                    stats[spec.scenario] = stats.get(spec.scenario, 0) + attempt
                    break
            else:
                raise RuntimeError(f"scenario {builder.__name__} could not satisfy its label in {MAX_RETRIES} tries")
    # final whole-dataset check: every label re-derived with ALL anchors present
    all_anchors = [h for s in accepted for h in s.history_rows]
    for s in accepted:
        assert oracle.label(s.form, s.truth, all_anchors, params) == (s.expected_decision, s.expected_rule), s.scenario
    print("retries per scenario (precondition re-draws):", {k: v for k, v in stats.items() if v})
    return accepted


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    rng = random.Random(SEED)
    params = oracle.load_params(str(ROOT / "policy" / "rules.yaml"))
    employees = world.make_employees(rng)
    specs = build_specs(rng, employees, params)

    rng.shuffle(specs)  # claim ids must not reveal the scenario
    for i, s in enumerate(specs, 1):
        s.claim_id = f"CLM-26-{i:04d}"
        s.form = {"claim_id": s.claim_id, **s.form}

    splits = assign_splits([(s.claim_id, s.scenario) for s in specs], SPLIT_SEED)

    for sub in ("claims", "labels", "sealed"):
        shutil.rmtree(DATA / sub, ignore_errors=True)
    (DATA / "labels").mkdir(parents=True)
    (DATA / "sealed").mkdir(parents=True)

    render_rng = random.Random(SEED + 1)
    rows = {"dev": [], "test": []}
    truths = {"dev": [], "test": []}
    for s in sorted(specs, key=lambda x: x.claim_id):
        split = splits[s.claim_id]
        layout = render.choose_layout(render_rng, s.truth["category"], split)
        noise = render_rng.choices([0, 1, 2], [50, 30, 20])[0]
        as_pdf = render_rng.random() < 0.3
        text = render.render(s.truth, layout, noise, render_rng)
        d = DATA / "claims" / split / s.claim_id
        d.mkdir(parents=True)
        bill_file = "bill.pdf" if as_pdf else "bill.txt"
        if as_pdf:
            render.write_pdf(text, str(d / bill_file))
        else:
            (d / bill_file).write_text(text + "\n", encoding="utf-8")
        (d / "claim.json").write_text(json.dumps({**s.form, "bill_file": bill_file}, indent=2) + "\n", encoding="utf-8")
        rows[split].append(
            {
                "claim_id": s.claim_id,
                "decision": s.expected_decision,
                "rule": s.expected_rule,
                "scenario": s.scenario,
                "layout": layout,
                "noise": noise,
                "format": bill_file[-3:],
            }
        )
        truths[split].append({"claim_id": s.claim_id, **{k: v for k, v in s.truth.items()}})

    def write_labels(path: Path, data: list[dict]) -> None:
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)

    write_labels(DATA / "labels" / "dev_labels.csv", rows["dev"])
    write_labels(DATA / "sealed" / "test_labels.csv", rows["test"])
    for split, folder in (("dev", "labels"), ("test", "sealed")):
        with (DATA / folder / f"{split}_truth.jsonl").open("w", encoding="utf-8") as fh:
            for t in truths[split]:
                fh.write(json.dumps(t, sort_keys=True) + "\n")

    anchors = [h for s in specs for h in s.history_rows]
    hist_rows = history.generate_history(random.Random(SEED + 2), employees, anchors)
    history.write_history(hist_rows, DATA / "generated" / "history" / "claims_history.csv")
    with (DATA / "generated" / "employees.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["employee_id", "name", "grade", "home_city"])
        for e in employees:
            w.writerow([e.employee_id, e.name, e.grade, e.home_city])

    seal = {
        "seed": SEED,
        "split_seed": SPLIT_SEED,
        "n_dev": len(rows["dev"]),
        "n_test": len(rows["test"]),
        "test_labels_sha256": _sha256(DATA / "sealed" / "test_labels.csv"),
        "test_truth_sha256": _sha256(DATA / "sealed" / "test_truth.jsonl"),
        "rule": "Sealed before any extraction/decision code existed. Never used for tuning.",
        "history": [
            "v1 sealed in commit 0891eb2.",
            "v2 re-sealed once, still before any extraction/decision code existed: the cab email-receipt layout "
            "omitted the vendor name (a data defect that made R1.2 labels debatable). Only layout text changed; "
            "claims, labels and the split are identical.",
        ],
    }
    (DATA / "sealed" / "SEAL.json").write_text(json.dumps(seal, indent=2) + "\n", encoding="utf-8")
    print(
        f"claims: dev={len(rows['dev'])} test={len(rows['test'])}  history rows={len(hist_rows)} "
        f"(anchors={len(anchors)})"
    )


if __name__ == "__main__":
    main()

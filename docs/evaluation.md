# Evaluation and error analysis

## Protocol

- **Metric (official):** decision accuracy: approve / reject / needs_more_info matches the label.
  We also report:
  - decision + rule accuracy;
  - false approvals (paying a claim that should not be paid, the costliest error);
  - the share decided automatically, and the accuracy on exactly those claims.
- **Labels** come from the scenario's stated intent, double-checked by an independent oracle on clean truth (`DATA.md`).
- **Dev (87)** was used for every tuning decision.
- **Test (37, sealed in the first commit)** was run **once**:
  - The run used commit `c41d145`, on the system frozen in `7d48cce`.
  - 14 of the 37 claims use bill layouts that never appear in dev.
- **Systems:**

| System | What it is |
|---|---|
| B0 `majority` | always "approve / R3.1" (the most common dev label) |
| B1 `regex` | the deterministic reader + **the same** policy engine and SQL facts; isolates what the LLM adds |
| B2 `llm_judge` | the same local LLM gets the retrieved policy rules (Postgres FTS), the claim form, the employee's reimbursed bills during the trip, and the bill, then decides on its own; isolates what rules-as-code adds |
| **ClaimLens** | LLM reader + grounding verification + policy engine + SQL facts |

The LLM is `qwen3:4b` via Ollama, run locally at temperature 0. Every answer is cached in `data/llm_cache/`, so
`uv run claimlens predict ... && uv run claimlens evaluate ...` reproduces these tables with no model.
CI re-checks this on every push.

## Results: sealed test set (37 claims)

| System | Decision acc. | Decision + rule acc. | False approvals | Auto-decided | Acc. on auto-decided |
|---|---:|---:|---:|---:|---:|
| B0 majority | 40.5% (15/37) | 10.8% | 22 | 100% | 40.5% |
| B1 regex + engine | 78.4% (29/37) | 78.4% | 0 | 97% | 77.8% |
| B2 LLM-only judge | 43.2% (16/37) | 35.1% | **20** | 100% | 43.2% |
| **ClaimLens** | **91.9% (34/37)** | **91.9%** | **1** | 84% | 90.3% |

With 37 claims, one claim is 2.7 points. ClaimLens beats the regex baseline by 5 claims and the majority
baseline by 19.

**Breakdown (decision accuracy):**

| Slice | B1 regex | ClaimLens |
|---|---:|---:|
| layouts seen in dev (23) | 17/23 | 22/23 |
| layouts **never seen** (14) | 12/14 | 12/14 |
| noise 0 / 1 / 2 | 13/14 · 13/17 · 3/6 | 13/14 · 15/17 · **6/6** |
| text / PDF bills | 14/21 · 15/16 | 20/21 · 14/16 |

**Confusion (label → prediction), ClaimLens:**
- approve→approve 14, approve→reject 1;
- reject→reject 11, reject→approve **1**;
- needs_more_info→needs_more_info 9, needs_more_info→reject 1.

**What rules-as-code adds (B2 vs ClaimLens):** the *same* local model, given the retrieved rules and the
employee's bills, decides only 43.2% correctly and approves 20 of the 22 claims it should not pay. It approved
35 of 37 claims, rejected 2, and never answered "needs more info". With the full policy in its prompt,
the small model collapses to "approve". Used only as a reader whose every value is checked, the same model reaches
91.9% with one false approval. This is the core design result: **the LLM reads; code decides.**

**What the LLM adds:** heavily OCR-damaged bills. At noise level 2, regex gets 3/6 and ClaimLens 6/6. Every
regex error is a "needs more info" on a bill whose total or date it could not read. That is safe (no false
approvals), but it is the rework the product exists to remove.

**What it costs:** in unseen layouts the LLM's flexibility cuts both ways (errors 2 and 3 below). Rules-as-code
plus verification keep this to one false approval.

## Results: dev (87 claims, used for tuning)

| System | Decision acc. | Decision + rule acc. | False approvals | Auto-decided |
|---|---:|---:|---:|---:|
| B0 majority | 39.1% | 11.5% | 53 | 100% |
| B1 regex + engine | 89.7% | 88.5% | 0 | 97% |
| B2 LLM-only judge | 41.4% | 29.9% | 46 | 100% |
| ClaimLens (frozen, `7d48cce`) | 100.0% | 100.0% | 0 | 91% |
| ClaimLens (current, post-test review flags) | 100.0% | 100.0% | 0 | 75% |

Dev reaches 100% because every dev error was studied and fixed, so dev is not an honest estimate. The test
number is the one to read.

## Extraction accuracy per field (dev, `extraction_eval.py`)

| Field | Regex reader | LLM reader + verify (first run) | LLM reader + verify (after dev fixes) |
|---|---:|---:|---:|
| vendor (normalised) | 83% | 92% | 92% |
| bill no | 100% | 100% | 100% |
| bill date | 97% | 82% | 100% |
| total | 92% | 98% | 100% |
| two different totals | 100% | 99% | 100% |
| cab start time | 84% | 92% | 96% |
| airport / railway station | 96% | 68% | 100% |
| room tariff per night | 86% | 100% | 100% |
| nights / class / PNR / GSTIN / alcohol | 90–100% | 100% | 100% |

The fixes were all general:
- **Parsers:** OCR-damaged month names and digits ("Octobcr", "l0-Nov", "2O26-11-07"); a year split by
  OCR spacing ("01/11/20 26"); spaced times ("10:0 3 PM"). These were shared, so the regex baseline got
  better too.
- **Verifier, dates:** for hotels, a date quoted from an "Arrival / Check-in" line is replaced by the check-out date (POLICY §7).
- **Verifier, totals:** a total left null but quoted is parsed from the quote; "two different totals" is decided by the deterministic count.
- **Verifier, airport / station:** decided by an OCR-tolerant keyword check that excludes "Station Rd" and metro.
- **Prompts:** none changed; the LLM cache was reused.

The remaining vendor misses are OCR letter swaps inside names ("RailConncct"). They are grounded, so they are
kept, and they don't change any dev decision. They would weaken exact duplicate matching (`limitations.md`).

## Error analysis: every ClaimLens test error

| Claim | Label | ClaimLens | Cause | Category |
|---|---|---|---|---|
| CLM-26-0023 | approve R4.1 (airport cab at 10:34) | reject R4.1 | OCR split "Airpo rt". The LLM correctly said "airport", but the dev-tuned rule "the keyword check decides airport/station" overruled it. The two readers disagreed, but that disagreement was informational, not a review flag. | verification rule too strict on an unseen noise pattern |
| CLM-26-0092 | reject R1.4 (duplicate) | **approve R6.1** (false approval) | Unseen SMS ticket layout. It prints the train number ("TRN:12163") and no bill/transaction number. The LLM read the train number as the bill number; it is printed, so it passed grounding. The duplicate key (real transaction number) never matched. **The label is also debatable:** with no bill number printed, R1.2 "needs more info" (what the regex baseline said) is defensible. We left the sealed label unchanged. | LLM picked the wrong printed identifier + a data/layout defect we found only on test |
| CLM-26-0097 | needs_more_info R1.2 (torn bill, no total) | reject R1.5 | Only "Sub Total 463.00" is printed. The LLM used the subtotal as the total, against the prompt. Grounding passed because 463.00 is printed. The regex reader correctly found no final total, but "only one reader has a value" was not flagged. | LLM misreads subtotal; verification gap |

**Shared lesson.** All three errors are cases where the two readers did *not* agree:
- the airport answer differed;
- only the LLM found a bill number;
- only the LLM found a total.

Grounding ("is the value printed?") is necessary but not enough. A printed value can still be the wrong field.

## Post-test change (made after the single test run; validated on dev only)

`verify.py` now raises a **review** flag in three cases:
- the airport/station readers disagree (`airport_readers_disagree`);
- only the LLM found a total (`total_only_llm`);
- only the LLM found a bill number (`bill_no_only_llm`).

Effect:
- **On dev:** accuracy unchanged at 100%. Auto-decided falls from 91% to 75%: the price of this safety.
- **On test (analysis only, not re-scored):** each of the 3 errors above now carries one of these flags, so none
  would have been auto-decided. The false approval would have gone to a reviewer.

The submitted `predictions/test_predictions.csv` is the **frozen** system's output, unchanged. We don't report a
post-change test accuracy, because that would be tuning on the test set.

## Threats to validity

- **Synthetic data and our own layouts.** The unseen layouts are a partial guard. Real bills are more varied.
- **Small test set.** 37 claims; differences of 1–2 claims are not meaningful.
- **Label risk.** One test label (CLM-26-0092) is debatable, as described above.
- **One model.** These are `qwen3:4b` results. A larger model would likely misread fewer fields; the
  verification layer is model-independent.

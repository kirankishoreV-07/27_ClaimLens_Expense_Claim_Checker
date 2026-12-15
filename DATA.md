# DATA.md: where the data comes from and how far to trust it

No data was provided with Track A. **Everything here is synthetic**, made by a seeded generator in
[`datagen/`](datagen/). There are no real people, companies or bills. The GSTINs are random but have
valid checksums, and the vendor names are invented. `uv run python -m datagen.generate` regenerates every file
byte for byte (seed `20261215`, split seed `41`).

## What is in `data/`

| Path | What | Rows |
|---|---|---:|
| `claims/dev/<id>/claim.json` + `bill.txt` / `bill.pdf` | dev claims: claim form + bill | 87 |
| `claims/test/<id>/…` | sealed test claims (inputs only) | 37 |
| `labels/dev_labels.csv`, `labels/dev_truth.jsonl` | dev labels + clean field-level truth | 87 |
| `sealed/test_labels.csv`, `sealed/test_truth.jsonl`, `sealed/SEAL.json` | test labels + SHA-256 seal | 37 |
| `generated/employees.csv` | 400 employees, grades E1–M2, home cities | 400 |
| `generated/history/claims_history.csv` | past reimbursed bills, loaded into `bills` | 50,014 |
| `llm_cache/` | cached LLM answers (so results reproduce without an LLM) | – |

Label distribution:

| | approve | reject | needs_more_info | text / PDF bills | noise 0 / 1 / 2 |
|---|---:|---:|---:|---|---|
| dev (87) | 34 | 31 | 22 | 61 / 26 | 46 / 23 / 18 |
| test (37) | 15 | 12 | 10 | 21 / 16 | 14 / 17 / 6 |

## How a claim is made

1. **Scenario.** One of 27 scenario builders (`datagen/scenarios.py`) states the intended outcome.
   Examples: "meal over the daily cap because of an earlier claim the same day", "cab at 14:00, not an
   airport trip", "hotel above Rs 4,000 with no approval reference", "duplicate of a history bill",
   "GSTIN with a wrong check character". Every rule in [`policy/POLICY.md`](policy/POLICY.md) has at least
   one failing scenario and one passing one, and the order of checks is exercised (for example, alcohol beats the cap).
2. **Clean truth.** The scenario produces the true bill fields: vendor, number, date, time, line
   items, taxes, total, GSTIN, tariff, class, PNR.
3. **Independent label check.** [`datagen/oracle.py`](datagen/oracle.py) applies the policy to the
   *clean truth*, reading the same thresholds from `rules.yaml`. It is a separate, much smaller
   implementation that never sees a rendered bill. **Generation fails if the oracle disagrees with the
   scenario's label**, so each label is agreed by two independent sources. The product's engine is a third
   implementation, written later, that only sees the messy bill.
4. **Rendering.** The truth is printed as a bill in one of 13 layouts (thermal receipt, A4 tax invoice,
   app receipt, email receipt, hotel folio, e-ticket, SMS ticket, …). Variation includes:
   - money styles: `Rs.`, `INR`, `₹`, `/-`, plain, Indian lakh grouping;
   - six date formats;
   - 12/24-hour times;
   - optional OCR-style noise.
   About 30% of bills are written as text-layer PDFs.
5. **History.** 50,000 past reimbursed bills, spread over 400 employees and 2025-01..2026-09. Scenarios
   that need history (a duplicate of an old bill, an earlier meal the same day) add specific **anchor**
   rows, so the cross-claim rules really depend on the database.

## How the split was done, and why it is fair

- **Stratified by scenario**, test fraction ⅓ (`datagen/split.py`), so every rule appears in both splits.
- **Unseen layouts:** the last layout of each category (`test_kot_slip`, `test_meter_slip`, `test_ledger`,
  `test_sms`) appears **only in test**. 14 of 37 test claims use them. The test set therefore measures whether
  extraction generalises to formats nobody tuned on, not memorised templates.
- **Sealed before any product code.** The test labels and truth were committed with their SHA-256
  (`SEAL.json`) in commit `0891eb2`, before any extraction or decision code existed.
  - It was re-sealed once (commit `ede2075`), still before any product code: the cab email layout omitted the vendor name.
    Only that layout's text changed; labels and split are byte-identical. `SEAL.json` records why.
- **Order-free evaluation.** Test claims don't depend on each other: history anchors don't overlap, and
  no test claim duplicates another claim. Accuracy does not depend on the order claims are processed.
- **No leakage.** The product reads only `claims/<split>/` inputs. Labels and truth are read only by the scorers
  (`evaluation/evaluate.py`, `evaluation/extraction_eval.py`, the latter on dev only). Tuning
  (prompt wording, regex patterns, verification rules) used **dev only**. The test split was scored once.

## Noise model, and what it deliberately leaves out

Level 1 adds letter confusions inside words (`rn→m`, `e→c`, `i→l`, `o→0`, `t→f`) and broken spacing. Level 2 also swaps
digits and letters inside numbers (`0→O`, `1→l`, `5→S`, `8→B`). **Identifier lines (GSTIN, PNR,
bill/invoice numbers) are never corrupted.** Corrupting them would change the *correct* answer: a mangled
GSTIN really is invalid, and a mangled bill number really is a different bill. Labels would then depend on
noise, not policy. Real OCR does corrupt identifiers. That is a known limitation, listed in
`docs/limitations.md`.

## Known biases and limits of this data

- **Text in, not images.** Bills are text or text-layer PDFs. Real expense systems mostly receive phone
  photos; a vision/OCR front-end is out of scope.
- **Layouts are hand-designed** by us. Real bills are more varied; the unseen-layout test is our guard
  against overfitting, but it is not the real world.
- **India-specific:** INR, GST, Indian Railways classes. Lakh grouping and DD/MM dates are assumed for numeric dates.
- **Clean policy boundaries.** Scenarios sit clearly inside or outside a rule (a cab at 14:00, not at 20:59),
  except where the boundary itself is tested (`tests/test_engine.py`). Real claims have more borderline cases.
- **Small test set (37).** One error moves accuracy by 2.7 points. We report counts next to percentages.
- **History is uniform random.** Real spending clusters by team, season and city; the window and range queries
  would see different selectivity on real data.

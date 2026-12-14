# Running log: places the AI agent was wrong, and how each was caught

Raw notes kept during the build; AI_USAGE.md is written from this.

1. **Non-reproducible data.** The agent's PDF writer embedded a creation timestamp and a random
   document ID, so the same seed produced different `bill.pdf` bytes on every run.
   *Caught by:* hashing every generated file across two runs (42 PDFs differed).
   *Fix:* reportlab `invariant=1`. Re-verified: identical hashes.
2. **Unrealistic synthetic data.** Cab trips went between cities ("Bandra West → Hitech City" is
   Mumbai → Hyderabad), and hotels were in the employee's home city.
   *Caught by:* reading generated bills by eye before sealing.
   *Fix:* city-specific pickup and drop spots; trips go to a destination city other than home.
3. **Ambiguous labels.** A "missing bill date" hotel bill still showed check-in and nights (so check-out
   can be inferred), and a train ticket "missing a bill number" still had a PNR.
   *Caught by:* asking, for each scenario, "would a careful human reviewer agree with this label?"
   *Fix:* those missing-field scenarios are restricted to categories where the field is truly absent.
4. **Bad refactor.** A global find-and-replace (`emp.home_city` → `_dest(rng, emp)`) also rewrote the
   helper's own body, so `_dest` called itself forever.
   *Caught by:* RecursionError on the next run. *Fix:* restored the helper body.
5. **Real brand name in synthetic data.** An alcohol item was called "Kingfisher-style Lager", which
   borrows a real brand, against the "no real companies" rule.
   *Caught by:* review. *Fix:* renamed to "Premium Lager".
6. **Data defect found in a layout audit (led to a documented re-seal).** The cab "email receipt"
   layout never printed the vendor name, only an email domain. That made "approve" labels debatable
   under R1.2 ("bill must show the vendor name").
   *Caught by:* auditing every layout against the R1.2 fields before writing extraction code.
   *Fix:* the vendor name now appears in the subject line. Re-sealed once (SEAL.json `history`),
   **before any extraction or decision code existed**. Labels and split are byte-identical; only 17
   email-receipt bills changed.

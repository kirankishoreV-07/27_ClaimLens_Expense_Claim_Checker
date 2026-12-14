# Known limitations

Stated plainly, roughly in the order we would fix them.

1. **Text bills only.** We read text and text-layer PDFs. Phone photos and scanned PDFs need an OCR or
   vision step in front of extraction. Berghaus et al. (arXiv 2509.04469) show image input can beat text
   parsing for scans. The verification layer would not change: values are still checked against the OCR text.
2. **Exact-key duplicates only.** The UNIQUE index catches the same vendor, bill number, date and amount. A
   re-typed or OCR-mangled bill number (`INV-1O23`), or the same meal claimed by two colleagues splitting it,
   gets through. Next step: a `pg_trgm` similarity search on `(vendor_norm, bill_no)` within ±3 days and
   the same amount, which routes to **review**, not reject (a near-match is evidence, not proof).
3. **Identifiers are never noised in our data** (see DATA.md). Real OCR corrupts GSTINs and bill numbers,
   so our duplicate and GSTIN results are optimistic for photographed bills.
4. **Small local model.** Results use `qwen3:4b` through Ollama, because the Gemini key we had returned
   "prepayment credits depleted" (402) for every model. A stronger model should reduce review routing.
   The code supports Gemini with one setting (`LLM_PROVIDER=gemini`).
5. **Synthetic data, our own layouts.** The unseen-layout test split guards against overfitting to our
   templates, not against the variety of real Indian bills. The test set is 37 claims: one error is 2.7 points.
6. **No authentication or roles.** Anyone who can reach the API can submit or resolve. A real deployment
   needs SSO, reviewer roles, and the reviewer identity taken from the session, not a typed name.
7. **One bill per claim.** Real expense reports bundle many bills. The schema already separates `claims`
   and `bills`; the API and engine would need a loop and a per-report summary.
8. **Policy changes need a code change for new rule logic.** Thresholds are config; a new kind of check is
   a function in `engine.py` plus a test. This is deliberate (reviewable, testable), but slower than a
   rules DSL.
9. **Unindexed small tables.** `decisions(claim_id)` and `claims(status)` are sequential scans today (a few
   hundred rows). `data_model.md` lists the indexes we would add at about 1M rows.
10. **Cache-based reproducibility.** The reported LLM numbers reproduce from `data/llm_cache/`. Re-running
    the model gives the same answers only to the extent Ollama is deterministic at temperature 0 with a
    fixed seed, which held on our machine but is not guaranteed across hardware or versions.

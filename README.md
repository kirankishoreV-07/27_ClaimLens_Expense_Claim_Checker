# ClaimLens

AI-led, human-assured expense claim adjudication: ValueHealth AI/ML hackathon, **Track A (Expense Claim Checker)**.

> Work in progress. This first commit contains the policy, the seeded data generator and the **sealed test set**.
> They are committed before any extraction or decision code exists (see `data/sealed/SEAL.json` and the git history).

- Policy: [`policy/POLICY.md`](policy/POLICY.md)
- Research and design: [`docs/planning/03_RESEARCH_AND_DESIGN.md`](docs/planning/03_RESEARCH_AND_DESIGN.md)
- Regenerate the data: `uv run python -m datagen.generate`

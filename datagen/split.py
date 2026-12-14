"""Seeded, stratified dev/test split. The test set is sealed BEFORE any product code exists.

Stratified by scenario so every rule and decision type appears in both splits.
Run as part of `python -m datagen.generate`; the seed and this script are committed.
"""

from __future__ import annotations

import random
from collections import defaultdict

SPLIT_SEED = 41
TEST_FRACTION = 1 / 3


def assign_splits(
    claims: list[tuple[str, str]], seed: int = SPLIT_SEED, test_fraction: float = TEST_FRACTION
) -> dict[str, str]:
    """claims: (claim_id, scenario) pairs -> {claim_id: 'dev' | 'test'}."""
    by_scenario: dict[str, list[str]] = defaultdict(list)
    for cid, scenario in claims:
        by_scenario[scenario].append(cid)
    rng = random.Random(seed)
    out: dict[str, str] = {}
    for scenario in sorted(by_scenario):
        ids = sorted(by_scenario[scenario])
        rng.shuffle(ids)
        n_test = max(1, round(len(ids) * test_fraction))
        for i, cid in enumerate(ids):
            out[cid] = "test" if i < n_test else "dev"
    return out

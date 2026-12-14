"""GSTIN generation for synthetic vendors (data side only).

GSTIN = 2-digit state code + 10-char PAN + entity digit + 'Z' + check character.
The check character is the GSTN mod-36 checksum. The product has its own independent validator
(src/claimlens/extraction/gstin.py); the data generator does not share code with it.
"""

from __future__ import annotations

import random
import string

_ALNUM = string.digits + string.ascii_uppercase  # value of a char = its index (0-35)


def check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        product = _ALNUM.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _ALNUM[(36 - total % 36) % 36]


def random_gstin(rng: random.Random, state_code: str) -> str:
    pan = "".join(rng.choices(string.ascii_uppercase, k=3)) + rng.choice("CFHPT") + rng.choice(string.ascii_uppercase)
    pan += "".join(rng.choices(string.digits, k=4)) + rng.choice(string.ascii_uppercase)
    first14 = f"{state_code}{pan}{rng.choice('123')}Z"
    return first14 + check_char(first14)


def corrupt_gstin(rng: random.Random, gstin: str) -> str:
    """Return a GSTIN with a wrong check character (a realistic typo)."""
    wrong = [c for c in _ALNUM if c != gstin[-1]]
    return gstin[:-1] + rng.choice(wrong)

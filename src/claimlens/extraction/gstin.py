"""GSTIN validation (product side; written independently of datagen/gstin.py).

Format: 2-digit state code (01-38) + PAN (5 letters, 4 digits, 1 letter) + entity code (1-9/A-Z) +
'Z' + check character (GSTN mod-36 checksum over the first 14 characters).
"""

from __future__ import annotations

import re

_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")


def checksum_char(first14: str) -> str:
    acc = 0
    for pos, ch in enumerate(first14):
        value = _CHARSET.index(ch) * (1 if pos % 2 == 0 else 2)
        acc += value // 36 + value % 36
    return _CHARSET[(36 - acc % 36) % 36]


def is_valid_gstin(gstin: str | None) -> bool:
    if not gstin:
        return False
    g = gstin.strip().upper()
    if not GSTIN_RE.fullmatch(g):
        return False
    if not 1 <= int(g[:2]) <= 38:
        return False
    return checksum_char(g[:14]) == g[14]


def find_gstins(text: str) -> list[str]:
    return GSTIN_RE.findall(text.upper())

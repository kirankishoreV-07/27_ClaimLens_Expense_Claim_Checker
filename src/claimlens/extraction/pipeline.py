"""Extraction entry point: regex reading + (optionally) LLM reading -> verified Extraction."""

from __future__ import annotations

import logging

from claimlens.extraction import regex_parser
from claimlens.extraction.gstin import is_valid_gstin
from claimlens.extraction.llm import LLMError, llm_extract
from claimlens.extraction.schema import Extraction
from claimlens.extraction.verify import coerce_llm, verify

log = logging.getLogger(__name__)


def extract_bill(text: str, mode: str = "llm") -> Extraction:
    """mode='regex': deterministic only (baseline B1). mode='llm': LLM + verification (ClaimLens)."""
    rx = regex_parser.extract(text)
    if mode == "regex":
        return Extraction(fields=rx, gstin_valid=is_valid_gstin(rx.gstin), source="regex")
    try:
        raw, name = llm_extract(text)
    except LLMError as exc:
        log.warning("LLM unavailable, falling back to regex reading: %s", exc)
        return Extraction(
            fields=rx, gstin_valid=is_valid_gstin(rx.gstin), flags=["llm_unavailable"], source="regex(fallback)"
        )
    llm_fields, quotes, parse_flags = coerce_llm(raw)
    ex = verify(llm_fields, quotes, rx, text, source=f"llm:{name}")
    ex.flags = parse_flags + ex.flags
    return ex

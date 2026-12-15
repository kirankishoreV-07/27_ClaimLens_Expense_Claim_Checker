"""LLM extraction: one prompt + JSON schema, pluggable providers, and a content-addressed cache.

Providers: Gemini (google-genai), Ollama (local), Fake (tests). The cache (data/llm_cache/) is keyed by
sha256(provider model + prompt version + bill text) and committed, so predictions can be re-run
without an API key.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Protocol

import httpx

from claimlens.config import get_settings

log = logging.getLogger(__name__)
PROMPT_VERSION = "v1"

SYSTEM_PROMPT = """You extract fields from ONE expense bill so an Indian company can check it against its
reimbursement policy. The text may come from OCR: inside numbers, letters can replace digits
(O->0, l->1, S->5, B->8); repair them in the values you return. Return JSON only.

Field rules:
- category: meal (restaurant/food), cab (taxi/ride), hotel (room stay) or train (rail ticket).
- vendor: name of the business that issued the bill (restaurant, cab company, hotel, ticket issuer).
  Never a person, never an e-mail address.
- bill_no: the bill / invoice / receipt / folio / ride / trip / transaction number exactly as printed.
  Not the PNR, not the GSTIN, not a table number. null if none is printed.
- bill_date (YYYY-MM-DD): the bill date. Hotel: check-out / departure date. Train: date of journey,
  never the booking date. Numeric dates are day/month/year. null if no such date is printed.
- start_time (HH:MM, 24-hour): only for cabs, the pickup / ride start time. null otherwise or if absent.
- total: the final amount payable including taxes (Grand Total, Net Amount, Amount payable/charged,
  Total fare). Never the subtotal, a tax line, a fare component or a suggested tip. If the bill prints
  two DIFFERENT final totals, set conflicting_totals=true and total=null. If the final total is cut
  off or missing, total=null.
- gstin: the 15-character GSTIN if printed (copy exactly), else null.
- alcohol_items: names of alcoholic drink lines (beer, lager, wine, whisky, rum, vodka, cocktails ...); [] if none.
- airport_or_station: true only if a cab's pickup or drop is an airport or a railway station
  (metro stations, bus stands and roads named "Station Rd" do NOT count).
- room_tariff_per_night: hotel room rate per night excluding taxes; nights: number of nights.
- travel_class: train class code, one of SL, 3E, 3A, 2A, CC, 1A, EC. pnr: the 10-digit PNR, or null.
- vendor_quote, bill_no_quote, bill_date_quote, total_quote, start_time_quote: copy the exact span of
  bill text you read each value from (null when the value is null)."""

_STR = {"type": ["string", "null"]}
_NUM = {"type": ["number", "null"]}
SCHEMA: dict = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": ["meal", "cab", "hotel", "train"]},
        "vendor": _STR,
        "vendor_quote": _STR,
        "bill_no": _STR,
        "bill_no_quote": _STR,
        "bill_date": _STR,
        "bill_date_quote": _STR,
        "start_time": _STR,
        "start_time_quote": _STR,
        "total": _NUM,
        "total_quote": _STR,
        "conflicting_totals": {"type": "boolean"},
        "gstin": _STR,
        "alcohol_items": {"type": "array", "items": {"type": "string"}},
        "airport_or_station": {"type": "boolean"},
        "room_tariff_per_night": _NUM,
        "nights": {"type": ["integer", "null"]},
        "travel_class": _STR,
        "pnr": _STR,
    },
    "required": [
        "category",
        "vendor",
        "vendor_quote",
        "bill_no",
        "bill_no_quote",
        "bill_date",
        "bill_date_quote",
        "start_time",
        "start_time_quote",
        "total",
        "total_quote",
        "conflicting_totals",
        "gstin",
        "alcohol_items",
        "airport_or_station",
        "room_tariff_per_night",
        "nights",
        "travel_class",
        "pnr",
    ],
}


class LLMError(RuntimeError):
    pass


class Provider(Protocol):
    name: str

    def extract_json(self, system: str, user: str, schema: dict) -> dict: ...


class OllamaProvider:
    def __init__(self, url: str, model: str, timeout: float):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout
        self.name = f"ollama/{model}"

    def extract_json(self, system: str, user: str, schema: dict) -> dict:
        body = {
            "model": self.model,
            "stream": False,
            "think": False,
            "format": schema,
            "options": {"temperature": 0, "seed": 7, "num_ctx": 4096, "num_predict": 600},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
            r.raise_for_status()
            return json.loads(r.json()["message"]["content"])
        except (httpx.HTTPError, KeyError, json.JSONDecodeError) as exc:
            raise LLMError(f"{self.name}: {exc}") from exc


class GeminiProvider:
    def __init__(self, api_key: str, model: str):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.name = f"gemini/{model}"

    def extract_json(self, system: str, user: str, schema: dict) -> dict:
        from google.genai import errors, types

        cfg = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            seed=7,
            response_mime_type="application/json",
            response_json_schema=schema,
        )
        for attempt in range(4):
            try:
                resp = self.client.models.generate_content(model=self.model, contents=user, config=cfg)
                return json.loads(resp.text)
            except errors.APIError as exc:
                if getattr(exc, "code", None) in (429, 500, 503) and attempt < 3:
                    time.sleep(2**attempt * 5)  # free-tier rate limits
                    continue
                raise LLMError(f"{self.name}: {exc}") from exc
            except (json.JSONDecodeError, TypeError) as exc:
                raise LLMError(f"{self.name}: bad JSON: {exc}") from exc
        raise LLMError(f"{self.name}: retries exhausted")


class FakeProvider:
    """Deterministic provider for tests: returns canned answers keyed by a substring of the bill."""

    name = "fake/test"

    def __init__(self, answers: dict[str, dict]):
        self.answers = answers

    def extract_json(self, system: str, user: str, schema: dict) -> dict:
        for key, ans in self.answers.items():
            if key in user:
                return ans
        raise LLMError("fake: no canned answer")


_provider: Provider | None = None


def get_provider() -> Provider | None:
    """Configured provider, or None when LLM_PROVIDER=none."""
    global _provider
    if _provider is not None:
        return _provider
    s = get_settings()
    if s.llm_provider == "gemini":
        if not s.gemini_api_key:
            raise LLMError("LLM_PROVIDER=gemini but GEMINI_API_KEY is not set")
        _provider = GeminiProvider(s.gemini_api_key.get_secret_value(), s.gemini_model)
    elif s.llm_provider == "ollama":
        _provider = OllamaProvider(s.ollama_url, s.ollama_model, s.llm_timeout_s)
    else:
        return None
    return _provider


def set_provider(p: Provider | None) -> None:
    global _provider
    _provider = p


def _cache_path(provider: Provider, payload: str) -> Path:
    key = hashlib.sha256(f"{provider.name}|{payload}".encode()).hexdigest()
    return get_settings().data_dir / "llm_cache" / f"{key[:2]}" / f"{key}.json"


def call_json(
    system: str, user: str, schema: dict, cache_payload: str, provider: Provider | None = None, use_cache: bool = True
) -> tuple[dict, str]:
    """Cached structured LLM call. cache_payload must change whenever the prompt changes (it embeds the
    prompt version). Returns (JSON dict, provider name). Raises LLMError on failure."""
    provider = provider or get_provider()
    if provider is None:
        raise LLMError("no LLM provider configured")
    tag = cache_payload.split("|", 1)[0]
    path = _cache_path(provider, cache_payload)
    if use_cache and path.exists():
        return json.loads(path.read_text(encoding="utf-8")), provider.name
    t0 = time.perf_counter()
    try:
        out = provider.extract_json(system, user, schema)
    except LLMError as exc:  # one repair retry, then the caller falls back / routes to review
        log.warning("llm %s %s failed once (%s); retrying", provider.name, tag, exc)
        out = provider.extract_json(system, user + "\n\nReturn ONLY valid JSON matching the schema.", schema)
    log.info("llm %s %s in %.1fs", provider.name, tag, time.perf_counter() - t0)
    if use_cache and not provider.name.startswith("fake"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return out, provider.name


def llm_extract(text: str, provider: Provider | None = None, use_cache: bool = True) -> tuple[dict, str]:
    """Extraction call. Returns (raw JSON dict, provider name). Raises LLMError on failure."""
    return call_json(SYSTEM_PROMPT, f"BILL TEXT:\n{text}", SCHEMA, f"{PROMPT_VERSION}|{text}", provider, use_cache)

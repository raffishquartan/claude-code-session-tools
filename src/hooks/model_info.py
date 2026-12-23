"""Model id -> context window size, cache-read and cache-write prices, display name.

Consumed by context_window_warning to name the model, to estimate a per-turn cost
with a warm cache (cache reads) and with a cold one (the whole context written
back to the cache), and for the window only as a fallback: the hook prefers the
window Claude Code reports in its hook input and uses `context_window` here only
when that is missing or implausible.

Context windows as of 2026-12-23: every listed model has 1,000,000 tokens (the default, not
a beta long-context mode) except Haiku 4.5, which has 200,000.
Prices are each model's published first-party cache-read ("cache hits and
refreshes") and cache-write (5-minute and 1-hour) rates per million tokens, from
https://platform.claude.com/docs/en/about-claude/pricing (checked 2026-12-23).
They are not a fixed fraction of the input price: the Fable and Mythos 5.1 and 5.2 models read at
0.025x, Opus and Sonnet 5.5 and 5.6 at 0.05x, every other model here at 0.1x. Haiku 5.5 is priced
by prompt length; the prices here are those over 100,000 tokens, which a warning is always past.

Re-check this table whenever a new model ships. A model not matched by any
case (`is_known` is False) falls through to the default window and prices
(200000 tokens / $0.50 per MTok read / $6.25 and $10.00 per MTok write) - deliberately the same window as every
pre-Claude-5 model, so an unknown model degrades to conservative,
already-correct-for-most-history behaviour rather than going quiet or firing
too early. Those defaults are assumptions, and the warning says so; only
`display_name` has no default (it raises KeyError for an unknown id).

Deliberately not `claude_code_usage.pricing`: that module imports pandas, too
heavy for a hook that runs on every Stop event. tests/test_pricing.py asserts
that every cache-read and cache-write price here matches that module's table.
"""
from __future__ import annotations

import re

_WINDOW_1M = {
    "claude-fable-5", "claude-mythos-5",
    "claude-opus-5", "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6",
    "claude-sonnet-5", "claude-sonnet-4-6",
    "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-1", "claude-mythos-5-1",
    "claude-sonnet-5-6", "claude-opus-5-6", "claude-fable-5-2", "claude-mythos-5-2", "claude-haiku-5-5",
}
_CACHE_READ_PRICE = {
    "claude-fable-5-1": 0.25, "claude-mythos-5-1": 0.25, "claude-fable-5": 1.00, "claude-mythos-5": 1.00,
    "claude-opus-5-5": 0.20,
    "claude-opus-5": 0.50, "claude-opus-4-8": 0.50, "claude-opus-4-7": 0.50, "claude-opus-4-6": 0.50,
    "claude-sonnet-5-5": 0.10, "claude-sonnet-5": 0.20, "claude-sonnet-4-6": 0.30,
    "claude-haiku-4-5": 0.10,
    "claude-sonnet-5-6": 0.10, "claude-opus-5-6": 0.20, "claude-fable-5-2": 0.20, "claude-mythos-5-2": 0.20,
    "claude-haiku-5-5": 0.05,
}
# (5-minute write, 1-hour write) per MTok.
_CACHE_WRITE_PRICE = {
    "claude-fable-5-1": (12.50, 20.00), "claude-mythos-5-1": (12.50, 20.00),
    "claude-fable-5": (12.50, 20.00), "claude-mythos-5": (12.50, 20.00),
    "claude-opus-5-5": (5.00, 8.00),
    "claude-opus-5": (6.25, 10.00), "claude-opus-4-8": (6.25, 10.00),
    "claude-opus-4-7": (6.25, 10.00), "claude-opus-4-6": (6.25, 10.00),
    "claude-sonnet-5-5": (2.50, 4.00), "claude-sonnet-5": (2.50, 4.00),
    "claude-sonnet-4-6": (3.75, 6.00),
    "claude-haiku-4-5": (1.25, 2.00),
    "claude-sonnet-5-6": (2.50, 4.00), "claude-opus-5-6": (5.00, 8.00),
    "claude-fable-5-2": (10.00, 16.00), "claude-mythos-5-2": (10.00, 16.00),
    "claude-haiku-5-5": (0.625, 1.00),
}
_NAME = {
    "claude-fable-5": "Fable 5", "claude-mythos-5": "Mythos 5",
    "claude-opus-5": "Opus 5", "claude-opus-4-8": "Opus 4.8",
    "claude-opus-4-7": "Opus 4.7", "claude-opus-4-6": "Opus 4.6",
    "claude-sonnet-5": "Sonnet 5", "claude-sonnet-4-6": "Sonnet 4.6",
    "claude-sonnet-5-5": "Sonnet 5.5", "claude-opus-5-5": "Opus 5.5",
    "claude-fable-5-1": "Fable 5.1", "claude-mythos-5-1": "Mythos 5.1",
    "claude-haiku-4-5": "Haiku 4.5",
    "claude-sonnet-5-6": "Sonnet 5.6", "claude-opus-5-6": "Opus 5.6",
    "claude-fable-5-2": "Fable 5.2", "claude-mythos-5-2": "Mythos 5.2", "claude-haiku-5-5": "Haiku 5.5",
}
_DEFAULT_WINDOW = 200_000
_DEFAULT_CACHE_READ_PRICE = 0.50
_DEFAULT_CACHE_WRITE_PRICE = (6.25, 10.00)


_DATED_SNAPSHOT = re.compile(r"(.+)-\d{8}")


def _canonical(model_id: str) -> str:
    """A dated snapshot id (`<id>-YYYYMMDD`) resolves to its undated row. Applied once, and
    only for an exactly-eight-digit suffix: any other suffix (or a snapshot of an unknown id)
    stays unknown. `[1m]`/`-latest` are not handled - transcripts' `message.model` never
    carries them."""
    match = _DATED_SNAPSHOT.fullmatch(model_id)
    return match.group(1) if match else model_id


def context_window(model_id: str) -> int:
    return 1_000_000 if _canonical(model_id) in _WINDOW_1M else _DEFAULT_WINDOW


def cache_read_price_per_mtok(model_id: str) -> float:
    return _CACHE_READ_PRICE.get(_canonical(model_id), _DEFAULT_CACHE_READ_PRICE)


def cache_write_price_per_mtok(model_id: str, ttl: str) -> float:
    """Price of writing a prompt to the cache for `ttl` ("5m" or "1h")."""
    five_minute, one_hour = _CACHE_WRITE_PRICE.get(_canonical(model_id), _DEFAULT_CACHE_WRITE_PRICE)
    return one_hour if ttl == "1h" else five_minute


def is_known(model_id: str) -> bool:
    return _canonical(model_id) in _NAME


def display_name(model_id: str) -> str:
    """Raises KeyError for an unknown id: callers check `is_known` first."""
    return _NAME[_canonical(model_id)]

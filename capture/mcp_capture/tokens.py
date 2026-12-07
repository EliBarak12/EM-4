"""Token estimate of what a tool result adds to the model's context.

Exact counts depend on the client's model tokenizer, which the server can't see. We use o200k_base (tiktoken) as a
stable, model-agnostic estimate and record which tokenizer produced it; falls back to chars/4.
"""

from __future__ import annotations

from functools import lru_cache

TOKENIZER = "chars/4"
try:
    import tiktoken

    _enc = tiktoken.get_encoding("o200k_base")
    TOKENIZER = "o200k_base"
except Exception:  # offline or not installed
    _enc = None


@lru_cache(maxsize=4096)
def _count(text: str) -> int:
    if _enc is not None:
        return len(_enc.encode(text, disallowed_special=()))
    return (len(text) + 3) // 4


def count_tokens(text: str | None) -> int:
    if not text:
        return 0
    if len(text) > 400_000:  # bound CPU on huge payloads: extrapolate from a prefix
        return int(_count(text[:100_000]) * len(text) / 100_000)
    return _count(text)

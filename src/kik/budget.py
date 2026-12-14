"""ميزانية التوكنز: قص السياق بعدد توكنز حقيقي، مش بعدد حروف.

من غير `tiktoken` (اختياري، MIT) بنرجع لتقدير 4 حروف = توكن. النتيجة إن
السياق مايتعداش الحد بدل ما الطلب يترفض من الموديل.
"""
from __future__ import annotations

from typing import Iterable

DEFAULT_LIMIT = 6000
CHARS_PER_TOKEN = 4

_ENCODER = None


def _encoder():
    global _ENCODER
    if _ENCODER is None:
        try:
            import tiktoken

            _ENCODER = tiktoken.get_encoding("cl100k_base")
        except Exception:  # noqa: BLE001
            _ENCODER = False
    return _ENCODER


def count_tokens(text: str) -> int:
    body = text or ""
    encoder = _encoder()
    if encoder:
        try:
            return len(encoder.encode(body))
        except Exception:  # noqa: BLE001
            pass
    return max(1, len(body) // CHARS_PER_TOKEN) if body else 0


def fits(text: str, limit: int = DEFAULT_LIMIT) -> bool:
    return count_tokens(text) <= limit


def trim(text: str, limit: int = DEFAULT_LIMIT) -> str:
    """بيقصر النص من الآخر (الأقدم) لحد ما يدخل في الحد."""
    body = text or ""
    if fits(body, limit):
        return body
    encoder = _encoder()
    if encoder:
        try:
            tokens = encoder.encode(body)
            kept = tokens[-limit:] if limit > 0 else []
            return encoder.decode(kept)
        except Exception:  # noqa: BLE001
            pass
    keep_chars = max(0, limit * CHARS_PER_TOKEN)
    return body[-keep_chars:]


def trim_lines(lines: Iterable[str], limit: int = DEFAULT_LIMIT) -> list[str]:
    """بيرجع أقدم سطور بتدخل في الحد، من الآخر."""
    kept: list[str] = []
    total = 0
    for line in reversed(list(lines)):
        cost = count_tokens(line)
        if total + cost > limit and kept:
            break
        kept.append(line)
        total += cost
    return list(reversed(kept))


def backend() -> str:
    return "tiktoken" if _encoder() else "estimate"

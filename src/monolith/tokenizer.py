"""Per-file and total token estimation using tiktoken with offline fallback."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import tiktoken

from monolith.scanner import ScannedFile

DEFAULT_ENCODING = "o200k_base"
FALLBACK_LABEL = "chars/4 fallback"


@dataclass(frozen=True)
class FileTokenCount:
    """Token count for a single bundled file."""

    relative_path: str
    tokens: int


@dataclass(frozen=True)
class TokenReport:
    """Aggregate token summary for a monolith run."""

    total_tokens: int
    file_tokens: list[FileTokenCount]
    encoding_name: str
    is_fallback: bool

    def top_files(self, limit: int = 5) -> list[FileTokenCount]:
        """Return the top `limit` largest files sorted by token count descending."""
        return self.file_tokens[:limit]


def estimate_tokens_fallback(text: str) -> int:
    """Offline heuristic token estimator: `len(text) // 4`."""
    return len(text) // 4


@lru_cache(maxsize=4)
def _load_encoding(encoding_name: str) -> Any | None:
    """Load and cache a tiktoken encoding, returning None if unavailable (e.g. offline)."""
    try:
        return tiktoken.get_encoding(encoding_name)
    except Exception:
        return None


def reset_encoding_cache() -> None:
    """Clear the cached tiktoken encoding lookup (useful in tests)."""
    _load_encoding.cache_clear()


def count_tokens(text: str, *, encoding_name: str = DEFAULT_ENCODING) -> int:
    """Count tokens using `tiktoken` (`o200k_base`), falling back to `len(text) // 4`."""
    if not text:
        return 0
    encoding = _load_encoding(encoding_name)
    if encoding is None:
        return estimate_tokens_fallback(text)
    try:
        return len(encoding.encode(text, disallowed_special=()))
    except Exception:
        return estimate_tokens_fallback(text)


def analyze_tokens(
    bundled_text: str,
    files: Sequence[ScannedFile],
    *,
    encoding_name: str = DEFAULT_ENCODING,
    count_files: bool = True,
) -> TokenReport:
    """Compute total tokens for the bundled output and per-file token rankings."""
    encoding = _load_encoding(encoding_name)
    is_fallback = encoding is None
    active_label = FALLBACK_LABEL if is_fallback else encoding_name

    def _count(text: str) -> int:
        if not text:
            return 0
        if encoding is None:
            return estimate_tokens_fallback(text)
        try:
            return len(encoding.encode(text, disallowed_special=()))
        except Exception:
            return estimate_tokens_fallback(text)

    total_tokens = _count(bundled_text)

    file_tokens: list[FileTokenCount] = []
    if count_files:
        file_tokens = [
            FileTokenCount(relative_path=f.relative_path, tokens=_count(f.content))
            for f in files
        ]
        file_tokens.sort(key=lambda item: (-item.tokens, item.relative_path))

    return TokenReport(
        total_tokens=total_tokens,
        file_tokens=file_tokens,
        encoding_name=active_label,
        is_fallback=is_fallback,
    )

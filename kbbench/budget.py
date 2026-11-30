"""Shared evidence cap. Every arm's search and list output goes through this.

The cap is part of the independent-variable control: the same limit and the
same character budget, applied in rank order. A unit that does not fit is
truncated. A later, shorter unit is not substituted for it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Evidence:
    id: str
    title: str
    text: str
    score: float | None = None
    truncated_chars: int = 0
    truncated_tokens: int = 0


def cap_evidence(
    units: list[Evidence],
    *,
    limit: int,
    budget_chars: int | None = None,
    budget_tokens: int | None = None,
    token_counter=None,
) -> tuple[list[Evidence], int]:
    """Return units in the given order, plus the total units cut off.

    Set ``budget_chars`` or ``budget_tokens``, not both. A unit that does not
    fit is truncated. A later, shorter unit is not substituted for it.
    """
    if limit < 1:
        raise ValueError("limit must be >= 1")
    if (budget_chars is None) == (budget_tokens is None):
        raise ValueError("set exactly one of budget_chars or budget_tokens")
    if budget_tokens is not None and token_counter is None:
        raise ValueError("budget_tokens requires token_counter")
    if budget_chars is not None:
        if budget_chars < 1:
            raise ValueError("budget_chars must be >= 1")
        budget = budget_chars

        def measure(text: str) -> int:
            return len(text)

        def cut_text(text: str, remaining: int) -> str:
            return text[:remaining]

        token_mode = False
    else:
        if budget_tokens < 1:
            raise ValueError("budget_tokens must be >= 1")
        budget = budget_tokens
        measure = token_counter.count
        cut_text = token_counter.truncate
        token_mode = True
    chosen: list[Evidence] = []
    cut = 0
    remaining = budget
    for unit in units[:limit]:
        if remaining <= 0:
            break
        size = measure(unit.text)
        if size <= remaining:
            chosen.append(unit)
            remaining -= size
            continue
        piece = cut_text(unit.text, remaining)
        kept = measure(piece)
        removed = size - kept
        cut += removed
        chosen.append(
            Evidence(
                id=unit.id,
                title=unit.title,
                text=piece,
                score=unit.score,
                truncated_chars=0 if token_mode else unit.truncated_chars + removed,
                truncated_tokens=unit.truncated_tokens + removed if token_mode else unit.truncated_tokens,
            )
        )
        break
    return chosen, cut

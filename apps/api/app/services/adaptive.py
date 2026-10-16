"""Adaptive difficulty policy.

Moves a learner between CEFR-aligned levels based on recorded performance. Pure
functions so the policy is easy to unit-test and tune.
"""

from __future__ import annotations

from app.core.config import settings

LEVELS = ["Beginner", "Intermediate", "Advanced"]


def level_index(level: str) -> int:
    try:
        return LEVELS.index(level)
    except ValueError:
        return 0


def evaluate_level_change(
    *,
    current_level: str,
    total_attempts: int,
    accuracy: int,
    min_attempts: int | None = None,
    promote_at: int | None = None,
    demote_at: int | None = None,
) -> tuple[str, bool]:
    """Return ``(new_level, changed)``.

    Promotion requires sustained accuracy above ``promote_at``; demotion only
    triggers on clearly poor performance. Never moves more than one level at a
    time, and never below the lowest or above the highest level.
    """
    min_attempts = settings.level_min_attempts if min_attempts is None else min_attempts
    promote_at = settings.level_promote_accuracy if promote_at is None else promote_at
    demote_at = settings.level_demote_accuracy if demote_at is None else demote_at

    index = level_index(current_level)
    if total_attempts < min_attempts:
        return current_level, False

    if accuracy >= promote_at and index < len(LEVELS) - 1:
        return LEVELS[index + 1], True
    if accuracy <= demote_at and index > 0:
        return LEVELS[index - 1], True
    return current_level, False

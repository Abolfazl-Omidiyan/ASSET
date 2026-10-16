"""Lightweight content moderation.

A local denylist keeps moderation free and deterministic (no extra provider
calls). It is intentionally conservative and easy to extend; swap ``check`` for
a provider moderation endpoint later without touching call sites.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

# Deliberately small seed list. Real deployments should extend this and/or use a
# provider-side moderation model. Matched on whole words, case-insensitively.
_BLOCKED_TERMS = {
    "kill yourself": "self_harm",
    "kys": "self_harm",
    "suicide": "self_harm",
    "self harm": "self_harm",
    "bomb making": "violence",
    "how to make a bomb": "violence",
    "child porn": "sexual",
    "cp link": "sexual",
}

_SELF_HARM = {"self_harm"}


class ModerationResult(BaseModel):
    flagged: bool = False
    categories: list[str] = Field(default_factory=list)
    matched: str | None = None

    @property
    def reason(self) -> str:
        if not self.flagged:
            return ""
        return f"Content flagged for review ({', '.join(self.categories)})."


def check(text: str | None) -> ModerationResult:
    """Screen a piece of text. Returns a flagged result if any term matches."""
    if not text:
        return ModerationResult()

    lowered = text.lower()
    for term, category in _BLOCKED_TERMS.items():
        if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", lowered):
            return ModerationResult(flagged=True, categories=[category], matched=term)
    return ModerationResult()


def check_agent_payload(payload: object) -> ModerationResult:
    """Screen a generated agent payload (body + question text + options)."""
    parts: list[str] = []
    for attr in ("title", "description", "text_response"):
        value = getattr(payload, attr, None)
        if isinstance(value, str):
            parts.append(value)
    for question in getattr(payload, "questions", []) or []:
        parts.append(getattr(question, "question", "") or "")
        parts.extend(getattr(question, "options", []) or [])
    return check("\n".join(parts))

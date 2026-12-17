"""Deterministic turn router for the AI Companion.

Three routes, decided with plain string/regex checks (never a model call):

- ``simple``: a pure pleasantry ("hi", "thank you", "how are you?"). It needs
  no memory retrieval, no quiz directive and no full tutor prompt.
- ``agent``: the message matched a registered skill, so the structured agent
  path (quiz/lesson-plan/game) owns it.
- ``conversational``: everything else — the normal tutor reply with relevant
  history and pedagogical memory.

The simple check is an allowlist of complete pleasantry phrases, so a short
task ("make a quiz", "explain past perfect") is never downgraded to small talk
just because it is short.
"""

from __future__ import annotations

import re

SIMPLE = "simple"
CONVERSATIONAL = "conversational"
AGENT = "agent"

_PLEASANTRY = re.compile(
    r"^(?:(?:hi|hello|hey|yo|hiya|good (?:morning|afternoon|evening|night)|"
    r"how are you(?: doing)?|how's it going|how are things|what's up|"
    r"thanks(?: so much| a lot)?|thank you(?: so much| very much)?|thx|appreciate it|"
    r"ok(?:ay)?|cool|great|nice|perfect|awesome|got it|sounds good|"
    r"bye|goodbye|see you(?: later)?|talk to you later)[\s!.,?)]*)+$",
    re.IGNORECASE,
)

# Work-shaped words that must never route to the simple path.
_TASK_HINT = re.compile(
    r"\b(quiz|game|lesson|plan|exercise|practice|worksheet|explain|teach|learn|"
    r"translate|summar\w*|correct|grammar|vocabulary|pronounc\w*|create|make|"
    r"build|generate|write|draft|improve|rewrite|analy[sz]e|compare|review)\b",
    re.IGNORECASE,
)


def is_simple_pleasantry(text: str) -> bool:
    normalized = " ".join((text or "").strip().split())
    if not normalized or len(normalized) > 60:
        return False
    if _TASK_HINT.search(normalized):
        return False
    return _PLEASANTRY.match(normalized) is not None


def classify_turn(
    text: str, *, has_skill: bool = False, has_attachment: bool = False
) -> str:
    """Route one Companion message without any model or database call."""
    if has_attachment or has_skill:
        return AGENT
    if is_simple_pleasantry(text):
        return SIMPLE
    return CONVERSATIONAL

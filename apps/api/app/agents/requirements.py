"""Accumulated per-project requirements for AI Studio.

The clarification loop had no memory: every user message was analysed in
isolation, so answers disappeared and the model re-asked the same questions.

This module keeps one explicit, mergeable :class:`RequirementState` per
project (persisted as JSON on ``studio_projects``). Extraction of the fields
that matter for routing/decisions is deterministic (regex over the accumulated
user text); the LLM is never the only thing that remembers what the user said.
Later messages update fields instead of replacing the whole state, and an
explicit "use defaults / generate now" authorizes sensible defaults.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

SUPPORTED_TYPES = (
    "quiz",
    "game",
    "lesson",
    "reading",
    "listening",
    "flashcard",
    "mini_app",
    "video",
)

_LEVEL_PATTERNS = (
    (re.compile(r"\b(a1|a2)\b", re.I), "Beginner"),
    (re.compile(r"\b(b1|b2)\b", re.I), "Intermediate"),
    (re.compile(r"\b(c1|c2)\b", re.I), "Advanced"),
    (re.compile(r"\bbeginner\b", re.I), "Beginner"),
    (re.compile(r"\bintermediate\b", re.I), "Intermediate"),
    (re.compile(r"\badvanced\b", re.I), "Advanced"),
)

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}

_COUNT_PATTERN = re.compile(
    r"\b(?:exactly\s+)?(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+"
    r"(words?|questions?|rounds?|items?|cards?|levels?|exercises?)\b",
    re.I,
)

_DEFAULTS_PATTERN = re.compile(
    r"\b(do not ask|don't ask|no questions|without questions|without further questions|"
    r"generate (it )?now|start generating|just generate|proceed|reasonable defaults|"
    r"sensible defaults|use defaults|no clarification)\b",
    re.I,
)

_TYPE_PATTERNS = (
    ("lesson", re.compile(r"\blesson plan\b", re.I)),
    ("listening", re.compile(r"\blistening\b", re.I)),
    ("video", re.compile(r"\bvideo\b", re.I)),
    ("reading", re.compile(r"\breading\b", re.I)),
    ("quiz", re.compile(r"\bquiz\b", re.I)),
    ("mini_app", re.compile(r"\bmini[- ]?app\b|\binteractive app\b", re.I)),
)
_GAME_PATTERN = re.compile(r"\bgame\b|\bduolingo\b|\bhearts?\b|\bstreak\b|\bxp\b", re.I)
_FLASHCARD_PATTERN = re.compile(r"\bflashcards?\b", re.I)
# Interaction that only makes sense inside a playable activity.
_GAME_INTERACTION = re.compile(
    r"\bmatching\b|\bsequencing\b|\bprogress bar\b|\breplay\b|\bplay again\b|"
    r"\bhearts?\b|\bstreak\b|\bscore\b|\bxp\b|\bpoints?\b",
    re.I,
)
_MCQ_PATTERN = re.compile(r"multiple[- ]choice|\d\s*(?:or|-)\s*\d\s+answer options?", re.I)

_TOPIC_PATTERN = re.compile(
    r"\b(?:about|on|for|covering)\s+(?:the\s+)?([a-z][a-z ,-]{2,60}?)"
    r"(?:\s+(?:vocabulary|words|topic|quiz|game|lesson|flashcards?)\b|[,.]|$)",
    re.I,
)

_MECHANIC_PATTERNS = (
    ("multiple_choice", re.compile(r"multiple[- ]choice|\d\s*(?:or|-)\s*\d\s+answer options?", re.I)),
    ("matching", re.compile(r"\bmatching\b", re.I)),
    ("progress_bar", re.compile(r"progress bar", re.I)),
    ("score_xp", re.compile(r"\bscore\b|\bxp\b|\bpoints?\b", re.I)),
    ("hearts_streak", re.compile(r"\bhearts?\b|\bstreak\b", re.I)),
    ("instant_feedback", re.compile(r"instant feedback|immediate feedback|feedback", re.I)),
    ("correct_answer_reveal", re.compile(r"correct answer", re.I)),
    ("final_score", re.compile(r"final score", re.I)),
    ("replay", re.compile(r"\breplay\b|\bplay again\b", re.I)),
)

_MAX_OBJECTIVE_CHARS = 6000


@dataclass
class RequirementState:
    """Everything the user has told us about this project, merged forward."""

    objective: str = ""
    artifact_type: str | None = None
    level: str | None = None
    # What the user actually wrote (e.g. "B1"), so an explicit level is never
    # mistaken for the generic default later.
    level_evidence: str | None = None
    topic: str | None = None
    item_count: int | None = None
    mechanics: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    approved_defaults: bool = False
    clarification_rounds: int = 0
    last_question: str | None = None

    # --- serialization -----------------------------------------------------
    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str | None) -> "RequirementState":
        if not raw:
            return cls()
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})

    # --- merge ---------------------------------------------------------------
    def merge(self, text: str) -> "RequirementState":
        """Update from one user message (never discards earlier information)."""
        clean = " ".join((text or "").split())
        if not clean:
            return self
        if clean not in self.objective:
            self.objective = (self.objective + "\n" + clean).strip()[:_MAX_OBJECTIVE_CHARS]

        for pattern, level in _LEVEL_PATTERNS:
            match = pattern.search(clean)
            if match:
                self.level = level
                self.level_evidence = match.group(0)
                break

        detected = _detect_type(clean)
        if detected is not None:
            self.artifact_type = detected

        topic_match = _TOPIC_PATTERN.search(clean)
        if topic_match:
            self.topic = topic_match.group(1).strip(" ,.-")

        count_match = _COUNT_PATTERN.search(clean)
        if count_match:
            raw = count_match.group(1).lower()
            self.item_count = int(raw) if raw.isdigit() else _NUMBER_WORDS.get(raw)

        for name, pattern in _MECHANIC_PATTERNS:
            if pattern.search(clean) and name not in self.mechanics:
                self.mechanics.append(name)

        if _DEFAULTS_PATTERN.search(clean):
            self.approved_defaults = True
        if re.search(r"\bexactly\b|\bmust\b|\bonly\b", clean, re.I):
            self.constraints.append(clean[:300])
            self.constraints = self.constraints[-5:]
        return self

    # --- decisions -----------------------------------------------------------
    def missing_essentials(self) -> list[str]:
        return [] if self.effective_type() is not None else ["artifact_type"]

    def effective_type(self) -> str | None:
        if self.artifact_type:
            return self.artifact_type
        if self.approved_defaults:
            return "quiz"  # documented default when the user authorizes defaults
        return None

    def effective_level(self) -> str:
        return self.level or "Intermediate"

    def is_ready(self) -> bool:
        return self.effective_type() is not None

    def next_question(self) -> str | None:
        if "artifact_type" in self.missing_essentials():
            return (
                "What would you like me to build: a quiz, a game, flashcards, "
                "a reading, a listening activity, or a lesson plan?"
            )
        return None

    def generation_prompt(self) -> str:
        """Accumulated user objective, not just the latest message."""
        return self.objective.strip() or "Create an English learning activity."


def _detect_type(text: str) -> str | None:
    """Artifact type by precedence: explicit > interaction/content > compatible > none.

    - An explicit non-ambiguous format wins (lesson plan, listening, reading…).
    - Flashcard wording alone stays a flashcard; it becomes a game only when
      the requested interaction is game-shaped (matching, hearts, progress…).
    - Vocabulary matching / sequencing are playable games; plain
      multiple-choice grammar practice is a quiz.
    """
    explicit = None
    for name, pattern in _TYPE_PATTERNS:
        if pattern.search(text):
            explicit = name
            break
    wants_flashcard = bool(_FLASHCARD_PATTERN.search(text))
    wants_game = bool(_GAME_PATTERN.search(text))
    game_interaction = bool(_GAME_INTERACTION.search(text))
    mcq = bool(_MCQ_PATTERN.search(text))

    if explicit in ("lesson", "listening", "video", "reading", "mini_app"):
        return explicit
    if explicit == "quiz":
        # "quiz" plus game mechanics ("quiz game with hearts") is a game.
        return "game" if (wants_game or game_interaction) else "quiz"
    if wants_game or (wants_flashcard and game_interaction):
        return "game"
    if wants_flashcard:
        return "flashcard"
    if game_interaction:
        return "game"
    if mcq:
        return "quiz"
    return None

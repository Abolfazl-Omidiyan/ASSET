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

import hashlib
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

# A count may carry up to two modifier words ("5 travel words"), but
# "one more travel word" is an incremental edit, not a target count.
_COUNT_PATTERN = re.compile(
    r"\b(?:exactly\s+)?(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+"
    r"(?!(?:more|another|extra|additional)\b)"
    r"(?:[a-z]+\s+){0,2}?"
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
# Requests rarely say "about X": "Create a B1 English travel vocabulary game"
# still has a clear topic. Only noun phrases that name a learning domain count.
_TOPIC_NOUN_PHRASE = re.compile(
    r"\b([a-z][a-z]+)\s+(vocabulary|words|grammar|spelling|pronunciation|reading|listening)\b",
    re.I,
)

# "…5 travel words with short B1 definitions: itinerary, boarding pass, …"
# and the parenthesised form "…five words (itinerary, boarding pass, …)".
_TARGET_WORDS_PATTERNS = (
    re.compile(
        r"\bwords?\b[^:]{0,120}:\s*"
        r"([A-Za-z][A-Za-z \-']*(?:,\s*[A-Za-z][A-Za-z \-']*)+)",
        re.I,
    ),
    re.compile(r"\bwords?\b[^)]{0,120}\(([^)]+)\)", re.I),
)

_LANGUAGE_PATTERN = re.compile(
    r"\b(english|spanish|french|german|italian|portuguese|russian|turkish|"
    r"arabic|persian|farsi|chinese|japanese|korean)\b",
    re.I,
)

_PRESENTATION_PATTERNS = (
    ("duolingo_style", re.compile(r"\bduolingo\b", re.I)),
    ("mobile_friendly", re.compile(r"\bmobile[\s-]?friendly\b|\bmobile\b", re.I)),
    ("flashcard_style", re.compile(r"\bflashcard[\s-](?:style|format)\b", re.I)),
)

_HTML_EXPORT_PATTERN = re.compile(
    r"\bsingle\s+(?:standalone\s+)?html\b|\bstandalone\s+html\b|\bhtml\s+file\b",
    re.I,
)

_MECHANIC_PATTERNS = (
    # Accept a hyphen, en dash or em dash: "3–4 answer options".
    ("multiple_choice", re.compile(r"multiple[-\u2010\u2011\u2012\u2013\u2014\u2015 ]choice|\d\s*(?:or|[-\u2010\u2011\u2012\u2013\u2014\u2015])\s*\d\s+answer options?", re.I)),
    ("matching", re.compile(r"\bmatching\b", re.I)),
    ("progress_bar", re.compile(r"progress bar", re.I)),
    ("score_xp", re.compile(r"\bscore\b|\bxp\b|\bpoints?\b", re.I)),
    ("hearts_streak", re.compile(r"\bhearts?\b|\bstreak\b", re.I)),
    ("instant_feedback", re.compile(r"instant feedback|immediate feedback|feedback", re.I)),
    ("correct_answer_reveal", re.compile(r"correct answer", re.I)),
    ("final_score", re.compile(r"final score", re.I)),
    ("replay", re.compile(r"\breplay\b|\bplay again\b|\bretry\b|\btry again\b", re.I)),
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
    # --- Phase 7B: the resolved contract the acceptance journey depends on ---
    language: str | None = None
    # Exact target content the user pinned ("itinerary, boarding pass, …").
    target_words: list[str] = field(default_factory=list)
    presentation: list[str] = field(default_factory=list)
    definitions_requested: bool = False
    # The user asked for a standalone HTML file; the platform ships a native
    # structured artifact with a live preview instead, and must say so.
    html_export_requested: bool = False
    # Fingerprint of the requirements the last *successful* generation used, so
    # a repeated prompt confirms instead of regenerating or clarifying again.
    last_generated_fp: str | None = None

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

        topic = _topic_from(clean)
        if topic:
            self.topic = topic

        count_match = _COUNT_PATTERN.search(clean)
        if count_match:
            raw = count_match.group(1).lower()
            self.item_count = int(raw) if raw.isdigit() else _NUMBER_WORDS.get(raw)

        for pattern in _TARGET_WORDS_PATTERNS:
            list_match = pattern.search(clean)
            if not list_match:
                continue
            words = _split_word_list(list_match.group(1))
            if words:
                self.target_words = words
            break

        language_match = _LANGUAGE_PATTERN.search(clean)
        if language_match:
            self.language = language_match.group(0).title()

        for name, pattern in _PRESENTATION_PATTERNS:
            if pattern.search(clean) and name not in self.presentation:
                self.presentation.append(name)

        if re.search(r"\bdefinitions?\b", clean, re.I):
            self.definitions_requested = True
        if _HTML_EXPORT_PATTERN.search(clean):
            self.html_export_requested = True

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

    def fingerprint(self) -> str:
        """Digest of the structural contract a generation must satisfy.

        Only fields that *require a rebuild* take part (type, level, topic,
        item count, pinned words). Cosmetic additions such as "add a progress
        bar" keep the fingerprint stable so they are applied as a revision of
        the existing artifact instead of regenerating it, and a repeated
        complete prompt reproduces the same fingerprint instead of looping.
        """
        payload = {
            "type": self.effective_type(),
            "level": self.level,
            "topic": self.topic,
            "count": self.item_count,
            "words": self.target_words,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        )
        return digest.hexdigest()[:16]


# "green for correct, red for incorrect" is not a learning topic.
_TOPIC_FALSE_POSITIVES = frozenset(
    {
        "correct",
        "incorrect",
        "right",
        "wrong",
        "something",
        "anything",
        "everything",
        "this",
        "that",
        "these",
        "those",
        "them",
        "learners",
        "students",
        "my students",
        "my class",
    }
)


def _topic_from(text: str) -> str | None:
    """A learning domain, never an incidental preposition phrase.

    A noun phrase that names a domain ("travel vocabulary") is the strongest
    signal; otherwise fall back to "about/for/on X" and reject common false
    positives such as "for correct, red for incorrect".
    """
    noun_match = _TOPIC_NOUN_PHRASE.search(text)
    if noun_match:
        return f"{noun_match.group(1)} {noun_match.group(2)}".lower()
    prep_match = _TOPIC_PATTERN.search(text)
    if prep_match:
        candidate = prep_match.group(1).strip(" ,.-").lower()
        if len(candidate) >= 3 and candidate not in _TOPIC_FALSE_POSITIVES:
            return candidate
    return None


def _split_word_list(raw: str) -> list[str]:
    """Split "itinerary, boarding pass and luggage" into exact target words."""
    parts = re.split(r"\s*(?:,|\band\b)\s*", raw.strip().strip(".;:"))
    words: list[str] = []
    for part in parts:
        cleaned = " ".join(part.split())
        if len(cleaned) < 2 or len(words) >= 20:
            continue
        if not re.fullmatch(r"[A-Za-z][A-Za-z \-']*", cleaned):
            continue
        if cleaned.lower() in {"words", "word", "items", "questions", "the"}:
            continue
        words.append(cleaned)
    return words


# Actions a message can require once an artifact already exists.
_GENERATION_AUTH = re.compile(
    r"\bgenerate\b|\bregenerate\b|\bcreate\b|\bbuild\b", re.I
)
_EDIT_VERBS = re.compile(
    r"\b(change|make|add|remove|delete|rewrite|shorten|fix|update|translate|"
    r"replace|edit|adjust|improve|rename|reword|swap|increase|decrease|"
    r"reorder|rebuild|redo|tighten|expand)\b",
    re.I,
)


def decide_action(
    state: RequirementState,
    *,
    module_type: str | None,
    text: str,
) -> str:
    """Deterministic routing for a message about an existing artifact.

    ``generate`` rebuilds the artifact as a new version (requirements changed),
    ``revise`` applies a local edit through the editor, ``confirm`` answers a
    repeat of requirements that are already applied - and never asks a
    clarification question, so a repeated complete prompt cannot loop.
    """
    if module_type is None:
        return "generate"

    current = state.effective_type()
    if state.last_generated_fp is None:
        # Project linked to an artifact that this project never generated: we
        # have no recorded baseline, so only a clearly different requested type
        # justifies rebuilding it. Everything else stays a revision.
        if current is not None and current != module_type and _GENERATION_AUTH.search(text):
            return "generate"
        return "revise"

    if current is not None and current != module_type:
        return "generate"
    if state.fingerprint() != state.last_generated_fp:
        return "generate"
    if _EDIT_VERBS.search(text):
        return "revise"
    return "confirm"


# Deterministic, testable mapping from resolved requirements to a playable
# typed game. None means "no playable contract fits" and the legacy path runs.
_GAME_TYPE_RULES = (
    ("grammar.true_or_false", re.compile(r"\btrue or false\b", re.I)),
    ("vocab.synonym_challenge", re.compile(r"\bsynonyms?\b", re.I)),
    ("vocab.antonym_challenge", re.compile(r"\bantonyms?\b", re.I)),
    ("vocab.odd_one_out", re.compile(r"\bold one out\b", re.I)),
)
_VOCABULARY_SIGNAL = re.compile(
    r"\bvocabulary\b|\bwords?\b|\blexicon\b|\bspelling\b", re.I
)


def select_game_type(state: RequirementState) -> str | None:
    """Pick the playable catalogue game that fits the resolved requirements.

    Crucially, if the user has pinned target words (e.g. "5 words: ...") or the
    haystack contains a vocabulary signal, we default to vocab.word_matching even
    when effective_type() is not yet "game" — this supports 5-word vocab game
    specs that don't include the explicit word "game" in the free-text request.
    """
    haystack = " ".join(
        part
        for part in (state.topic or "", " ".join(state.mechanics), state.objective)
        if part
    )
    # If the user has pinned at least two target words (e.g. "5 words:
    # itinerary, boarding pass, …") default to vocab.word_matching even when
    # effective_type() is not yet "game". This is the fix for the P0 production
    # failure: 5-word vocabs free‑text without the word "game" previously caused
    # effective_type() → None → approved_defaults → "quiz" mismatch → LLM
    # pipeline failure → generic "generation_failed".
    if state.target_words and len(state.target_words) >= 2:
        return "vocab.word_matching"
    if state.effective_type() != "game":
        return None
    for game_type, pattern in _GAME_TYPE_RULES:
        if pattern.search(haystack):
            return game_type
    if state.target_words or _VOCABULARY_SIGNAL.search(haystack):
        return "vocab.word_matching"
    return None


def platform_notes(state: RequirementState) -> str:
    """Honest platform limits, stated instead of silently unmet."""
    notes: list[str] = []
    if state.html_export_requested:
        notes.append(
            "ASSET builds a native structured artifact with a live playable "
            "preview in this workspace rather than a standalone HTML file, and "
            "does not run model-written HTML or JavaScript in the app."
        )
    if "hearts_streak" in state.mechanics:
        notes.append(
            "Progress, score, instant feedback and replay are part of the "
            "runtime; hearts/streak is recorded as a requirement but is not "
            "rendered yet."
        )
    if not notes:
        return ""
    return "Platform notes: " + " ".join(notes)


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

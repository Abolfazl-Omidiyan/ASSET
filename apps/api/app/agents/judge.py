"""Grammaticality adjudication for word-order answers (Phase 9).

A word-order exercise has more than one grammatical answer far more often than a
single ``answer`` field suggests::

    "The CEO outlined the strategic vision for sustainable growth."
    "The CEO outlined the vision for sustainable strategic growth."

Both are English. Comparing strings exactly therefore produces false negatives —
the learner writes a perfectly good sentence and is told they are wrong.

When an arrangement differs from the stored key *but is built from exactly the
same words* (see :func:`app.services.grading.is_word_order_attempt`), we ask the
model one narrow question: is this a grammatical English sentence that uses the
given words? :func:`judge_word_order` returns that verdict.

Three details matter for accuracy, all learned from watching this fail:

* the reference order is deliberately **not** sent to the model. Anchoring on it
  made the judge reject a valid swap of two adjectives as "word order incorrect".
* the learner's sentence is **tidied** (first letter capitalised, full stop added)
  before it is judged, so the model is not distracted by the raw tile-joined
  string and spends its judgement on word order alone.
* the prompt spells out the specific freedoms a word-order exercise allows —
  swapped adjectives, a differently placed adverb, and a **fronted time or place
  adverbial** ("Yesterday she finished the report.") — with worked examples.

The call only happens on a mismatch, so a learner who reproduces the key pays
nothing. Failures are swallowed and treated as "not approved" — grading must
never break because the adjudicator is unavailable.
"""

from __future__ import annotations

import json
import logging

from app.agents.llm import complete_json
from app.core.config import settings

logger = logging.getLogger("asset.agents.judge")

_SYSTEM = (
    "You decide whether a sentence a learner built is acceptable English.\n"
    "The learner was given a set of words and arranged them into a sentence. There "
    "is NO single correct order — judge ONLY whether the sentence is good English.\n"
    "\n"
    "Reply valid=true when the sentence is well-formed, natural English using "
    "exactly the given words. All of the following are valid and MUST be accepted:\n"
    "- two adjectives in either order (\"the strategic vision\" / \"the vision ... "
    "strategic\");\n"
    "- an adverb of manner or frequency in any position a native speaker accepts "
    "(\"They clearly presented the results.\" / \"They presented the results "
    "clearly.\");\n"
    "- a time or place adverbial at the beginning OR the end (\"Yesterday she "
    "finished the report.\" / \"She finished the report yesterday.\");\n"
    "- a reordered prepositional phrase, or any other arrangement a competent "
    "speaker would produce.\n"
    "\n"
    "Reply valid=false when the sentence is ungrammatical, meaningless, or does not "
    "use exactly the given words. Examples of invalid: \"They every evening watch "
    "TV.\" (the time phrase cannot sit between subject and verb), \"She bought a "
    "popcorn and drink.\" (article attached to the wrong noun).\n"
    "\n"
    "CAPITALISATION IS NOT PART OF THE EXERCISE. The words come from a shuffled "
    "list and keep whatever capitals they had, so a capital letter in the middle of "
    "the learner's sentence (\"Yesterday She finished the report.\") is NOT an "
    "error and must never by itself make you answer valid=false. Judge word order "
    "and grammar only. Likewise ignore a missing final full stop.\n"
    "\n"
    "Worked examples:\n"
    'words: ["She","reads","books","every","evening."]\n'
    '  "She reads books every evening." -> valid=true\n'
    'words: ["She","finished","the","report","yesterday."]\n'
    '  "Yesterday she finished the report." -> valid=true (fronted time phrase)\n'
    'words: ["The","CEO","outlined","the","strategic","vision","for","sustainable","growth."]\n'
    '  "The CEO outlined the vision for sustainable strategic growth." -> valid=true '
    "(adjectives swapped)\n"
    'words: ["They","clearly","presented","the","results."]\n'
    '  "They presented the results clearly." -> valid=true (adverb at the end)\n'
    'words: ["They","watch","TV","every","evening."]\n'
    '  "They every evening watch TV." -> valid=false (adverbial misplaced)\n'
    'words: ["She","bought","popcorn","and","a","drink."]\n'
    '  "She bought a popcorn and drink." -> valid=false (article on wrong noun)\n'
    "\n"
    'Respond ONLY with strict JSON: {"valid": true|false, "reason": "<max 12 words>"}'
)


def _tidy(sentence: str) -> str:
    """Give the tile-joined string a sentence-final stop for judging.

    The learner's answer arrives as ``yesterday She finished the report`` with no
    stop, which looks unfinished at a glance. Capitalisation is deliberately left
    alone (and declared irrelevant in the prompt): the tiles keep their original
    capitals, so rewriting them would invent errors the learner never made.
    """
    text = sentence.strip()
    if text and text[-1] not in ".!?":
        text += "."
    return text


def judge_word_order(
    *, sentence: str, reference: str, tokens: list[str] | None = None
) -> tuple[bool, str]:
    """Return ``(accepted, reason)`` for a reordered word-order answer.

    ``reference`` is accepted for call-site symmetry but deliberately not sent to
    the model — see the module docstring. ``accepted`` is True only when the model
    confirms the learner's sentence is valid English built from the given words.
    Any failure returns ``(False, \"\")`` so the caller marks the answer incorrect.
    """
    if not settings.word_order_judge_enabled:
        return False, ""

    payload = {
        "words": tokens or reference.split(),
        "learner_sentence": _tidy(sentence),
    }
    try:
        result = complete_json(
            _SYSTEM,
            json.dumps(payload, ensure_ascii=False),
            surface="companion",
            temperature=0.0,
            max_tokens=settings.word_order_judge_max_tokens,
            model=settings.tutor_model,
            # This provider emits free-form reasoning instead of JSON when thinking
            # is enabled, which breaks strict extraction; the prompt does the work.
            disable_thinking=True,
        )
    except Exception as exc:  # noqa: BLE001 - adjudication must never break grading
        logger.warning("word-order adjudication failed: %s", exc)
        return False, ""

    data = result.data or {}
    accepted = bool(data.get("valid"))
    reason = str(data.get("reason") or "").strip()
    logger.info(
        "word-order adjudication",
        extra={
            "accepted": accepted,
            "sentence": sentence,
            "tidied": payload["learner_sentence"],
            "reason": reason,
        },
    )
    return accepted, reason

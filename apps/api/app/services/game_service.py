"""Server-authoritative evaluation for legacy and typed game artifacts.

The expected answer stays in the private artifact of the *published* version.
Learner/public serialization strips it (see :mod:`artifact_projection`); this
module is the only place that reads it back, and it never returns the key.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.schemas.game import (
    ChoiceRound,
    GameAnswer,
    MatchingRound,
    OrderingRound,
    TextEntryRound,
)
from app.services import game_artifact_service

# Common aliases accepted by generated artifacts. They are answer material and
# are therefore stripped from learner-safe projections as well.
_ACCEPTED_ANSWER_FIELDS = (
    "accepted_answers",
    "acceptedAnswers",
    "acceptable_answers",
    "acceptableAnswers",
    "alternatives",
)


class GameUnavailable(ValueError):
    """The token/round does not resolve to a published, gradable game round."""


class GameVersionChanged(GameUnavailable):
    """The supplied version is no longer the module's published version."""


@dataclass(frozen=True)
class LoadedGameRound:
    round_index: int
    total_rounds: int
    legacy_round: dict[str, Any] | None = None
    typed_round: ChoiceRound | TextEntryRound | OrderingRound | MatchingRound | None = None
    game_type: str = ""


@dataclass(frozen=True)
class GameEvaluation:
    is_correct: bool
    accepted_alternative: bool = False
    points_awarded: int = 0


def _load_artifact(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        artifact = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return artifact if isinstance(artifact, dict) else None


def _normalise(value: Any) -> str | None:
    """Match the old renderer's case-insensitive, whitespace-trimmed rule."""
    if isinstance(value, str):
        normal = value.strip().casefold()
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        normal = str(value).strip().casefold()
    else:
        return None
    return normal or None


def _primary_answer(round_: dict[str, Any]) -> str | None:
    return _normalise(round_.get("answer"))


def _accepted_answers(round_: dict[str, Any]) -> set[str]:
    candidates: list[Any] = []
    for field in _ACCEPTED_ANSWER_FIELDS:
        value = round_.get(field)
        if isinstance(value, str):
            candidates.append(value)
        elif isinstance(value, list):
            candidates.extend(value)
    return {
        normal
        for normal in (_normalise(candidate) for candidate in candidates)
        if normal is not None
    }


def load_published_game_round(
    db: Session, token: str, round_index: int, published_version_id: int
) -> LoadedGameRound:
    """Resolve a round from the version the learner actually retrieved."""
    module = db.query(ContentModule).filter(ContentModule.share_token == token).first()
    if module is None or module.status != "published" or not module.published_version_id:
        raise GameUnavailable("Activity not available")
    if module.published_version_id != published_version_id:
        raise GameVersionChanged("Game version is no longer available")

    version = db.get(ContentModuleVersion, published_version_id)
    if version is None or version.module_id != module.id:
        raise GameVersionChanged("Game version is no longer available")

    artifact = _load_artifact(version.artifact_json)
    if artifact is None:
        raise GameUnavailable("Activity not available")
    try:
        parsed = game_artifact_service.parse_game_artifact(artifact)
    except ValueError:
        raise GameUnavailable("Activity not available")

    if parsed.legacy is not None:
        rounds = parsed.legacy.get("rounds")
        if not isinstance(rounds, list) or not rounds:
            raise GameUnavailable("Activity not available")
        if not 0 <= round_index < len(rounds):
            raise GameUnavailable("Round not available")
        round_ = rounds[round_index]
        if not isinstance(round_, dict) or _primary_answer(round_) is None:
            raise GameUnavailable("Round not available")
        return LoadedGameRound(
            round_index=round_index,
            total_rounds=len(rounds),
            legacy_round=round_,
        )

    typed = parsed.typed
    if typed is None:  # pragma: no cover - parser invariant
        raise GameUnavailable("Activity not available")
    if not 0 <= round_index < len(typed.rounds):
        raise GameUnavailable("Round not available")
    return LoadedGameRound(
        round_index=round_index,
        total_rounds=len(typed.rounds),
        typed_round=typed.rounds[round_index],
        game_type=typed.game_type,
    )


def _evaluate_legacy(round_: dict[str, Any], submitted: Any) -> GameEvaluation:
    if not isinstance(submitted, str):
        return GameEvaluation(False)
    expected = _primary_answer(round_)
    if expected is None:
        raise GameUnavailable("Round not available")
    given = _normalise(submitted)
    if given is None:
        return GameEvaluation(False)
    if given == expected:
        return GameEvaluation(True, points_awarded=1)
    if given in _accepted_answers(round_):
        return GameEvaluation(True, accepted_alternative=True, points_awarded=1)
    return GameEvaluation(False)


def _evaluate_typed(round_, submitted: GameAnswer) -> GameEvaluation:
    if isinstance(round_, ChoiceRound):
        if isinstance(submitted, str):
            chosen = [submitted]
        elif isinstance(submitted, list) and all(isinstance(item, str) for item in submitted):
            chosen = submitted
        else:
            return GameEvaluation(False)
        if len(chosen) != len(set(chosen)):
            return GameEvaluation(False)
        correct = set(chosen) == set(round_.evaluation.correct_option_ids) and len(
            chosen
        ) == len(round_.evaluation.correct_option_ids)
        return GameEvaluation(
            correct, points_awarded=round_.evaluation.points if correct else 0
        )

    if isinstance(round_, TextEntryRound):
        if not isinstance(submitted, str):
            return GameEvaluation(False)
        given = _normalise(submitted)
        accepted = [
            normal
            for normal in (
                _normalise(answer) for answer in round_.evaluation.accepted_answers
            )
            if normal is not None
        ]
        if given is None or not accepted:
            return GameEvaluation(False)
        correct = given in accepted
        return GameEvaluation(
            correct,
            accepted_alternative=correct and given != accepted[0],
            points_awarded=round_.evaluation.points if correct else 0,
        )

    if isinstance(round_, OrderingRound):
        if not isinstance(submitted, list) or not all(
            isinstance(item, str) for item in submitted
        ):
            return GameEvaluation(False)
        correct = submitted == round_.evaluation.correct_order
        return GameEvaluation(
            correct, points_awarded=round_.evaluation.points if correct else 0
        )

    if isinstance(round_, MatchingRound):
        if not isinstance(submitted, dict):
            return GameEvaluation(False)
        correct = submitted == round_.evaluation.correct_matches
        return GameEvaluation(
            correct, points_awarded=round_.evaluation.points if correct else 0
        )

    return GameEvaluation(False)


def evaluate_answer(loaded: LoadedGameRound, submitted: GameAnswer) -> GameEvaluation:
    """Evaluate one answer against the loaded published round only."""
    if loaded.legacy_round is not None:
        return _evaluate_legacy(loaded.legacy_round, submitted)
    if loaded.typed_round is not None:
        return _evaluate_typed(loaded.typed_round, submitted)
    raise GameUnavailable("Round not available")

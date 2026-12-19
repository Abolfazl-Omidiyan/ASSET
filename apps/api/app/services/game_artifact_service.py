"""Validation and compatibility parsing for game artifacts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.games.catalogue import get_game_type
from app.schemas.game import GameArtifactV2

LEGACY_SCHEMA_VERSION = 1
TYPED_SCHEMA_VERSION = 2


class InvalidGameArtifact(ValueError):
    """The artifact cannot be validated or served safely."""


@dataclass(frozen=True)
class ParsedGameArtifact:
    schema_version: int
    legacy: dict[str, Any] | None = None
    typed: GameArtifactV2 | None = None


def parse_game_artifact(artifact: Any) -> ParsedGameArtifact:
    """Parse legacy or v2 games without reinterpreting legacy content."""
    if not isinstance(artifact, dict):
        raise InvalidGameArtifact("Game artifact must be an object")
    if artifact.get("type") != "game":
        raise ValueError("Artifact type must be game")

    raw_version = artifact.get("schema_version")
    if raw_version in (None, LEGACY_SCHEMA_VERSION):
        rounds = artifact.get("rounds")
        if not isinstance(rounds, list) or not rounds:
            raise ValueError("Legacy game artifact has no rounds")
        return ParsedGameArtifact(
            schema_version=LEGACY_SCHEMA_VERSION, legacy=artifact
        )

    if raw_version == TYPED_SCHEMA_VERSION:
        try:
            typed = GameArtifactV2.model_validate(artifact)
        except ValidationError as exc:
            # Keep the field-level diagnosis: callers log it and feed it back
            # to the generator as retry guidance, so a bare "invalid" message
            # would make the retry deterministic-blind.
            details = "; ".join(
                f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
                for err in exc.errors()[:3]
            )
            raise ValueError(f"Invalid typed game artifact: {details}") from exc
        entry = get_game_type(typed.game_type)
        if entry is None:
            raise ValueError(f"Unknown game type: {typed.game_type}")
        if entry.category != typed.category:
            raise ValueError("Game category does not match the catalogue")
        return ParsedGameArtifact(
            schema_version=TYPED_SCHEMA_VERSION, typed=typed
        )

    raise ValueError(f"Unsupported game schema version: {raw_version}")


def validate_game_artifact(artifact: Any) -> ParsedGameArtifact:
    return parse_game_artifact(artifact)


def is_typed_game(artifact: Any) -> bool:
    try:
        return parse_game_artifact(artifact).schema_version == TYPED_SCHEMA_VERSION
    except ValueError:
        return False

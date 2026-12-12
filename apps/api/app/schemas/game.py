"""Versioned mini-game artifact contract (Phase 2A).

Legacy games remain the unversioned ``GameArtifact`` shape. New games carry
``schema_version: 2`` and a discriminated round union. Learner-visible
interaction data lives outside ``evaluation``; the learner-safe projection must
remove every ``evaluation`` object before serialization.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import settings
from app.games.media import parse_media_reference, validate_media_host

GameCategory = Literal[
    "vocabulary",
    "grammar",
    "listening",
    "reading",
    "speaking",
    "integrated",
]

GameMechanic = Literal["choice", "text_entry", "ordering", "matching"]


class GameMedia(BaseModel):
    """Validated media references.

    Unsupported video/TTS fields are deliberately absent: ``extra="forbid"``
    rejects them instead of accepting and silently ignoring them.
    """

    model_config = ConfigDict(extra="forbid")

    image_url: str | None = Field(default=None, max_length=2048)
    image_alt: str | None = Field(default=None, max_length=500)
    audio_url: str | None = Field(default=None, max_length=2048)
    audio_transcript: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _validate_references(self) -> GameMedia:
        if self.image_url:
            if not (self.image_alt or "").strip():
                raise ValueError("image_alt is required when image_url is set")
            reference = parse_media_reference(self.image_url, media_kind="image")
            validate_media_host(
                reference, tuple(settings.game_media_allowed_hosts)
            )
        elif self.image_alt:
            raise ValueError("image_alt requires image_url")

        if self.audio_url:
            if not (self.audio_transcript or "").strip():
                raise ValueError(
                    "audio_transcript is required when audio_url is set"
                )
            reference = parse_media_reference(self.audio_url, media_kind="audio")
            validate_media_host(
                reference, tuple(settings.game_media_allowed_hosts)
            )
        elif self.audio_transcript:
            raise ValueError("audio_transcript requires audio_url")
        return self


class GameAccessibility(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instructions: str = Field(default="", max_length=2000)
    keyboard_hint: str = Field(default="", max_length=500)


class GameItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=1000)


class ChoiceOption(GameItem):
    pass


class ChoiceInteraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    options: list[ChoiceOption] = Field(min_length=1, max_length=100)
    multi_select: bool = False


class ChoiceEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correct_option_ids: list[str] = Field(min_length=1, max_length=100)
    points: int = Field(default=1, ge=0, le=100)


class ChoiceRound(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mechanic: Literal["choice"] = "choice"
    prompt: str = Field(min_length=1, max_length=2000)
    hint: str = Field(default="", max_length=500)
    interaction: ChoiceInteraction
    evaluation: ChoiceEvaluation

    @model_validator(mode="after")
    def _validate_evaluation(self) -> ChoiceRound:
        option_ids = {option.id for option in self.interaction.options}
        if len(option_ids) != len(self.interaction.options):
            raise ValueError("choice option IDs must be unique")
        key_ids = self.evaluation.correct_option_ids
        if len(set(key_ids)) != len(key_ids):
            raise ValueError("correct option IDs must be unique")
        if not set(key_ids) <= option_ids:
            raise ValueError("correct option ID is not an option")
        if not self.interaction.multi_select and len(key_ids) != 1:
            raise ValueError("single-select choice needs exactly one key")
        return self


class TextEntryInteraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    placeholder: str = Field(default="", max_length=200)
    max_length: int = Field(default=500, ge=1, le=2000)


AcceptedAnswer = Annotated[str, Field(min_length=1, max_length=500)]


class TextEntryEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accepted_answers: list[AcceptedAnswer] = Field(min_length=1, max_length=50)
    points: int = Field(default=1, ge=0, le=100)


class TextEntryRound(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mechanic: Literal["text_entry"] = "text_entry"
    prompt: str = Field(min_length=1, max_length=2000)
    hint: str = Field(default="", max_length=500)
    interaction: TextEntryInteraction = Field(default_factory=TextEntryInteraction)
    evaluation: TextEntryEvaluation

    @model_validator(mode="after")
    def _validate_evaluation(self) -> TextEntryRound:
        if not any(answer.strip() for answer in self.evaluation.accepted_answers):
            raise ValueError("accepted answers cannot all be blank")
        return self


class OrderingInteraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[GameItem] = Field(min_length=2, max_length=100)


class OrderingEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correct_order: list[str] = Field(min_length=2, max_length=100)
    points: int = Field(default=1, ge=0, le=100)


class OrderingRound(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mechanic: Literal["ordering"] = "ordering"
    prompt: str = Field(min_length=1, max_length=2000)
    hint: str = Field(default="", max_length=500)
    interaction: OrderingInteraction
    evaluation: OrderingEvaluation

    @model_validator(mode="after")
    def _validate_evaluation(self) -> OrderingRound:
        item_ids = [item.id for item in self.interaction.items]
        if len(set(item_ids)) != len(item_ids):
            raise ValueError("ordering item IDs must be unique")
        if sorted(self.evaluation.correct_order) != sorted(item_ids):
            raise ValueError("correct order must contain every item exactly once")
        return self


class MatchingInteraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    left_items: list[GameItem] = Field(min_length=1, max_length=100)
    right_items: list[GameItem] = Field(min_length=1, max_length=100)


class MatchingEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correct_matches: dict[str, str] = Field(min_length=1, max_length=100)
    points: int = Field(default=1, ge=0, le=100)


class MatchingRound(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mechanic: Literal["matching"] = "matching"
    prompt: str = Field(min_length=1, max_length=2000)
    hint: str = Field(default="", max_length=500)
    interaction: MatchingInteraction
    evaluation: MatchingEvaluation

    @model_validator(mode="after")
    def _validate_evaluation(self) -> MatchingRound:
        left_ids = [item.id for item in self.interaction.left_items]
        right_ids = [item.id for item in self.interaction.right_items]
        if len(set(left_ids)) != len(left_ids):
            raise ValueError("matching left IDs must be unique")
        if len(set(right_ids)) != len(right_ids):
            raise ValueError("matching right IDs must be unique")
        if set(self.evaluation.correct_matches) != set(left_ids):
            raise ValueError("every left item needs exactly one correct match")
        if not set(self.evaluation.correct_matches.values()) <= set(right_ids):
            raise ValueError("correct match references an unknown right item")
        return self


GameRoundV2 = Annotated[
    ChoiceRound | TextEntryRound | OrderingRound | MatchingRound,
    Field(discriminator="mechanic"),
]


class GameArtifactV2(BaseModel):
    """Typed game definition. ``evaluation`` fields are server-private."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["game"] = "game"
    schema_version: Literal[2] = 2
    game_type: str = Field(min_length=1, max_length=100)
    category: GameCategory
    skill: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=255)
    instructions: str = Field(default="", max_length=5000)
    level: str | None = Field(default=None, max_length=20)
    media: GameMedia = Field(default_factory=GameMedia)
    accessibility: GameAccessibility = Field(default_factory=GameAccessibility)
    rounds: list[GameRoundV2] = Field(min_length=1, max_length=100)


GameTextAnswer = Annotated[str, Field(min_length=1, max_length=1000)]
GameAnswerList = Annotated[list[GameTextAnswer], Field(max_length=100)]
GameAnswerValue = Annotated[str, Field(max_length=1000)]
GameAnswerMap = Annotated[dict[str, GameAnswerValue], Field(max_length=100)]
GameAnswer = GameTextAnswer | GameAnswerList | GameAnswerMap

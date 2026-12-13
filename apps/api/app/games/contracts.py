"""Closed vocabulary for the mini-game catalogue."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.game import GameCategory

PrimarySkill = Literal[
    "Vocabulary",
    "Grammar",
    "Listening",
    "Reading",
    "Speaking & Pronunciation",
    "Integrated",
]

BaseMechanic = Literal[
    "choice",
    "text_entry",
    "ordering",
    "matching",
    "cloze",
    "classification",
    "grid",
    "letter_state",
    "span_selection",
    "memory",
    "speech",
    "dialogue",
]

MechanicWrapper = Literal[
    "timed",
    "story",
    "boss",
    "daily",
    "multiplayer",
    "randomizer",
]

RendererId = Literal[
    "choice",
    "text_entry",
    "ordering",
    "matching",
    "classification",
    "grid",
    "hangman",
    "span_selection",
    "memory",
    "speech",
    "dialogue",
    "wheel",
]

EvaluationStrategyId = Literal[
    "exact_choice",
    "normalized_text",
    "accepted_set",
    "exact_order",
    "exact_matching",
    "rubric_planned",
    "speech_transcript",
    "grid_state",
    "dictionary_check",
    "span_key",
    "stateful_key",
    "multiplayer_key",
]

MediaAsset = Literal["image", "audio", "passage", "transcript"]

DeviceCapability = Literal[
    "audio_playback",
    "microphone",
    "speech_recognition",
    "text_to_speech",
]

ImplementationStatus = Literal["planned", "in_progress", "implemented"]
RegistryStatus = Literal["implemented", "planned"]


@dataclass(frozen=True)
class RendererDefinition:
    id: RendererId
    status: RegistryStatus
    description: str


@dataclass(frozen=True)
class EvaluationStrategyDefinition:
    id: EvaluationStrategyId
    status: RegistryStatus
    description: str
    requires_rubric: bool = False


RENDERERS: dict[RendererId, RendererDefinition] = {
    "choice": RendererDefinition("choice", "implemented", "Single or multi-select options"),
    "text_entry": RendererDefinition("text_entry", "implemented", "Free-text answer"),
    "ordering": RendererDefinition("ordering", "implemented", "Order tokens or items"),
    "matching": RendererDefinition("matching", "implemented", "Match left items to right items"),
    "classification": RendererDefinition("classification", "planned", "Sort items into groups"),
    "grid": RendererDefinition("grid", "planned", "Crossword or word-search grid"),
    "hangman": RendererDefinition("hangman", "planned", "Letter-state guessing"),
    "span_selection": RendererDefinition("span_selection", "planned", "Select text evidence"),
    "memory": RendererDefinition("memory", "planned", "Flip-and-recall pairs"),
    "speech": RendererDefinition("speech", "planned", "Microphone response"),
    "dialogue": RendererDefinition("dialogue", "planned", "Turn-based role-play"),
    "wheel": RendererDefinition("wheel", "planned", "Randomizer presentation"),
}

EVALUATION_STRATEGIES: dict[
    EvaluationStrategyId, EvaluationStrategyDefinition
] = {
    "exact_choice": EvaluationStrategyDefinition(
        "exact_choice", "implemented", "Exact option-ID set"
    ),
    "normalized_text": EvaluationStrategyDefinition(
        "normalized_text", "implemented", "Trim and casefolded text"
    ),
    "accepted_set": EvaluationStrategyDefinition(
        "accepted_set", "implemented", "Text matched against accepted answers"
    ),
    "exact_order": EvaluationStrategyDefinition(
        "exact_order", "implemented", "Exact ordered ID sequence"
    ),
    "exact_matching": EvaluationStrategyDefinition(
        "exact_matching", "implemented", "Exact mapping equality"
    ),
    "rubric_planned": EvaluationStrategyDefinition(
        "rubric_planned",
        "planned",
        "Rubric-based evaluation; contract only, not implemented",
        requires_rubric=True,
    ),
    "speech_transcript": EvaluationStrategyDefinition(
        "speech_transcript", "planned", "Transcript similarity, not acoustic assessment"
    ),
    "grid_state": EvaluationStrategyDefinition(
        "grid_state", "planned", "Validated crossword/word-search grid"
    ),
    "dictionary_check": EvaluationStrategyDefinition(
        "dictionary_check", "planned", "Dictionary-validated word chain"
    ),
    "span_key": EvaluationStrategyDefinition(
        "span_key", "planned", "Selected text span against a key"
    ),
    "stateful_key": EvaluationStrategyDefinition(
        "stateful_key", "planned", "Multi-stage state plus server key"
    ),
    "multiplayer_key": EvaluationStrategyDefinition(
        "multiplayer_key", "planned", "Real-time shared game state"
    ),
}


class GameCatalogueEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z]+\.[a-z0-9_]+$")
    name: str = Field(min_length=1, max_length=120)
    category: GameCategory
    primary_skill: PrimarySkill
    base_mechanic: BaseMechanic
    composition: tuple[BaseMechanic, ...] = ()
    wrappers: tuple[MechanicWrapper, ...] = ()
    renderer_id: RendererId
    evaluation_strategy_id: EvaluationStrategyId
    media_assets_required: tuple[MediaAsset, ...] = ()
    media_assets_optional: tuple[MediaAsset, ...] = ()
    device_capabilities_required: tuple[DeviceCapability, ...] = ()
    implementation_status: ImplementationStatus = "planned"
    rubric_reference: str | None = Field(default=None, max_length=120)
    learner_input: str = ""

    @model_validator(mode="after")
    def _validate_composition(self) -> GameCatalogueEntry:
        if len(set(self.composition)) != len(self.composition):
            raise ValueError("composition mechanics must be unique")
        if self.base_mechanic in self.composition:
            raise ValueError("composition must not repeat the base mechanic")
        if len(set(self.wrappers)) != len(self.wrappers):
            raise ValueError("wrappers must be unique")
        for values, label in (
            (self.media_assets_required, "required media"),
            (self.media_assets_optional, "optional media"),
            (self.device_capabilities_required, "device capabilities"),
        ):
            if len(set(values)) != len(values):
                raise ValueError(f"{label} must be unique")
        if set(self.media_assets_required) & set(self.media_assets_optional):
            raise ValueError("media cannot be both required and optional")
        strategy = EVALUATION_STRATEGIES[self.evaluation_strategy_id]
        if strategy.requires_rubric and not self.rubric_reference:
            raise ValueError("rubric strategy requires a rubric reference")
        if self.implementation_status == "implemented":
            if RENDERERS[self.renderer_id].status != "implemented":
                raise ValueError("implemented game needs an implemented renderer")
            if strategy.status != "implemented":
                raise ValueError("implemented game needs an implemented strategy")
        return self

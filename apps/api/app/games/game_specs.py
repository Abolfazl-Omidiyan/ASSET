"""Playable mini-games built on GameArtifactV2.

These specs are the bridge between the 80-game catalogue and generation:
they constrain which round mechanic a selected game may use and describe the
exact artifact the Generator must emit.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.games.catalogue import CATALOGUE_BY_ID
from app.schemas.game import (
    ChoiceRound,
    GameArtifactV2,
    GameMechanic,
    MatchingRound,
    OrderingRound,
)


class InvalidGameSpec(ValueError):
    """The artifact does not match the selected playable game."""


@dataclass(frozen=True)
class PlayableGameSpec:
    id: str
    mechanic: GameMechanic
    rounds_min: int
    rounds_max: int
    content_instruction: str
    round_contract: str

    @property
    def catalogue_entry(self):
        return CATALOGUE_BY_ID[self.id]


PLAYABLE_GAME_SPECS: dict[str, PlayableGameSpec] = {
    "vocab.word_matching": PlayableGameSpec(
        id="vocab.word_matching",
        mechanic="matching",
        rounds_min=3,
        rounds_max=5,
        content_instruction=(
            "Create matching rounds that pair vocabulary words or phrases with "
            "their definitions or translations. Right-side targets must be unique "
            "within a round."
        ),
        round_contract=(
            '{"mechanic":"matching","prompt":"...",'
            '"interaction":{"left_items":[{"id":"l1","text":"..."}],'
            '"right_items":[{"id":"r1","text":"..."}]},'
            '"evaluation":{"correct_matches":{"l1":"r1"},"points":1}}'
        ),
    ),
    "vocab.odd_one_out": PlayableGameSpec(
        id="vocab.odd_one_out",
        mechanic="choice",
        rounds_min=4,
        rounds_max=6,
        content_instruction=(
            "Each choice round shows a group of four related items and exactly "
            "one odd item. Set multi_select to false and exactly one correct ID."
        ),
        round_contract=(
            '{"mechanic":"choice","prompt":"Which one is the odd one out?",'
            '"interaction":{"options":[{"id":"a","text":"..."}],'
            '"multi_select":false},'
            '"evaluation":{"correct_option_ids":["a"],"points":1}}'
        ),
    ),
    "vocab.synonym_challenge": PlayableGameSpec(
        id="vocab.synonym_challenge",
        mechanic="choice",
        rounds_min=4,
        rounds_max=6,
        content_instruction=(
            "Each choice round names a target word and offers candidate words. "
            "Exactly one candidate is a synonym. Keep option texts unique."
        ),
        round_contract=(
            '{"mechanic":"choice","prompt":"Choose the synonym of ...",'
            '"interaction":{"options":[{"id":"a","text":"..."}],'
            '"multi_select":false},'
            '"evaluation":{"correct_option_ids":["a"],"points":1}}'
        ),
    ),
    "vocab.antonym_challenge": PlayableGameSpec(
        id="vocab.antonym_challenge",
        mechanic="choice",
        rounds_min=4,
        rounds_max=6,
        content_instruction=(
            "Each choice round names a target word and offers candidate words. "
            "Exactly one candidate is an unambiguous antonym. Keep option texts "
            "unique."
        ),
        round_contract=(
            '{"mechanic":"choice","prompt":"Choose the antonym of ...",'
            '"interaction":{"options":[{"id":"a","text":"..."}],'
            '"multi_select":false},'
            '"evaluation":{"correct_option_ids":["a"],"points":1}}'
        ),
    ),
    "grammar.sentence_builder": PlayableGameSpec(
        id="grammar.sentence_builder",
        mechanic="ordering",
        rounds_min=3,
        rounds_max=5,
        content_instruction=(
            "Create ordering rounds from complete sentences. Items are shuffled "
            "sentence components with stable IDs; correct_order contains every "
            "item exactly once in the intended sentence order."
        ),
        round_contract=(
            '{"mechanic":"ordering","prompt":"Arrange the sentence.",'
            '"interaction":{"items":[{"id":"1","text":"..."}]},'
            '"evaluation":{"correct_order":["1"],"points":1}}'
        ),
    ),
    "grammar.fill_in_the_blanks": PlayableGameSpec(
        id="grammar.fill_in_the_blanks",
        mechanic="text_entry",
        rounds_min=4,
        rounds_max=6,
        content_instruction=(
            "Create text-entry rounds with one blank per prompt. Accepted answers "
            "must be tight, bounded alternatives, not broad paraphrases."
        ),
        round_contract=(
            '{"mechanic":"text_entry","prompt":"She ___ to school.",'
            '"interaction":{"placeholder":"missing word","max_length":100},'
            '"evaluation":{"accepted_answers":["went"],"points":1}}'
        ),
    ),
    "grammar.true_or_false": PlayableGameSpec(
        id="grammar.true_or_false",
        mechanic="choice",
        rounds_min=4,
        rounds_max=6,
        content_instruction=(
            "Each round states one grammar claim. Offer exactly two options with "
            "texts 'True' and 'False'; exactly one is correct."
        ),
        round_contract=(
            '{"mechanic":"choice","prompt":"The past of go is went.",'
            '"interaction":{"options":[{"id":"a","text":"True"},'
            '{"id":"b","text":"False"}],"multi_select":false},'
            '"evaluation":{"correct_option_ids":["a"],"points":1}}'
        ),
    ),
    "grammar.preposition_challenge": PlayableGameSpec(
        id="grammar.preposition_challenge",
        mechanic="choice",
        rounds_min=4,
        rounds_max=6,
        content_instruction=(
            "Each prompt is a sentence with one missing preposition. Provide "
            "unique preposition options and exactly one correct ID."
        ),
        round_contract=(
            '{"mechanic":"choice","prompt":"She arrived ___ noon.",'
            '"interaction":{"options":[{"id":"a","text":"at"},'
            '{"id":"b","text":"on"}],"multi_select":false},'
            '"evaluation":{"correct_option_ids":["a"],"points":1}}'
        ),
    ),
    "grammar.article_challenge": PlayableGameSpec(
        id="grammar.article_challenge",
        mechanic="choice",
        rounds_min=4,
        rounds_max=6,
        content_instruction=(
            "Each prompt needs an article choice. Include an explicit 'no article' "
            "option when zero article is intended; never omit a possible choice. "
            "Exactly one option is correct."
        ),
        round_contract=(
            '{"mechanic":"choice","prompt":"She is ___ teacher.",'
            '"interaction":{"options":[{"id":"a","text":"a"},'
            '{"id":"b","text":"an"},{"id":"c","text":"the"},'
            '{"id":"d","text":"no article"}],"multi_select":false},'
            '"evaluation":{"correct_option_ids":["a"],"points":1}}'
        ),
    ),
    "reading.story_sequencing": PlayableGameSpec(
        id="reading.story_sequencing",
        mechanic="ordering",
        rounds_min=3,
        rounds_max=5,
        content_instruction=(
            "Each round is a short story or event list with at least three items. "
            "Items are shuffled; correct_order is the complete chronological order."
        ),
        round_contract=(
            '{"mechanic":"ordering","prompt":"Put the story in order.",'
            '"interaction":{"items":[{"id":"1","text":"First event"},'
            '{"id":"2","text":"Second event"},{"id":"3","text":"Third event"}]},'
            '"evaluation":{"correct_order":["1","2","3"],"points":1}}'
        ),
    ),
    "reading.reading_comprehension_quiz": PlayableGameSpec(
        id="reading.reading_comprehension_quiz",
        mechanic="choice",
        rounds_min=3,
        rounds_max=5,
        content_instruction=(
            "Put the complete reading passage in artifact.instructions. Each "
            "choice round asks one comprehension question about that passage and "
            "has exactly one correct option."
        ),
        round_contract=(
            '{"mechanic":"choice","prompt":"What is the main idea?",'
            '"interaction":{"options":[{"id":"a","text":"..."},'
            '{"id":"b","text":"..."}],"multi_select":false},'
            '"evaluation":{"correct_option_ids":["a"],"points":1}}'
        ),
    ),
}


def get_playable_game_spec(game_type: str | None) -> PlayableGameSpec | None:
    return PLAYABLE_GAME_SPECS.get(game_type or "")


def playable_game_types() -> tuple[str, ...]:
    return tuple(PLAYABLE_GAME_SPECS)


def generation_guidance(
    game_type: str, item_count: int | None = None
) -> str:
    spec = get_playable_game_spec(game_type)
    if spec is None:
        raise ValueError(f"Game type is not supported for generation: {game_type}")
    entry = spec.catalogue_entry
    if item_count is not None and spec.rounds_min <= item_count <= spec.rounds_max:
        # The user pinned an item count ("exactly these 5 words"); honour it
        # instead of letting the model pick any count inside the range.
        rounds_line = f"- Produce exactly {item_count} rounds.\n"
    else:
        rounds_line = f"- Produce {spec.rounds_min}-{spec.rounds_max} rounds.\n"
    return (
        "\nMINI-GAME CONTRACT (must follow exactly):\n"
        f"- Selected game: {entry.name} ({entry.id})\n"
        f"- category: {entry.category}; skill: {entry.primary_skill}\n"
        "- artifact.type = game; artifact.schema_version = 2\n"
        f"- artifact.game_type = {entry.id}\n"
        f"- Every round mechanic must be {spec.mechanic}.\n"
        f"{rounds_line}"
        f"- {spec.content_instruction}\n"
        f"- Round shape: {spec.round_contract}\n"
        "- Put answer keys and points only inside each round's evaluation object.\n"
        "- Put learner-visible prompts, options, items and media in interaction.\n"
        "- artifact must contain exactly these top-level keys: type, schema_version, "
        "game_type, category, skill, title, instructions, rounds. Each round must "
        "contain exactly: mechanic, prompt, interaction, evaluation (hint optional). "
        "Do not add any other keys anywhere.\n"
    )


def validate_game_content_for_type(
    artifact: GameArtifactV2, game_type: str | None
) -> None:
    if not game_type:
        return
    spec = get_playable_game_spec(game_type)
    if spec is None:
        raise ValueError(f"Game type is not supported for generation: {game_type}")
    entry = spec.catalogue_entry
    if artifact.game_type != game_type:
        raise ValueError("Artifact game_type does not match the selected game")
    if entry.base_mechanic != spec.mechanic:
        raise ValueError("Catalogue mechanic no longer matches the game spec")
    if not spec.rounds_min <= len(artifact.rounds) <= spec.rounds_max:
        raise ValueError(
            f"{entry.name} needs {spec.rounds_min}-{spec.rounds_max} rounds"
        )

    for round_ in artifact.rounds:
        if round_.mechanic != spec.mechanic:
            raise ValueError(
                f"{entry.name} rounds must use the {spec.mechanic} mechanic"
            )

    if spec.mechanic == "choice":
        for round_ in artifact.rounds:
            if not isinstance(round_, ChoiceRound):
                raise InvalidGameSpec("Choice round is required")
            option_texts = [option.text for option in round_.interaction.options]
            if len(set(option_texts)) != len(option_texts):
                raise ValueError("Choice option text must be unique within a round")

    if game_type == "vocab.word_matching":
        for round_ in artifact.rounds:
            if not isinstance(round_, MatchingRound):
                raise InvalidGameSpec("Matching round is required")
            left_texts = [item.text for item in round_.interaction.left_items]
            right_texts = [item.text for item in round_.interaction.right_items]
            if len(set(left_texts)) != len(left_texts):
                raise ValueError("Matching left text must be unique")
            if len(set(right_texts)) != len(right_texts):
                raise ValueError("Matching right text must be unique")
            targets = list(round_.evaluation.correct_matches.values())
            if len(set(targets)) != len(targets):
                raise ValueError("Matching targets must be unambiguous")

    if game_type == "grammar.true_or_false":
        for round_ in artifact.rounds:
            if not isinstance(round_, ChoiceRound):
                raise InvalidGameSpec("Choice round is required")
            texts = {
                option.text.strip().casefold()
                for option in round_.interaction.options
            }
            if texts != {"true", "false"}:
                raise ValueError("True or False needs exactly True and False options")

    if game_type == "reading.story_sequencing":
        for round_ in artifact.rounds:
            if not isinstance(round_, OrderingRound):
                raise InvalidGameSpec("Ordering round is required")
            if len(round_.interaction.items) < 3:
                raise ValueError("Story sequencing needs at least three events")

    if (
        game_type == "reading.reading_comprehension_quiz"
        and len(artifact.instructions.strip()) < 20
    ):
        raise ValueError("Reading comprehension requires a passage")

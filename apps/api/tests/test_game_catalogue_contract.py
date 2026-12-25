"""Phase 2A.2B: typed catalogue and bounded mechanic composition."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.games.catalogue import (
    CATALOGUE_BY_ID,
    GAME_CATALOGUE,
    category_counts,
    validate_catalogue,
)
from app.games.contracts import (
    EVALUATION_STRATEGIES,
    RENDERERS,
    GameCatalogueEntry,
)

EXPECTED_NAMES = {
    "vocabulary": (
        "Word Matching", "Word Scramble", "Missing Letters", "Picture Quiz",
        "Word Association", "Odd One Out", "Synonym Challenge",
        "Antonym Challenge", "Vocabulary Race", "Word Classification",
        "Word Formation", "Guess the Word", "Crossword Puzzle", "Word Search",
        "Hangman",
    ),
    "grammar": (
        "Sentence Builder", "Fill in the Blanks", "Grammar Detective",
        "Tense Challenge", "True or False", "Sentence Transformation",
        "Error Correction", "Question Builder", "Preposition Challenge",
        "Article Challenge", "Verb Conjugation", "Conditional Challenge",
        "Passive Voice Challenge", "Sentence Completion", "Grammar Quiz",
    ),
    "listening": (
        "Listen and Choose", "Audio Dictation", "Listen and Repeat",
        "Listen and Match", "Sound Detective", "Listen and Arrange",
        "Missing Words", "Who Is Speaking?", "Listen and Guess",
        "Accent Challenge",
    ),
    "reading": (
        "Reading Detective", "Story Sequencing", "Reading Comprehension Quiz",
        "Find the Evidence", "Inference Challenge", "Main Idea Challenge",
        "Skimming Challenge", "Scanning Challenge", "Headline Matching",
        "Missing Sentence",
    ),
    "speaking": (
        "Pronunciation Challenge", "Tongue Twister", "Describe the Picture",
        "Role-play Challenge", "Speak for 30 Seconds", "Question and Answer",
        "Storytelling Challenge", "Shadowing Challenge", "Minimal Pairs",
        "Conversation Completion",
    ),
    "integrated": (
        "Vocabulary Treasure Hunt", "Speed Challenge", "Mini Escape Room",
        "Spin the Wheel", "Grammar Boss Battle", "Daily Language Challenge",
        "Mystery Word", "Virtual Scavenger Hunt", "Language Memory Game",
        "Quiz Battle", "Word Chain", "Sentence Race", "Story Completion",
        "Find the Mistake", "Situation Challenge", "Emoji Vocabulary Quiz",
        "Dialogue Ordering", "Mystery Story", "Timed Challenge",
        "Final Boss Quiz",
    ),
}


def test_manager_names_and_categories_are_preserved():
    actual = {
        category: tuple(
            entry.name for entry in GAME_CATALOGUE if entry.category == category
        )
        for category in EXPECTED_NAMES
    }
    assert actual == EXPECTED_NAMES


def test_catalogue_is_complete_and_valid():
    validate_catalogue()
    assert len(GAME_CATALOGUE) == 80
    assert len({entry.id for entry in GAME_CATALOGUE}) == 80
    assert category_counts() == {
        "vocabulary": 15,
        "grammar": 15,
        "listening": 10,
        "reading": 10,
        "speaking": 10,
        "integrated": 20,
    }
    implemented = {
        entry.id
        for entry in GAME_CATALOGUE
        if entry.implementation_status == "implemented"
    }
    assert implemented == {
        "vocab.word_matching",
        "vocab.odd_one_out",
        "vocab.synonym_challenge",
        "vocab.antonym_challenge",
        "vocab.word_scramble",
        "vocab.word_association",
        "vocab.word_formation",
        "vocab.guess_the_word",
        "grammar.sentence_builder",
        "grammar.fill_in_the_blanks",
        "grammar.true_or_false",
        "grammar.preposition_challenge",
        "grammar.article_challenge",
        "grammar.tense_challenge",
        "grammar.sentence_transformation",
        "grammar.error_correction",
        "grammar.question_builder",
        "grammar.verb_conjugation",
        "grammar.conditional_challenge",
        "grammar.passive_voice_challenge",
        "grammar.grammar_quiz",
        "reading.story_sequencing",
        "reading.reading_comprehension_quiz",
        "integrated.mystery_word",
        "integrated.emoji_vocabulary_quiz",
        "integrated.dialogue_ordering",
        "reading.main_idea_challenge",
        "reading.scanning_challenge",
        "reading.headline_matching",
        "reading.missing_sentence",
    }
    assert sum(
        entry.implementation_status == "planned" for entry in GAME_CATALOGUE
    ) == 50


def test_classification_game_remains_deferred():
    entry = CATALOGUE_BY_ID["vocab.word_classification"]
    assert entry.implementation_status == "planned"
    assert RENDERERS["classification"].status == "planned"


def test_renderer_and_evaluation_ids_resolve():
    for entry in GAME_CATALOGUE:
        assert entry.renderer_id in RENDERERS
        assert entry.evaluation_strategy_id in EVALUATION_STRATEGIES


def test_timed_games_compose_wrapper_with_base_mechanics():
    race = CATALOGUE_BY_ID["vocab.vocabulary_race"]
    assert race.wrappers == ("timed",)
    assert race.base_mechanic == "choice"
    assert "text_entry" in race.composition

    sentence_race = CATALOGUE_BY_ID["integrated.sentence_race"]
    assert sentence_race.wrappers == ("timed",)
    assert sentence_race.base_mechanic == "ordering"

    speak = CATALOGUE_BY_ID["speaking.speak_for_30_seconds"]
    assert speak.wrappers == ("timed",)
    assert speak.base_mechanic == "speech"

    escape = CATALOGUE_BY_ID["integrated.mini_escape_room"]
    assert escape.wrappers == ("story",)
    assert escape.base_mechanic == "choice"
    assert {"text_entry", "ordering", "matching"} <= set(escape.composition)


def test_media_assets_and_device_capabilities_are_distinct():
    picture = CATALOGUE_BY_ID["vocab.picture_quiz"]
    assert picture.media_assets_required == ("image",)
    assert picture.device_capabilities_required == ()

    repeat = CATALOGUE_BY_ID["listening.listen_and_repeat"]
    assert repeat.media_assets_required == ("audio", "transcript")
    assert repeat.device_capabilities_required == (
        "audio_playback",
        "microphone",
        "speech_recognition",
    )

    pronounce = CATALOGUE_BY_ID["speaking.pronunciation_challenge"]
    assert pronounce.media_assets_required == ()
    assert pronounce.device_capabilities_required == (
        "microphone",
        "speech_recognition",
    )


def test_composition_is_bounded_and_does_not_repeat_base():
    data = CATALOGUE_BY_ID["vocab.vocabulary_race"].model_dump()
    data["composition"] = ("choice",)
    with pytest.raises(ValidationError):
        GameCatalogueEntry.model_validate(data)

    data = CATALOGUE_BY_ID["vocab.vocabulary_race"].model_dump()
    data["wrappers"] = ("timed", "timed")
    with pytest.raises(ValidationError):
        GameCatalogueEntry.model_validate(data)


def test_rubric_contract_is_explicitly_planned():
    entry = CATALOGUE_BY_ID["reading.inference_challenge"]
    assert entry.evaluation_strategy_id == "rubric_planned"
    assert entry.rubric_reference == "rubric.reading.inference"
    assert EVALUATION_STRATEGIES["rubric_planned"].status == "planned"
    assert EVALUATION_STRATEGIES["rubric_planned"].requires_rubric is True

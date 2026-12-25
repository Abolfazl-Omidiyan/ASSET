"""Canonical typed 80-game catalogue from the manager's requirements.

Every game is ``planned``: shared mechanics may exist, but no individual game
is claimed implemented. Composition is bounded: one base mechanic, optional
additional mechanics, and optional wrappers such as timed or story.

Wrappers are planning metadata only. Current V2 artifacts do not execute
timed/story/boss/daily/multiplayer wrapper behavior, and declaring a wrapper
does not mean that runtime exists. Wrapper configuration and execution must be
designed before games depending on them are implemented.
"""

from __future__ import annotations

from app.games.contracts import (
    EVALUATION_STRATEGIES,
    RENDERERS,
    BaseMechanic,
    DeviceCapability,
    EvaluationStrategyId,
    GameCatalogueEntry,
    ImplementationStatus,
    MechanicWrapper,
    MediaAsset,
    PrimarySkill,
    RendererId,
)
from app.schemas.game import GameCategory

CATEGORY_ORDER = (
    "vocabulary",
    "grammar",
    "listening",
    "reading",
    "speaking",
    "integrated",
)


def _e(
    game_id: str,
    name: str,
    category: GameCategory,
    primary_skill: PrimarySkill,
    base_mechanic: BaseMechanic,
    evaluation_strategy_id: EvaluationStrategyId,
    renderer_id: RendererId,
    *,
    learner_input: str,
    composition: tuple[BaseMechanic, ...] = (),
    wrappers: tuple[MechanicWrapper, ...] = (),
    media_required: tuple[MediaAsset, ...] = (),
    media_optional: tuple[MediaAsset, ...] = (),
    devices: tuple[DeviceCapability, ...] = (),
    rubric_reference: str | None = None,
    implementation_status: ImplementationStatus = "planned",
) -> GameCatalogueEntry:
    return GameCatalogueEntry(
        id=game_id,
        name=name,
        category=category,
        primary_skill=primary_skill,
        base_mechanic=base_mechanic,
        composition=composition,
        wrappers=wrappers,
        renderer_id=renderer_id,
        evaluation_strategy_id=evaluation_strategy_id,
        media_assets_required=media_required,
        media_assets_optional=media_optional,
        device_capabilities_required=devices,
        implementation_status=implementation_status,
        rubric_reference=rubric_reference,
        learner_input=learner_input,
    )


GAME_CATALOGUE: tuple[GameCatalogueEntry, ...] = (
    # --- Vocabulary (15) ---
    _e("vocab.word_matching", "Word Matching", "vocabulary", "Vocabulary", "matching", "exact_matching", "matching", learner_input="select word-meaning pairs", implementation_status="implemented"),
    _e("vocab.word_scramble", "Word Scramble", "vocabulary", "Vocabulary", "text_entry", "normalized_text", "text_entry", learner_input="type the unscrambled word", implementation_status="implemented"),
    _e("vocab.missing_letters", "Missing Letters", "vocabulary", "Vocabulary", "cloze", "normalized_text", "text_entry", learner_input="complete the missing letters"),
    _e("vocab.picture_quiz", "Picture Quiz", "vocabulary", "Vocabulary", "choice", "exact_choice", "choice", learner_input="choose the word for the image", media_required=("image",)),
    _e("vocab.word_association", "Word Association", "vocabulary", "Vocabulary", "text_entry", "accepted_set", "text_entry", learner_input="list associated words", implementation_status="implemented"),
    _e("vocab.odd_one_out", "Odd One Out", "vocabulary", "Vocabulary", "choice", "exact_choice", "choice", learner_input="choose the unrelated item", implementation_status="implemented"),
    _e("vocab.synonym_challenge", "Synonym Challenge", "vocabulary", "Vocabulary", "choice", "exact_choice", "choice", learner_input="choose a synonym", implementation_status="implemented"),
    _e("vocab.antonym_challenge", "Antonym Challenge", "vocabulary", "Vocabulary", "choice", "exact_choice", "choice", learner_input="choose an antonym", implementation_status="implemented"),
    _e("vocab.vocabulary_race", "Vocabulary Race", "vocabulary", "Vocabulary", "choice", "exact_choice", "choice", learner_input="answer rapid vocabulary items", composition=("text_entry",), wrappers=("timed",)),
    _e("vocab.word_classification", "Word Classification", "vocabulary", "Vocabulary", "classification", "exact_matching", "classification", learner_input="group words into categories"),
    _e("vocab.word_formation", "Word Formation", "vocabulary", "Vocabulary", "text_entry", "accepted_set", "text_entry", learner_input="type the derived word", implementation_status="implemented"),
    _e("vocab.guess_the_word", "Guess the Word", "vocabulary", "Vocabulary", "text_entry", "normalized_text", "text_entry", learner_input="guess from clues or letters", implementation_status="implemented"),
    _e("vocab.crossword_puzzle", "Crossword Puzzle", "vocabulary", "Vocabulary", "grid", "grid_state", "grid", learner_input="enter letters in the grid"),
    _e("vocab.word_search", "Word Search", "vocabulary", "Vocabulary", "grid", "grid_state", "grid", learner_input="select hidden words"),
    _e("vocab.hangman", "Hangman", "vocabulary", "Vocabulary", "letter_state", "stateful_key", "hangman", learner_input="guess letters"),

    # --- Grammar (15) ---
    _e("grammar.sentence_builder", "Sentence Builder", "grammar", "Grammar", "ordering", "exact_order", "ordering", learner_input="arrange word tokens", implementation_status="implemented"),
    _e("grammar.fill_in_the_blanks", "Fill in the Blanks", "grammar", "Grammar", "text_entry", "normalized_text", "text_entry", learner_input="type the missing word", implementation_status="implemented"),
    _e("grammar.grammar_detective", "Grammar Detective", "grammar", "Grammar", "span_selection", "span_key", "span_selection", learner_input="select the erroneous span"),
    _e("grammar.tense_challenge", "Tense Challenge", "grammar", "Grammar", "choice", "exact_choice", "choice", learner_input="identify the tense", implementation_status="implemented"),
    _e("grammar.true_or_false", "True or False", "grammar", "Grammar", "choice", "exact_choice", "choice", learner_input="judge the sentence", implementation_status="implemented"),
    _e("grammar.sentence_transformation", "Sentence Transformation", "grammar", "Grammar", "text_entry", "accepted_set", "text_entry", learner_input="rewrite the sentence", implementation_status="implemented"),
    _e("grammar.error_correction", "Error Correction", "grammar", "Grammar", "text_entry", "accepted_set", "text_entry", learner_input="correct the sentence", implementation_status="implemented"),
    _e("grammar.question_builder", "Question Builder", "grammar", "Grammar", "ordering", "exact_order", "ordering", learner_input="build a question", implementation_status="implemented"),
    _e("grammar.preposition_challenge", "Preposition Challenge", "grammar", "Grammar", "choice", "exact_choice", "choice", learner_input="choose the preposition", implementation_status="implemented"),
    _e("grammar.article_challenge", "Article Challenge", "grammar", "Grammar", "choice", "exact_choice", "choice", learner_input="choose the article", implementation_status="implemented"),
    _e("grammar.verb_conjugation", "Verb Conjugation", "grammar", "Grammar", "text_entry", "accepted_set", "text_entry", learner_input="type the conjugated form", implementation_status="implemented"),
    _e("grammar.conditional_challenge", "Conditional Challenge", "grammar", "Grammar", "text_entry", "accepted_set", "text_entry", learner_input="transform the conditional", implementation_status="implemented"),
    _e("grammar.passive_voice_challenge", "Passive Voice Challenge", "grammar", "Grammar", "text_entry", "accepted_set", "text_entry", learner_input="transform active and passive", implementation_status="implemented"),
    _e("grammar.sentence_completion", "Sentence Completion", "grammar", "Grammar", "cloze", "normalized_text", "text_entry", learner_input="complete the sentence"),
    _e("grammar.grammar_quiz", "Grammar Quiz", "grammar", "Grammar", "choice", "exact_choice", "choice", learner_input="answer grammar MCQs", implementation_status="implemented"),

    # --- Listening (10) ---
    _e("listening.listen_and_choose", "Listen and Choose", "listening", "Listening", "choice", "exact_choice", "choice", learner_input="choose after listening", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.audio_dictation", "Audio Dictation", "listening", "Listening", "text_entry", "normalized_text", "text_entry", learner_input="transcribe the audio", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.listen_and_repeat", "Listen and Repeat", "listening", "Listening", "speech", "speech_transcript", "speech", learner_input="repeat what was heard", media_required=("audio", "transcript"), devices=("audio_playback", "microphone", "speech_recognition")),
    _e("listening.listen_and_match", "Listen and Match", "listening", "Listening", "matching", "exact_matching", "matching", learner_input="match audio to words or images", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.sound_detective", "Sound Detective", "listening", "Listening", "choice", "exact_choice", "choice", learner_input="identify the sound or word", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.listen_and_arrange", "Listen and Arrange", "listening", "Listening", "ordering", "exact_order", "ordering", learner_input="order what was heard", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.missing_words", "Missing Words", "listening", "Listening", "text_entry", "normalized_text", "text_entry", learner_input="fill words missing from audio", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.who_is_speaking", "Who Is Speaking?", "listening", "Listening", "choice", "exact_choice", "choice", learner_input="identify the speaker", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.listen_and_guess", "Listen and Guess", "listening", "Listening", "choice", "exact_choice", "choice", learner_input="infer the topic", media_required=("audio", "transcript"), devices=("audio_playback",)),
    _e("listening.accent_challenge", "Accent Challenge", "listening", "Listening", "choice", "exact_choice", "choice", learner_input="identify the accent", media_required=("audio", "transcript"), devices=("audio_playback",)),

    # --- Reading (10) ---
    _e("reading.reading_detective", "Reading Detective", "reading", "Reading", "span_selection", "span_key", "span_selection", learner_input="select evidence to solve the mystery", composition=("text_entry",), media_required=("passage",)),
    _e("reading.story_sequencing", "Story Sequencing", "reading", "Reading", "ordering", "exact_order", "ordering", learner_input="order story events", media_required=("passage",), implementation_status="implemented"),
    _e("reading.reading_comprehension_quiz", "Reading Comprehension Quiz", "reading", "Reading", "choice", "exact_choice", "choice", learner_input="answer comprehension MCQs", media_required=("passage",), implementation_status="implemented"),
    _e("reading.find_the_evidence", "Find the Evidence", "reading", "Reading", "span_selection", "span_key", "span_selection", learner_input="select the supporting span", media_required=("passage",)),
    _e("reading.inference_challenge", "Inference Challenge", "reading", "Reading", "text_entry", "rubric_planned", "text_entry", learner_input="explain an inference", media_required=("passage",), rubric_reference="rubric.reading.inference"),
    _e("reading.main_idea_challenge", "Main Idea Challenge", "reading", "Reading", "choice", "exact_choice", "choice", learner_input="identify the main idea", media_required=("passage",), implementation_status="implemented"),
    _e("reading.skimming_challenge", "Skimming Challenge", "reading", "Reading", "choice", "exact_choice", "choice", learner_input="answer a timed gist question", wrappers=("timed",), media_required=("passage",)),
    _e("reading.scanning_challenge", "Scanning Challenge", "reading", "Reading", "text_entry", "normalized_text", "text_entry", learner_input="find specific information", media_required=("passage",), implementation_status="implemented"),
    _e("reading.headline_matching", "Headline Matching", "reading", "Reading", "matching", "exact_matching", "matching", learner_input="match headlines to texts", media_required=("passage",), implementation_status="implemented"),
    _e("reading.missing_sentence", "Missing Sentence", "reading", "Reading", "choice", "exact_choice", "choice", learner_input="choose the missing sentence", media_required=("passage",), implementation_status="implemented"),

    # --- Speaking and Pronunciation (10) ---
    _e("speaking.pronunciation_challenge", "Pronunciation Challenge", "speaking", "Speaking & Pronunciation", "speech", "speech_transcript", "speech", learner_input="read the target aloud", devices=("microphone", "speech_recognition")),
    _e("speaking.tongue_twister", "Tongue Twister", "speaking", "Speaking & Pronunciation", "speech", "speech_transcript", "speech", learner_input="read the tongue twister", devices=("microphone", "speech_recognition")),
    _e("speaking.describe_the_picture", "Describe the Picture", "speaking", "Speaking & Pronunciation", "speech", "rubric_planned", "speech", learner_input="describe the image", media_required=("image",), devices=("microphone", "speech_recognition"), rubric_reference="rubric.speaking.picture_description"),
    _e("speaking.role_play_challenge", "Role-play Challenge", "speaking", "Speaking & Pronunciation", "dialogue", "rubric_planned", "dialogue", learner_input="respond in role", composition=("speech",), devices=("microphone", "speech_recognition"), rubric_reference="rubric.speaking.role_play"),
    _e("speaking.speak_for_30_seconds", "Speak for 30 Seconds", "speaking", "Speaking & Pronunciation", "speech", "rubric_planned", "speech", learner_input="speak for thirty seconds", wrappers=("timed",), devices=("microphone", "speech_recognition"), rubric_reference="rubric.speaking.monologue"),
    _e("speaking.question_and_answer", "Question and Answer", "speaking", "Speaking & Pronunciation", "speech", "speech_transcript", "speech", learner_input="answer the question aloud", composition=("text_entry",), devices=("microphone", "speech_recognition")),
    _e("speaking.storytelling_challenge", "Storytelling Challenge", "speaking", "Speaking & Pronunciation", "speech", "rubric_planned", "speech", learner_input="tell a story", devices=("microphone", "speech_recognition"), rubric_reference="rubric.speaking.storytelling"),
    _e("speaking.shadowing_challenge", "Shadowing Challenge", "speaking", "Speaking & Pronunciation", "speech", "speech_transcript", "speech", learner_input="shadow the audio", media_required=("audio", "transcript"), devices=("audio_playback", "microphone", "speech_recognition")),
    _e("speaking.minimal_pairs", "Minimal Pairs", "speaking", "Speaking & Pronunciation", "choice", "exact_choice", "choice", learner_input="distinguish and pronounce the pair", composition=("speech",), media_required=("audio", "transcript"), devices=("audio_playback", "microphone", "speech_recognition")),
    _e("speaking.conversation_completion", "Conversation Completion", "speaking", "Speaking & Pronunciation", "dialogue", "rubric_planned", "dialogue", learner_input="complete the dialogue", composition=("text_entry",), devices=("microphone", "speech_recognition"), rubric_reference="rubric.speaking.conversation"),

    # --- Integrated and Creative (20) ---
    _e("integrated.vocabulary_treasure_hunt", "Vocabulary Treasure Hunt", "integrated", "Integrated", "choice", "stateful_key", "choice", learner_input="navigate stages and solve vocabulary tasks", composition=("text_entry", "matching"), wrappers=("story",)),
    _e("integrated.speed_challenge", "Speed Challenge", "integrated", "Integrated", "choice", "exact_choice", "choice", learner_input="complete rapid mixed tasks", composition=("text_entry", "ordering", "matching"), wrappers=("timed",)),
    _e("integrated.mini_escape_room", "Mini Escape Room", "integrated", "Integrated", "choice", "stateful_key", "choice", learner_input="solve staged puzzles", composition=("text_entry", "ordering", "matching"), wrappers=("story",)),
    _e("integrated.spin_the_wheel", "Spin the Wheel", "integrated", "Integrated", "choice", "exact_choice", "wheel", learner_input="spin then answer the selected task", wrappers=("randomizer",)),
    _e("integrated.grammar_boss_battle", "Grammar Boss Battle", "integrated", "Integrated", "choice", "stateful_key", "choice", learner_input="answer to reduce boss HP", composition=("text_entry",), wrappers=("story", "boss")),
    _e("integrated.daily_language_challenge", "Daily Language Challenge", "integrated", "Integrated", "choice", "stateful_key", "choice", learner_input="complete the daily task", composition=("text_entry",), wrappers=("daily",)),
    _e("integrated.mystery_word", "Mystery Word", "integrated", "Integrated", "text_entry", "normalized_text", "text_entry", learner_input="guess the mystery word", implementation_status="implemented"),
    _e("integrated.virtual_scavenger_hunt", "Virtual Scavenger Hunt", "integrated", "Integrated", "matching", "stateful_key", "matching", learner_input="explore and match scene items", composition=("choice",), wrappers=("story",), media_required=("image",)),
    _e("integrated.language_memory_game", "Language Memory Game", "integrated", "Integrated", "memory", "exact_matching", "memory", learner_input="flip and match pairs"),
    _e("integrated.quiz_battle", "Quiz Battle", "integrated", "Integrated", "choice", "multiplayer_key", "choice", learner_input="answer against an opponent", wrappers=("multiplayer",)),
    _e("integrated.word_chain", "Word Chain", "integrated", "Integrated", "text_entry", "dictionary_check", "text_entry", learner_input="continue the word chain"),
    _e("integrated.sentence_race", "Sentence Race", "integrated", "Integrated", "ordering", "exact_order", "ordering", learner_input="build sentences quickly", composition=("text_entry",), wrappers=("timed",)),
    _e("integrated.story_completion", "Story Completion", "integrated", "Integrated", "text_entry", "rubric_planned", "text_entry", learner_input="complete the narrative", rubric_reference="rubric.integrated.story_completion"),
    _e("integrated.find_the_mistake", "Find the Mistake", "integrated", "Integrated", "span_selection", "span_key", "span_selection", learner_input="locate the error", composition=("text_entry",)),
    _e("integrated.situation_challenge", "Situation Challenge", "integrated", "Integrated", "choice", "rubric_planned", "choice", learner_input="choose a response in context", composition=("dialogue",), rubric_reference="rubric.integrated.situation"),
    _e("integrated.emoji_vocabulary_quiz", "Emoji Vocabulary Quiz", "integrated", "Integrated", "choice", "exact_choice", "choice", learner_input="guess the word from emoji", implementation_status="implemented"),
    _e("integrated.dialogue_ordering", "Dialogue Ordering", "integrated", "Integrated", "ordering", "exact_order", "ordering", learner_input="order dialogue turns", implementation_status="implemented"),
    _e("integrated.mystery_story", "Mystery Story", "integrated", "Integrated", "text_entry", "rubric_planned", "text_entry", learner_input="solve the mystery", composition=("choice",), wrappers=("story",), rubric_reference="rubric.integrated.mystery"),
    _e("integrated.timed_challenge", "Timed Challenge", "integrated", "Integrated", "choice", "exact_choice", "choice", learner_input="complete mixed timed tasks", composition=("text_entry", "ordering", "matching"), wrappers=("timed",)),
    _e("integrated.final_boss_quiz", "Final Boss Quiz", "integrated", "Integrated", "choice", "stateful_key", "choice", learner_input="complete the multi-skill final quiz", composition=("text_entry", "ordering", "matching"), wrappers=("boss",)),
)

CATALOGUE_BY_ID = {entry.id: entry for entry in GAME_CATALOGUE}


def catalogue_payload() -> list[dict]:
    """Teacher/learner-safe catalogue listing (entries are definitions only;
    they contain no answer material)."""
    return [
        {
            "id": e.id,
            "name": e.name,
            "category": e.category,
            "skill": e.primary_skill,
            "mechanic": e.base_mechanic,
            "renderer": e.renderer_id,
            "evaluation": e.evaluation_strategy_id,
            "learner_input": e.learner_input,
            "implementation_status": e.implementation_status,
        }
        for e in GAME_CATALOGUE
    ]


def get_game_type(game_type: str) -> GameCatalogueEntry | None:
    return CATALOGUE_BY_ID.get(game_type)


def category_counts() -> dict[str, int]:
    counts = {category: 0 for category in CATEGORY_ORDER}
    for entry in GAME_CATALOGUE:
        counts[entry.category] += 1
    return counts


def validate_catalogue() -> None:
    """Assert the canonical invariants; called by tests and import-time checks."""
    if len(GAME_CATALOGUE) != 80 or len(CATALOGUE_BY_ID) != 80:
        raise ValueError("Catalogue must contain exactly 80 unique games")
    if category_counts() != {
        "vocabulary": 15,
        "grammar": 15,
        "listening": 10,
        "reading": 10,
        "speaking": 10,
        "integrated": 20,
    }:
        raise ValueError("Catalogue category counts are incorrect")
    for entry in GAME_CATALOGUE:
        if entry.renderer_id not in RENDERERS:
            raise ValueError(f"Unknown renderer for {entry.id}")
        if entry.evaluation_strategy_id not in EVALUATION_STRATEGIES:
            raise ValueError(f"Unknown evaluation strategy for {entry.id}")

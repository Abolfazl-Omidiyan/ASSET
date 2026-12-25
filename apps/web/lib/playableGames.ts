import type { GameMechanic } from "@/components/games/types";

/** Games supported by the current runtime and generation flow. */
export const PLAYABLE_GAMES = [
  { id: "vocab.word_matching", name: "Word Matching", mechanic: "matching" },
  { id: "vocab.word_scramble", name: "Word Scramble", mechanic: "text_entry" },
  { id: "vocab.word_association", name: "Word Association", mechanic: "text_entry" },
  { id: "vocab.word_formation", name: "Word Formation", mechanic: "text_entry" },
  { id: "vocab.guess_the_word", name: "Guess the Word", mechanic: "text_entry" },
  { id: "grammar.tense_challenge", name: "Tense Challenge", mechanic: "choice" },
  { id: "grammar.sentence_transformation", name: "Sentence Transformation", mechanic: "text_entry" },
  { id: "grammar.error_correction", name: "Error Correction", mechanic: "text_entry" },
  { id: "grammar.question_builder", name: "Question Builder", mechanic: "ordering" },
  { id: "grammar.verb_conjugation", name: "Verb Conjugation", mechanic: "text_entry" },
  { id: "grammar.conditional_challenge", name: "Conditional Challenge", mechanic: "text_entry" },
  { id: "grammar.passive_voice_challenge", name: "Passive Voice Challenge", mechanic: "text_entry" },
  { id: "grammar.grammar_quiz", name: "Grammar Quiz", mechanic: "choice" },
  { id: "integrated.mystery_word", name: "Mystery Word", mechanic: "text_entry" },
  { id: "integrated.emoji_vocabulary_quiz", name: "Emoji Vocabulary Quiz", mechanic: "choice" },
  { id: "integrated.dialogue_ordering", name: "Dialogue Ordering", mechanic: "ordering" },
  { id: "reading.main_idea_challenge", name: "Main Idea Challenge", mechanic: "choice" },
  { id: "reading.scanning_challenge", name: "Scanning Challenge", mechanic: "text_entry" },
  { id: "reading.headline_matching", name: "Headline Matching", mechanic: "matching" },
  { id: "reading.missing_sentence", name: "Missing Sentence", mechanic: "choice" },
  { id: "vocab.odd_one_out", name: "Odd One Out", mechanic: "choice" },
  { id: "vocab.synonym_challenge", name: "Synonym Challenge", mechanic: "choice" },
  { id: "vocab.antonym_challenge", name: "Antonym Challenge", mechanic: "choice" },
  { id: "grammar.sentence_builder", name: "Sentence Builder", mechanic: "ordering" },
  { id: "grammar.fill_in_the_blanks", name: "Fill in the Blanks", mechanic: "text_entry" },
  { id: "grammar.true_or_false", name: "True or False", mechanic: "choice" },
  { id: "grammar.preposition_challenge", name: "Preposition Challenge", mechanic: "choice" },
  { id: "grammar.article_challenge", name: "Article Challenge", mechanic: "choice" },
  { id: "reading.story_sequencing", name: "Story Sequencing", mechanic: "ordering" },
  { id: "reading.reading_comprehension_quiz", name: "Reading Comprehension Quiz", mechanic: "choice" },
] as const satisfies ReadonlyArray<{
  id: string;
  name: string;
  mechanic: GameMechanic;
}>;

export const PLAYABLE_GAME_MECHANICS: Record<string, GameMechanic> =
  Object.fromEntries(PLAYABLE_GAMES.map((game) => [game.id, game.mechanic]));

import type { GameMechanic } from "@/components/games/types";

/** Games supported by the current runtime and generation flow. */
export const PLAYABLE_GAMES = [
  { id: "vocab.word_matching", name: "Word Matching", mechanic: "matching" },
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

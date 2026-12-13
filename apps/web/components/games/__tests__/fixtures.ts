import type { GameArtifactV2, GameRoundV2 } from "../types";

/** ArtifactRenderer accepts the untyped JSON shape from the API. */
export function artifactRecord(value: unknown): Record<string, unknown> {
  return value as Record<string, unknown>;
}

export function v2Artifact(
  rounds: GameRoundV2[],
  overrides: Partial<GameArtifactV2> = {},
): GameArtifactV2 {
  return {
    type: "game",
    schema_version: 2,
    game_type: "integrated.speed_challenge",
    category: "vocabulary",
    skill: "Vocabulary",
    title: "Test game",
    instructions: "Complete each round.",
    level: "A2",
    media: {},
    accessibility: {
      instructions: "Use Tab and Enter.",
      keyboard_hint: "All controls are keyboard accessible.",
    },
    rounds,
    ...overrides,
  };
}

export const choiceRound: GameRoundV2 = {
  mechanic: "choice",
  prompt: "Choose A",
  interaction: {
    options: [
      { id: "a", text: "Option A" },
      { id: "b", text: "Option B" },
    ],
    multi_select: false,
  },
  evaluation: { correct_option_ids: ["a"], points: 2 },
};

export const textRound: GameRoundV2 = {
  mechanic: "text_entry",
  prompt: "Type hello",
  interaction: { placeholder: "your answer", max_length: 20 },
  evaluation: { accepted_answers: ["hello", "hi"], points: 1 },
};

export const textRoundWithoutMax: GameRoundV2 = {
  mechanic: "text_entry",
  prompt: "Type freely",
  interaction: {},
  evaluation: { accepted_answers: ["hello"], points: 1 },
};

export const orderingRound: GameRoundV2 = {
  mechanic: "ordering",
  prompt: "Order the words",
  interaction: {
    items: [
      { id: "1", text: "First" },
      { id: "2", text: "Second" },
    ],
  },
  evaluation: { correct_order: ["1", "2"], points: 3 },
};

export const matchingRound: GameRoundV2 = {
  mechanic: "matching",
  prompt: "Match the pairs",
  interaction: {
    left_items: [{ id: "l1", text: "Left one" }],
    right_items: [{ id: "r1", text: "Right one" }],
  },
  evaluation: { correct_matches: { l1: "r1" }, points: 4 },
};

export const legacyArtifact = {
  type: "game",
  title: "Legacy game",
  rules: "Type the answer.",
  rounds: [{ prompt: "Legacy prompt", answer: "legacy-answer", hint: "hint" }],
};

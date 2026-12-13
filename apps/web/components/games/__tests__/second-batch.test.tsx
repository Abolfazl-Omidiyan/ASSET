import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { GameV2 } from "../GameV2";
import type { GameRoundV2 } from "../types";
import { v2Artifact } from "./fixtures";

function server(points = 1) {
  return vi.fn().mockResolvedValue({
    round_index: 0,
    is_correct: true,
    points_awarded: points,
  });
}

function expectNoPrivateEvaluation() {
  const text = document.body.textContent ?? "";
  for (const field of [
    "correct_option_ids",
    "correct_order",
    "accepted_answers",
    "evaluation",
  ]) {
    expect(text).not.toContain(field);
  }
}

const trueFalseRound: GameRoundV2 = {
  mechanic: "choice",
  prompt: "The past tense of go is went.",
  interaction: {
    options: [
      { id: "a", text: "True" },
      { id: "b", text: "False" },
    ],
    multi_select: false,
  },
  evaluation: { correct_option_ids: ["a"], points: 1 },
};

const prepositionRound: GameRoundV2 = {
  mechanic: "choice",
  prompt: "She arrived ___ noon.",
  interaction: {
    options: [
      { id: "a", text: "at" },
      { id: "b", text: "on" },
    ],
    multi_select: false,
  },
  evaluation: { correct_option_ids: ["a"], points: 1 },
};

const articleRound: GameRoundV2 = {
  mechanic: "choice",
  prompt: "She is ___ teacher.",
  interaction: {
    options: [
      { id: "a", text: "a" },
      { id: "b", text: "an" },
      { id: "c", text: "the" },
      { id: "d", text: "no article" },
    ],
    multi_select: false,
  },
  evaluation: { correct_option_ids: ["a"], points: 1 },
};

const storyRound: GameRoundV2 = {
  mechanic: "ordering",
  prompt: "Put the story in order.",
  interaction: {
    items: [
      { id: "1", text: "Mina found a seed." },
      { id: "2", text: "She planted it." },
      { id: "3", text: "A flower grew." },
    ],
  },
  evaluation: { correct_order: ["1", "2", "3"], points: 1 },
};

describe("second playable batch", () => {
  it("plays True or False", async () => {
    const evaluator = server();
    render(
      <GameV2
        artifact={v2Artifact([trueFalseRound], {
          game_type: "grammar.true_or_false",
          title: "True or False",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "True" }));
    expect(evaluator).toHaveBeenCalledWith(0, "a");
    expect(await screen.findByText("Correct! +1")).toBeInTheDocument();
    expectNoPrivateEvaluation();
  });

  it("plays Preposition Challenge", async () => {
    const evaluator = server();
    render(
      <GameV2
        artifact={v2Artifact([prepositionRound], {
          game_type: "grammar.preposition_challenge",
          title: "Preposition Challenge",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "at" }));
    expect(evaluator).toHaveBeenCalledWith(0, "a");
    expectNoPrivateEvaluation();
  });

  it("plays Article Challenge including a no-article option", async () => {
    const evaluator = server();
    render(
      <GameV2
        artifact={v2Artifact([articleRound], {
          game_type: "grammar.article_challenge",
          title: "Article Challenge",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    expect(screen.getByRole("button", { name: "no article" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "a" }));
    expect(evaluator).toHaveBeenCalledWith(0, "a");
    expectNoPrivateEvaluation();
  });

  it("plays Story Sequencing", async () => {
    const evaluator = server();
    render(
      <GameV2
        artifact={v2Artifact([storyRound], {
          game_type: "reading.story_sequencing",
          title: "Story Sequencing",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Mina found a seed." }));
    await user.click(screen.getByRole("button", { name: "She planted it." }));
    await user.click(screen.getByRole("button", { name: "A flower grew." }));
    await user.click(screen.getByRole("button", { name: "Submit order" }));
    expect(evaluator).toHaveBeenCalledWith(0, ["1", "2", "3"]);
    expectNoPrivateEvaluation();
  });

  it("plays Reading Comprehension Quiz with a visible passage", async () => {
    const evaluator = server();
    const passage =
      "Mina walked to the market and bought two apples. She gave one to her brother.";
    render(
      <GameV2
        artifact={v2Artifact([choiceQuestion()], {
          game_type: "reading.reading_comprehension_quiz",
          title: "Reading Comprehension Quiz",
          instructions: passage,
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    expect(screen.getByText(passage)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Two apples" }));
    expect(evaluator).toHaveBeenCalledWith(0, "a");
    expectNoPrivateEvaluation();
  });
});

function choiceQuestion(): GameRoundV2 {
  return {
    mechanic: "choice",
    prompt: "What did Mina buy?",
    interaction: {
      options: [
        { id: "a", text: "Two apples" },
        { id: "b", text: "A book" },
      ],
      multi_select: false,
    },
    evaluation: { correct_option_ids: ["a"], points: 1 },
  };
}

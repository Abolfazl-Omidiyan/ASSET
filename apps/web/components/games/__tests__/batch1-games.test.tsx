import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ArtifactRenderer } from "@/components/studio/ArtifactRenderer";
import { GameV2 } from "../GameV2";
import { artifactRecord, orderingRound, textRound, v2Artifact } from "./fixtures";

function server(points: number) {
  return vi.fn().mockResolvedValue({
    round_index: 0,
    is_correct: true,
    points_awarded: points,
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

function expectNoPrivateEvaluation() {
  const text = document.body.textContent ?? "";
  for (const privateField of ["correct_option_ids", "accepted_answers", "correct_order", "evaluation"]) {
    expect(text).not.toContain(privateField);
  }
}

describe("Batch 1 newly playable games", () => {
  it("renders and grades Word Scramble (text_entry) through the server", async () => {
    const evaluator = server(1);
    render(
      <GameV2
        artifact={v2Artifact([textRound], {
          game_type: "vocab.word_scramble",
          title: "Word Scramble",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    await user.type(screen.getByRole("textbox"), "hello{Enter}");
    expect(evaluator).toHaveBeenCalledWith(0, "hello");
    expect(await screen.findByText("Correct! +1")).toBeInTheDocument();
    expectNoPrivateEvaluation();
  });

  it("renders and grades Question Builder (ordering) through the server", async () => {
    const evaluator = server(3);
    render(
      <GameV2
        artifact={v2Artifact([orderingRound], {
          game_type: "grammar.question_builder",
          title: "Question Builder",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "First" }));
    await user.click(screen.getByRole("button", { name: "Second" }));
    await user.click(screen.getByRole("button", { name: "Submit order" }));
    expect(evaluator).toHaveBeenCalledWith(0, ["1", "2"]);
    expect(await screen.findByText("Correct! +3")).toBeInTheDocument();
    expectNoPrivateEvaluation();
  });

  it("rejects mechanic-mismatched rounds for a Batch 1 game type", async () => {
    // ordering mechanic required for question_builder; a text_entry round
    // must fail validation in the renderer (not render as playable).
    render(
      <ArtifactRenderer
        artifact={artifactRecord(
          v2Artifact([textRound], {
            game_type: "grammar.question_builder",
            title: "Question Builder",
          }),
        )}
        moduleType="game"
        mode="learner"
      />,
    );
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });
});

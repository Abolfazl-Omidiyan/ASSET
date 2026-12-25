import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GameV2 } from "../GameV2";
import { choiceRound, matchingRound, textRound, v2Artifact } from "./fixtures";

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
  for (const privateField of ["correct_option_ids", "accepted_answers", "correct_matches", "evaluation"]) {
    expect(text).not.toContain(privateField);
  }
}

describe("Batch 1b reading games (inline passage)", () => {
  it("renders and grades Main Idea Challenge (choice) through the server", async () => {
    const evaluator = server(2);
    render(
      <GameV2
        artifact={v2Artifact([choiceRound], {
          game_type: "reading.main_idea_challenge",
          title: "Main Idea Challenge",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Option A" }));
    expect(evaluator).toHaveBeenCalledWith(0, "a");
    expect(await screen.findByText("Correct! +2")).toBeInTheDocument();
    expectNoPrivateEvaluation();
  });

  it("renders and grades Scanning Challenge (text_entry) through the server", async () => {
    const evaluator = server(1);
    render(
      <GameV2
        artifact={v2Artifact([textRound], {
          game_type: "reading.scanning_challenge",
          title: "Scanning Challenge",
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

  it("renders and grades Headline Matching (matching) through the server", async () => {
    const evaluator = server(4);
    render(
      <GameV2
        artifact={v2Artifact([matchingRound], {
          game_type: "reading.headline_matching",
          title: "Headline Matching",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    const select = screen.getByRole("combobox", { name: "Match for Left one" });
    await user.selectOptions(select, "r1");
    await user.click(screen.getByRole("button", { name: "Submit matches" }));
    expect(evaluator).toHaveBeenCalledWith(0, { l1: "r1" });
    expect(await screen.findByText("Correct! +4")).toBeInTheDocument();
    expectNoPrivateEvaluation();
  });

  it("renders and grades Missing Sentence (choice) through the server", async () => {
    const evaluator = server(2);
    render(
      <GameV2
        artifact={v2Artifact([choiceRound], {
          game_type: "reading.missing_sentence",
          title: "Missing Sentence",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Option A" }));
    expect(evaluator).toHaveBeenCalledWith(0, "a");
    expect(await screen.findByText("Correct! +2")).toBeInTheDocument();
    expectNoPrivateEvaluation();
  });
});

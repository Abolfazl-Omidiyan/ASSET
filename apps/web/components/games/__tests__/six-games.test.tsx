import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GameV2 } from "../GameV2";
import type { GameRoundV2 } from "../types";
import {
  choiceRound,
  matchingRound,
  orderingRound,
  textRound,
  v2Artifact,
} from "./fixtures";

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
  for (const privateField of [
    "correct_option_ids",
    "accepted_answers",
    "correct_order",
    "correct_matches",
    "evaluation",
  ]) {
    expect(text).not.toContain(privateField);
  }
}

describe("first six playable games", () => {
  it("renders and grades Word Matching through the server", async () => {
    const evaluator = server(4);
    render(
      <GameV2
        artifact={v2Artifact([matchingRound], {
          game_type: "vocab.word_matching",
          title: "Word Matching",
        })}
        mode="learner"
        evaluator={evaluator}
      />,
    );
    const user = userEvent.setup();
    const select = screen.getByRole("combobox", { name: "Match for Left one" });
    expect(select.tagName).toBe("SELECT");
    await user.selectOptions(select, "r1");
    await user.click(screen.getByRole("button", { name: "Submit matches" }));
    expect(evaluator).toHaveBeenCalledWith(0, { l1: "r1" });
    expect(await screen.findByText("Correct! +4")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute(
      "aria-valuenow",
      "1",
    );
    expectNoPrivateEvaluation();
  });

  it("shuffles Word Matching presentation without changing the mapping", async () => {
    const matchingTwo: GameRoundV2 = {
      mechanic: "matching",
      prompt: matchingRound.prompt,
      interaction: {
        left_items: [
          { id: "l1", text: "Left one" },
          { id: "l2", text: "Left two" },
        ],
        right_items: [
          { id: "r1", text: "Right one" },
          { id: "r2", text: "Right two" },
        ],
      },
      evaluation: {
        correct_matches: { l1: "r1", l2: "r2" },
        points: 4,
      },
    };
    const random = vi
      .spyOn(Math, "random")
      .mockReturnValueOnce(0)
      .mockReturnValueOnce(0.99);
    const evaluator = server(4);
    const element = (
      <GameV2
        artifact={v2Artifact([matchingTwo], {
          game_type: "vocab.word_matching",
          title: "Word Matching",
        })}
        mode="learner"
        evaluator={evaluator}
      />
    );
    const { rerender } = render(element);

    expect(random).toHaveBeenCalledTimes(2);
    expect(screen.getAllByText(/^Left /).map((node) => node.textContent)).toEqual([
      "Left two",
      "Left one",
    ]);
    const firstSelect = screen.getByRole("combobox", {
      name: "Match for Left one",
    });
    expect(
      within(firstSelect)
        .getAllByRole("option")
        .map((option) => option.getAttribute("value"))
        .filter(Boolean),
    ).toEqual(["r1", "r2"]);

    rerender(element);
    expect(random).toHaveBeenCalledTimes(2);
    expect(screen.getAllByText(/^Left /).map((node) => node.textContent)).toEqual([
      "Left two",
      "Left one",
    ]);

    random.mockReturnValue(0.5);
    const user = userEvent.setup();
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Match for Left one" }),
      "r1",
    );
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Match for Left two" }),
      "r2",
    );
    await user.click(screen.getByRole("button", { name: "Submit matches" }));
    expect(evaluator).toHaveBeenCalledWith(0, { l1: "r1", l2: "r2" });
    expectNoPrivateEvaluation();
  });

  it.each([
    ["Odd One Out", "vocab.odd_one_out"],
    ["Synonym Challenge", "vocab.synonym_challenge"],
    ["Antonym Challenge", "vocab.antonym_challenge"],
  ])("renders and grades %s through the server", async (name, gameType) => {
    const evaluator = server(2);
    render(
      <GameV2
        artifact={v2Artifact([choiceRound], { game_type: gameType, title: name })}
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

  it("renders and grades Sentence Builder through the server", async () => {
    const evaluator = server(3);
    render(
      <GameV2
        artifact={v2Artifact([orderingRound], {
          game_type: "grammar.sentence_builder",
          title: "Sentence Builder",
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

  it("renders and grades Fill in the Blanks through the server", async () => {
    const evaluator = server(1);
    render(
      <GameV2
        artifact={v2Artifact([textRound], {
          game_type: "grammar.fill_in_the_blanks",
          title: "Fill in the Blanks",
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
});

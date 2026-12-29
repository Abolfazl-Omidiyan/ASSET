import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { GameV2 } from "../GameV2";
import type { MatchingRound } from "../types";
import {
  choiceRound,
  matchingRound,
  orderingRound,
  textRound,
  textRoundWithoutMax,
  v2Artifact,
} from "./fixtures";

function evaluator(result = { is_correct: true, points_awarded: 1 }) {
  return vi.fn().mockResolvedValue({
    round_index: 0,
    ...result,
  });
}

describe("GameV2 learner/owner boundary", () => {
  it("does not evaluate locally in learner mode when the evaluator is missing", async () => {
    const user = userEvent.setup();
    render(<GameV2 artifact={v2Artifact([choiceRound])} mode="learner" />);

    await user.click(screen.getByRole("button", { name: "Option A" }));

    expect(await screen.findByText("Game evaluation is unavailable.")).toBeInTheDocument();
    expect(screen.queryByText(/Correct!/)).not.toBeInTheDocument();
  });

  it("evaluates locally in owner preview", async () => {
    const user = userEvent.setup();
    // The artifact comes from the owner-authorized content path in the app.
    render(<GameV2 artifact={v2Artifact([choiceRound])} mode="owner_preview" />);

    await user.click(screen.getByRole("button", { name: "Option A" }));

    expect(await screen.findByText("Correct! +2")).toBeInTheDocument();
  });

  it("reveals the correct answer after a mistake", async () => {
    const user = userEvent.setup();
    render(<GameV2 artifact={v2Artifact([choiceRound])} mode="owner_preview" />);

    await user.click(screen.getByRole("button", { name: "Option B" }));

    expect(
      await screen.findByText("Not quite. Correct answer: Option A"),
    ).toBeInTheDocument();
  });

  it("does not render private evaluation fields", () => {
    const { container } = render(
      <GameV2
        artifact={v2Artifact([choiceRound], {
          rounds: [choiceRound],
        })}
        mode="learner"
        evaluator={evaluator()}
      />,
    );
    expect(container.textContent).not.toContain("correct_option_ids");
    expect(container.textContent).not.toContain("accepted_answers");
    expect(container.textContent).not.toContain("evaluation");
  });
});

describe("GameV2 accessibility and keyboard behavior", () => {
  it("announces feedback and focuses it after submission", async () => {
    const user = userEvent.setup();
    render(<GameV2 artifact={v2Artifact([choiceRound])} mode="owner_preview" />);

    await user.click(screen.getByRole("button", { name: "Option A" }));

    const feedback = await screen.findByText("Correct! +2");
    expect(feedback).toHaveAttribute("role", "status");
    expect(feedback).toHaveAttribute("aria-live", "polite");
    expect(document.activeElement).toBe(feedback);
  });

  it("moves focus to the next round", async () => {
    const user = userEvent.setup();
    render(
      <GameV2
        artifact={v2Artifact([choiceRound, choiceRound])}
        mode="owner_preview"
      />,
    );

    await user.click(screen.getByRole("button", { name: "Option A" }));
    await user.click(await screen.findByRole("button", { name: "Next round" }));

    await waitFor(() => {
      expect(document.activeElement).toHaveAttribute("aria-label", "Round 2 of 2");
    });
  });

  it("supports keyboard choice submission", async () => {
    const server = evaluator();
    render(
      <GameV2
        artifact={v2Artifact([choiceRound])}
        mode="learner"
        evaluator={server}
      />,
    );
    const user = userEvent.setup();
    screen.getByRole("button", { name: "Option A" }).focus();
    await user.keyboard("{Enter}");
    expect(server).toHaveBeenCalledWith(0, "a");
  });

  it("supports keyboard text-entry submission", async () => {
    const server = evaluator();
    render(
      <GameV2
        artifact={v2Artifact([textRound])}
        mode="learner"
        evaluator={server}
      />,
    );
    const user = userEvent.setup();
    const input = screen.getByRole("textbox");
    await user.type(input, "hello{Enter}");
    expect(server).toHaveBeenCalledWith(0, "hello");
  });

  it("supports keyboard ordering", async () => {
    const server = evaluator();
    render(
      <GameV2
        artifact={v2Artifact([orderingRound])}
        mode="learner"
        evaluator={server}
      />,
    );
    const user = userEvent.setup();

    screen.getByRole("button", { name: "First" }).focus();
    await user.keyboard("{Enter}");
    screen.getByRole("button", { name: "Second" }).focus();
    await user.keyboard("{Enter}");
    screen.getByRole("button", { name: "Submit order" }).focus();
    await user.keyboard("{Enter}");

    expect(server).toHaveBeenCalledWith(0, ["1", "2"]);
  });

  it("plays multi-round matching in owner preview with feedback", async () => {
    const user = userEvent.setup();
    const first: MatchingRound = {
      mechanic: "matching",
      prompt: "Match the first pair",
      interaction: {
        left_items: [{ id: "l1", text: "Left one" }],
        right_items: [
          { id: "r1", text: "Right one" },
          { id: "r2", text: "Right two" },
        ],
      },
      evaluation: { correct_matches: { l1: "r1" }, points: 1 },
    };
    const second: MatchingRound = {
      mechanic: "matching",
      prompt: "Match the second pair",
      interaction: {
        left_items: [{ id: "l2", text: "Left two" }],
        right_items: [
          { id: "r3", text: "Right three" },
          { id: "r4", text: "Right four" },
        ],
      },
      evaluation: { correct_matches: { l2: "r4" }, points: 1 },
    };
    render(
      <GameV2
        artifact={v2Artifact([first, second], {
          game_type: "vocab.word_matching",
        })}
        mode="owner_preview"
      />,
    );

    await user.selectOptions(
      screen.getByRole("combobox", { name: "Match for Left one" }),
      "r2",
    );
    await user.click(screen.getByRole("button", { name: "Submit matches" }));
    expect(
      await screen.findByText("Not quite. Correct answer: Left one → Right one"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next round" }));
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Match for Left two" }),
      "r4",
    );
    await user.click(screen.getByRole("button", { name: "Submit matches" }));
    expect(await screen.findByText("Correct! +1")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Finish" }));
    expect(await screen.findByText("Finished! Score 1/2")).toBeInTheDocument();
  });

  it("supports labeled matching controls", async () => {
    const server = evaluator();
    render(
      <GameV2
        artifact={v2Artifact([matchingRound])}
        mode="learner"
        evaluator={server}
      />,
    );
    const user = userEvent.setup();
    const select = screen.getByRole("combobox", { name: "Match for Left one" });
    await user.selectOptions(select, "r1");
    await user.click(screen.getByRole("button", { name: "Submit matches" }));
    expect(server).toHaveBeenCalledWith(0, { l1: "r1" });
  });
});

describe("Text entry maximum length", () => {
  it("uses an explicit configured maximum", () => {
    render(
      <GameV2 artifact={v2Artifact([textRound])} mode="owner_preview" />,
    );
    expect(screen.getByRole("textbox")).toHaveAttribute("maxlength", "20");
  });

  it("defaults to the backend maximum of 500", () => {
    render(
      <GameV2 artifact={v2Artifact([textRoundWithoutMax])} mode="owner_preview" />,
    );
    expect(screen.getByRole("textbox")).toHaveAttribute("maxlength", "500");
  });
});

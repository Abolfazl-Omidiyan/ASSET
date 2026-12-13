import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ArtifactRenderer } from "../../studio/ArtifactRenderer";
import {
  artifactRecord,
  choiceRound,
  legacyArtifact,
  v2Artifact,
} from "./fixtures";

describe("ArtifactRenderer dispatch", () => {
  it.each([
    ["missing", undefined],
    ["null", null],
    ["version 1", 1],
  ])("renders legacy artifacts with %s schema version", async (_label, version) => {
    const user = userEvent.setup();
    const artifact = {
      ...legacyArtifact,
      ...(version !== undefined ? { schema_version: version } : {}),
    };
    const evaluator = vi.fn().mockResolvedValue({
      round_index: 0,
      is_correct: true,
      points_awarded: 1,
    });

    render(
      <ArtifactRenderer
        artifact={artifact}
        moduleType="game"
        mode="learner"
        evaluateGameRound={evaluator}
      />,
    );

    expect(screen.getByText("Legacy prompt")).toBeInTheDocument();
    await user.type(screen.getByRole("textbox"), "legacy-answer");
    await user.click(screen.getByRole("button", { name: "Submit" }));
    expect(evaluator).toHaveBeenCalledWith(0, "legacy-answer");
  });

  it("does not locally grade a legacy artifact in learner mode", async () => {
    const user = userEvent.setup();
    render(<ArtifactRenderer artifact={legacyArtifact} moduleType="game" mode="learner" />);
    await user.type(screen.getByRole("textbox"), "legacy-answer");
    await user.click(screen.getByRole("button", { name: "Submit" }));
    expect(await screen.findByText("This game is not available.")).toBeInTheDocument();
    expect(screen.queryByText("Correct!")).not.toBeInTheDocument();
  });

  it("allows legacy local grading only in owner preview", async () => {
    const user = userEvent.setup();
    render(
      <ArtifactRenderer
        artifact={legacyArtifact}
        moduleType="game"
        mode="owner_preview"
      />,
    );
    await user.type(screen.getByRole("textbox"), "legacy-answer");
    await user.click(screen.getByRole("button", { name: "Submit" }));
    expect(await screen.findByText("Finished! Score 1/1")).toBeInTheDocument();
  });

  it("renders a valid V2 game and uses the server evaluator", async () => {
    const user = userEvent.setup();
    const evaluator = vi.fn().mockResolvedValue({
      round_index: 0,
      is_correct: true,
      points_awarded: 2,
    });

    render(
      <ArtifactRenderer
        artifact={artifactRecord(v2Artifact([choiceRound]))}
        moduleType="game"
        mode="learner"
        evaluateGameRound={evaluator}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Option A" }));
    expect(evaluator).toHaveBeenCalledWith(0, "a");
    expect(await screen.findByText("Correct! +2")).toBeInTheDocument();
  });

  it("shows an explicit error for a malformed V2 interaction", () => {
    const malformed = v2Artifact([
      {
        mechanic: "choice",
        prompt: "Broken choice",
        interaction: {
          options: [{ id: "", text: "" }],
          multi_select: false,
        },
        evaluation: { correct_option_ids: ["a"], points: 1 },
      },
    ]);
    render(
      <ArtifactRenderer artifact={artifactRecord(malformed)} moduleType="game" />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/invalid/i);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it.each([3, "2", 0])(
    "shows an unsupported-version error for schema version %s",
    (version) => {
      render(
        <ArtifactRenderer
          artifact={{ ...legacyArtifact, schema_version: version }}
          moduleType="game"
        />,
      );
      expect(screen.getByRole("alert")).toHaveTextContent(
        /unsupported game schema version/i,
      );
    },
  );

  it("rejects an unsupported mechanic inside V2", () => {
    const artifact = v2Artifact([
      {
        mechanic: "grid",
        prompt: "Grid",
        interaction: {},
        evaluation: {},
      } as never,
    ]);
    render(
      <ArtifactRenderer artifact={artifactRecord(artifact)} moduleType="game" />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/unsupported mechanic/i);
  });

  it("does not render a catalogue mechanic mismatch as playable", () => {
    render(
      <ArtifactRenderer
        artifact={artifactRecord(
          v2Artifact([choiceRound], { game_type: "vocab.word_matching" }),
        )}
        moduleType="game"
        mode="learner"
        evaluateGameRound={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      /round mechanic does not match selected game/i,
    );
    expect(screen.queryByRole("button", { name: "Option A" })).not.toBeInTheDocument();
  });

  it("does not let artifact data select owner preview", () => {
    const artifact = { ...v2Artifact([choiceRound]), mode: "owner_preview" };
    render(
      <ArtifactRenderer
        artifact={artifactRecord(artifact)}
        moduleType="game"
        mode="learner"
        evaluateGameRound={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/unknown fields/i);
  });

  it("does not treat schema_version as artifact-wide for flashcards", () => {
    render(
      <ArtifactRenderer
        artifact={{
          type: "flashcard",
          schema_version: 2,
          cards: [{ front: "Front", back: "Back" }],
        }}
        moduleType="flashcard"
      />,
    );
    expect(screen.getByText("Front")).toBeInTheDocument();
  });
});

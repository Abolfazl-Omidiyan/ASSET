import { describe, expect, it } from "vitest";

import { validateGameArtifactV2, type GameRoundV2 } from "../types";
import {
  choiceRound,
  matchingRound,
  orderingRound,
  textRound,
  v2Artifact,
} from "./fixtures";

describe("validateGameArtifactV2", () => {
  it("accepts all four implemented mechanics", () => {
    const result = validateGameArtifactV2(
      v2Artifact([choiceRound, textRound, orderingRound, matchingRound]),
    );
    expect(result.ok).toBe(true);
  });

  it("rejects a malformed nested choice interaction", () => {
    const malformedChoice: GameRoundV2 = {
      mechanic: "choice",
      prompt: "Broken",
      interaction: {
        options: [{ id: "a", text: "" }],
        multi_select: false,
      },
      evaluation: { correct_option_ids: ["a"], points: 1 },
    };
    const artifact = v2Artifact([malformedChoice]);
    expect(validateGameArtifactV2(artifact)).toEqual({
      ok: false,
      reason: "each item needs id and text",
    });
  });

  it("rejects unknown fields like the backend extra=forbid contract", () => {
    const artifact = { ...v2Artifact([choiceRound]), unexpected: true };
    expect(validateGameArtifactV2(artifact).ok).toBe(false);
  });

  it("rejects overlong titles", () => {
    const artifact = v2Artifact([choiceRound], { title: "x".repeat(256) });
    expect(validateGameArtifactV2(artifact)).toEqual({
      ok: false,
      reason: "title is too long",
    });
  });

  it.each([
    "javascript:alert(1)",
    "data:image/png;base64,AAAA",
    "file:///etc/passwd",
    "//cdn.example.com/image.png",
    "https://user:pass@cdn.example.com/image.png",
  ])("rejects unsafe media URL %s", (url) => {
    const artifact = v2Artifact([choiceRound], {
      media: { image_url: url, image_alt: "Alt" },
    });
    expect(validateGameArtifactV2(artifact).ok).toBe(false);
  });

  it("accepts application-managed media paths", () => {
    const artifact = v2Artifact([choiceRound], {
      media: {
        image_url: "/games/apple.png",
        image_alt: "A red apple",
        audio_url: "/games/apple.mp3",
        audio_transcript: "Apple.",
      },
    });
    expect(validateGameArtifactV2(artifact).ok).toBe(true);
  });

  it("accepts structurally valid HTTPS media and leaves host policy to the server", () => {
    const artifact = v2Artifact([choiceRound], {
      media: {
        image_url: "https://cdn.example.com/apple.png",
        image_alt: "A red apple",
      },
    });
    expect(validateGameArtifactV2(artifact).ok).toBe(true);
  });

  it("requires image descriptions and audio transcripts", () => {
    expect(
      validateGameArtifactV2(
        v2Artifact([choiceRound], { media: { image_url: "/games/apple.png" } }),
      ).ok,
    ).toBe(false);
    expect(
      validateGameArtifactV2(
        v2Artifact([choiceRound], { media: { audio_url: "/games/apple.mp3" } }),
      ).ok,
    ).toBe(false);
  });

  it("rejects overlong accepted answers", () => {
    const overlongText: GameRoundV2 = {
      mechanic: "text_entry",
      prompt: "Type",
      interaction: { max_length: 500 },
      evaluation: {
        accepted_answers: ["x".repeat(501)],
        points: 1,
      },
    };
    const artifact = v2Artifact([overlongText]);
    expect(validateGameArtifactV2(artifact).ok).toBe(false);
  });

  it("rejects unsupported mechanics", () => {
    const artifact = v2Artifact([
      {
        mechanic: "grid",
        prompt: "Grid",
        interaction: {},
        evaluation: {},
      } as never,
    ]);
    expect(validateGameArtifactV2(artifact)).toEqual({
      ok: false,
      reason: "unsupported mechanic",
    });
  });

  it("rejects a round mechanic that does not match the selected playable game", () => {
    const artifact = v2Artifact([choiceRound], {
      game_type: "vocab.word_matching",
    });
    expect(validateGameArtifactV2(artifact)).toEqual({
      ok: false,
      reason: "round mechanic does not match selected game",
    });
  });

  it("rejects unknown schema versions", () => {
    expect(
      validateGameArtifactV2({ ...v2Artifact([choiceRound]), schema_version: 3 }),
    ).toEqual({ ok: false, reason: "schema_version must be 2" });
  });
});

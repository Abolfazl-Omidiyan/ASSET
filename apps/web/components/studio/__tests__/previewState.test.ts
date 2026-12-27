import { describe, expect, it } from "vitest";

import {
  buildingSteps,
  derivePreviewState,
  type PreviewStateInput,
} from "../previewState";
import { restoredDiagnostic } from "../StudioWorkspace";
import type { ChatMessage } from "@/lib/api";
import {
  DEFAULT_PROJECT_TITLE,
  deriveProjectTitle,
  isDefaultProjectTitle,
} from "../projectTitle";

const base: PreviewStateInput = {
  artifact: null,
  busy: false,
  statusText: "",
  stage: "idle",
  lastError: "",
  previewError: "",
};

describe("derivePreviewState", () => {
  it("is empty before anything exists (no fake application)", () => {
    expect(derivePreviewState(base)).toEqual({ kind: "empty" });
  });

  it("is building while a job runs, with honest observed steps only", () => {
    const state = derivePreviewState({
      ...base,
      busy: true,
      statusText: "Generating the first artifact…",
      stage: "planning",
    });
    expect(state.kind).toBe("building");
    if (state.kind === "building") {
      expect(state.statusText).toBe("Generating the first artifact…");
      expect(state.steps.map((s) => s.state)).toEqual([
        "done",
        "done",
        "current",
        "upcoming",
        "upcoming",
      ]);
    }
  });

  it("reconnect status text alone counts as building", () => {
    const state = derivePreviewState({
      ...base,
      statusText: "Reconnecting to the active Studio job…",
    });
    expect(state.kind).toBe("building");
  });

  it("is failed with the real error when nothing was created", () => {
    expect(
      derivePreviewState({ ...base, lastError: "provider at capacity" }),
    ).toEqual({ kind: "failed", message: "provider at capacity" });
    expect(
      derivePreviewState({ ...base, previewError: "preview exploded" }),
    ).toEqual({ kind: "failed", message: "preview exploded" });
  });

  it("is ready only from a real artifact; a later failure becomes a warning", () => {
    const artifact = { type: "game" };
    expect(derivePreviewState({ ...base, artifact })).toEqual({
      kind: "ready",
      warning: null,
    });
    expect(
      derivePreviewState({ ...base, artifact, lastError: "revision failed" }),
    ).toEqual({ kind: "ready", warning: "revision failed" });
  });

  it("restores the persisted diagnostic after reload and clears it after success", () => {
    const failedMessages: ChatMessage[] = [
      { sender: "user", text: "Build a crashing game" },
      {
        sender: "ai",
        kind: "studio_error",
        text: "The built application failed its smoke test and was not saved.\nFailed checks: runtime_root_nonempty\nRuntime diagnostic [untrusted build output]:\nUncaught Error: boom-persist",
      },
    ];
    // Reload/reopen: no live event this session, recovery from history.
    expect(restoredDiagnostic(failedMessages, "")).toContain("boom-persist");
    // A live event diagnostic wins over history.
    expect(restoredDiagnostic(failedMessages, "live-diag")).toBe("live-diag");
    // A later success supersedes the failure (latest agent outcome wins).
    const recovered: ChatMessage[] = [
      ...failedMessages,
      { sender: "ai", kind: "studio_artifact", text: "Built the application. Version 1 is ready in the preview." },
    ];
    expect(restoredDiagnostic(recovered, "")).toBe("");
    // No diagnostic marker in the persisted error -> empty (generic fallback).
    expect(
      restoredDiagnostic(
        [{ sender: "ai", kind: "studio_error", text: "provider at capacity" }],
        "",
      ),
    ).toBe("");
  });

  it("carries the build diagnostic into failed and ready-with-warning states", () => {
    expect(
      derivePreviewState({
        ...base,
        lastError: "runtime verification failed",
        buildDiagnostic: "Uncaught Error: boom",
      }),
    ).toEqual({
      kind: "failed",
      message: "runtime verification failed",
      diagnostic: "Uncaught Error: boom",
    });
    expect(
      derivePreviewState({
        ...base,
        artifact: { type: "game" },
        lastError: "revision failed",
        buildDiagnostic: "Uncaught Error: boom",
      }),
    ).toEqual({
      kind: "ready",
      warning: "revision failed",
      diagnostic: "Uncaught Error: boom",
    });
    const failed = derivePreviewState({ ...base, lastError: "x" });
    if (failed.kind === "failed") expect(failed.diagnostic).toBeUndefined();
  });

  it("an older error superseded by success is not reported as current", () => {
    // latestError() in the workspace enforces this; here the input contract
    // is simply that ready+building suppresses the warning.
    const state = derivePreviewState({
      ...base,
      artifact: { type: "game" },
      busy: true,
      statusText: "Working…",
      lastError: "old failure",
    });
    expect(state).toEqual({ kind: "ready", warning: null });
  });

  it("buildingSteps marks only observed progress", () => {
    expect(buildingSteps("idle").map((s) => s.state)).toEqual([
      "current",
      "upcoming",
      "upcoming",
      "upcoming",
      "upcoming",
    ]);
    expect(buildingSteps("saving").map((s) => s.state)).toEqual([
      "done",
      "done",
      "done",
      "done",
      "current",
    ]);
  });
});

describe("project titles", () => {
  it("derives a concise title from the first line of the request", () => {
    expect(deriveProjectTitle("Make a matching game for B1 travel words")).toBe(
      "Make a matching game for B1 travel words",
    );
    expect(deriveProjectTitle("\n\n  Create   a quiz\nabout food")).toBe(
      "Create a quiz",
    );
    expect(deriveProjectTitle("")).toBe(DEFAULT_PROJECT_TITLE);
    expect(deriveProjectTitle("   \n  ")).toBe(DEFAULT_PROJECT_TITLE);
  });

  it("truncates long titles at a word boundary", () => {
    const long = "word ".repeat(30).trim();
    const title = deriveProjectTitle(long);
    expect(title.length).toBeLessThanOrEqual(49);
    expect(title.endsWith("…")).toBe(true);
  });

  it("recognises the placeholder title", () => {
    expect(isDefaultProjectTitle(DEFAULT_PROJECT_TITLE)).toBe(true);
    expect(isDefaultProjectTitle(undefined)).toBe(true);
    expect(isDefaultProjectTitle("My chosen name")).toBe(false);
  });
});

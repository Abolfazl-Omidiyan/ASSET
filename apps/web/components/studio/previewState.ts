/**
 * Preview-state derivation for the Studio application-environment panel.
 *
 * This is the UI-side preview adapter boundary (Phase 9B): it decides which
 * of the four honest states the right panel shows — Empty / Building /
 * Ready / Failed — purely from data the platform has actually persisted.
 * A state of `ready` requires a real artifact; the derivation can never
 * manufacture one. When the Builder service lands (Phase 9C+), `ready` will
 * carry a bundle URL instead of an artifact object, behind this same union.
 */

export type AgentActivityStage =
  | "idle"
  | "accepted"
  | "working"
  | "planning"
  | "generating"
  | "saving";

export interface BuildingStep {
  id: string;
  label: string;
  state: "done" | "current" | "upcoming";
}

const STEP_DEFS: Array<{ id: string; label: string; stage: AgentActivityStage }> = [
  { id: "accepted", label: "Request received", stage: "accepted" },
  { id: "working", label: "Studio Agent is working", stage: "working" },
  { id: "planning", label: "Plan ready", stage: "planning" },
  { id: "generating", label: "Building your application", stage: "generating" },
  { id: "saving", label: "Saving preview", stage: "saving" },
];

/** Steps with honest progress: only stages actually observed are marked. */
export function buildingSteps(stage: AgentActivityStage): BuildingStep[] {
  const reached = STEP_DEFS.findIndex((step) => step.stage === stage);
  return STEP_DEFS.map((step, index) => ({
    id: step.id,
    label: step.label,
    state:
      reached === -1
        ? index === 0
          ? "current"
          : "upcoming"
        : index < reached
          ? "done"
          : index === reached
            ? "current"
            : "upcoming",
  }));
}

export type PreviewState =
  | { kind: "empty" }
  | {
      kind: "building";
      statusText: string;
      steps: BuildingStep[];
    }
  | { kind: "ready"; warning: string | null; diagnostic?: string }
  | { kind: "failed"; message: string; diagnostic?: string };

export interface PreviewStateInput {
  /** The artifact that would be rendered right now (current or historical). */
  artifact: Record<string, unknown> | null;
  /** Built-app preview is ready (signed URL minted) — alternative to artifact. */
  appPreviewReady?: boolean;
  /** True while a send/stream is in flight in this workspace. */
  busy: boolean;
  /** Genuine agent status text from the active/reconnected job, if any. */
  statusText: string;
  /** Most advanced activity stage observed for the current job. */
  stage: AgentActivityStage;
  /** Text of the latest generation failure visible to the user, if any. */
  lastError: string;
  /** Preview fetch failed (e.g. artifact endpoint error). */
  previewError: string;
  /** Sanitized runtime-failure diagnostic excerpt from the build event. */
  buildDiagnostic?: string;
}

export function derivePreviewState(input: PreviewStateInput): PreviewState {
  const building = input.busy || input.statusText.trim().length > 0;

  // A persisted artifact is always showable — even while a follow-up change
  // is building or after one failed (the failure surfaces as a warning, and
  // the conversation keeps the real error). Never the reverse.
  if (input.artifact || input.appPreviewReady) {
    return {
      kind: "ready",
      warning: !building && input.lastError ? input.lastError : null,
      diagnostic: input.buildDiagnostic || undefined,
    };
  }
  if (building) {
    return {
      kind: "building",
      statusText: input.statusText || "Studio Agent is working…",
      steps: buildingSteps(input.stage),
    };
  }
  const message = input.previewError || input.lastError;
  if (message) {
    return { kind: "failed", message, diagnostic: input.buildDiagnostic || undefined };
  }
  return { kind: "empty" };
}

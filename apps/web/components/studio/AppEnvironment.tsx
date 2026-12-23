"use client";

/**
 * Right panel of the Studio workspace (Phase 9B): the application
 * environment. It renders exactly one of four honest states derived by
 * `derivePreviewState` — Empty / Building / Ready / Failed — and never
 * presents a preview for an application that was not actually created.
 *
 * Ready rendering goes through the existing `ArtifactRenderer` (the
 * controlled preview adapter for artifact projects). A future Builder
 * adapter will supply a sandboxed bundle URL behind this same component;
 * the normal user never sees source code here.
 */

import { useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { api, ApiError, type StudioAppPublication, type StudioVersion, type StudioVersionDetail } from "@/lib/api";
import { ArtifactRenderer } from "./ArtifactRenderer";
import type { PreviewState } from "./previewState";

export interface AppEnvironmentProps {
  state: PreviewState;
  /** Resolved artifact to render in Ready state (current or historical). */
  artifact: Record<string, unknown> | null;
  moduleType?: string | null;
  displayVersionId?: number | null;
  isHistorical?: boolean;
  historicalVersion?: StudioVersionDetail | null;
  /** Signed URL for a built app preview (kind=app projects); sandboxed iframe. */
  appPreviewUrl?: string | null;
  appPreviewVersionId?: number | null;
  appPublication?: StudioAppPublication | null;
  projectId?: number | null;
  onPublishApp?: () => Promise<void>;
  onUnpublishApp?: () => Promise<void>;
  previewLoading?: boolean;
  versions?: StudioVersion[];
  versionsLoading?: boolean;
  versionsError?: string;
  onSelectVersion?: (versionId: number) => void;
  onReturnToCurrent?: () => void;
  onRestoreVersion?: (versionId: number) => Promise<void>;
  onRefreshPreview?: () => Promise<void>;
  className?: string;
}

function BuildingView({ state }: { state: Extract<PreviewState, { kind: "building" }> }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-4 p-8 text-center">
      <p
        className="inline-flex items-center gap-2 text-sm font-bold text-foreground"
        role="status"
        aria-live="polite"
      >
        <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-brand" aria-hidden="true" />
        Building your application…
      </p>
      <p className="max-w-md text-xs text-muted">{state.statusText}</p>
      <ol className="w-full max-w-xs space-y-2 text-start" aria-label="Build progress">
        {state.steps.map((step) => (
          <li
            key={step.id}
            className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
              step.state === "current"
                ? "border-brand/40 bg-brand-soft font-semibold text-foreground"
                : step.state === "done"
                  ? "border-border text-muted"
                  : "border-border text-muted opacity-60"
            }`}
          >
            <span aria-hidden="true">
              {step.state === "done" ? "✓" : step.state === "current" ? "◉" : "○"}
            </span>
            <span>{step.label}</span>
            <span className="sr-only">({step.state})</span>
          </li>
        ))}
      </ol>
      <p className="text-[11px] text-muted">
        Your conversation and project are preserved while the Agent works.
      </p>
    </div>
  );
}

export function AppEnvironment({
  state,
  artifact,
  moduleType = null,
  displayVersionId = null,
  isHistorical = false,
  historicalVersion = null,
  appPreviewUrl = null,
  appPreviewVersionId = null,
  appPublication = null,
  projectId = null,
  onPublishApp,
  onUnpublishApp,
  previewLoading = false,
  versions = [],
  versionsLoading = false,
  versionsError = "",
  onSelectVersion,
  onReturnToCurrent,
  onRestoreVersion,
  onRefreshPreview,
  className = "",
}: AppEnvironmentProps) {
  const [previewMode, setPreviewMode] = useState<"preview" | "structure">("preview");
  const [fullscreen, setFullscreen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [restoringId, setRestoringId] = useState<number | null>(null);
  const [restoreMessage, setRestoreMessage] = useState("");
  const [restoreError, setRestoreError] = useState("");
  const [pubBusy, setPubBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  // Trusted-parent bridge for built-app graded submission (T2-B3): the
  // sandboxed iframe may only *request* submission; this parent validates
  // the source window + payload shape, mints the scoped attempt capability
  // itself (generated code never sees it), submits answers with the
  // learner's own session, and relays only the server-graded result back.
  useEffect(() => {
    if (!appPreviewUrl) return;
    const handler = async (event: MessageEvent) => {
      const frame = iframeRef.current;
      if (!frame?.contentWindow || event.source !== frame.contentWindow) return;
      const data = event.data as {
        type?: unknown;
        answers?: unknown;
        idempotency_key?: unknown;
      } | null;
      if (!data || data.type !== "asset-app-submit") return;
      const reply = (payload: Record<string, unknown>) =>
        frame.contentWindow?.postMessage({ type: "asset-app-result", ...payload }, "*");
      const answers = data.answers;
      const key = typeof data.idempotency_key === "string" ? data.idempotency_key : "";
      if (!Array.isArray(answers) || answers.length === 0 || answers.length > 100 || key.length < 8) {
        reply({ ok: false, error: "invalid_payload" });
        return;
      }
      if (!projectId || !appPublication?.published || !appPublication.share_token) {
        reply({ ok: false, error: "not_published" });
        return;
      }
      const shareToken = appPublication.share_token;
      try {
        let capability = (await api.studio.attemptToken(projectId)).attempt_token;
        try {
          const result = await api.studio.submitGradedAttempt(shareToken, capability, {
            idempotency_key: key,
            answers: answers as Array<{ round_index: number; answer: unknown }>,
          });
          reply({ ok: true, result });
        } catch (err) {
          if (err instanceof ApiError && err.status === 403) {
            capability = (await api.studio.attemptToken(projectId)).attempt_token;
            const result = await api.studio.submitGradedAttempt(shareToken, capability, {
              idempotency_key: key,
              answers: answers as Array<{ round_index: number; answer: unknown }>,
            });
            reply({ ok: true, result });
          } else {
            throw err;
          }
        }
      } catch {
        reply({ ok: false, error: "submission_failed" });
      }
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [appPreviewUrl, appPublication?.published, appPublication?.share_token, projectId]);

  const restore = async (versionId: number) => {
    if (!onRestoreVersion || restoringId !== null) return;
    if (
      typeof window !== "undefined" &&
      !window.confirm(
        "Restore this version? A new version will be created and the current artifact will change.",
      )
    ) {
      return;
    }
    setRestoringId(versionId);
    setRestoreMessage("");
    setRestoreError("");
    try {
      await onRestoreVersion(versionId);
      setRestoreMessage("Version restored. The live preview has been refreshed.");
    } catch (err) {
      setRestoreError(err instanceof Error ? err.message : "Restore failed.");
    } finally {
      setRestoringId(null);
    }
  };

  const refreshPreview = async () => {
    if (!onRefreshPreview || refreshing) return;
    setRefreshing(true);
    try {
      await onRefreshPreview();
    } finally {
      setRefreshing(false);
    }
  };

  const heading = isHistorical ? "Historical preview" : "Live preview";

  return (
    <section
      aria-label="Artifact preview"
      className={
        fullscreen
          ? `fixed inset-0 z-50 flex flex-col overflow-hidden bg-surface ${className}`
          : `flex-col overflow-hidden rounded-2xl border border-border bg-surface ${className}`
      }
    >
      <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-foreground">{heading}</h2>
          <p className="text-[11px] text-muted">
            {moduleType ? `${moduleType} application` : "Application environment"}
          </p>
        </div>
        <div className="flex items-center gap-1">
          {displayVersionId && <Badge tone="brand">v{displayVersionId}</Badge>}
          <Button
            type="button"
            size="sm"
            variant={previewMode === "preview" ? "primary" : "secondary"}
            aria-pressed={previewMode === "preview"}
            onClick={() => setPreviewMode("preview")}
          >
            Rendered
          </Button>
          <Button
            type="button"
            size="sm"
            variant={previewMode === "structure" ? "primary" : "secondary"}
            aria-pressed={previewMode === "structure"}
            onClick={() => setPreviewMode("structure")}
          >
            Structure
          </Button>
          {onRefreshPreview && !isHistorical && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              loading={refreshing}
              onClick={() => void refreshPreview()}
            >
              Refresh
            </Button>
          )}
          <Button
            type="button"
            size="sm"
            variant="secondary"
            aria-pressed={fullscreen}
            onClick={() => setFullscreen((value) => !value)}
          >
            {fullscreen ? "Exit fullscreen" : "Fullscreen"}
          </Button>
        </div>
      </div>

      <details className="border-b border-border px-4 py-2 text-xs">
        <summary className="cursor-pointer font-semibold text-foreground">
          Version history ({versions.length})
        </summary>
        <div className="mt-2 max-h-56 space-y-2 overflow-y-auto">
          {versionsLoading && (
            <p className="text-muted" role="status">
              Loading versions…
            </p>
          )}
          {versionsError && (
            <p className="text-danger" role="alert">
              {versionsError}
            </p>
          )}
          {!versionsLoading && !versionsError && versions.length === 0 && (
            <p className="text-muted">No versions yet.</p>
          )}
          {versions.map((version) => (
            <div
              key={version.id}
              className={`rounded-xl border p-2 ${
                displayVersionId === version.id
                  ? "border-brand bg-brand-soft"
                  : "border-border bg-surface"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectVersion?.(version.id)}
                className="w-full text-start"
              >
                <span className="font-bold">v{version.version_number}</span>
                <span className="ms-2 text-[10px] uppercase text-muted">
                  {version.origin.replaceAll("_", " ")}
                </span>
                <div className="mt-1 text-[10px] text-muted">
                  {new Date(version.created_at).toLocaleString()}
                </div>
                {version.description && (
                  <div className="mt-1 line-clamp-2 text-[10px] text-muted">
                    {version.description}
                  </div>
                )}
              </button>
              <div className="mt-1 flex flex-wrap gap-1">
                {version.is_current && <Badge tone="success">current</Badge>}
                {version.is_published && <Badge tone="brand">published</Badge>}
                {version.job_status && (
                  <Badge tone="neutral">job {version.job_status}</Badge>
                )}
              </div>
            </div>
          ))}
        </div>
        {historicalVersion && (
          <div className="mt-2 flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={onReturnToCurrent}
            >
              Return to current
            </Button>
            {!historicalVersion.is_current && onRestoreVersion && (
              <Button
                type="button"
                size="sm"
                loading={restoringId === historicalVersion.id}
                onClick={() => void restore(historicalVersion.id)}
              >
                Restore v{historicalVersion.version_number}
              </Button>
            )}
          </div>
        )}
        {restoreMessage && (
          <p className="mt-2 text-success" role="status">
            {restoreMessage}
          </p>
        )}
        {restoreError && (
          <p className="mt-2 text-danger" role="alert">
            {restoreError}
          </p>
        )}
      </details>

      <div className="flex-1 overflow-y-auto p-4">
        {isHistorical && historicalVersion && (
          <div className="mb-3 rounded-xl border border-warning-soft bg-warning-soft p-3 text-xs text-warning">
            Viewing historical v{historicalVersion.version_number}. The
            current live preview is unchanged.
          </div>
        )}
        {previewLoading && (
          <p className="text-xs text-muted" role="status">
            Loading preview…
          </p>
        )}

        {!previewLoading && state.kind === "empty" && (
          <div className="flex h-full min-h-64 flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-border bg-surface-2 p-8 text-center">
            <p className="text-sm font-bold text-foreground">No application yet</p>
            <p className="max-w-sm text-xs text-muted">
              Describe an application in the chat — for example a B1 vocabulary
              matching game — and the Studio Agent will build it here. A live
              preview appears only after a version is successfully created.
            </p>
          </div>
        )}

        {!previewLoading && state.kind === "building" && <BuildingView state={state} />}

        {!previewLoading && state.kind === "failed" && (
          <div className="flex h-full min-h-64 flex-col items-center justify-center gap-3 rounded-xl border border-danger-soft bg-danger-soft p-8 text-center" role="alert">
            <p className="text-sm font-bold text-danger">
              The application could not be created
            </p>
            <p className="max-w-md text-xs text-danger">{state.message}</p>
            <p className="max-w-md text-[11px] text-muted">
              Your conversation is preserved. Ask the Studio Agent in the chat
              to try again or correct the request — no preview is shown until
              an application is successfully created.
            </p>
          </div>
        )}

        {!previewLoading && state.kind === "ready" && previewMode === "preview" && appPreviewUrl && (
          <div className="space-y-3">
            {state.warning && (
              <p className="rounded-xl border border-warning-soft bg-warning-soft px-3 py-2 text-[11px] text-warning" role="status">
                The last change did not complete: {state.warning} The preview
                below still shows the last successfully created version.
              </p>
            )}
            {appPublication && (
              <div className="rounded-xl border border-border bg-surface-2 p-3 text-xs">
                {appPublication.published ? (
                  <>
                    <p className="font-semibold">
                      Published v{appPublication.published_version_number} — students can
                      open this link:
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <input
                        readOnly
                        aria-label="Learner share URL"
                        value={
                          appPublication.share_token
                            ? `${typeof window !== "undefined" ? window.location.origin : ""}/api/v1/studio/public/apps/${appPublication.share_token}`
                            : ""
                        }
                        className="min-w-0 flex-1 rounded-lg border border-border bg-background px-2 py-1.5"
                      />
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          const url = `${window.location.origin}/api/v1/studio/public/apps/${appPublication.share_token}`;
                          void navigator.clipboard?.writeText(url).then(() => setCopied(true)).catch(() => undefined);
                        }}
                      >
                        {copied ? "Copied" : "Copy link"}
                      </Button>
                      {onUnpublishApp && (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={pubBusy}
                          onClick={() => {
                            setPubBusy(true);
                            void onUnpublishApp().finally(() => setPubBusy(false));
                          }}
                        >
                          Unpublish
                        </Button>
                      )}
                    </div>
                    {!appPublication.is_current_published &&
                      appPublication.current_version_number != null && (
                        <p className="mt-2 text-muted">
                          v{appPublication.current_version_number} is built but not yet
                          published.{" "}
                          {onPublishApp && (
                            <button
                              type="button"
                              className="font-bold text-brand underline"
                              disabled={pubBusy}
                              onClick={() => {
                                setPubBusy(true);
                                void onPublishApp().finally(() => setPubBusy(false));
                              }}
                            >
                              Publish v{appPublication.current_version_number}
                            </button>
                          )}
                        </p>
                      )}
                  </>
                ) : (
                  <p className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">Not published yet.</span>
                    {onPublishApp && (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={pubBusy}
                        onClick={() => {
                          setPubBusy(true);
                          void onPublishApp().finally(() => setPubBusy(false));
                        }}
                      >
                        Publish current version
                      </Button>
                    )}
                  </p>
                )}
              </div>
            )}
            {/* Built-app preview: sandboxed iframe (scripts only — no
                allow-same-origin, so generated code gets an opaque origin:
                no parent access, no cookies/storage, and the served CSP
                blocks network calls back into ASSET. */}
            <iframe
              ref={iframeRef}
              key={appPreviewVersionId ?? appPreviewUrl}
              title="Generated application preview"
              src={appPreviewUrl}
              sandbox="allow-scripts"
              referrerPolicy="no-referrer"
              className="h-[560px] w-full rounded-xl border border-border bg-white"
            />
          </div>
        )}
        {!previewLoading && state.kind === "ready" && previewMode === "preview" && artifact && !appPreviewUrl && (
          <div className="space-y-3">
            {state.warning && (
              <p className="rounded-xl border border-warning-soft bg-warning-soft px-3 py-2 text-[11px] text-warning" role="status">
                The last change did not complete: {state.warning} The preview
                below still shows the last successfully created version.
              </p>
            )}
            <ArtifactRenderer
              artifact={artifact}
              moduleType={moduleType ?? "lesson"}
              mode="owner_preview"
            />
          </div>
        )}
        {!previewLoading && state.kind === "ready" && previewMode === "structure" && artifact && (
          <div className="space-y-2">
            <p className="rounded-xl border border-border bg-surface-2 px-3 py-2 text-[11px] text-muted">
              Read-only structure of the saved artifact. Changes are made through
              the agent conversation and validated before a new version is saved.
            </p>
            <pre
              aria-label="Artifact structure"
              className="overflow-x-auto rounded-xl border border-border bg-background p-3 text-[11px] leading-relaxed text-foreground"
            >
              {JSON.stringify(artifact, null, 2)}
            </pre>
          </div>
        )}
      </div>
    </section>
  );
}

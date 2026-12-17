"use client";

import { useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import type {
  ChatMessage,
  StudioProject,
  StudioVersion,
  StudioVersionDetail,
} from "@/lib/api";
import { ArtifactRenderer } from "./ArtifactRenderer";

type MobilePanel = "chat" | "preview";

export function StudioWorkspace({
  project,
  messages,
  artifact,
  moduleType,
  currentVersionId,
  publishedVersionId,
  loading = false,
  previewLoading = false,
  previewError = "",
  error = "",
  agentStatus = "",
  versions = [],
  versionsLoading = false,
  versionsError = "",
  historicalVersion = null,
  onSelectVersion,
  onReturnToCurrent,
  onRestoreVersion,
  onSendMessage,
  onRefreshPreview,
  onPublish,
  onRename,
  onBack,
}: {
  project: StudioProject;
  messages: ChatMessage[];
  artifact: Record<string, unknown> | null;
  moduleType?: string | null;
  currentVersionId?: number | null;
  publishedVersionId?: number | null;
  loading?: boolean;
  previewLoading?: boolean;
  previewError?: string;
  error?: string;
  agentStatus?: string;
  versions?: StudioVersion[];
  versionsLoading?: boolean;
  versionsError?: string;
  historicalVersion?: StudioVersionDetail | null;
  onSelectVersion?: (versionId: number) => void;
  onReturnToCurrent?: () => void;
  onRestoreVersion?: (versionId: number) => Promise<void>;
  onSendMessage: (text: string) => Promise<void>;
  /** Reload the live preview artifact from the server. */
  onRefreshPreview?: () => Promise<void>;
  /** Publish the current version; resolves with the share token (if any). */
  onPublish?: () => Promise<{ share_token?: string | null }>;
  /** Persist a new project title. */
  onRename?: (title: string) => Promise<void>;
  onBack: () => void;
}) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [mobilePanel, setMobilePanel] = useState<MobilePanel>("chat");
  const [restoringId, setRestoringId] = useState<number | null>(null);
  const [restoreMessage, setRestoreMessage] = useState("");
  const [restoreError, setRestoreError] = useState("");
  const [fullscreen, setFullscreen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState("");
  const [shareToken, setShareToken] = useState<string | null>(null);
  /** "preview" renders the interactive artifact; "structure" inspects its JSON. */
  const [previewMode, setPreviewMode] = useState<"preview" | "structure">("preview");
  const [renaming, setRenaming] = useState(false);
  const [renameDraft, setRenameDraft] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState("");

  const send = async () => {
    const text = draft.trim();
    if (!text || sending) return;
    setSending(true);
    setSendError("");
    setDraft("");
    try {
      await onSendMessage(text);
    } catch (err) {
      // Preserve anything the user typed while the request was in flight;
      // otherwise restore the failed message.
      setDraft((prev) => prev || text);
      setSendError(err instanceof Error ? err.message : "Could not save message.");
    } finally {
      setSending(false);
    }
  };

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

  const saveRename = async () => {
    const title = renameDraft.trim();
    if (!onRename || !title || renameBusy) return;
    setRenameBusy(true);
    setRenameError("");
    try {
      await onRename(title);
      setRenaming(false);
    } catch (err) {
      setRenameError(err instanceof Error ? err.message : "Rename failed.");
    } finally {
      setRenameBusy(false);
    }
  };

  const publish = async () => {
    if (!onPublish || publishing) return;
    setPublishing(true);
    setPublishError("");
    try {
      const result = await onPublish();
      setShareToken(result.share_token ?? null);
    } catch (err) {
      setPublishError(err instanceof Error ? err.message : "Publish failed.");
    } finally {
      setPublishing(false);
    }
  };

  const displayArtifact = historicalVersion?.artifact ?? artifact;
  const displayModuleType = historicalVersion?.module_type ?? moduleType;
  const displayVersionId = historicalVersion?.id ?? currentVersionId;
  const isHistorical = Boolean(
    historicalVersion && !historicalVersion.is_current,
  );

  const saveLabel = sending ? "Saving…" : sendError ? "Not saved" : "Saved";

  return (
    <main
      aria-label="AI Studio workspace"
      className="mx-auto flex w-full max-w-7xl flex-col gap-4 px-4 py-5 sm:px-6"
    >
      <header className="flex flex-wrap items-center gap-3 rounded-2xl border border-border bg-surface p-4">
        <Button type="button" variant="secondary" size="sm" onClick={onBack}>
          Back to projects
        </Button>
        <div className="min-w-0 flex-1">
          {renaming ? (
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                void saveRename();
              }}
            >
              <input
                aria-label="Project title"
                value={renameDraft}
                onChange={(event) => setRenameDraft(event.target.value)}
                autoFocus
                className="min-w-0 flex-1 rounded-xl border border-border bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-brand focus:ring-4 focus:ring-brand/10"
              />
              <Button type="submit" size="sm" loading={renameBusy} disabled={!renameDraft.trim()}>
                Save
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setRenaming(false)}
              >
                Cancel
              </Button>
            </form>
          ) : (
            <div className="flex items-center gap-2">
              <h1 className="truncate text-lg font-bold text-foreground">{project.title}</h1>
              {onRename && (
                <button
                  type="button"
                  aria-label="Rename project"
                  onClick={() => {
                    setRenameDraft(project.title);
                    setRenameError("");
                    setRenaming(true);
                  }}
                  className="text-xs font-semibold text-muted underline-offset-2 hover:text-foreground hover:underline"
                >
                  Rename
                </button>
              )}
            </div>
          )}
          <p className="text-xs text-muted">
            Project #{project.id} · Session {project.chat_session_id}
          </p>
          {renameError && (
            <p className="text-xs text-danger" role="alert">
              {renameError}
            </p>
          )}
        </div>
        <Badge tone={project.status === "active" ? "success" : "neutral"}>
          {project.status}
        </Badge>
        <span
          className={`text-xs font-semibold ${sendError ? "text-danger" : "text-muted"}`}
          role="status"
          aria-live="polite"
        >
          {saveLabel}
        </span>
        {(currentVersionId || publishedVersionId) && (
          <span className="text-xs text-muted">
            Version {currentVersionId ?? "—"}
            {publishedVersionId
              ? ` · Published ${publishedVersionId}`
              : " · Not published"}
          </span>
        )}
        {onPublish && currentVersionId ? (
          <Button
            type="button"
            size="sm"
            loading={publishing}
            onClick={() => void publish()}
          >
            Publish
          </Button>
        ) : null}
      </header>

      {shareToken && (
        <p className="rounded-xl border border-success-soft bg-success-soft px-3 py-2 text-xs text-success" role="status">
          Published. Share link: /public/activities/{shareToken}
        </p>
      )}
      {publishError && (
        <p className="rounded-xl border border-danger-soft bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">
          {publishError}
        </p>
      )}

      <div
        className="flex gap-2 md:hidden"
        role="group"
        aria-label="Workspace panel"
      >
        <Button
          type="button"
          size="sm"
          variant={mobilePanel === "chat" ? "primary" : "secondary"}
          aria-pressed={mobilePanel === "chat"}
          onClick={() => setMobilePanel("chat")}
        >
          Chat
        </Button>
        <Button
          type="button"
          size="sm"
          variant={mobilePanel === "preview" ? "primary" : "secondary"}
          aria-pressed={mobilePanel === "preview"}
          onClick={() => setMobilePanel("preview")}
        >
          Preview
        </Button>
      </div>

      <div className="grid gap-4 md:h-[calc(100vh-13rem)] md:grid-cols-2">
        <section
          aria-label="Project conversation"
          className={`min-h-[26rem] flex-col overflow-hidden rounded-2xl border border-border bg-surface ${
            mobilePanel === "preview" ? "hidden md:flex" : "flex"
          }`}
        >
          <div className="border-b border-border px-4 py-3">
            <h2 className="text-sm font-bold text-foreground">Agent chat</h2>
            <p className="text-[11px] text-muted">
              Conversation for this project only.
            </p>
            {agentStatus && (
              <p className="mt-2 text-[11px] font-semibold text-brand-ink" role="status" aria-live="polite">
                {agentStatus}
              </p>
            )}
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-4" aria-live="polite">
            {loading && <p className="text-xs text-muted">Loading conversation…</p>}
            {error && (
              <div className="rounded-xl border border-danger-soft bg-danger-soft p-3 text-xs text-danger" role="alert">
                {error}
              </div>
            )}
            {!loading && !error && messages.length === 0 && (
              <p className="text-xs text-muted">
                No messages yet. Describe the application you want to build.
              </p>
            )}
            {messages.map((message, index) => {
              const isAgent = message.sender === "ai" || message.sender === "agent";
              return (
                <article
                  key={`${message.created_at ?? "message"}-${index}`}
                  aria-label={isAgent ? "Agent message" : "Your message"}
                  className={`max-w-[92%] rounded-2xl border px-3 py-2 text-xs ${
                    isAgent
                      ? "border-border bg-surface-2 text-foreground"
                      : "ms-auto border-brand/30 bg-brand-soft text-brand-ink"
                  }`}
                >
                  <div className="mb-1 text-[10px] font-bold uppercase tracking-wide opacity-70">
                    {isAgent ? "Agent" : "You"}
                  </div>
                  <p className="whitespace-pre-wrap">{message.text}</p>
                </article>
              );
            })}
          </div>

          <div className="border-t border-border p-3">
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void send();
              }}
            >
              <label
                htmlFor="studio-message"
                className="mb-1 block text-[11px] font-semibold text-muted"
              >
                Message
              </label>
              <textarea
                id="studio-message"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void send();
                  }
                }}
                rows={3}
                placeholder="Describe a new application or a change…"
                className="w-full resize-y rounded-xl border border-border bg-background p-3 text-xs text-foreground outline-none focus:border-brand focus:ring-4 focus:ring-brand/10"
              />
              {sendError && (
                <p className="mt-1 text-[11px] text-danger" role="alert">
                  {sendError}
                </p>
              )}
              <div className="mt-2 flex items-center justify-between gap-2">
                <span className="text-[10px] text-muted">
                  Enter sends · Shift+Enter adds a line
                </span>
                <Button
                  type="submit"
                  size="sm"
                  loading={sending}
                  disabled={!draft.trim()}
                >
                  Send
                </Button>
              </div>
            </form>
          </div>
        </section>

        <section
          aria-label="Artifact preview"
          className={
            fullscreen
              ? "fixed inset-0 z-50 flex flex-col overflow-hidden bg-surface"
              : `min-h-[26rem] flex-col overflow-hidden rounded-2xl border border-border bg-surface ${
                  mobilePanel === "chat" ? "hidden md:flex" : "flex"
                }`
          }
        >
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <div className="min-w-0">
              <h2 className="text-sm font-bold text-foreground">
                {isHistorical ? "Historical preview" : "Live preview"}
              </h2>
              <p className="text-[11px] text-muted">
                {displayModuleType
                  ? `${displayModuleType} artifact`
                  : "Project artifact"}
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
            {!previewLoading && previewError && (
              <div className="rounded-xl border border-danger-soft bg-danger-soft p-3 text-xs text-danger" role="alert">
                {previewError}
              </div>
            )}
            {!previewLoading && !previewError && !displayArtifact && (
              <div className="rounded-xl border border-dashed border-border p-6 text-center text-xs text-muted">
                No artifact yet. A preview will appear after generation
                produces a version for this project.
              </div>
            )}
            {!previewLoading && !previewError && displayArtifact && previewMode === "preview" && (
              <ArtifactRenderer
                artifact={displayArtifact}
                moduleType={displayModuleType ?? "lesson"}
                mode="owner_preview"
              />
            )}
            {!previewLoading && !previewError && displayArtifact && previewMode === "structure" && (
              <div className="space-y-2">
                <p className="rounded-xl border border-border bg-surface-2 px-3 py-2 text-[11px] text-muted">
                  Read-only structure of the saved artifact. Changes are made through
                  the agent conversation and validated before a new version is saved.
                </p>
                <pre
                  aria-label="Artifact structure"
                  className="overflow-x-auto rounded-xl border border-border bg-background p-3 text-[11px] leading-relaxed text-foreground"
                >
                  {JSON.stringify(displayArtifact, null, 2)}
                </pre>
              </div>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}

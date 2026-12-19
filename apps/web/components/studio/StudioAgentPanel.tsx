"use client";

/**
 * Left panel of the two-panel Studio workspace (Phase 9B): the Studio Agent.
 * Owns conversation presentation, the composer, project title/rename,
 * publishing, and project-history navigation. All server state stays in
 * StudioProjectLoader; this component is presentation + local UI state.
 */

import { useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import type { ChatMessage, StudioProject } from "@/lib/api";
import { ProjectHistoryNav } from "./ProjectHistoryNav";

export interface StudioAgentPanelProps {
  project: StudioProject;
  messages: ChatMessage[];
  loading?: boolean;
  error?: string;
  agentStatus?: string;
  currentVersionId?: number | null;
  publishedVersionId?: number | null;
  /** Notifies the workspace shell while a send/stream is in flight. */
  onBusyChange?: (busy: boolean) => void;
  onSendMessage: (text: string) => Promise<void>;
  onPublish?: () => Promise<{ share_token?: string | null }>;
  onRename?: (title: string) => Promise<void>;
  onBack?: () => void;
  projects?: StudioProject[];
  projectsLoading?: boolean;
  projectsError?: string;
  creatingProject?: boolean;
  onOpenProject?: (project: StudioProject) => void;
  onNewProject?: () => Promise<void> | void;
  className?: string;
}

export function StudioAgentPanel({
  project,
  messages,
  loading = false,
  error = "",
  agentStatus = "",
  currentVersionId = null,
  publishedVersionId = null,
  onBusyChange,
  onSendMessage,
  onPublish,
  onRename,
  onBack,
  projects = [],
  projectsLoading = false,
  projectsError = "",
  creatingProject = false,
  onOpenProject,
  onNewProject,
  className = "",
}: StudioAgentPanelProps) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState("");
  const [shareToken, setShareToken] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [renameDraft, setRenameDraft] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState("");

  const send = async () => {
    const text = draft.trim();
    if (!text || sending) return;
    setSending(true);
    onBusyChange?.(true);
    setSendError("");
    setDraft("");
    try {
      await onSendMessage(text);
    } catch (err) {
      // Preserve anything typed while the request was in flight; otherwise
      // restore the failed message so nothing the user wrote is lost.
      setDraft((prev) => prev || text);
      setSendError(err instanceof Error ? err.message : "Could not save message.");
    } finally {
      setSending(false);
      onBusyChange?.(false);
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

  const saveLabel = sending ? "Saving…" : sendError ? "Not saved" : "Saved";
  const showHistory = Boolean(onOpenProject || onNewProject);

  return (
    <section
      aria-label="Project conversation"
      className={`flex-col overflow-hidden rounded-2xl border border-border bg-surface ${className}`}
    >
      <div className="space-y-3 border-b border-border px-4 py-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-[10px] font-bold uppercase tracking-widest text-brand-ink">
              Studio Agent
            </p>
            {renaming ? (
              <form
                className="mt-1 flex flex-wrap items-center gap-2"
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
              <div className="mt-0.5 flex items-center gap-2">
                <h1 className="truncate text-base font-bold text-foreground">
                  {project.title}
                </h1>
                {onRename && (
                  <button
                    type="button"
                    aria-label="Rename project"
                    onClick={() => {
                      setRenameDraft(project.title);
                      setRenameError("");
                      setRenaming(true);
                    }}
                    className="shrink-0 text-xs font-semibold text-muted underline-offset-2 hover:text-foreground hover:underline"
                  >
                    Rename
                  </button>
                )}
              </div>
            )}
            <p className="mt-0.5 text-[11px] text-muted">
              Describe an application — the Agent builds it here.
            </p>
            {renameError && (
              <p className="mt-1 text-xs text-danger" role="alert">
                {renameError}
              </p>
            )}
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1">
            <Badge tone={project.status === "active" ? "success" : "neutral"}>
              {project.status}
            </Badge>
            <span
              className={`text-[11px] font-semibold ${sendError ? "text-danger" : "text-muted"}`}
              role="status"
              aria-live="polite"
            >
              {saveLabel}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onBack && (
            <Button type="button" variant="secondary" size="sm" onClick={onBack}>
              Back to projects
            </Button>
          )}
          {(currentVersionId || publishedVersionId) && (
            <span className="text-[11px] text-muted">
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
        </div>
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

        {showHistory && onOpenProject && (
          <ProjectHistoryNav
            projects={projects}
            activeProjectId={project.id}
            loading={projectsLoading}
            error={projectsError}
            creating={creatingProject}
            onOpen={onOpenProject}
            onNewProject={onNewProject}
          />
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
            No messages yet. Describe the application you want to build — for
            example a B1 vocabulary matching game with five travel words.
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
                {isAgent ? "Studio Agent" : "You"}
              </div>
              <p className="whitespace-pre-wrap">{message.text}</p>
            </article>
          );
        })}
        {agentStatus && (
          <p className="text-[11px] font-semibold text-brand-ink" role="status" aria-live="polite">
            {agentStatus}
          </p>
        )}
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
            className="w-full resize-y rounded-xl border border-border bg-background p-3 text-sm text-foreground outline-none focus:border-brand focus:ring-4 focus:ring-brand/10"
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
  );
}

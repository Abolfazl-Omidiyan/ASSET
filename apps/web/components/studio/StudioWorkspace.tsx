"use client";

/**
 * Two-panel Studio workspace (Phase 9B): Studio Agent chat (left) +
 * application environment (right). This component is only the layout
 * composer — conversation/creation state lives in StudioProjectLoader,
 * presentation in StudioAgentPanel / AppEnvironment.
 *
 * The workspace renders under a local `.dark` ancestor so the shared design
 * tokens resolve to the dark workspace palette without affecting other pages.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import type {
  ChatMessage,
  StudioProject,
  StudioVersion,
  StudioVersionDetail,
} from "@/lib/api";
import { AppEnvironment } from "./AppEnvironment";
import {
  derivePreviewState,
  type AgentActivityStage,
} from "./previewState";
import { StudioAgentPanel } from "./StudioAgentPanel";

type MobilePanel = "chat" | "preview";

function latestError(messages: ChatMessage[]): string {
  // The most recent agent outcome decides: an error only counts as "current"
  // when no successful agent message has arrived after it.
  for (let i = messages.length - 1; i >= 0; i--) {
    const message = messages[i];
    const isAgent = message.sender === "ai" || message.sender === "agent";
    if (!isAgent) continue;
    return message.kind === "studio_error" ? message.text : "";
  }
  return "";
}

/**
 * Durable diagnostic recovery: a failed build persists its sanitized
 * excerpt inside the studio_error message text. When no live build event
 * supplied one this session, recover it from that latest error — a later
 * success already cleared `latestError`, so stale failures never revive.
 */
export function restoredDiagnostic(
  messages: ChatMessage[],
  liveDiagnostic: string,
): string {
  if (liveDiagnostic) return liveDiagnostic;
  const errorText = latestError(messages);
  const marker = "Runtime diagnostic [untrusted build output]:";
  const at = errorText.indexOf(marker);
  if (at < 0) return "";
  const excerpt = errorText.slice(at + marker.length).trim();
  return excerpt ? `Uncaught runtime failure:\n${excerpt}` : "";
}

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
  buildDiagnostic = "",
  error = "",
  agentStatus = "",
  activityStage = "idle",
  jobActive = false,
  versions = [],
  versionsLoading = false,
  versionsError = "",
  historicalVersion = null,
  appPreviewUrl = null,
  appPreviewVersionId = null,
  appCurrentVersionId = null,
  appPublication = null,
  onSourceSaved,
  onPublishApp,
  onUnpublishApp,
  projects = [],
  projectsLoading = false,
  projectsError = "",
  creatingProject = false,
  onSelectVersion,
  onReturnToCurrent,
  onRestoreVersion,
  onSendMessage,
  onRefreshPreview,
  onPublish,
  onRename,
  onBack,
  onOpenProject,
  onNewProject,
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
  buildDiagnostic?: string;
  error?: string;
  agentStatus?: string;
  activityStage?: AgentActivityStage;
  jobActive?: boolean;
  versions?: StudioVersion[];
  versionsLoading?: boolean;
  versionsError?: string;
  historicalVersion?: StudioVersionDetail | null;
  appPreviewUrl?: string | null;
  appPreviewVersionId?: number | null;
  appCurrentVersionId?: number | null;
  appPublication?: import("@/lib/api").StudioAppPublication | null;
  onSourceSaved?: (newVersionId: number) => void;
  onPublishApp?: () => Promise<void>;
  onUnpublishApp?: () => Promise<void>;
  projects?: StudioProject[];
  projectsLoading?: boolean;
  projectsError?: string;
  creatingProject?: boolean;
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
  onOpenProject?: (project: StudioProject) => void;
  onNewProject?: () => Promise<void> | void;
}) {
  const [mobilePanel, setMobilePanel] = useState<MobilePanel>("chat");
  const [busy, setBusy] = useState(false);

  const displayArtifact = historicalVersion?.artifact ?? artifact;
  const displayModuleType = historicalVersion?.module_type ?? moduleType;
  const displayVersionId =
    historicalVersion?.id ?? appPreviewVersionId ?? currentVersionId;
  const isHistorical = Boolean(
    (historicalVersion && !historicalVersion.is_current) ||
      (appPreviewVersionId != null &&
        appCurrentVersionId != null &&
        appPreviewVersionId !== appCurrentVersionId),
  );

  const previewState = derivePreviewState({
    artifact: displayArtifact,
    appPreviewReady: Boolean(appPreviewUrl),
    busy: busy || jobActive,
    statusText: agentStatus,
    stage: activityStage,
    lastError: latestError(messages),
    previewError,
    buildDiagnostic: restoredDiagnostic(messages, buildDiagnostic),
  });

  return (
    <main
      aria-label="AI Studio workspace"
      className="dark mx-auto flex w-full max-w-[1600px] flex-col gap-3 bg-background px-3 py-4 text-foreground sm:px-5"
    >
      <div
        className="flex gap-2 lg:hidden"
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

      <div className="grid gap-3 lg:h-[calc(100dvh-9rem)] lg:grid-cols-[minmax(340px,400px)_1fr]">
        <StudioAgentPanel
          project={project}
          messages={messages}
          loading={loading}
          error={error}
          agentStatus={agentStatus}
          currentVersionId={currentVersionId}
          publishedVersionId={publishedVersionId}
          onBusyChange={setBusy}
          onSendMessage={onSendMessage}
          onPublish={onPublish}
          onRename={onRename}
          onBack={onBack}
          projects={projects}
          projectsLoading={projectsLoading}
          projectsError={projectsError}
          creatingProject={creatingProject}
          onOpenProject={onOpenProject}
          onNewProject={onNewProject}
          className={
            mobilePanel === "preview" ? "hidden lg:flex" : "flex"
          }
        />
        <AppEnvironment
          state={previewState}
          artifact={displayArtifact}
          moduleType={displayModuleType}
          displayVersionId={displayVersionId}
          isHistorical={isHistorical}
          historicalVersion={historicalVersion}
          appPreviewUrl={appPreviewUrl}
          appPreviewVersionId={appPreviewVersionId}
          appPublication={appPublication}
          projectId={project.id}
          onSourceSaved={onSourceSaved}
          onPublishApp={onPublishApp}
          onUnpublishApp={onUnpublishApp}
          previewLoading={previewLoading}
          versions={versions}
          versionsLoading={versionsLoading}
          versionsError={versionsError}
          onSelectVersion={onSelectVersion}
          onReturnToCurrent={onReturnToCurrent}
          onRestoreVersion={onRestoreVersion}
          onRefreshPreview={onRefreshPreview}
          className={
            mobilePanel === "chat" ? "hidden lg:flex" : "flex"
          }
        />
      </div>
    </main>
  );
}

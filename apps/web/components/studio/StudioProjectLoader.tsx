"use client";

import { useCallback, useEffect, useState } from "react";

import {
  api,
  ApiError,
  type ChatMessage,
  type ContentModule,
  type StudioProject,
  type StudioVersion,
  type StudioVersionDetail,
} from "@/lib/api";
import Button from "@/components/ui/Button";
import {
  consumePendingPrompt,
  DEFAULT_PROJECT_TITLE,
  deriveProjectTitle,
  isDefaultProjectTitle,
} from "./projectTitle";
import type { AgentActivityStage } from "./previewState";
import { StudioWorkspace } from "./StudioWorkspace";

function mergeMessage(prev: ChatMessage[], incoming: ChatMessage): ChatMessage[] {
  if (incoming.id != null) {
    const index = prev.findIndex((message) => message.id === incoming.id);
    if (index >= 0) {
      const next = [...prev];
      const current = next[index];
      next[index] = {
        ...current,
        ...incoming,
        text:
          incoming.kind === "studio_delta"
            ? current.text + incoming.text
            : incoming.text,
      };
      return next;
    }
  }
  return [...prev, incoming];
}

export function StudioProjectLoader({
  projectId,
  onBack,
  onOpenProject,
}: {
  projectId: number;
  onBack: () => void;
  /** Navigate to another project (history nav / new project). */
  onOpenProject?: (project: StudioProject) => void;
}) {
  const [project, setProject] = useState<StudioProject | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [module, setModule] = useState<ContentModule | null>(null);
  const [loading, setLoading] = useState(true);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [buildDiagnostic, setBuildDiagnostic] = useState("");
  const [error, setError] = useState("");
  const [agentStatus, setAgentStatus] = useState("");
  const [versions, setVersions] = useState<StudioVersion[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(false);
  const [versionsError, setVersionsError] = useState("");
  const [historicalVersion, setHistoricalVersion] =
    useState<StudioVersionDetail | null>(null);
  const [appPublication, setAppPublication] = useState<import("@/lib/api").StudioAppPublication | null>(null);
  const [appPreviewUrl, setAppPreviewUrl] = useState<string | null>(null);
  const [appPreviewVersionId, setAppPreviewVersionId] = useState<number | null>(null);
  const [appCurrentVersionId, setAppCurrentVersionId] = useState<number | null>(null);
  const [projects, setProjects] = useState<StudioProject[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [projectsError, setProjectsError] = useState("");
  const [creatingProject, setCreatingProject] = useState(false);
  const [jobActive, setJobActive] = useState(false);
  const [activityStage, setActivityStage] = useState<AgentActivityStage>("idle");

  const loadAppPreview = useCallback(
    async (versionId?: number) => {
      try {
        const rows = await api.studio.appVersions(projectId);
        setVersions(
          rows.map((v) => ({
            id: v.id,
            version_number: v.version_number,
            description: v.description,
            created_at: v.created_at,
            is_current: v.is_current,
            is_published: false,
            origin: "builder",
            job_status: v.build_status,
          })),
        );
        const current = rows.find((v) => v.is_current) ?? rows[0];
        if (current) setAppCurrentVersionId(current.id);
        const target =
          rows.find((v) => v.id === versionId) ?? current ?? null;
        if (!target) {
          setAppPreviewUrl(null);
          setAppPreviewVersionId(null);
          return;
        }
        const minted = await api.studio.appPreviewUrl(projectId, target.id);
        setAppPreviewUrl(minted.url);
        setAppPreviewVersionId(target.id);
        setPreviewError("");
        try {
          setAppPublication(await api.studio.appPublication(projectId));
        } catch {
          setAppPublication(null);
        }
      } catch {
        setPreviewError("Could not load the application preview.");
      }
    },
    [projectId],
  );

  // Sanitized runtime-failure excerpt from build events (server-capped;
  // rendered as text only). Cleared on success/new send.
  const applyBuildEvent = useCallback((event: string, data: Record<string, unknown>) => {
    if (event !== "build") return;
    if (data.status === "failed") {
      setBuildDiagnostic(
        typeof data.runtime_diagnostic === "string" ? data.runtime_diagnostic : "",
      );
    } else {
      setBuildDiagnostic("");
    }
  }, []);

  const streamText = useCallback(
    async (text: string, currentTitle: string | undefined) => {
    // First request on a prompt-created project: derive its title from the
    // request itself (best effort — the placeholder stays on failure, and
    // explicit user titles are never overwritten).
    if (isDefaultProjectTitle(currentTitle)) {
      try {
        const updated = await api.studio.updateProject(projectId, {
          title: deriveProjectTitle(text),
        });
        setProject(updated);
        setProjects((prev) =>
          prev.map((row) => (row.id === updated.id ? updated : row)),
        );
      } catch {
        // Non-fatal: generation proceeds with the placeholder title.
      }
    }
    setJobActive(true);
    setBuildDiagnostic("");
    setActivityStage("accepted");
    let persisted = false;
    let streamError = "";
    const idempotencyKey =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `studio-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    try {
      await api.studio.streamMessage(
        projectId,
        text,
        {
          onStatus: (status, data) => {
            setAgentStatus(status);
            const stage = typeof data?.stage === "string" ? data.stage : "";
            setActivityStage(
              stage.includes("plan")
                ? "planning"
                : stage.includes("generat")
                  ? "generating"
                  : "working",
            );
            const userId = data?.user_message_id;
            if (typeof userId === "number" && !persisted) {
              persisted = true;
              setMessages((prev) =>
                mergeMessage(prev, {
                  id: userId,
                  sender: "user",
                  text,
                }),
              );
            }
          },
          onDelta: (delta, data) => {
            setAgentStatus("");
            const messageId = data?.message_id;
            setMessages((prev) =>
              mergeMessage(prev, {
                id: typeof messageId === "number" ? messageId : undefined,
                sender: "ai",
                text: delta,
                kind: "studio_delta",
              }),
            );
          },
          onClarification: (data) => {
            setAgentStatus("");
            const messageId = data.message_id;
            setMessages((prev) =>
              mergeMessage(prev, {
                id: typeof messageId === "number" ? messageId : undefined,
                sender: "ai",
                text: String(data.text ?? "Clarification needed."),
                kind: "studio_clarification",
              }),
            );
          },
          onArtifact: () => {
            setActivityStage("saving");
            setAgentStatus("Artifact persisted. Preparing the preview…");
          },
          onVersion: () => {
            setActivityStage("saving");
            setAgentStatus("New artifact version saved…");
          },
          onPreviewReady: (data) => {
            setBuildDiagnostic("");
            const appVersionId = data.version_id;
            if (typeof appVersionId === "number") {
              void loadAppPreview(appVersionId);
            }
            const moduleId = data.module_id;
            if (typeof moduleId === "number") {
              void api.content
                .get(moduleId)
                .then((loaded) => {
                  setModule(loaded);
                  setPreviewError("");
                })
                .catch(() => setPreviewError("Could not refresh the preview."));
            }
          },
          onEvent: (event, data) => {
            applyBuildEvent(event, data);
            if (event === "plan") {
              setActivityStage("planning");
              setAgentStatus(
                `Plan ready: ${String(data.title ?? data.module_type ?? "content plan")}`,
              );
            }
          },
          onError: (message, _code, data) => {
            streamError = message;
            setAgentStatus("");
            const messageId = data?.message_id;
            setMessages((prev) =>
              mergeMessage(prev, {
                id: typeof messageId === "number" ? messageId : undefined,
                sender: "ai",
                text: message,
                kind: "studio_error",
              }),
            );
          },
          onEventId: (eventId) => {
            if (typeof window === "undefined") return;
            const jobId = eventId.includes(":")
              ? eventId.split(":")[0]
              : "current";
            window.localStorage.setItem(`studio:lastEvent:${jobId}`, eventId);
          },
          onDone: () => {
            setAgentStatus("");
            void api.studio
              .messages(projectId)
              .then(setMessages)
              .catch(() => undefined);
            void api.studio
              .versions(projectId)
              .then(setVersions)
              .catch(() => undefined);
          },
        },
        idempotencyKey,
      );
    } finally {
      setJobActive(false);
      setActivityStage("idle");
    }
    if (!persisted) {
      throw new Error(streamError || "The message was not saved.");
    }
    },
    [projectId, loadAppPreview, applyBuildEvent],
  );

  const handleNewProject = useCallback(async () => {
    if (creatingProject) return;
    setCreatingProject(true);
    setProjectsError("");
    try {
      const created = await api.studio.createProject({
        title: DEFAULT_PROJECT_TITLE,
      });
      setProjects((prev) => [
        created,
        ...prev.filter((row) => row.id !== created.id),
      ]);
      onOpenProject?.(created);
    } catch {
      setProjectsError("Could not create a new project.");
    } finally {
      setCreatingProject(false);
    }
    },
    [creatingProject, onOpenProject],
  );

  useEffect(() => {
    let active = true;
    void (async () => {
      setLoading(true);
      setError("");
      try {
        const loadedProject = await api.studio.project(projectId);
        const loadedMessages = await api.studio.messages(projectId);
        if (!active) return;
        setProject(loadedProject);
        setMessages(loadedMessages);
        if (loadedProject.kind === "app") {
          void loadAppPreview();
        }

        if (loadedProject.content_module_id) {
          setPreviewLoading(true);
          try {
            const loadedModule = await api.content.get(
              loadedProject.content_module_id,
            );
            if (active) setModule(loadedModule);
          } catch (err) {
            if (active) {
              setPreviewError(
                err instanceof ApiError
                  ? err.message
                  : "Could not load the project artifact.",
              );
            }
          } finally {
            if (active) setPreviewLoading(false);
          }
          setVersionsLoading(true);
          try {
            const loadedVersions = await api.studio.versions(projectId);
            if (active) setVersions(loadedVersions);
          } catch {
            if (active) setVersionsError("Could not load version history.");
          } finally {
            if (active) setVersionsLoading(false);
          }
        }

        setProjectsLoading(true);
        void api.studio
          .projects()
          .then((rows) => {
            if (active) setProjects(rows);
          })
          .catch(() => {
            if (active) setProjectsError("Could not load project history.");
          })
          .finally(() => {
            if (active) setProjectsLoading(false);
          });

        const activeJob = await api.studio.activeJob(projectId).catch(() => null);
        if (active && activeJob) {
          setJobActive(true);
          setActivityStage("working");
          setAgentStatus("Reconnecting to the active Studio job…");
          const storageKey = `studio:lastEvent:${activeJob.id}`;
          void api.studio
            .streamJob(
              activeJob.id,
              {
                onStatus: (status) => {
                  if (active) setAgentStatus(status);
                },
                onPreviewReady: (data) => {
                  setBuildDiagnostic("");
                  const appVersionId = data.version_id;
                  if (typeof appVersionId === "number") {
                    void loadAppPreview(appVersionId);
                  }
                  const moduleId = data.module_id;
                  if (typeof moduleId === "number") {
                    void api.content
                      .get(moduleId)
                      .then((loaded) => {
                        if (active) {
                          setModule(loaded);
                          setPreviewError("");
                        }
                      })
                      .catch(() => {
                        if (active) setPreviewError("Could not refresh the preview.");
                      });
                  }
                },
                onEvent: (event, data) => applyBuildEvent(event, data),
                onEventId: (eventId) => {
                  if (typeof window !== "undefined") {
                    window.localStorage.setItem(storageKey, eventId);
                  }
                },
                onError: (message) => {
                  if (active) {
                    setAgentStatus("");
                    setJobActive(false);
                    setActivityStage("idle");
                    setError(message);
                  }
                },
                onDone: () => {
                  if (!active) return;
                  setAgentStatus("");
                  setJobActive(false);
                  setActivityStage("idle");
                  void api.studio
                    .messages(projectId)
                    .then((rows) => {
                      if (active) setMessages(rows);
                    })
                    .catch(() => undefined);
                  void api.studio
                    .versions(projectId)
                    .then((rows) => {
                      if (active) setVersions(rows);
                    })
                    .catch(() => undefined);
                },
              },
              typeof window !== "undefined"
                ? window.localStorage.getItem(storageKey) ?? undefined
                : undefined,
            )
            .catch(() => {
              if (active) {
                setAgentStatus("");
                setJobActive(false);
                setActivityStage("idle");
              }
            });
        }

        // Prompt-first home flow: a stashed first request for this fresh
        // project is sent exactly once here (cleared before sending).
        if (active && !activeJob && loadedMessages.length === 0) {
          const pending = consumePendingPrompt(projectId);
          if (pending) {
            void streamText(pending, loadedProject.title);
          }
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof ApiError && err.status === 404
              ? "Project not found or unavailable."
              : err instanceof ApiError
                ? err.message
                : "Could not load this project.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [projectId, streamText, loadAppPreview, applyBuildEvent]);

  if (loading) {
    return (
      <main className="mx-auto max-w-7xl p-6">
        <Button type="button" variant="secondary" size="sm" onClick={onBack}>
          Back to projects
        </Button>
        <p className="mt-4 text-xs text-muted" role="status">
          Loading project…
        </p>
      </main>
    );
  }

  if (error || !project) {
    return (
      <main className="mx-auto max-w-7xl p-6">
        <Button type="button" variant="secondary" size="sm" onClick={onBack}>
          Back to projects
        </Button>
        <div
          className="mt-4 rounded-xl border border-danger-soft bg-danger-soft p-4 text-xs text-danger"
          role="alert"
        >
          {error || "Project not found."}
        </div>
      </main>
    );
  }

  return (
    <StudioWorkspace
      project={project}
      messages={messages}
      artifact={module?.artifact ?? null}
      moduleType={module?.module_type}
      currentVersionId={module?.current_version_id}
      publishedVersionId={module?.published_version_id}
      previewLoading={previewLoading}
      previewError={previewError}
      buildDiagnostic={buildDiagnostic}
      agentStatus={agentStatus}
      versions={versions}
      versionsLoading={versionsLoading}
      versionsError={versionsError}
      historicalVersion={historicalVersion}
      appPreviewUrl={appPreviewUrl}
      appPreviewVersionId={appPreviewVersionId}
      appCurrentVersionId={appCurrentVersionId}
      appPublication={appPublication}
      onSourceSaved={async (newVersionId) => {
        await loadAppPreview(newVersionId);
      }}
      onPublishApp={async () => {
        await api.studio.publishApp(projectId, appCurrentVersionId);
        await loadAppPreview();
      }}
      onUnpublishApp={async () => {
        await api.studio.unpublishApp(projectId);
        await loadAppPreview();
      }}
      onSelectVersion={(versionId) => {
        if (project.kind === "app") {
          void loadAppPreview(versionId);
          return;
        }
        void api.studio
          .version(projectId, versionId)
          .then(setHistoricalVersion)
          .catch(() => setVersionsError("Could not load that version."));
      }}
      onReturnToCurrent={() => {
        setHistoricalVersion(null);
        if (project.kind === "app") {
          void loadAppPreview(appCurrentVersionId ?? undefined);
        }
      }}
      onRestoreVersion={async (versionId) => {
        const restored = await api.studio.restoreVersion(projectId, versionId);
        const loaded = await api.content.get(restored.module_id);
        const rows = await api.studio.versions(projectId);
        setModule(loaded);
        setVersions(rows);
        setHistoricalVersion(null);
        setPreviewError("");
      }}
      onBack={onBack}
      onRename={async (title) => {
        const updated = await api.studio.updateProject(projectId, { title });
        setProject(updated);
      }}
      onRefreshPreview={async () => {
        if (!module) return;
        const loaded = await api.content.get(module.id);
        setModule(loaded);
        setPreviewError("");
      }}
      onPublish={async () => {
        if (!module) throw new Error("Nothing to publish yet.");
        const published = await api.content.publish(module.id);
        setModule(published);
        const rows = await api.studio.versions(projectId).catch(() => null);
        if (rows) setVersions(rows);
        try {
          const share = await api.content.getShare(module.id);
          return { share_token: share.share_token };
        } catch {
          return { share_token: null };
        }
      }}
      onSendMessage={async (text) => {
        await streamText(text, project.title);
      }}
      activityStage={activityStage}
      jobActive={jobActive}
      projects={projects}
      projectsLoading={projectsLoading}
      projectsError={projectsError}
      creatingProject={creatingProject}
      onOpenProject={onOpenProject ? (row) => onOpenProject(row) : undefined}
      onNewProject={onOpenProject ? handleNewProject : undefined}
    />
  );
}

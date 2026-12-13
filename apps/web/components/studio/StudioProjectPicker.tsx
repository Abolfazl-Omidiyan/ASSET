"use client";

import { useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import type { StudioProject } from "@/lib/api";

export function StudioProjectPicker({
  projects,
  loading,
  error,
  onCreate,
  onOpen,
}: {
  projects: StudioProject[];
  loading: boolean;
  error: string;
  onCreate: (title: string) => Promise<void>;
  onOpen: (project: StudioProject) => void;
}) {
  const [title, setTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  const create = async () => {
    const value = title.trim();
    if (!value || creating) return;
    setCreating(true);
    setCreateError("");
    try {
      await onCreate(value);
      setTitle("");
    } catch (err) {
      setCreateError(
        err instanceof Error ? err.message : "Could not create project.",
      );
    } finally {
      setCreating(false);
    }
  };

  return (
    <main className="mx-auto w-full max-w-5xl space-y-5 px-4 py-6 sm:px-6">
      <header>
        <h1 className="text-2xl font-extrabold text-foreground">AI Studio</h1>
        <p className="mt-1 text-sm text-muted">
          Open a persistent project or start a new application workspace.
        </p>
      </header>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void create();
        }}
        className="rounded-2xl border border-border bg-surface p-4"
      >
        <label
          htmlFor="new-project-title"
          className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted"
        >
          New project
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="new-project-title"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            maxLength={255}
            placeholder="e.g. Travel vocabulary app"
            className="min-w-0 flex-1 rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-brand focus:ring-4 focus:ring-brand/10"
          />
          <Button type="submit" loading={creating} disabled={!title.trim()}>
            Create project
          </Button>
        </div>
        {createError && (
          <p className="mt-2 text-xs text-danger" role="alert">
            {createError}
          </p>
        )}
      </form>

      <section aria-label="Your projects" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-foreground">Your projects</h2>
          <Badge tone="neutral">{projects.length}</Badge>
        </div>

        {loading && <p className="text-xs text-muted">Loading projects…</p>}
        {error && (
          <div
            className="rounded-xl border border-danger-soft bg-danger-soft p-3 text-xs text-danger"
            role="alert"
          >
            {error}
          </div>
        )}
        {!loading && !error && projects.length === 0 && (
          <div className="rounded-2xl border border-dashed border-border p-8 text-center text-xs text-muted">
            No projects yet. Create one to open the Studio workspace.
          </div>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          {projects.map((project) => (
            <button
              key={project.id}
              type="button"
              onClick={() => onOpen(project)}
              className="rounded-2xl border border-border bg-surface p-4 text-start transition hover:border-brand/40 hover:bg-surface-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand/40"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="truncate text-sm font-bold text-foreground">
                    {project.title}
                  </div>
                  <div className="mt-1 text-[11px] text-muted">
                    Project #{project.id} · {project.chat_session_id}
                  </div>
                </div>
                <Badge tone={project.status === "active" ? "success" : "neutral"}>
                  {project.status}
                </Badge>
              </div>
              <div className="mt-3 text-[11px] text-muted">
                {project.content_module_id
                  ? `Artifact module #${project.content_module_id}`
                  : "No artifact linked yet"}
              </div>
            </button>
          ))}
        </div>
      </section>
    </main>
  );
}

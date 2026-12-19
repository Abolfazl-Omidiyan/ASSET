"use client";

/**
 * Project-history navigation for the Studio agent panel (Phase 9B).
 * Presentational only: the container (home page / StudioProjectLoader) owns
 * fetching, creation, and routing. Opening a project never mutates another
 * project's conversation or preview — each workspace is keyed by project id.
 */

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import type { StudioProject } from "@/lib/api";

export function ProjectHistoryNav({
  projects,
  activeProjectId = null,
  loading = false,
  error = "",
  creating = false,
  onOpen,
  onNewProject,
}: {
  projects: StudioProject[];
  activeProjectId?: number | null;
  loading?: boolean;
  error?: string;
  creating?: boolean;
  onOpen: (project: StudioProject) => void;
  onNewProject?: () => Promise<void> | void;
}) {
  return (
    <nav aria-label="Project history" className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-muted">
          Projects
        </h3>
        <div className="flex items-center gap-2">
          <Badge tone="neutral">{projects.length}</Badge>
          {onNewProject && (
            <Button
              type="button"
              size="sm"
              loading={creating}
              onClick={() => void onNewProject()}
            >
              New Project
            </Button>
          )}
        </div>
      </div>

      {loading && (
        <p className="text-xs text-muted" role="status">
          Loading projects…
        </p>
      )}
      {error && (
        <p className="text-xs text-danger" role="alert">
          {error}
        </p>
      )}
      {!loading && !error && projects.length === 0 && (
        <p className="rounded-xl border border-dashed border-border px-3 py-2 text-[11px] text-muted">
          No projects yet. Use New Project, then describe your application in
          the chat.
        </p>
      )}

      <ul className="max-h-44 space-y-1 overflow-y-auto pe-1">
        {projects.map((project) => {
          const active = project.id === activeProjectId;
          return (
            <li key={project.id}>
              <button
                type="button"
                onClick={() => onOpen(project)}
                aria-current={active ? "true" : undefined}
                className={`w-full rounded-xl border px-3 py-2 text-start transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand/40 ${
                  active
                    ? "border-brand bg-brand-soft"
                    : "border-border bg-surface hover:border-brand/40 hover:bg-surface-2"
                }`}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="min-w-0 truncate text-xs font-bold text-foreground">
                    {project.title}
                  </span>
                  <Badge tone={project.status === "active" ? "success" : "neutral"}>
                    {project.status}
                  </Badge>
                </span>
                <span className="mt-0.5 block text-[10px] text-muted">
                  {project.content_module_id
                    ? "Has an application (artifact)"
                    : "No application yet"}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

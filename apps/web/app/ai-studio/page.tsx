"use client";

/**
 * AI Studio home (Phase 9B): prompt-first entry into the two-panel builder.
 * The left column is the Studio Agent entry (project history + first
 * request); the right column is the empty application environment. The
 * first submitted request creates the project (title derived from the
 * request) and is handed off to the workspace, which sends it exactly once.
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import AppShell from "@/components/layout/AppShell";
import { AppEnvironment } from "@/components/studio/AppEnvironment";
import { ProjectHistoryNav } from "@/components/studio/ProjectHistoryNav";
import {
  DEFAULT_PROJECT_TITLE,
  deriveProjectTitle,
  stashPendingPrompt,
} from "@/components/studio/projectTitle";
import Button from "@/components/ui/Button";
import { api, ApiError, type StudioCatalogueGame, type StudioProject } from "@/lib/api";
import { PLAYABLE_GAMES } from "@/lib/playableGames";
import { getUser, isAuthenticated } from "@/lib/auth";

export default function AIStudioPage() {
  const router = useRouter();
  const [projects, setProjects] = useState<StudioProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState("");
  const [projectKind, setProjectKind] = useState<"artifact" | "app">("artifact");
  const [submitting, setSubmitting] = useState(false);
  const [creating, setCreating] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [catalogueGames, setCatalogueGames] = useState<StudioCatalogueGame[]>(
    PLAYABLE_GAMES.map((g) => ({
      id: g.id,
      name: g.name,
      category: "",
      skill: "",
      mechanic: g.mechanic,
      renderer: g.mechanic,
      evaluation: "",
      learner_input: "",
      implementation_status: "implemented",
    })),
  );

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace("/login");
      return;
    }
    const user = getUser();
    if (user && !["teacher", "admin"].includes(String(user.role))) {
      router.replace("/dashboard");
      return;
    }
    let active = true;
    api.studio
      .gamesCatalogue()
      .then((data) => {
        if (active) {
          setCatalogueGames(data.games.filter((g) => g.implementation_status === "implemented"));
        }
      })
      .catch(() => undefined); // static PLAYABLE_GAMES fallback stays
    api.studio
      .projects()
      .then((rows) => {
        if (active) setProjects(rows);
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof ApiError ? err.message : "Could not load projects.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [router]);

  const openProject = (project: StudioProject) => {
    router.push(`/ai-studio/${project.id}`);
  };

  const newProject = async () => {
    if (creating) return;
    setCreating(true);
    setSubmitError("");
    try {
      const created = await api.studio.createProject({
        title: DEFAULT_PROJECT_TITLE,
        kind: projectKind,
      });
      setProjects((prev) => [created, ...prev]);
      router.push(`/ai-studio/${created.id}`);
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Could not create a project.",
      );
      setCreating(false);
    }
  };

  const submitFirstRequest = async () => {
    const text = draft.trim();
    if (!text || submitting) return;
    setSubmitting(true);
    setSubmitError("");
    try {
      const created = await api.studio.createProject({
        title: deriveProjectTitle(text),
        kind: projectKind,
      });
      stashPendingPrompt(created.id, text);
      setProjects((prev) => [created, ...prev]);
      router.push(`/ai-studio/${created.id}`);
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Could not start the project.",
      );
      setSubmitting(false);
    }
  };

  return (
    <AppShell active="studio">
      <main className="dark mx-auto flex w-full max-w-[1600px] flex-col gap-3 bg-background px-3 py-4 text-foreground sm:px-5">
        <div className="grid gap-3 lg:h-[calc(100dvh-9rem)] lg:grid-cols-[minmax(340px,400px)_1fr]">
          <section
            aria-label="Studio Agent"
            className="flex flex-col overflow-hidden rounded-2xl border border-border bg-surface"
          >
            <div className="space-y-3 border-b border-border px-4 py-3">
              <div>
                <p className="text-[10px] font-bold uppercase tracking-widest text-brand-ink">
                  Studio Agent
                </p>
                <h1 className="mt-0.5 text-lg font-bold text-foreground">
                  AI Studio
                </h1>
                <p className="mt-0.5 text-[11px] text-muted">
                  Describe the application you want — the Agent builds it in
                  the preview. No project name needed first.
                </p>
              </div>
              <ProjectHistoryNav
                projects={projects}
                loading={loading}
                error={error}
                creating={creating}
                onOpen={openProject}
                onNewProject={newProject}
              />
            </div>

            <div className="border-b border-border px-4 py-3">
              <p className="text-[10px] font-bold uppercase tracking-widest text-brand-ink">
                Start from a game
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5" role="group" aria-label="Playable games">
                {catalogueGames.map((game) => (
                  <button
                    key={game.id}
                    type="button"
                    className="rounded-full border border-border bg-background px-3 py-1 text-[11px] font-semibold text-foreground hover:border-brand"
                    onClick={() => {
                      setProjectKind("artifact");
                      setDraft(`Create a B1 ${game.name} game for my students.`);
                      document.getElementById("studio-home-message")?.focus();
                    }}
                  >
                    {game.name}
                  </button>
                ))}
              </div>
              <p className="mt-1.5 text-[10px] text-muted">
                {catalogueGames.length} playable games · more catalogue titles coming
              </p>
            </div>

            <div className="flex-1" />
            <div className="border-t border-border p-3">
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  void submitFirstRequest();
                }}
              >
                <div
                  role="group"
                  aria-label="Project type"
                  className="mb-2 flex flex-wrap items-center gap-1.5"
                >
                  <Button
                    type="button"
                    size="sm"
                    variant={projectKind === "artifact" ? "primary" : "secondary"}
                    aria-pressed={projectKind === "artifact"}
                    onClick={() => setProjectKind("artifact")}
                  >
                    Artifact
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={projectKind === "app" ? "primary" : "secondary"}
                    aria-pressed={projectKind === "app"}
                    onClick={() => setProjectKind("app")}
                  >
                    App
                  </Button>
                  <span className="text-[10px] text-muted">
                    {projectKind === "app"
                      ? "Builds a real application you can preview and edit"
                      : "Lessons, quizzes and games in the preview"}
                  </span>
                </div>
                <label
                  htmlFor="studio-home-message"
                  className="mb-1 block text-[11px] font-semibold text-muted"
                >
                  Message
                </label>
                <textarea
                  id="studio-home-message"
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      void submitFirstRequest();
                    }
                  }}
                  rows={3}
                  placeholder="Describe the application you want to build…"
                  className="w-full resize-y rounded-xl border border-border bg-background p-3 text-sm text-foreground outline-none focus:border-brand focus:ring-4 focus:ring-brand/10"
                />
                {submitError && (
                  <p className="mt-1 text-[11px] text-danger" role="alert">
                    {submitError}
                  </p>
                )}
                <div className="mt-2 flex items-center justify-between gap-2">
                  <span className="text-[10px] text-muted">
                    Enter creates your project and sends this request
                  </span>
                  <Button
                    type="submit"
                    size="sm"
                    loading={submitting}
                    disabled={!draft.trim()}
                  >
                    Send
                  </Button>
                </div>
              </form>
            </div>
          </section>

          <AppEnvironment
            state={{ kind: "empty" }}
            artifact={null}
            moduleType={null}
          />
        </div>
      </main>
    </AppShell>
  );
}

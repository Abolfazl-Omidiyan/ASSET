import type { ReactNode } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AIStudioPage from "@/app/ai-studio/page";
import AIStudioProjectPage from "@/app/ai-studio/[projectId]/page";
import { api, type StudioProject } from "@/lib/api";

const nav = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
const authState = vi.hoisted(() => ({
  authenticated: true,
  user: { role: "teacher", name: "Teacher" },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => nav,
  useParams: () => ({ projectId: "7" }),
}));

vi.mock("@/lib/auth", () => ({
  isAuthenticated: () => authState.authenticated,
  getUser: () => authState.user,
}));

vi.mock("@/components/layout/AppShell", () => ({
  default: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));

vi.mock("@/lib/api", () => {
  class MockApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  }
  return {
    ApiError: MockApiError,
    api: {
      studio: {
        projects: vi.fn().mockResolvedValue([]),
        project: vi.fn(),
        createProject: vi.fn(),
        updateProject: vi.fn(),
        messages: vi.fn(),
        sendMessage: vi.fn(),
        streamMessage: vi.fn(),
        activeJob: vi.fn().mockResolvedValue(null),
        streamJob: vi.fn(),
        versions: vi.fn().mockResolvedValue([]),
        gamesCatalogue: vi.fn().mockResolvedValue({ games: [] }),
      },
      content: { get: vi.fn(), publish: vi.fn(), getShare: vi.fn() },
    },
  };
});

const project: StudioProject = {
  id: 7,
  owner_id: 1,
  content_module_id: null,
  chat_session_id: "studio_route",
  title: "Route project",
  status: "active",
  created_at: "2026-12-13T00:00:00",
  updated_at: "2026-12-13T00:00:00",
};

beforeEach(() => {
  vi.clearAllMocks();
  authState.authenticated = true;
  authState.user = { role: "teacher", name: "Teacher" };
});

describe("AI Studio routes", () => {
  it("renders the project list route", async () => {
    vi.mocked(api.studio.projects).mockResolvedValue([project]);
    render(<AIStudioPage />);
    expect(await screen.findByText("Route project")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "AI Studio" })).toBeInTheDocument();
  });

  it("renders the project workspace route", async () => {
    vi.mocked(api.studio.project).mockResolvedValue(project);
    vi.mocked(api.studio.messages).mockResolvedValue([
      { sender: "user", text: "Route history" },
    ]);
    render(<AIStudioProjectPage />);
    // Title appears as the workspace heading and in the history navigation.
    expect((await screen.findAllByText("Route project")).length).toBeGreaterThan(0);
    expect(screen.getByText("Route history")).toBeInTheDocument();
    expect(screen.getByLabelText("Artifact preview")).toBeInTheDocument();
  });

  it("redirects unauthenticated visitors", async () => {
    authState.authenticated = false;
    render(<AIStudioPage />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/login"));
  });

  it("prompt-first creation defaults to an artifact project and preserves the prompt", async () => {
    const user = userEvent.setup();
    vi.mocked(api.studio.createProject).mockResolvedValue(project);
    render(<AIStudioPage />);
    await screen.findByRole("heading", { name: "AI Studio" });

    // Artifact is the selected default before any interaction.
    expect(screen.getByRole("button", { name: "Artifact" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.type(screen.getByLabelText("Message"), "Make a matching game");
    await user.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(api.studio.createProject).toHaveBeenCalledWith({
        title: "Make a matching game",
        kind: "artifact",
      }),
    );
    expect(api.studio.createProject).toHaveBeenCalledTimes(1);
    expect(nav.push).toHaveBeenCalledWith("/ai-studio/7");
    expect(window.sessionStorage.getItem("studio:pendingPrompt:7")).toBe(
      "Make a matching game",
    );
  });

  it("selecting App sends kind=app on the prompt-first path and preserves the prompt", async () => {
    const user = userEvent.setup();
    vi.mocked(api.studio.createProject).mockResolvedValue(project);
    render(<AIStudioPage />);
    await screen.findByRole("heading", { name: "AI Studio" });

    await user.click(screen.getByRole("button", { name: "App" }));
    expect(screen.getByRole("button", { name: "App" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.type(
      screen.getByLabelText("Message"),
      "Build a flashcard trainer app",
    );
    await user.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(api.studio.createProject).toHaveBeenCalledWith({
        title: "Build a flashcard trainer app",
        kind: "app",
      }),
    );
    expect(api.studio.createProject).toHaveBeenCalledTimes(1);
    expect(nav.push).toHaveBeenCalledWith("/ai-studio/7");
    expect(window.sessionStorage.getItem("studio:pendingPrompt:7")).toBe(
      "Build a flashcard trainer app",
    );
  });

  it("selecting App sends kind=app on the ordinary New Project path", async () => {
    const user = userEvent.setup();
    vi.mocked(api.studio.createProject).mockResolvedValue(project);
    render(<AIStudioPage />);
    await screen.findByRole("heading", { name: "AI Studio" });

    await user.click(screen.getByRole("button", { name: "App" }));
    await user.click(screen.getByRole("button", { name: "New Project" }));

    await waitFor(() =>
      expect(api.studio.createProject).toHaveBeenCalledWith({
        title: "Untitled project",
        kind: "app",
      }),
    );
    expect(api.studio.createProject).toHaveBeenCalledTimes(1);
    expect(nav.push).toHaveBeenCalledWith("/ai-studio/7");
  });
});

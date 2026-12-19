import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, type StudioJob, type StudioProject } from "@/lib/api";
import { DEFAULT_PROJECT_TITLE } from "../projectTitle";
import { StudioProjectLoader } from "../StudioProjectLoader";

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
        project: vi.fn(),
        projects: vi.fn().mockResolvedValue([]),
        createProject: vi.fn(),
        updateProject: vi.fn(),
        messages: vi.fn(),
        sendMessage: vi.fn(),
        streamMessage: vi.fn(),
        activeJob: vi.fn(),
        streamJob: vi.fn(),
        versions: vi.fn(),
        version: vi.fn(),
        restoreVersion: vi.fn(),
      },
      content: { get: vi.fn(), publish: vi.fn(), getShare: vi.fn() },
    },
  };
});

const project: StudioProject = {
  id: 5,
  owner_id: 1,
  content_module_id: 12,
  chat_session_id: "studio_loader",
  title: "Loader project",
  status: "active",
  created_at: "2026-12-13T00:00:00",
  updated_at: "2026-12-13T00:00:00",
};

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  vi.mocked(api.studio.activeJob).mockResolvedValue(null);
  vi.mocked(api.studio.versions).mockResolvedValue([]);
});

describe("StudioProjectLoader", () => {
  it("loads project metadata, message history and artifact preview", async () => {
    vi.mocked(api.studio.project).mockResolvedValue(project);
    vi.mocked(api.studio.messages).mockResolvedValue([
      { sender: "user", text: "Existing message" },
    ]);
    vi.mocked(api.content.get).mockResolvedValue({
      id: 12,
      title: "Artifact",
      module_type: "flashcard",
      level: "A2",
      confidence: 1,
      status: "draft",
      created_by: 1,
      current_version_id: 3,
      published_version_id: null,
      questions: [],
      artifact: {
        type: "flashcard",
        title: "Cards",
        cards: [{ front: "Preview front", back: "Back" }],
      },
    });

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);

    expect(await screen.findByText("Loader project")).toBeInTheDocument();
    expect(screen.getByText("Existing message")).toBeInTheDocument();
    expect(screen.getByText("Preview front")).toBeInTheDocument();
    expect(api.content.get).toHaveBeenCalledWith(12);
  });

  it("shows an empty preview when no module is linked", async () => {
    vi.mocked(api.studio.project).mockResolvedValue({
      ...project,
      content_module_id: null,
    });
    vi.mocked(api.studio.messages).mockResolvedValue([]);

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);

    expect(await screen.findByText(/No application yet/)).toBeInTheDocument();
    expect(api.content.get).not.toHaveBeenCalled();
  });

  it("shows a safe project-not-found state", async () => {
    vi.mocked(api.studio.project).mockRejectedValue(
      new ApiError(404, "Project not found"),
    );
    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);
    expect(
      await screen.findByText("Project not found or unavailable."),
    ).toBeInTheDocument();
  });

  it("reconnects to an active job without resubmitting", async () => {
    const activeJob: StudioJob = {
      id: "sj_active",
      project_id: 5,
      owner_id: 1,
      user_message_id: 1,
      job_type: "initial_generation",
      status: "running",
      idempotency_key: "key",
      base_module_id: null,
      base_version_id: null,
      result_module_id: null,
      result_version_id: null,
      error_code: null,
      error_message: null,
      attempt_count: 1,
      created_at: "2026-12-13T00:00:00",
      updated_at: "2026-12-13T00:00:00",
      started_at: "2026-12-13T00:00:00",
      completed_at: null,
    };
    vi.mocked(api.studio.project).mockResolvedValue({
      ...project,
      content_module_id: null,
    });
    vi.mocked(api.studio.messages)
      .mockResolvedValueOnce([{ id: 1, sender: "user", text: "saved" }])
      .mockResolvedValueOnce([
        { id: 1, sender: "user", text: "saved" },
        { id: 2, sender: "ai", text: "recovered result" },
      ]);
    vi.mocked(api.studio.activeJob).mockResolvedValue(activeJob);
    window.localStorage.setItem("studio:lastEvent:sj_active", "sj_active:4");
    vi.mocked(api.studio.streamJob).mockImplementation(
      async (_jobId, handlers) => {
        handlers.onStatus?.("Reconnecting");
        handlers.onEventId?.("sj_active:5");
        handlers.onDone?.("");
      },
    );

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);

    await waitFor(() =>
      expect(api.studio.streamJob).toHaveBeenCalledWith(
        "sj_active",
        expect.any(Object),
        "sj_active:4",
      ),
    );
    expect(api.studio.streamMessage).not.toHaveBeenCalled();
    expect(await screen.findByText("recovered result")).toBeInTheDocument();
    expect(
      window.localStorage.getItem("studio:lastEvent:sj_active"),
    ).toBe("sj_active:5");
  });

  it("keeps chat usable when preview loading fails", async () => {
    vi.mocked(api.studio.project).mockResolvedValue(project);
    vi.mocked(api.studio.messages).mockResolvedValue([]);
    vi.mocked(api.content.get).mockRejectedValue(new Error("preview failed"));

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);

    expect(
      await screen.findByText("Could not load the project artifact."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toBeInTheDocument();
  });

  it("appends a successfully persisted project message", async () => {
    vi.mocked(api.studio.project).mockResolvedValue({
      ...project,
      content_module_id: null,
    });
    vi.mocked(api.studio.messages)
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([
        { id: 44, sender: "user", text: "Persist this" },
        { id: 45, sender: "ai", text: "Artifact ready" },
      ]);
    vi.mocked(api.studio.streamMessage).mockImplementation(
      async (_projectId, _text, handlers) => {
        handlers.onStatus?.("Request saved", { user_message_id: 44 });
        handlers.onDelta?.("Artifact ready", { message_id: 45 });
        handlers.onDone?.("");
      },
    );

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);
    const user = userEvent.setup();
    const composer = await screen.findByLabelText("Message");
    await user.type(composer, "Persist this{Enter}");

    await waitFor(() =>
      expect(api.studio.streamMessage).toHaveBeenCalledWith(
        5,
        "Persist this",
        expect.any(Object),
        expect.any(String),
      ),
    );
    expect(await screen.findByText("Artifact ready")).toBeInTheDocument();
    expect(composer).toHaveValue("");
  });

  it("derives the project title on the first send of a prompt-created project", async () => {
    const untitled = { ...project, title: DEFAULT_PROJECT_TITLE, content_module_id: null };
    vi.mocked(api.studio.project).mockResolvedValue(untitled);
    vi.mocked(api.studio.messages).mockResolvedValue([]);
    vi.mocked(api.studio.updateProject).mockResolvedValue({
      ...untitled,
      title: "Make a matching game for B1 travel words",
    });
    vi.mocked(api.studio.streamMessage).mockImplementation(
      async (_projectId, _text, handlers) => {
        handlers.onStatus?.("Request saved", { user_message_id: 51 });
        handlers.onDone?.("");
      },
    );

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);
    const user = userEvent.setup();
    const composer = await screen.findByLabelText("Message");
    await user.type(composer, "Make a matching game for B1 travel words{Enter}");

    await waitFor(() =>
      expect(api.studio.updateProject).toHaveBeenCalledWith(5, {
        title: "Make a matching game for B1 travel words",
      }),
    );
    expect(
      await screen.findByRole("heading", {
        name: "Make a matching game for B1 travel words",
      }),
    ).toBeInTheDocument();
  });

  it("never overwrites an explicit title on send", async () => {
    vi.mocked(api.studio.project).mockResolvedValue({
      ...project,
      content_module_id: null,
    });
    vi.mocked(api.studio.messages).mockResolvedValue([]);
    vi.mocked(api.studio.streamMessage).mockImplementation(
      async (_projectId, _text, handlers) => {
        handlers.onStatus?.("Request saved", { user_message_id: 61 });
        handlers.onDone?.("");
      },
    );

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);
    const user = userEvent.setup();
    const composer = await screen.findByLabelText("Message");
    await user.type(composer, "A completely different request{Enter}");

    await waitFor(() => expect(api.studio.streamMessage).toHaveBeenCalled());
    expect(api.studio.updateProject).not.toHaveBeenCalled();
  });

  it("consumes a stashed first prompt from the home screen exactly once", async () => {
    vi.mocked(api.studio.project).mockResolvedValue({
      ...project,
      title: "Create a quiz about food",
      content_module_id: null,
    });
    vi.mocked(api.studio.messages).mockResolvedValue([]);
    vi.mocked(api.studio.streamMessage).mockImplementation(
      async (_projectId, _text, handlers) => {
        handlers.onStatus?.("Request saved", { user_message_id: 71 });
        handlers.onDone?.("");
      },
    );
    window.sessionStorage.setItem(
      "studio:pendingPrompt:5",
      "Create a quiz about food",
    );

    render(<StudioProjectLoader projectId={5} onBack={vi.fn()} />);

    await waitFor(() =>
      expect(api.studio.streamMessage).toHaveBeenCalledWith(
        5,
        "Create a quiz about food",
        expect.any(Object),
        expect.any(String),
      ),
    );
    expect(window.sessionStorage.getItem("studio:pendingPrompt:5")).toBeNull();
  });
});

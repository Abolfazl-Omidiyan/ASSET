import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ChatMessage, StudioProject } from "@/lib/api";
import { StudioWorkspace } from "../StudioWorkspace";

const project: StudioProject = {
  id: 1,
  owner_id: 7,
  content_module_id: null,
  chat_session_id: "studio_session",
  title: "Vocabulary app",
  status: "active",
  created_at: "2026-12-13T00:00:00",
  updated_at: "2026-12-13T00:00:00",
};

const messages: ChatMessage[] = [
  { sender: "user", text: "Build a vocabulary app" },
  { sender: "ai", text: "Here is the current plan." },
];

function renderWorkspace(overrides: Partial<Parameters<typeof StudioWorkspace>[0]> = {}) {
  return render(
    <StudioWorkspace
      project={project}
      messages={messages}
      artifact={null}
      onSendMessage={vi.fn().mockResolvedValue(undefined)}
      onBack={vi.fn()}
      {...overrides}
    />,
  );
}

describe("StudioWorkspace", () => {
  it("renders project context, message history and an empty preview", () => {
    renderWorkspace();
    expect(screen.getByRole("heading", { name: "Vocabulary app" })).toBeInTheDocument();
    expect(screen.getByLabelText("Your message")).toHaveTextContent(
      "Build a vocabulary app",
    );
    expect(screen.getByLabelText("Agent message")).toHaveTextContent(
      "Here is the current plan.",
    );
    expect(screen.getByText(/No application yet/)).toBeInTheDocument();
  });

  it("publishes the current version and shows the share token", async () => {
    const user = userEvent.setup();
    const onPublish = vi.fn().mockResolvedValue({ share_token: "tok_pub_123" });
    renderWorkspace({ currentVersionId: 4, onPublish });
    await user.click(screen.getByRole("button", { name: "Publish" }));
    await waitFor(() => expect(onPublish).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Share link/)).toHaveTextContent("tok_pub_123");
  });

  it("reports a publish failure without claiming success", async () => {
    const user = userEvent.setup();
    const onPublish = vi.fn().mockRejectedValue(new Error("not permitted"));
    renderWorkspace({ currentVersionId: 4, onPublish });
    await user.click(screen.getByRole("button", { name: "Publish" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not permitted");
    expect(screen.queryByText(/Share link/)).not.toBeInTheDocument();
  });

  it("refreshes the preview and toggles fullscreen", async () => {
    const user = userEvent.setup();
    const onRefreshPreview = vi.fn().mockResolvedValue(undefined);
    renderWorkspace({ onRefreshPreview });
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(onRefreshPreview).toHaveBeenCalledTimes(1));

    const preview = screen.getByLabelText("Artifact preview");
    expect(preview.className).not.toContain("fixed");
    await user.click(screen.getByRole("button", { name: "Fullscreen" }));
    expect(preview.className).toContain("fixed");
    await user.click(screen.getByRole("button", { name: "Exit fullscreen" }));
    expect(preview.className).not.toContain("fixed");
  });

  it("renders agent status and clarification messages", () => {
    renderWorkspace({
      agentStatus: "Generating the first artifact…",
      messages: [
        {
          sender: "ai",
          text: "What proficiency level should I target?",
          kind: "studio_clarification",
        },
      ],
    });
    // The genuine status text shows in the chat panel and the building panel.
    const statusTexts = screen.getAllByText("Generating the first artifact…");
    expect(statusTexts.length).toBeGreaterThan(0);
    expect(statusTexts[0]).toHaveAttribute("role", "status");
    expect(screen.getByLabelText("Agent message")).toHaveTextContent(
      "What proficiency level should I target?",
    );
  });

  it("renders an existing artifact through the shared ArtifactRenderer", () => {
    renderWorkspace({
      artifact: {
        type: "flashcard",
        title: "Cards",
        cards: [{ front: "Front", back: "Back" }],
      },
      moduleType: "flashcard",
      currentVersionId: 4,
    });
    expect(screen.getByText("Front")).toBeInTheDocument();
    expect(screen.getByText("v4")).toBeInTheDocument();
  });

  it("persists a message successfully and clears the draft", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn().mockResolvedValue(undefined);
    renderWorkspace({ onSendMessage: onSend });
    const composer = screen.getByLabelText("Message");
    await user.type(composer, "Add a matching round");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(onSend).toHaveBeenCalledWith("Add a matching round"));
    expect(composer).toHaveValue("");
  });

  it("keeps the draft when persistence fails", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn().mockRejectedValue(new Error("network down"));
    renderWorkspace({ onSendMessage: onSend });
    const composer = screen.getByLabelText("Message");
    await user.type(composer, "Keep this draft");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("network down");
    expect(composer).toHaveValue("Keep this draft");
  });

  it("prevents duplicate submissions while a send is pending", async () => {
    const user = userEvent.setup();
    let resolveSend: () => void = () => {};
    const pending = new Promise<void>((resolve) => {
      resolveSend = resolve;
    });
    const onSend = vi.fn().mockReturnValue(pending);
    renderWorkspace({ onSendMessage: onSend });
    await user.type(screen.getByLabelText("Message"), "First");
    const send = screen.getByRole("button", { name: "Send" });
    await user.click(send);
    await user.click(send);
    expect(onSend).toHaveBeenCalledTimes(1);
    resolveSend();
    await waitFor(() =>
      expect(screen.queryByText("Saving…")).not.toBeInTheDocument(),
    );
  });

  it("switches mobile panels without unmounting the chat", async () => {
    const user = userEvent.setup();
    renderWorkspace();
    const preview = screen.getByLabelText("Artifact preview");
    expect(preview.classList.contains("hidden")).toBe(true);
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect(preview.classList.contains("hidden")).toBe(false);
    expect(screen.getByLabelText("Project conversation")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Preview" }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("previews and restores a historical version", async () => {
    const user = userEvent.setup();
    const onSelectVersion = vi.fn();
    const onRestoreVersion = vi.fn().mockResolvedValue(undefined);
    const versions = [
      {
        id: 8,
        version_number: 2,
        description: "second version",
        created_at: "2026-12-13T01:00:00",
        is_current: true,
        is_published: false,
        origin: "revision",
      },
      {
        id: 4,
        version_number: 1,
        description: "first version",
        created_at: "2026-12-13T00:00:00",
        is_current: false,
        is_published: false,
        origin: "initial_generation",
      },
    ];
    const historicalVersion = {
      ...versions[1],
      module_id: 3,
      module_type: "flashcard",
      artifact: {
        type: "flashcard",
        title: "Old artifact",
        cards: [{ front: "Old front", back: "Old back" }],
      },
    };
    vi.spyOn(window, "confirm").mockReturnValue(true);

    renderWorkspace({
      artifact: {
        type: "flashcard",
        title: "Current",
        cards: [{ front: "Current front", back: "Current back" }],
      },
      moduleType: "flashcard",
      versions,
      historicalVersion,
      onSelectVersion,
      onRestoreVersion,
    });

    expect(screen.getByText("Version history (2)")).toBeInTheDocument();
    expect(screen.getByText(/Viewing historical v1/)).toBeInTheDocument();
    expect(screen.getByText("Old front")).toBeInTheDocument();
    expect(screen.queryByText("Current front")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /first version/i }));
    expect(onSelectVersion).toHaveBeenCalledWith(4);

    await user.click(screen.getByRole("button", { name: "Restore v1" }));
    await waitFor(() => expect(onRestoreVersion).toHaveBeenCalledWith(4));
    expect(window.confirm).toHaveBeenCalled();
  });

  it("switches between the rendered preview and the read-only structure view", async () => {
    const user = userEvent.setup();
    renderWorkspace({
      artifact: {
        type: "flashcard",
        title: "Structured",
        cards: [{ front: "Front", back: "Back" }],
      },
      moduleType: "flashcard",
    });
    expect(screen.getByText("Front")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Structure" }));
    expect(screen.getByLabelText("Artifact structure")).toHaveTextContent('"title": "Structured"');
    expect(screen.queryByText("Front")).not.toBeInTheDocument();
    expect(screen.getByText(/Read-only structure/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Rendered" }));
    expect(screen.getByText("Front")).toBeInTheDocument();
  });

  it("renames the project through the toolbar", async () => {
    const user = userEvent.setup();
    const onRename = vi.fn().mockResolvedValue(undefined);
    renderWorkspace({ onRename });
    await user.click(screen.getByRole("button", { name: "Rename project" }));
    const input = screen.getByLabelText("Project title");
    await user.clear(input);
    await user.type(input, "Renamed app");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onRename).toHaveBeenCalledWith("Renamed app"));
  });

  it("shows preview and project error states", () => {
    renderWorkspace({
      error: "Project failed",
      previewError: "Preview failed",
    });
    expect(screen.getByText("Project failed")).toBeInTheDocument();
    expect(screen.getByText("Preview failed")).toBeInTheDocument();
  });
});

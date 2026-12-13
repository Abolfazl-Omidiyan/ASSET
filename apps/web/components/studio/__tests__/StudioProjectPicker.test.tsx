import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { StudioProject } from "@/lib/api";
import { StudioProjectPicker } from "../StudioProjectPicker";

const project: StudioProject = {
  id: 3,
  owner_id: 1,
  content_module_id: 9,
  chat_session_id: "studio_session",
  title: "Travel app",
  status: "draft",
  created_at: "2026-12-13T00:00:00",
  updated_at: "2026-12-13T00:00:00",
};

describe("StudioProjectPicker", () => {
  it("renders projects and opens one", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    render(
      <StudioProjectPicker
        projects={[project]}
        loading={false}
        error=""
        onCreate={vi.fn()}
        onOpen={onOpen}
      />,
    );
    await user.click(screen.getByRole("button", { name: /Travel app/ }));
    expect(onOpen).toHaveBeenCalledWith(project);
  });

  it("creates a project and clears the title", async () => {
    const user = userEvent.setup();
    const onCreate = vi.fn().mockResolvedValue(undefined);
    render(
      <StudioProjectPicker
        projects={[]}
        loading={false}
        error=""
        onCreate={onCreate}
        onOpen={vi.fn()}
      />,
    );
    const input = screen.getByLabelText("New project");
    await user.type(input, "Grammar builder");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(onCreate).toHaveBeenCalledWith("Grammar builder");
    expect(input).toHaveValue("");
  });

  it("preserves the title when creation fails", async () => {
    const user = userEvent.setup();
    const onCreate = vi.fn().mockRejectedValue(new Error("server error"));
    render(
      <StudioProjectPicker
        projects={[]}
        loading={false}
        error=""
        onCreate={onCreate}
        onOpen={vi.fn()}
      />,
    );
    const input = screen.getByLabelText("New project");
    await user.type(input, "Keep me");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("server error");
    expect(input).toHaveValue("Keep me");
  });

  it("shows loading, error and empty states", () => {
    const { rerender } = render(
      <StudioProjectPicker
        projects={[]}
        loading
        error=""
        onCreate={vi.fn()}
        onOpen={vi.fn()}
      />,
    );
    expect(screen.getByText("Loading projects…")).toBeInTheDocument();
    rerender(
      <StudioProjectPicker
        projects={[]}
        loading={false}
        error="Load failed"
        onCreate={vi.fn()}
        onOpen={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Load failed");
    rerender(
      <StudioProjectPicker
        projects={[]}
        loading={false}
        error=""
        onCreate={vi.fn()}
        onOpen={vi.fn()}
      />,
    );
    expect(screen.getByText(/No projects yet/)).toBeInTheDocument();
  });
});

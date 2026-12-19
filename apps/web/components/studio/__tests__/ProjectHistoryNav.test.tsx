import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { StudioProject } from "@/lib/api";
import { ProjectHistoryNav } from "../ProjectHistoryNav";

function project(id: number, title: string, linked = false): StudioProject {
  return {
    id,
    owner_id: 1,
    content_module_id: linked ? 50 : null,
    chat_session_id: `studio_${id}`,
    title,
    status: "active",
    created_at: "2026-12-13T00:00:00",
    updated_at: "2026-12-13T00:00:00",
  };
}

describe("ProjectHistoryNav", () => {
  it("lists projects, marks the active one and opens on click", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    render(
      <ProjectHistoryNav
        projects={[project(1, "Alpha", true), project(2, "Beta")]}
        activeProjectId={2}
        onOpen={onOpen}
        onNewProject={vi.fn()}
      />,
    );
    expect(screen.getByText("Alpha")).toBeInTheDocument();
    expect(screen.getByText("Beta")).toBeInTheDocument();
    expect(screen.getByText("Has an application (artifact)")).toBeInTheDocument();
    expect(screen.getByText("No application yet")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Alpha/ }));
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: 1 }));
  });

  it("starts a new project without a title form", async () => {
    const user = userEvent.setup();
    const onNewProject = vi.fn().mockResolvedValue(undefined);
    render(
      <ProjectHistoryNav projects={[]} onOpen={vi.fn()} onNewProject={onNewProject} />,
    );
    expect(screen.queryByLabelText("New project")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New Project" }));
    await waitFor(() => expect(onNewProject).toHaveBeenCalledTimes(1));
  });

  it("shows loading, error and empty states", () => {
    const { rerender } = render(
      <ProjectHistoryNav projects={[]} loading onOpen={vi.fn()} />,
    );
    expect(screen.getByText("Loading projects…")).toBeInTheDocument();
    rerender(<ProjectHistoryNav projects={[]} error="boom" onOpen={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("boom");
    rerender(<ProjectHistoryNav projects={[]} onOpen={vi.fn()} />);
    expect(screen.getByText(/No projects yet/)).toBeInTheDocument();
  });
});

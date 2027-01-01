import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { StudioProject } from "@/lib/api";
import { StudioWorkspace } from "../StudioWorkspace";
import { derivePreviewState } from "../previewState";

const project: StudioProject = {
  id: 3,
  owner_id: 7,
  content_module_id: null,
  kind: "app",
  chat_session_id: "studio_app",
  title: "Travel game",
  status: "active",
  created_at: "2026-12-23T00:00:00",
  updated_at: "2026-12-23T00:00:00",
};

describe("built-app preview (VPS-3)", () => {
  it("derives ready state from a minted app preview without an artifact", () => {
    const state = derivePreviewState({
      artifact: null,
      appPreviewReady: true,
      busy: false,
      statusText: "",
      stage: "idle",
      lastError: "",
      previewError: "",
    });
    expect(state.kind).toBe("ready");
  });

  it("shows published version, pending newer version, and publish action", async () => {
    const onPublishApp = vi.fn().mockResolvedValue(undefined);
    render(
      <StudioWorkspace
        project={project}
        messages={[]}
        artifact={null}
        appPreviewUrl="/api/v1/studio/projects/3/app/versions/2/preview?exp=1&t=x"
        appPreviewVersionId={2}
        appCurrentVersionId={2}
        appPublication={{
          published: true,
          share_token: "tok123",
          published_version_id: 1,
          published_version_number: 1,
          current_version_id: 2,
          current_version_number: 2,
          is_current_published: false,
        }}
        onPublishApp={onPublishApp}
        onUnpublishApp={vi.fn().mockResolvedValue(undefined)}
        onSendMessage={vi.fn().mockResolvedValue(undefined)}
        onBack={vi.fn()}
      />,
    );
    expect(screen.getByText(/Published v1/)).toBeInTheDocument();
    expect(
      (screen.getByLabelText("Learner share URL") as HTMLInputElement).value,
    ).toContain("/api/v1/studio/public/apps/tok123");
    expect(screen.getByText(/not yet\s+published/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Publish v2" }));
    expect(onPublishApp).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Unpublish" })).toBeInTheDocument();
  });

  it("shows publish action when nothing is published yet", () => {
    render(
      <StudioWorkspace
        project={project}
        messages={[]}
        artifact={null}
        appPreviewUrl="/api/v1/studio/projects/3/app/versions/2/preview?exp=1&t=x"
        appPreviewVersionId={2}
        appCurrentVersionId={2}
        appPublication={{
          published: false,
          share_token: null,
          published_version_id: null,
          published_version_number: null,
          current_version_id: 2,
          current_version_number: 2,
          is_current_published: false,
        }}
        onPublishApp={vi.fn().mockResolvedValue(undefined)}
        onSendMessage={vi.fn().mockResolvedValue(undefined)}
        onBack={vi.fn()}
      />,
    );
    expect(screen.getByText(/Not published yet/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Publish current version" }),
    ).toBeInTheDocument();
  });

  it("renders the generated app in a scripts-only sandboxed iframe", () => {
    render(
      <StudioWorkspace
        project={project}
        messages={[]}
        artifact={null}
        appPreviewUrl="/api/v1/studio/projects/3/app/versions/2/preview?exp=1&t=x"
        appPreviewVersionId={2}
        appCurrentVersionId={2}
        onSendMessage={vi.fn().mockResolvedValue(undefined)}
        onBack={vi.fn()}
      />,
    );
    const frame = screen.getByTitle("Generated application preview");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    expect(frame.getAttribute("sandbox") ?? "").not.toContain("allow-same-origin");
    expect(frame.getAttribute("allow") ?? "").toContain("camera 'none'");
    expect(frame.getAttribute("allow") ?? "").toContain("microphone 'none'");
    expect(frame).toHaveAttribute(
      "src",
      "/api/v1/studio/projects/3/app/versions/2/preview?exp=1&t=x",
    );
  });
});

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import { SourceEditorPanel } from "../SourceEditorPanel";

vi.mock("next/dynamic", () => ({
  default: () => {
    const MockEditor = ({
      value,
      onChange,
    }: {
      value?: string;
      onChange?: (v: string) => void;
    }) => (
      <textarea
        aria-label="Source editor"
        value={value ?? ""}
        onChange={(e) => onChange?.(e.target.value)}
      />
    );
    return MockEditor;
  },
}));

vi.mock("@monaco-editor/react", () => ({ Editor: () => null, loader: { config: vi.fn() } }));

describe("SourceEditorPanel (T3-A)", () => {
  beforeEach(() => {
    vi.spyOn(api.studio, "appSourceFiles").mockResolvedValue({
      version_id: 1,
      version_number: 1,
      files: [
        { path: "src/App.tsx", size_bytes: 10, editable: true },
        { path: "index.html", size_bytes: 5, editable: false },
      ],
    });
    vi.spyOn(api.studio, "appSourceFile").mockResolvedValue({
      path: "src/App.tsx",
      content: "hello game",
      editable: true,
    });
  });

  it("lists files, loads source, tracks unsaved state, and saves via backend", async () => {
    const onSaved = vi.fn();
    const saveSpy = vi.spyOn(api.studio, "saveAppSourceEdit").mockResolvedValue({
      ok: true,
      job_id: "sj_1",
      version_id: 2,
      version_number: 2,
      error_code: null,
    });
    render(<SourceEditorPanel projectId={1} versionId={1} onSaved={onSaved} />);

    expect(await screen.findByRole("button", { name: /src\/App\.tsx/ })).toBeInTheDocument();
    const editor = await screen.findByLabelText("Source editor");
    await waitFor(() => expect(editor).toHaveValue("hello game"));

    await userEvent.type(editor, " edited");
    expect(await screen.findByText(/Unsaved changes/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Save & build/ }));
    await waitFor(() => expect(saveSpy).toHaveBeenCalledTimes(1));
    const payload = saveSpy.mock.calls[0][2] as { edits: Record<string, string> };
    expect(payload.edits["src/App.tsx"]).toContain("edited");
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(2));
    expect(await screen.findByText(/Saved and built as v2/)).toBeInTheDocument();
  });

  it("shows build failure state without losing the draft", async () => {
    vi.spyOn(api.studio, "saveAppSourceEdit").mockResolvedValue({
      ok: false,
      job_id: "sj_2",
      version_id: null,
      version_number: null,
      error_code: "build_failed",
    });
    render(<SourceEditorPanel projectId={1} versionId={1} />);
    const editor = await screen.findByLabelText("Source editor");
    await waitFor(() => expect(editor).toHaveValue("hello game"));
    await userEvent.type(editor, " broken");
    await userEvent.click(screen.getByRole("button", { name: /Save & build/ }));
    expect(await screen.findByText(/Build failed/)).toBeInTheDocument();
    expect(editor).toHaveValue("hello game broken");
  });
});

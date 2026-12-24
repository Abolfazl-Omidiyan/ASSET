"use client";

/**
 * Source editor for built Studio apps (T3-A).
 *
 * Lists the persisted files of the displayed version, edits permitted
 * sources in Monaco (bundled locally — no CDN), and saves through the
 * validated backend pipeline, which builds a NEW immutable version.
 * The previous version (and any published snapshot of it) is never mutated.
 */
import { useEffect, useState } from "react";
import dynamic from "next/dynamic";

import { api, type StudioAppSourceFileInfo } from "@/lib/api";
import Button from "@/components/ui/Button";

const Editor = dynamic(() => import("./MonacoEditor"), {
  ssr: false,
  loading: () => <p className="p-4 text-xs text-muted">Loading editor…</p>,
});

function languageFor(path: string): string {
  if (path.endsWith(".tsx") || path.endsWith(".ts")) return "typescript";
  if (path.endsWith(".css")) return "css";
  if (path.endsWith(".json")) return "json";
  if (path.endsWith(".html")) return "html";
  return "plaintext";
}

export function SourceEditorPanel({
  projectId,
  versionId,
  onSaved,
}: {
  projectId: number;
  versionId: number;
  onSaved?: (newVersionId: number) => void;
}) {
  const [files, setFiles] = useState<StudioAppSourceFileInfo[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [savedContent, setSavedContent] = useState("");
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    void (async () => {
      try {
        const list = await api.studio.appSourceFiles(projectId, versionId);
        if (!active) return;
        setFiles(list.files);
        const preferred =
          list.files.find((f) => f.path === "src/App.tsx")?.path ??
          list.files.find((f) => f.editable)?.path ??
          list.files[0]?.path ??
          null;
        setSelected(preferred);
        if (preferred) {
          const file = await api.studio.appSourceFile(projectId, versionId, preferred);
          if (!active) return;
          setSavedContent(file.content);
          setDraft(file.content);
        } else {
          setSavedContent("");
          setDraft("");
        }
      } catch {
        if (active) setError("Could not load source files for this version.");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [projectId, versionId]);

  const selectFile = async (path: string) => {
    if (path === selected) return;
    if (draft !== savedContent) {
      const ok = window.confirm("Discard unsaved changes to stay on this file?");
      if (!ok) return;
    }
    setSelected(path);
    setError("");
    setNotice("");
    try {
      const file = await api.studio.appSourceFile(projectId, versionId, path);
      setSavedContent(file.content);
      setDraft(file.content);
    } catch {
      setError("Could not load that file.");
    }
  };

  const dirty = draft !== savedContent;
  const selectedInfo = files.find((f) => f.path === selected);
  const editable = Boolean(selectedInfo?.editable);

  const save = async () => {
    if (!selected || !editable || !dirty || saving) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const result = await api.studio.saveAppSourceEdit(projectId, versionId, {
        idempotency_key: crypto.randomUUID(),
        edits: { [selected]: draft },
      });
      if (result.ok && result.version_id != null) {
        setSavedContent(draft);
        setNotice(`Saved and built as v${result.version_number}. Preview updated.`);
        onSaved?.(result.version_id);
      } else {
        setError(
          result.error_code === "build_failed"
            ? "Build failed — your previous version is still live. Fix the code and save again."
            : `Save failed (${result.error_code ?? "unknown"}). Your previous version is still live.`,
        );
      }
    } catch {
      setError("Save failed. Your previous version is still live.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <p className="p-4 text-xs text-muted">Loading source files…</p>;
  if (error && files.length === 0) {
    return (
      <p className="p-4 text-xs text-danger" role="alert">
        {error}
      </p>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 lg:flex-row">
      <nav aria-label="Source files" className="shrink-0 lg:w-52">
        <ul className="flex gap-1 overflow-x-auto lg:flex-col lg:overflow-visible">
          {files.map((f) => (
            <li key={f.path}>
              <button
                type="button"
                onClick={() => void selectFile(f.path)}
                aria-current={f.path === selected ? "true" : undefined}
                className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-left text-xs ${
                  f.path === selected
                    ? "bg-brand-soft font-bold text-brand"
                    : "text-muted hover:bg-surface-2"
                }`}
              >
                {f.path}
                {!f.editable && <span className="ml-1 opacity-60">(read-only)</span>}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <section aria-label="Source editing workspace" className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-bold">{selected ?? "No file selected"}</span>
          {dirty && (
            <span className="rounded-full bg-warning-soft px-2 py-0.5 font-semibold text-warning">
              Unsaved changes
            </span>
          )}
          <span className="flex-1" />
          <Button
            type="button"
            size="sm"
            disabled={!editable || !dirty || saving}
            onClick={() => void save()}
          >
            {saving ? "Saving & building…" : "Save & build"}
          </Button>
        </div>
        {error && (
          <p className="text-xs text-danger" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="text-xs font-semibold text-success" role="status">
            {notice}
          </p>
        )}
        {selected ? (
          <div className="h-[480px] overflow-hidden rounded-xl border border-border">
            <Editor
              language={languageFor(selected)}
              readOnly={!editable}
              value={draft}
              onChange={setDraft}
            />
          </div>
        ) : (
          <p className="text-xs text-muted">No editable source files in this version.</p>
        )}
        <p className="text-[11px] text-muted">
          Saving builds a new version through the same validation pipeline. The current
          version stays live until the new build succeeds; publishing is never automatic.
        </p>
      </section>
    </div>
  );
}

"use client";

/**
 * Locally bundled Monaco editor (T3-A). Loaded via next/dynamic with
 * ssr:false from SourceEditorPanel, so this module (and the monaco-editor
 * ESM import) only evaluates in the browser. The loader is configured with
 * the self-hosted monaco instance — no CDN fetch at runtime.
 */
import { loader } from "@monaco-editor/react";
import Editor from "@monaco-editor/react";
import * as monaco from "monaco-editor";

loader.config({ monaco });

export default function MonacoEditor(props: {
  value: string;
  language: string;
  readOnly: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <Editor
      height="480px"
      language={props.language}
      theme="vs-dark"
      value={props.value}
      onChange={(v) => props.onChange(v ?? "")}
      options={{
        readOnly: props.readOnly,
        minimap: { enabled: false },
        fontSize: 13,
        scrollBeyondLastLine: false,
        automaticLayout: true,
      }}
    />
  );
}

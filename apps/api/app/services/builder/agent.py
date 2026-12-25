"""Bounded multi-step builder agent (Phase 9C-3).

Drives the provider through file operations (read/write/edit/delete/list),
with `run_build` against the configured executor as the verification step.
Native OpenAI-style tool calling is tried first; a strict JSON-envelope
fallback covers providers/models that don't emit tool calls. Hard caps on
steps, builds, malformed responses, and tokens prevent infinite loops and
uncontrolled spend. The agent only ever manipulates an in-memory file dict
plus executor calls — it executes nothing itself.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from app.agents.llm import extract_json
from app.services.builder.types import (
    ERR_BUILDER_UNAVAILABLE,
    BuilderError,
    BuildOutcome,
    BuildRequest,
    validate_files,
)

logger = logging.getLogger("asset.studio.builder.agent")

ERR_PROVIDER_INVALID_RESPONSE = "provider_invalid_response"
MAX_STEPS = 8
MAX_BUILDS = 3
MAX_MALFORMED = 2
MAX_TOTAL_TOKENS = 60_000

_TOOL_DEFS = [
    {"name": "list_files", "description": "List project file paths.", "parameters": {"type": "object", "properties": {}}},
    {"name": "read_file", "description": "Read one file's content.", "parameters": {"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}}},
    {"name": "write_file", "description": "Create or overwrite a file.", "parameters": {"type": "object", "required": ["path", "content"], "properties": {"path": {"type": "string"}, "content": {"type": "string"}}}},
    {"name": "edit_file", "description": "Replace an exact unique snippet in a file.", "parameters": {"type": "object", "required": ["path", "old_text", "new_text"], "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}}},
    {"name": "delete_file", "description": "Delete a file (not index.html/package.json/src/main.tsx).", "parameters": {"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}}},
    {"name": "run_build", "description": "Build the current file set; returns ok/errors/smoke checks.", "parameters": {"type": "object", "properties": {}}},
    {"name": "finish", "description": "Finish successfully with a summary (only after a successful run_build).", "parameters": {"type": "object", "required": ["summary"], "properties": {"summary": {"type": "string"}}}},
]

_SYSTEM = (
    "You are ASSET's application builder agent for English-education apps. "
    "You create/edit a small React+TypeScript+Vite project through tools. "
    "Rules: keep unrelated files untouched; verify with run_build before finishing; "
    "fix build errors via edit_file; be economical with steps. "
    "Template files already exist unless list_files shows otherwise. "
    "Preserve package.json, package-lock.json, vite.config.ts and tsconfig files "
    "exactly — they are validated server-side and must stay build-compatible; "
    "implement the request in src/App.tsx (and src/index.css if needed). "
    "Educational content must match the requested CEFR level (B1 by default), "
    "include clear instructions, and for game-like requests provide immediate "
    "feedback, score/progress tracking, and a replay/restart control."
)


@dataclass
class AgentResult:
    files: dict[str, str]
    summary: str
    steps: int = 0
    builds: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    final_build: BuildOutcome | None = None
    build_manifest_hash: str | None = None


def _manifest_hash(files: dict[str, str]) -> str:
    manifest = validate_files(files)
    return json.dumps(manifest, sort_keys=True)


class BuilderAgent:
    def __init__(self, complete_fn=None, executor=None, *, max_steps=MAX_STEPS,
                 max_builds=MAX_BUILDS, max_total_tokens=MAX_TOTAL_TOKENS) -> None:
        self._complete_fn = complete_fn
        self._executor = executor
        self.max_steps = max_steps
        self.max_builds = max_builds
        self.max_total_tokens = max_total_tokens

    # -- provider transport ---------------------------------------------------
    def _default_complete(self, messages, tools):
        from app.agents import llm
        from app.agents.providers import get_client, resolve_model_name

        client = get_client("studio")
        kwargs = {
            "model": resolve_model_name("studio"),
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 4000,
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
        }
        if tools:
            kwargs["tools"] = [
                {"type": "function", "function": t} for t in tools
            ]
            kwargs["tool_choice"] = "auto"
        completion = llm._chat_completions(client, surface="studio", **kwargs)
        message = completion.choices[0].message
        calls = []
        for tc in getattr(message, "tool_calls", None) or []:
            fn = getattr(tc, "function", None)
            raw_args = getattr(fn, "arguments", "") or ""
            try:
                args = json.loads(raw_args) if raw_args else {}
            except (json.JSONDecodeError, TypeError, ValueError):
                args = {"_malformed_arguments": raw_args}
            calls.append({"name": getattr(fn, "name", ""), "args": args})
        usage = getattr(completion, "usage", None)
        return {
            "content": getattr(message, "content", None),
            "tool_calls": calls,
            "usage": {
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
            },
        }

    def _complete(self, messages, tools):
        fn = self._complete_fn or self._default_complete
        return fn(messages, tools)

    # -- tool execution ---------------------------------------------------------
    def _apply_tool(self, name, args, files, state) -> tuple[str, bool]:
        """Returns (tool_result_text, finished). Mutates `files` in place."""
        if name == "list_files":
            return json.dumps({"files": sorted(files)}), False
        if name == "read_file":
            path = args.get("path", "")
            if path not in files:
                return json.dumps({"error": f"no such file: {path}"}), False
            return json.dumps({"path": path, "content": files[path][:20000]}), False
        if name == "write_file":
            path, content = args.get("path", ""), args.get("content", "")
            if not isinstance(content, str):
                return json.dumps({"error": "content must be a string"}), False
            files[path] = content
            return json.dumps({"ok": True, "path": path}), False
        if name == "edit_file":
            path = args.get("path", "")
            old, new = args.get("old_text", ""), args.get("new_text", "")
            current = files.get(path)
            if current is None:
                return json.dumps({"error": f"no such file: {path}"}), False
            if current.count(old) != 1:
                return json.dumps({"error": "old_text must match exactly once"}), False
            files[path] = current.replace(old, new, 1)
            return json.dumps({"ok": True, "path": path}), False
        if name == "delete_file":
            path = args.get("path", "")
            if path in ("index.html", "package.json", "src/main.tsx"):
                return json.dumps({"error": "protected file cannot be deleted"}), False
            files.pop(path, None)
            return json.dumps({"ok": True, "path": path}), False
        if name == "run_build":
            return self._run_build_tool(files, state), False
        if name == "finish":
            if state.get("last_build_ok") is not True:
                return json.dumps({"error": "run_build must succeed before finish"}), False
            return json.dumps({"ok": True}), True
        return json.dumps({"error": f"unknown tool {name}"}), False

    def _run_build_tool(self, files, state) -> str:
        state["builds"] = state.get("builds", 0) + 1
        if state["builds"] > self.max_builds:
            raise BuilderError("build_failed", "Build attempts exhausted.")
        executor = self._executor
        if executor is None:
            from app.services.builder.executor import get_executor

            executor = get_executor()
        try:
            validate_files(files)
            # 9C-5D: intermediate agent builds dispatch real executors too, so
            # the dependency policy applies before any dispatch. The mock
            # executor never runs npm/network (synthetic file sets in tests),
            # so it is exempt here; real executors also re-check at their own
            # choke points (service + GitHub executor bundle creation).
            if getattr(executor, "name", "") != "mock":
                from app.services.builder.service import (
                    ensure_template_lockfile,
                    validate_dependency_policy,
                )

                ensure_template_lockfile(files)
                validate_dependency_policy(files)
        except BuilderError as exc:
            state["last_build_ok"] = False
            state["final_build"] = None
            return json.dumps({"ok": False, "error_code": exc.code, "errors": [exc.message]})
        outcome: BuildOutcome = executor.execute(
            BuildRequest(
                job_id=state.get("job_id", "agent"),
                project_id=state.get("project_id", 0),
                owner_id=state.get("owner_id", 0),
                files=dict(files),
                dependencies={"react": "^19.3.1", "react-dom": "^19.3.1"},
            )
        )
        state["last_build_ok"] = outcome.ok
        state["final_build"] = outcome if outcome.ok else None
        state["final_build_hash"] = _manifest_hash(files) if outcome.ok else None
        return json.dumps({
            "ok": outcome.ok,
            "error_code": outcome.error_code,
            "errors": outcome.errors[:5],
            "smoke_checks": outcome.smoke_checks,
            "log_tail": (outcome.logs or "")[-1500:],
        })

    # -- main loop ----------------------------------------------------------------
    def run(self, *, base_files: dict[str, str], user_text: str, job_id: str = "agent",
            project_id: int = 0, owner_id: int = 0) -> AgentResult:
        files: dict[str, str] = dict(base_files)
        state: dict = {
            "builds": 0, "last_build_ok": None, "final_build": None,
            "final_build_hash": None, "job_id": job_id,
            "project_id": project_id, "owner_id": owner_id,
        }
        manifest = sorted(files)
        if files:
            instruction = (
                "A validated starter project already exists. Implement the "
                "request by editing src/App.tsx (and src/index.css only if "
                "needed) with meaningful, request-specific changes — not "
                "just a title change. Preserve package.json, "
                "package-lock.json, vite.config.ts and tsconfigs exactly."
            )
        else:
            instruction = (
                "For create requests, write index.html, src/main.tsx, "
                "src/App.tsx, src/index.css, package.json."
            )
        messages = [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": (
                f"Request: {user_text}\nExisting files: {manifest}. "
                "Use tools to implement the request, run_build to verify, "
                f"then finish. {instruction}"
            )},
        ]
        total_tokens = 0
        prompt_total = 0
        completion_total = 0
        malformed = 0
        native_tools = True
        for step in range(1, self.max_steps + 1):
            try:
                resp = self._complete(messages, _TOOL_DEFS if native_tools else None)
            except BuilderError:
                raise
            except Exception as exc:  # provider boundary: any transport/tool error falls back or fails closed
                if native_tools:
                    native_tools = False
                    logger.warning("builder agent native tools unavailable, falling back to JSON mode: %s", exc)
                    continue
                raise BuilderError(ERR_BUILDER_UNAVAILABLE, "Provider call failed.") from exc
            usage = (resp or {}).get("usage") or {}
            prompt_total += int(usage.get("prompt_tokens", 0) or 0)
            completion_total += int(usage.get("completion_tokens", 0) or 0)
            total_tokens = prompt_total + completion_total
            if total_tokens > self.max_total_tokens and self.max_total_tokens > 0:
                raise BuilderError("build_failed", "Agent token budget exceeded.")
            calls = (resp or {}).get("tool_calls") or []
            if not calls and not native_tools:
                parsed = extract_json((resp or {}).get("content") or "")
                if isinstance(parsed, dict) and parsed.get("tool"):
                    calls = [{"name": parsed["tool"], "args": parsed.get("args") or {}}]
            if not calls:
                malformed += 1
                if malformed > MAX_MALFORMED:
                    raise BuilderError(
                        ERR_PROVIDER_INVALID_RESPONSE,
                        "Provider returned responses without tool calls.",
                    )
                messages.append({"role": "user", "content": "Respond with a tool call."})
                continue
            malformed = 0
            finished = False
            summary = ""
            for call in calls:
                name = call.get("name", "")
                args = call.get("args") or {}
                if isinstance(args, dict) and "_malformed_arguments" in args:
                    malformed += 1
                    result_text = json.dumps({"error": "malformed tool arguments"})
                else:
                    result_text, finished = self._apply_tool(name, args, files, state)
                    if finished:
                        summary = str(args.get("summary", ""))
                messages.append({"role": "tool", "name": name, "content": result_text})
            if finished:
                return AgentResult(
                    files=files, summary=summary or "Built.",
                    steps=step, builds=state.get("builds", 0),
                    prompt_tokens=prompt_total, completion_tokens=completion_total,
                    final_build=state.get("final_build"),
                    build_manifest_hash=state.get("final_build_hash"),
                )
        raise BuilderError("build_failed", "Agent exceeded the maximum number of steps.")

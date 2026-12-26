"""Render Sandboxes executor (Phase 9C-3) — implemented, DISABLED by default.

Real execution happens only inside an isolated Render Sandbox VM with an
HTTPS egress allowlist (npm registry only). The trusted API process never
runs generated code: it uploads files, execs the pinned toolchain inside
the sandbox, downloads the built `dist/`, and terminates the sandbox.

Enablement is gated twice: ``STUDIO_BUILDER_EXECUTOR=sandbox`` AND
``STUDIO_BUILDER_SANDBOX_ENABLED=true`` (factory enforces the second).
The gate stays off until E1 live verification passes (9C-2 report §7).
The Render SDK is imported lazily and is not a hard dependency of the app.
"""

from __future__ import annotations

import os
import shutil
import tempfile

from app.services.builder.executor import BaseExecutor
from app.services.builder.types import (
    ERR_BUILDER_UNAVAILABLE,
    BuilderError,
    WorkspaceHandle,
)

REGISTRY_HOST = "registry.npmjs.org"


class SandboxExecutor(BaseExecutor):
    name = "sandbox"

    def __init__(self, client=None) -> None:
        self._client = client
        self._staged: dict[str, str] = {}

    def _sandboxes(self):
        if self._client is None:
            try:
                from render import Render
            except Exception as exc:  # pragma: no cover - import guard
                raise BuilderError(
                    ERR_BUILDER_UNAVAILABLE,
                    "Render SDK is not installed in this environment.",
                ) from exc
            self._client = Render().sandboxes
        return self._client

    # -- workspace lifecycle -------------------------------------------------
    def create_workspace(self, request) -> WorkspaceHandle:
        try:
            from render.sandbox import EgressRule, NetworkPolicy

            sandbox = self._sandboxes().create(
                plan="1c-2g",
                timeout_seconds=900,
                idle_timeout_seconds=300,
                network_policy=NetworkPolicy(
                    type="allow-list",
                    rules=[EgressRule(domain=REGISTRY_HOST)],
                ),
                wait=True,
            )
        except BuilderError:
            raise
        except Exception as exc:
            raise BuilderError(
                ERR_BUILDER_UNAVAILABLE, "Sandbox creation failed."
            ) from exc
        staging = tempfile.mkdtemp(prefix="asset-builder-upload-")
        self._staged[sandbox.id] = staging
        # path carries the sandbox id for this executor (executor-private).
        return WorkspaceHandle(id=sandbox.id, path=sandbox.id)

    def upload_files(self, workspace: WorkspaceHandle, files: dict[str, str]) -> None:
        client = self._sandboxes()
        staging = self._staged[workspace.id]
        for rel, content in files.items():
            target = os.path.join(staging, *rel.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(content)
        client.copy_to(workspace.id, staging, ".")

    # -- command execution ----------------------------------------------------
    def _exec(self, workspace: WorkspaceHandle, command: str) -> tuple[int | None, str]:
        out: list[str] = []
        exit_code: int | None = None
        for event in self._sandboxes().exec(workspace.id, command):
            data = getattr(event, "data", None)
            if isinstance(data, str):
                out.append(data)
            code = getattr(event, "exit_code", None)
            if isinstance(code, int):
                exit_code = code
        return exit_code, "".join(out)

    def install_dependencies(self, workspace, dependencies):
        code, out = self._exec(
            workspace, "npm ci --ignore-scripts --no-audit --no-fund"
        )
        tail = "\n".join(out.splitlines()[-20:])
        return code == 0, tail or f"npm ci exit={code}"

    def build(self, workspace):
        code, out = self._exec(workspace, "npm run build")
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        errors = lines[-5:] if code != 0 else []
        return code == 0, "\n".join(lines[-30:]), errors

    def smoke_test(self, workspace):
        # Presence checks only today. Before this executor can be enabled
        # (it remains gated off), its smoke stage must mirror the GitHub
        # executor's browser runtime verification inside the sandbox:
        # serve dist/ on loopback, load it in pinned headless Chrome as
        # the sandbox user, and report runtime_load /
        # runtime_root_nonempty / runtime_no_page_errors like the
        # GitHub result.json evidence contract.
        _code, out = self._exec(
            workspace,
            "test -f dist/index.html && echo IDX_OK; "
            "ls dist/assets/*.js >/dev/null 2>&1 && echo JS_OK",
        )
        checks = {"index_html": "IDX_OK" in out, "js_asset": "JS_OK" in out}
        return all(checks.values()), checks, f"sandbox-smoke: {checks}"

    def collect_artifact(self, workspace) -> bytes:
        staging = self._staged[workspace.id]
        self._sandboxes().copy_from(workspace.id, "dist", os.path.join(staging, "dist-out"))
        import io
        import tarfile

        buf = io.BytesIO()
        dist_dir = os.path.join(staging, "dist-out")
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for root, _dirs, names in os.walk(dist_dir):
                for name in sorted(names):
                    full = os.path.join(root, name)
                    arc = os.path.relpath(full, staging).replace(os.sep, "/")
                    tar.add(full, arcname=arc, recursive=False)
        return buf.getvalue()

    def publish_preview(self, project_id: int, version_number: int, artifact_key: str) -> str:
        # Logical preview contract only. Real hosting is a separate-origin
        # static service (9C-3 §storage/preview); sandbox port URLs are
        # unauthenticated and are never used as preview links.
        return f"preview://projects/{project_id}/versions/{version_number}"

    def terminate(self, workspace: WorkspaceHandle) -> None:
        try:
            self._sandboxes().terminate(workspace.id)
        except Exception:  # noqa: BLE001, S110 - best-effort cleanup; runtime timeout is the backstop
            pass
        staging = self._staged.pop(workspace.id, None)
        if staging:
            shutil.rmtree(staging, ignore_errors=True)

"""Provider-neutral builder executor interface + factory (Phase 9C-1).

An executor turns a validated file set into a built artifact inside an
isolated workspace. Implementations must never execute generated code in
the trusted API process: the mock executor writes files to a temp dir and
simulates build/smoke outcomes deterministically; the future sandbox
executor (9C-2) will run real builds inside Render Sandboxes.
"""

from __future__ import annotations

import time
from typing import Protocol

from app.core.config import settings
from app.services.builder.types import (
    ERR_BUILDER_UNAVAILABLE,
    BuilderError,
    BuildOutcome,
    BuildRequest,
    WorkspaceHandle,
)


class BuildExecutor(Protocol):
    """One isolated build environment implementation."""

    name: str

    def create_workspace(self, request: BuildRequest) -> WorkspaceHandle: ...

    def upload_files(self, workspace: WorkspaceHandle, files: dict[str, str]) -> None: ...

    def install_dependencies(
        self, workspace: WorkspaceHandle, dependencies: dict[str, str]
    ) -> tuple[bool, str]: ...

    def build(self, workspace: WorkspaceHandle) -> tuple[bool, str, list[str]]: ...

    def smoke_test(self, workspace: WorkspaceHandle) -> tuple[bool, dict[str, bool], str]: ...

    def collect_artifact(self, workspace: WorkspaceHandle) -> bytes: ...

    def publish_preview(self, project_id: int, version_number: int, artifact_key: str) -> str: ...

    def terminate(self, workspace: WorkspaceHandle) -> None: ...


class BaseExecutor:
    """Shared orchestration: workspace → upload → install → build → smoke → collect."""

    name = "base"

    def execute(self, request: BuildRequest) -> BuildOutcome:
        started = time.monotonic()
        workspace = self.create_workspace(request)
        logs: list[str] = []
        try:
            self.upload_files(workspace, request.files)
            logs.append(f"uploaded {len(request.files)} files")
            ok, log = self.install_dependencies(workspace, request.dependencies)
            logs.append(log)
            if not ok:
                return BuildOutcome(
                    ok=False, logs="\n".join(logs),
                    errors=[log], error_code="dependency_install_failed",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    executor=self.name,
                )
            ok, log, errors = self.build(workspace)
            logs.append(log)
            if not ok:
                return BuildOutcome(
                    ok=False, logs="\n".join(logs), errors=errors,
                    error_code="build_failed",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    executor=self.name,
                )
            passed, checks, log = self.smoke_test(workspace)
            logs.append(log)
            if not passed:
                failed = [k for k, v in checks.items() if not v]
                return BuildOutcome(
                    ok=False, logs="\n".join(logs),
                    errors=[f"smoke check failed: {', '.join(failed)}"],
                    error_code="smoke_failed", smoke_checks=checks,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    executor=self.name,
                )
            artifact = self.collect_artifact(workspace)
            import hashlib

            return BuildOutcome(
                ok=True, artifact_key=hashlib.sha256(artifact).hexdigest(),
                artifact_bytes=artifact,
                logs="\n".join(logs), smoke_checks=checks,
                duration_ms=int((time.monotonic() - started) * 1000),
                executor=self.name,
            )
        finally:
            self.terminate(workspace)


def get_executor() -> BuildExecutor:
    """Resolve the configured executor. Unknown/unavailable fails closed.

    "sandbox" additionally requires the explicit
    ``studio_builder_sandbox_enabled`` gate (E1 live verification + E2 probe),
    so real sandboxed execution cannot be switched on by accident.
    """
    kind = (settings.studio_builder_executor or "mock").strip().lower()
    if kind == "mock":
        from app.services.builder.mock_executor import MockExecutor

        return MockExecutor()
    if kind == "sandbox":
        if not settings.studio_builder_sandbox_enabled:
            raise BuilderError(
                ERR_BUILDER_UNAVAILABLE,
                "Sandbox builder is disabled pending E1/E2 verification gates.",
            )
        from app.services.builder.sandbox_executor import SandboxExecutor

        return SandboxExecutor()
    if kind == "github-actions":
        if not settings.studio_builder_github_enabled:
            raise BuilderError(
                ERR_BUILDER_UNAVAILABLE,
                "GitHub Actions builder is disabled by configuration.",
            )
        from app.services.builder.github_executor import GitHubActionsExecutor

        return GitHubActionsExecutor()
    raise BuilderError(
        ERR_BUILDER_UNAVAILABLE,
        f"Builder executor {kind!r} is not available in this milestone.",
    )

"""Deterministic mock executor for tests (Phase 9C-1).

Writes the file set into a temp workspace and simulates install/build/smoke
with content-based rules. **Executes nothing**: no child processes, no
generated code runs anywhere near the API process. Produces a deterministic
artifact so manifest addressing and versioning can be tested end-to-end.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import shutil
import tarfile
import tempfile
import uuid

from app.services.builder.executor import BaseExecutor
from app.services.builder.types import WorkspaceHandle, validate_files

ALLOWED_DEPENDENCIES = {"react", "react-dom"}


class MockExecutor(BaseExecutor):
    name = "mock"

    def create_workspace(self, request) -> WorkspaceHandle:
        path = tempfile.mkdtemp(prefix=f"asset-builder-{request.job_id}-")
        return WorkspaceHandle(id=f"mock-{uuid.uuid4().hex[:12]}", path=path)

    def upload_files(self, workspace: WorkspaceHandle, files: dict[str, str]) -> None:
        validate_files(files)
        for path, content in files.items():
            target = os.path.join(workspace.path, *path.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(content)

    def _read(self, workspace: WorkspaceHandle, path: str) -> str:
        target = os.path.join(workspace.path, *path.split("/"))
        if not os.path.exists(target):
            return ""
        with open(target, encoding="utf-8") as fh:
            return fh.read()

    def _all_content(self, workspace: WorkspaceHandle) -> str:
        parts: list[str] = []
        for root, _dirs, names in os.walk(workspace.path):
            for name in sorted(names):
                with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
                    parts.append(fh.read())
        return "\n".join(parts)

    def install_dependencies(self, workspace, dependencies):
        disallowed = sorted(set(dependencies) - ALLOWED_DEPENDENCIES)
        if disallowed:
            return False, f"mock-install: dependency not allowlisted: {', '.join(disallowed)}"
        return True, f"mock-install: ok ({len(dependencies)} deps)"

    def build(self, workspace):
        content = self._all_content(workspace)
        if "BUILD_FAIL" in content:
            return False, "mock-build: simulated compile failure", [
                "src/App.tsx: mock compile error (BUILD_FAIL marker)"
            ]
        if not self._read(workspace, "src/App.tsx"):
            return False, "mock-build: missing src/App.tsx", [
                "src/App.tsx: file not found"
            ]
        return True, "mock-build: ok (simulated)", []

    def smoke_test(self, workspace):
        # Simulated checks only: the mock executor never runs a browser,
        # so its results are NOT runtime proof (unlike the GitHub
        # executor's headless-Chrome runtime verification).
        checks = {
            "index_html": bool(self._read(workspace, "index.html").strip()),
            "main_tsx": bool(self._read(workspace, "src/main.tsx").strip()),
            "app_tsx": bool(self._read(workspace, "src/App.tsx").strip()),
            "no_smoke_marker": "SMOKE_FAIL" not in self._all_content(workspace),
        }
        passed = all(checks.values())
        return passed, checks, f"mock-smoke: {'ok' if passed else 'failed'} {checks}"

    def collect_artifact(self, workspace) -> bytes:
        # Deterministic synthetic dist: content derives only from the file set,
        # so identical manifests always yield identical artifact keys.
        manifest_src = {}
        for root, _dirs, names in os.walk(workspace.path):
            for name in sorted(names):
                full = os.path.join(root, name)
                rel = os.path.relpath(full, workspace.path).replace(os.sep, "/")
                with open(full, encoding="utf-8") as fh:
                    manifest_src[rel] = fh.read()
        digest = hashlib.sha256(
            json.dumps(manifest_src, sort_keys=True).encode("utf-8")
        ).hexdigest()
        index_html = (
            "<!doctype html><html><head><title>mock-build</title></head>"
            f"<body><!-- manifest:{digest} --></body></html>"
        )
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for arcname, data in (
                ("index.html", index_html.encode("utf-8")),
                ("assets/index.js", f"// mock bundle {digest}".encode()),
            ):
                info = tarfile.TarInfo(arcname)
                info.size = len(data)
                info.mtime = 0
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                tar.addfile(info, io.BytesIO(data))
        return gzip.compress(buf.getvalue(), mtime=0)

    def publish_preview(self, project_id: int, version_number: int, artifact_key: str) -> str:
        return f"mock://preview/{project_id}/v{version_number}/{artifact_key[:12]}"

    def terminate(self, workspace: WorkspaceHandle) -> None:
        shutil.rmtree(workspace.path, ignore_errors=True)

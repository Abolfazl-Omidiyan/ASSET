"""Builder contracts: file sets, manifests, outcomes, validation (Phase 9C-1)."""

from __future__ import annotations

import hashlib
import posixpath
from dataclasses import dataclass, field

TEMPLATE_VERSION = "vite-react-ts-1"

MAX_FILES = 60
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    ".ts", ".tsx", ".js", ".jsx", ".css", ".json", ".html", ".svg", ".md", ".txt",
}

# Error codes surfaced to jobs/users (aligned with the Phase 8H taxonomy style).
ERR_BUILD_FAILED = "build_failed"
ERR_DEPENDENCY_INSTALL_FAILED = "dependency_install_failed"
ERR_SMOKE_FAILED = "smoke_failed"
ERR_BUILDER_UNAVAILABLE = "builder_unavailable"
ERR_INVALID_FILES = "invalid_files"


class BuilderError(Exception):
    """Builder-layer failure carrying a stable, user-safe error code."""

    def __init__(
        self, code: str, message: str, *, failure_category: str | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.failure_category = failure_category


@dataclass
class BuildRequest:
    job_id: str
    project_id: int
    owner_id: int
    files: dict[str, str]  # complete resulting file set (path -> content)
    dependencies: dict[str, str] = field(default_factory=dict)
    template_version: str = TEMPLATE_VERSION


@dataclass
class BuildOutcome:
    ok: bool
    artifact_key: str | None = None
    artifact_bytes: bytes | None = None
    logs: str = ""
    errors: list[str] = field(default_factory=list)
    error_code: str | None = None
    smoke_checks: dict[str, bool] = field(default_factory=dict)
    duration_ms: int = 0
    executor: str = "mock"
    # Sanitized, capped browser-error excerpt from runtime verification
    # (untrusted build output; empty when unavailable). Executor-agnostic:
    # only the GitHub executor sets it from real browser evidence.
    runtime_diagnostic: str = ""


@dataclass
class WorkspaceHandle:
    id: str
    path: str  # executor-private location; never surface to users


def validate_files(files: dict[str, str]) -> dict[str, dict]:
    """Validate a complete file set and return its manifest.

    Manifest: ``{path: {"sha256": ..., "size": ...}}`` — the version contract.
    Raises BuilderError(ERR_INVALID_FILES) on any violation.
    """
    if not files:
        raise BuilderError(ERR_INVALID_FILES, "The application has no files.")
    if len(files) > MAX_FILES:
        raise BuilderError(ERR_INVALID_FILES, f"Too many files (max {MAX_FILES}).")
    manifest: dict[str, dict] = {}
    total = 0
    for path, content in files.items():
        normalized = _validate_path(path)
        if normalized in manifest:
            raise BuilderError(ERR_INVALID_FILES, f"Duplicate file path: {path}")
        data = content.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise BuilderError(ERR_INVALID_FILES, f"File too large: {path}")
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise BuilderError(ERR_INVALID_FILES, "Application files are too large in total.")
        manifest[normalized] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        }
    return manifest


def _validate_path(path: str) -> str:
    if not path or path.startswith(("/", "\\")):
        raise BuilderError(ERR_INVALID_FILES, f"Invalid file path: {path!r}")
    normalized = posixpath.normpath(path.replace("\\", "/"))
    if normalized.startswith("../") or normalized == ".." or "/../" in f"/{normalized}/":
        raise BuilderError(ERR_INVALID_FILES, f"Invalid file path: {path!r}")
    ext = posixpath.splitext(normalized)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise BuilderError(ERR_INVALID_FILES, f"Unsupported file type: {path!r}")
    return normalized


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()

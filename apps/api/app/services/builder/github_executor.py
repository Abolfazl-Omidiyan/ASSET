"""GitHub Actions executor (Phase 9C-5A) — implemented, DISABLED by default.

Security design (see docs/ASSET_PHASE_9C_5A_GITHUB_EXECUTOR.md):
- The runner never checks out the repo and never sees a GitHub credential.
  It downloads a short-lived, job-scoped, HMAC-signed source bundle from
  this API, builds inside an iptables-restricted ephemeral VM (registry
  allowlist for install, deny-all for build/smoke), and uploads a result
  artifact. The only credential involved is a fine-grained PAT held solely
  by the API process env (settings.github_builder_token), scoped to
  dispatching this one workflow in this one repo.
- Artifact zips are validated (size cap, safe entry paths, required
  dist/index.html + result.json) before anything is stored or trusted.
- Any provider/transport failure fails closed as builder_unavailable;
  workflow-reported build failures map to build_failed.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import re
import tarfile
import time
import urllib.error
import urllib.request
import zipfile

from app.core.config import settings
from app.services.builder.executor import BaseExecutor
from app.services.builder.types import (
    ERR_BUILDER_UNAVAILABLE,
    BuilderError,
    BuildOutcome,
    BuildRequest,
    WorkspaceHandle,
)

MAX_ARTIFACT_BYTES = 25 * 1024 * 1024
MAX_ARTIFACT_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_ARTIFACT_FILE_BYTES = 25 * 1024 * 1024
MAX_ARTIFACT_FILES = 500
BUNDLE_TTL_SECONDS = 300

# Runtime-diagnostic excerpt bounds (workflow output is untrusted evidence:
# re-sanitized and re-capped here at the executor boundary).
RUNTIME_DIAGNOSTIC_MAX_CHARS = 500
RUNTIME_DIAGNOSTIC_MAX_LINES = 3
RUNTIME_DIAGNOSTIC_LINE_CHARS = 200
_URL_RE = re.compile(r"https?://[^\s'\")\]]+")
_LOOPBACK_RE = re.compile(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?([/?#].*)?$")


def _sanitize_runtime_diagnostic(value) -> str:
    """Bounded, safe diagnostic excerpt from untrusted workflow output.

    Non-string input yields "" (older results without the field stay
    compatible). Control characters are stripped, non-loopback URLs are
    replaced with a placeholder, and the result is capped to the first
    RUNTIME_DIAGNOSTIC_MAX_LINES lines / RUNTIME_DIAGNOSTIC_MAX_CHARS.
    """
    if not isinstance(value, str):
        return ""
    cleaned_lines: list[str] = []
    for raw in value.splitlines():
        line = "".join(ch for ch in raw if ch >= " " or ch in "\t")
        line = _URL_RE.sub(
            lambda m: m.group(0) if _LOOPBACK_RE.match(m.group(0)) else "[url]",
            line,
        ).strip()
        if line:
            cleaned_lines.append(line[:RUNTIME_DIAGNOSTIC_LINE_CHARS])
        if len(cleaned_lines) >= RUNTIME_DIAGNOSTIC_MAX_LINES:
            break
    return "\n".join(cleaned_lines)[:RUNTIME_DIAGNOSTIC_MAX_CHARS]

# In-process bundle registry (monolith assumption, same as job threads):
# job_id -> (tar.gz bytes, expiry epoch). Pruned opportunistically.
_BUNDLES: dict[str, tuple[bytes, float]] = {}


def _secret() -> str:
    # R4: dedicated bundle-signing secret only. No fallback to the GitHub PAT
    # or the app SECRET_KEY (key separation) — missing config fails closed.
    secret = settings.studio_builder_bundle_secret
    if not secret:
        raise BuilderError(
            ERR_BUILDER_UNAVAILABLE,
            "Bundle signing secret is not configured.",
        )
    return secret


def _validate_public_base_url(base_url: str) -> None:
    """Fail fast unless the bundle URL is HTTPS on a non-loopback host.

    The bundle URL carries a signed token and is fetched by a GitHub-hosted
    runner: plain HTTP would expose it in transit, and a loopback/localhost
    base (e.g. an SSH-tunnel-only pilot) is unreachable from the runner, so
    either misconfiguration must surface here — before any dispatch — rather
    than as an opaque workflow failure minutes later (VPS-5A readiness).
    """
    from urllib.parse import urlparse

    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    is_local = host in ("localhost", "") or host.endswith(".localhost")
    if not is_local and host:
        try:
            import ipaddress

            is_local = ipaddress.ip_address(host).is_loopback or ipaddress.ip_address(
                host
            ).is_unspecified
        except ValueError:
            pass
    if parsed.scheme != "https" or is_local:
        raise BuilderError(
            ERR_BUILDER_UNAVAILABLE,
            "Public base URL for bundle delivery must be a non-loopback HTTPS URL.",
        )


def make_bundle_token(job_id: str, exp: int) -> str:
    mac = hmac.new(_secret().encode(), f"{job_id}|{exp}".encode(), hashlib.sha256)
    return mac.hexdigest()


def verify_bundle_token(job_id: str, exp: int, token: str) -> bool:
    if int(exp) < int(time.time()):
        return False
    try:
        expected = make_bundle_token(job_id, exp)
    except BuilderError:
        return False
    return hmac.compare_digest(expected, token or "")


def register_bundle(job_id: str, data: bytes, ttl: int = BUNDLE_TTL_SECONDS) -> tuple[str, int]:
    now = int(time.time())
    for stale in [k for k, (_v, e) in _BUNDLES.items() if e < now]:
        _BUNDLES.pop(stale, None)
    exp = now + ttl
    _BUNDLES[job_id] = (data, exp)
    return make_bundle_token(job_id, exp), exp


def pop_bundle(job_id: str) -> bytes | None:
    """One-time bundle retrieval (R3): a successful pop consumes the bundle."""
    now = int(time.time())
    entry = _BUNDLES.pop(job_id, None)
    if entry is None:
        return None
    data, exp = entry
    if exp < now:
        return None
    return data


def build_bundle_tar(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in sorted(files):
            data = files[path].encode("utf-8")
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class _UrllibHttp:
    """Default transport: returns (status, body_bytes). Never logs headers.

    Redirects are followed manually with an opener that refuses automatic
    redirects, and the Authorization header is stripped whenever the redirect
    crosses hosts. GitHub artifact downloads 302 to pre-signed blob URLs that
    reject forwarded Authorization headers — urllib's default redirect handling
    forwards them and fails (9C-5C live finding: small artifacts served inline
    worked, redirected ones 403'd).
    """

    def request(self, method, url, headers=None, json_body=None):
        from urllib.parse import urljoin, urlparse

        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        opener = urllib.request.build_opener(_NoRedirect)
        data = json.dumps(json_body).encode() if json_body is not None else None
        cur_headers = dict(headers or {})
        if json_body is not None:
            cur_headers["Content-Type"] = "application/json"
        cur_url, cur_method, cur_data = url, method, data
        for _ in range(6):
            req = urllib.request.Request(cur_url, data=cur_data, method=cur_method, headers=cur_headers)
            try:
                with opener.open(req, timeout=120) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as exc:
                if exc.code in (301, 302, 303, 307, 308) and exc.headers.get("Location"):
                    nxt = urljoin(cur_url, exc.headers["Location"])
                    if urlparse(nxt).netloc != urlparse(cur_url).netloc:
                        cur_headers.pop("Authorization", None)
                    cur_url, cur_method, cur_data = nxt, "GET", None
                    continue
                return exc.code, exc.read()
            except BuilderError:
                raise
            except Exception as exc:
                raise BuilderError(ERR_BUILDER_UNAVAILABLE, "GitHub API unreachable.") from exc
        raise BuilderError(ERR_BUILDER_UNAVAILABLE, "GitHub API unreachable.")


class GitHubActionsExecutor(BaseExecutor):
    name = "github-actions"

    def __init__(self, http_client=None, *, poll_interval_s: float = 5.0,
                 timeout_s: float = 900.0) -> None:
        self._http = http_client or _UrllibHttp()
        self.poll_interval_s = poll_interval_s
        self.timeout_s = timeout_s
        self._run_ids: dict[str, str] = {}
        self._bundle_exps: dict[str, int] = {}

    # -- transport helpers ------------------------------------------------------
    def _api(self, method, path, body=None):
        token = settings.github_builder_token
        if not token:
            raise BuilderError(
                ERR_BUILDER_UNAVAILABLE,
                "GitHub builder token is not configured.",
            )
        status, raw = self._http.request(
            method,
            f"https://api.github.com{path}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            json_body=body,
        )
        return status, raw

    def _api_json(self, method, path, body=None):
        status, raw = self._api(method, path, body)
        if status >= 400:
            raise BuilderError(
                ERR_BUILDER_UNAVAILABLE,
                f"GitHub API {method} {path.split('/')[1]} failed (HTTP {status}).",
            )
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except Exception as exc:
            raise BuilderError(ERR_BUILDER_UNAVAILABLE, "GitHub API returned invalid JSON.") from exc

    # -- lifecycle (Protocol surface; execute() orchestrates dispatch) -----------
    def create_workspace(self, request: BuildRequest) -> WorkspaceHandle:
        if not settings.github_builder_token:
            raise BuilderError(
                ERR_BUILDER_UNAVAILABLE,
                "GitHub builder token is not configured.",
            )
        if not settings.studio_builder_public_base_url:
            raise BuilderError(
                ERR_BUILDER_UNAVAILABLE,
                "Public base URL for bundle delivery is not configured.",
            )
        _validate_public_base_url(settings.studio_builder_public_base_url)
        # 9C-5D choke point: refuse to bundle/dispatch any file set whose
        # package.json/lockfile deviates from the allowlisted registry-only
        # template shapes, whatever path produced the request.
        from app.services.builder.service import validate_dependency_policy

        validate_dependency_policy(request.files)
        bundle = build_bundle_tar(request.files)
        _token, exp = register_bundle(request.job_id, bundle)
        self._bundle_exps[request.job_id] = exp
        return WorkspaceHandle(id=request.job_id, path=_token)

    def upload_files(self, workspace: WorkspaceHandle, files: dict[str, str]) -> None:
        # Files travel inside the signed bundle created in create_workspace.
        return None

    def install_dependencies(self, workspace, dependencies):
        return True, "github-actions: install runs inside the workflow"

    def build(self, workspace):
        return True, "github-actions: build runs inside the workflow", []

    def smoke_test(self, workspace):
        return True, {}, "github-actions: smoke runs inside the workflow"

    def collect_artifact(self, workspace) -> bytes:
        raise BuilderError(ERR_BUILDER_UNAVAILABLE, "collect_artifact is driven by execute()")

    def publish_preview(self, project_id: int, version_number: int, artifact_key: str) -> str:
        return f"preview://projects/{project_id}/versions/{version_number}"

    def terminate(self, workspace: WorkspaceHandle) -> None:
        run_id = self._run_ids.pop(workspace.id, None)
        if run_id:
            try:
                self._api("POST", f"/repos/{settings.studio_builder_github_repo}/actions/runs/{run_id}/cancel", {})
            except Exception:  # noqa: BLE001, S110 - best-effort; workflow timeout-minutes is the backstop
                pass

    # -- dispatch + poll + collect ------------------------------------------------
    def execute(self, request: BuildRequest) -> BuildOutcome:
        started = time.monotonic()
        workspace = self.create_workspace(request)
        job_id = request.job_id
        try:
            exp = self._bundle_exps.pop(job_id, int(time.time()) + BUNDLE_TTL_SECONDS)
            token = make_bundle_token(job_id, exp)
            base = settings.studio_builder_public_base_url.rstrip("/")
            bundle_url = f"{base}/api/v1/studio/builder/bundles/{job_id}?t={token}&exp={exp}"
            repo = settings.studio_builder_github_repo
            workflow = settings.studio_builder_github_workflow
            status, _raw = self._api(
                "POST",
                f"/repos/{repo}/actions/workflows/{workflow}/dispatches",
                {"ref": "master", "inputs": {"job_id": job_id, "bundle_url": bundle_url}},
            )
            if status != 204:
                raise BuilderError(
                    ERR_BUILDER_UNAVAILABLE,
                    f"Workflow dispatch failed (HTTP {status}).",
                )
            run_id = self._await_run(repo, workflow, job_id, started)
            outcome = self._collect(repo, run_id, started)
            # Run already completed: terminate() must not cancel it.
            self._run_ids.pop(job_id, None)
            return outcome
        finally:
            self.terminate(workspace)

    def _await_run(self, repo: str, workflow: str, job_id: str, started: float) -> str:
        run_id: str | None = None
        deadline = started + self.timeout_s
        while time.monotonic() < deadline:
            if run_id is None:
                data = self._api_json(
                    "GET",
                    f"/repos/{repo}/actions/workflows/{workflow}/runs?event=workflow_dispatch&per_page=10",
                )
                for run in data.get("workflow_runs", []):
                    if job_id in (run.get("name") or ""):
                        run_id = str(run["id"])
                        self._run_ids[job_id] = run_id
                        break
            else:
                run = self._api_json("GET", f"/repos/{repo}/actions/runs/{run_id}")
                if run.get("status") == "completed":
                    return run_id
            time.sleep(self.poll_interval_s)
        raise BuilderError(ERR_BUILDER_UNAVAILABLE, "Builder workflow timed out.")

    def _collect(self, repo: str, run_id: str, started: float) -> BuildOutcome:
        data = self._api_json("GET", f"/repos/{repo}/actions/runs/{run_id}/artifacts")
        artifact = None
        for item in data.get("artifacts", []):
            if item.get("name") == "build-output":
                artifact = item
                break
        if artifact is None:
            return BuildOutcome(ok=False, logs="", errors=["no build-output artifact"],
                                error_code="build_failed", executor=self.name,
                                duration_ms=int((time.monotonic() - started) * 1000))
        # Artifacts can lag run completion briefly (eventual consistency):
        # retry transient download failures before failing closed.
        raw = b""
        for attempt in range(12):
            status, raw = self._api("GET", f"/repos/{repo}/actions/artifacts/{artifact['id']}/zip")
            if status < 400 and raw:
                break
            if attempt < 11:
                time.sleep(self.poll_interval_s)
        if status >= 400 or not raw:
            raise BuilderError(ERR_BUILDER_UNAVAILABLE, "Artifact download failed.")
        return self._validate_and_build_outcome(raw, started)

    def _validate_and_build_outcome(self, raw: bytes, started: float) -> BuildOutcome:
        duration = int((time.monotonic() - started) * 1000)
        if len(raw) > MAX_ARTIFACT_BYTES:
            return BuildOutcome(ok=False, errors=["artifact too large"],
                                error_code="build_failed", executor=self.name,
                                duration_ms=duration)
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw))
        except Exception as exc:
            raise BuilderError(ERR_BUILDER_UNAVAILABLE, "Artifact is not a valid zip.") from exc
        names = zf.namelist()
        if len(names) > MAX_ARTIFACT_FILES:
            return BuildOutcome(ok=False, errors=["artifact has too many files"],
                                error_code="build_failed", executor=self.name, duration_ms=duration)
        # R5: duplicate entries (exact or after path normalization) are ambiguous
        # to every downstream extractor — reject the artifact outright.
        import posixpath
        import stat as _stat

        normalized = [posixpath.normpath(n.replace("\\", "/")) for n in names]
        if len(set(normalized)) != len(normalized):
            return BuildOutcome(ok=False, errors=["artifact contains duplicate paths"],
                                error_code="build_failed", executor=self.name, duration_ms=duration)
        total_uncompressed = 0
        for info in zf.infolist():
            name = info.filename
            parts = name.replace("\\", "/").split("/")
            if name.startswith("/") or ".." in parts:
                return BuildOutcome(ok=False, errors=["artifact contains unsafe paths"],
                                    error_code="build_failed", executor=self.name, duration_ms=duration)
            mode = (info.external_attr >> 16) & 0xFFFF
            # Entries without type bits (common in zips from many tools) are
            # treated as regular files; present-but-special types are rejected.
            if _stat.S_IFMT(mode) and not (_stat.S_ISREG(mode) or _stat.S_ISDIR(mode)):
                return BuildOutcome(ok=False, errors=["artifact contains non-regular entries"],
                                    error_code="build_failed", executor=self.name, duration_ms=duration)
            total_uncompressed += info.file_size
            if info.file_size > MAX_ARTIFACT_FILE_BYTES or total_uncompressed > MAX_ARTIFACT_UNCOMPRESSED_BYTES:
                return BuildOutcome(ok=False, errors=["artifact exceeds uncompressed size limits"],
                                    error_code="build_failed", executor=self.name, duration_ms=duration)
        if "result.json" not in names or "dist/index.html" not in names:
            return BuildOutcome(ok=False, errors=["artifact missing result.json or dist/index.html"],
                                error_code="build_failed", executor=self.name, duration_ms=duration)
        try:
            result = json.loads(zf.read("result.json").decode("utf-8"))
            if not isinstance(result, dict):
                raise TypeError("result.json is not an object")
        except Exception:  # noqa: BLE001 - malformed evidence fails closed below
            # Malformed evidence fails closed as a typed smoke failure:
            # no version is persisted and no preview is emitted.
            return BuildOutcome(
                ok=False, errors=["artifact result.json is malformed"],
                error_code="smoke_failed", executor=self.name,
                duration_ms=duration,
            )
        # R1/R2 evidence binding: a success claim must carry the trusted
        # workflow's adversarial-check results, all true. Missing/false
        # checks downgrade the outcome to build_failed (never trusted).
        # Optional diagnostic excerpt (older results may omit it entirely).
        diagnostic = _sanitize_runtime_diagnostic(result.get("runtime_diagnostic"))
        adversarial = result.get("adversarial_checks") or {}
        required_checks = ("sudo_denied", "runtime_token_unavailable", "metadata_blocked", "egress_blocked")
        if result.get("ok") and not all(adversarial.get(k) is True for k in required_checks):
            return BuildOutcome(
                ok=False, logs=str(result.get("log_tail", ""))[-4000:],
                errors=["adversarial checks missing or failed"],
                error_code="build_failed",
                smoke_checks=result.get("smoke_checks") or {},
                runtime_diagnostic=diagnostic,
                executor=self.name, duration_ms=duration,
            )
        # Runtime verification evidence: a compiled app that crashes on
        # load must not be accepted. All three checks must be explicitly
        # true; missing/false/malformed evidence fails closed as
        # smoke_failed (no version persisted, no preview_ready).
        required_runtime = (
            "runtime_load",
            "runtime_root_nonempty",
            "runtime_no_page_errors",
        )
        smoke_checks = result.get("smoke_checks") or {}
        if result.get("ok") and not all(
            smoke_checks.get(k) is True for k in required_runtime
        ):
            failed = [k for k in required_runtime if smoke_checks.get(k) is not True]
            return BuildOutcome(
                ok=False, logs=str(result.get("log_tail", ""))[-4000:],
                errors=[f"runtime verification failed: {', '.join(failed)}"],
                error_code="smoke_failed",
                smoke_checks=smoke_checks,
                runtime_diagnostic=diagnostic,
                executor=self.name, duration_ms=duration,
            )
        if not result.get("ok"):
            return BuildOutcome(
                ok=False, logs=str(result.get("log_tail", ""))[-4000:],
                errors=[str(e) for e in (result.get("errors") or [])][:5],
                error_code=str(result.get("error_code") or "build_failed"),
                smoke_checks=result.get("smoke_checks") or {},
                runtime_diagnostic=diagnostic,
                executor=self.name, duration_ms=duration,
            )
        return BuildOutcome(
            ok=True, artifact_key=hashlib.sha256(raw).hexdigest(), artifact_bytes=raw,
            logs=str(result.get("log_tail", ""))[-4000:],
            smoke_checks=result.get("smoke_checks") or {},
            runtime_diagnostic=diagnostic,
            executor=self.name, duration_ms=duration,
        )

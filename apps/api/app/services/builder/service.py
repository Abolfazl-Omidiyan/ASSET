"""Builder orchestration service (Phase 9C-1 foundation).

Owns the app-project lifecycle around the executor: file-set assembly
(stub agent for now — the real LLM agent arrives in 9C-2), validation,
build execution, and version persistence. A version row is created and the
project's current pointer moved **only after** a successful build, in one
commit — failed builds leave no version and no pointer movement
(false-success prevention, mirroring the artifact pipeline's Phase 8H guards).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.studio_app import StudioAppAttempt, StudioAppFileBlob, StudioAppVersion
from app.models.studio_job import StudioJob
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import chat_service
from app.services.builder.executor import get_executor
from app.services.builder.types import (
    ERR_BUILDER_UNAVAILABLE,
    ERR_INVALID_FILES,
    TEMPLATE_VERSION,
    BuilderError,
    BuildRequest,
    content_hash,
    validate_files,
)

logger = logging.getLogger("asset.studio.builder")

TEMPLATE_DEPENDENCIES = {"react": "^19.3.1", "react-dom": "^19.3.1"}

TEMPLATE_DEV_DEPENDENCIES = {
    "@types/node": "^26.6.12",
    "@types/react": "^19.3.3",
    "@types/react-dom": "^19.3.0",
    "@vitejs/plugin-react": "^6.3.1",
    "typescript": "~7.0.2",
    "vite": "^8.4.3",
}

# Phase 9C-5D install-egress hardening: the only hosts npm may ever contact
# during dependency installation. Enforced server-side on every dispatch path
# (service, agent run_build, GitHub executor bundle creation) before any
# untrusted-adjacent process runs.
ALLOWED_REGISTRY_HOST = "registry.npmjs.org"
_TEMPLATE_PACKAGE_KEYS = {"name", "private", "type", "dependencies",
                          "devDependencies", "scripts"}
_TEMPLATE_SCRIPTS = {"build": "tsc -b && vite build"}


def _load_template_lockfile() -> str:
    from pathlib import Path

    return (Path(__file__).parent / "template_package_lock.json").read_text(
        encoding="utf-8"
    )


def ensure_template_lockfile(files: dict[str, str]) -> None:
    """Inject the pinned template lockfile when package.json is exactly the
    template shape but no lockfile was supplied (e.g. an LLM-agent create
    flow that writes package.json from its prompt). Deviating shapes are
    left untouched so validate_dependency_policy rejects them."""
    if "package-lock.json" in files:
        return
    try:
        pkg = json.loads(files.get("package.json") or "")
    except Exception:  # noqa: BLE001 - malformed input is rejected downstream
        return
    if (
        isinstance(pkg, dict)
        and pkg.get("dependencies") == TEMPLATE_DEPENDENCIES
        and pkg.get("devDependencies") == TEMPLATE_DEV_DEPENDENCIES
        and pkg.get("scripts") == _TEMPLATE_SCRIPTS
    ):
        files["package-lock.json"] = _load_template_lockfile()


def validate_dependency_policy(files: dict[str, str]) -> None:
    """Fail closed unless package.json + package-lock.json are exactly the
    allowlisted template shapes (9C-5D).

    Closes the install-phase DNS/egress vector at its source: with
    ``npm ci --ignore-scripts`` the only process running during install is
    npm itself, and npm's network activity is driven solely by dependency
    specs and lockfile ``resolved`` URLs. Restricting both server-side to
    registry semver specs / registry.npmjs.org URLs means npm never has a
    reason to query or connect to an attacker-controlled host — regardless
    of the general DNS allowance the runner firewall must keep for its
    stub-resolver forwarding (see 9C-5D doc). Any deviation raises
    BuilderError(invalid_files) before dispatch; nothing is built.
    """
    import re
    from urllib.parse import urlparse

    allowed_names = set(TEMPLATE_DEPENDENCIES) | set(TEMPLATE_DEV_DEPENDENCIES)
    spec_re = re.compile(r"^[~^<>=\d][0-9A-Za-z.+*^~<>|=\- ]*$")

    def reject(reason: str) -> None:
        raise BuilderError(ERR_INVALID_FILES, f"Dependency policy violation: {reason}")

    raw_pkg = files.get("package.json")
    if raw_pkg is None:
        reject("package.json missing")
    try:
        pkg = json.loads(raw_pkg or "")
    except Exception:  # noqa: BLE001 - converted to a policy rejection below
        reject("package.json is not valid JSON")
    if not isinstance(pkg, dict):
        reject("package.json must be an object")
    unexpected = set(pkg) - _TEMPLATE_PACKAGE_KEYS
    if unexpected:
        reject(f"unexpected package.json keys: {sorted(unexpected)}")
    if pkg.get("scripts") != _TEMPLATE_SCRIPTS:
        reject("package.json scripts must be exactly the template build script")
    declared: dict[str, str] = {}
    for section in ("dependencies", "devDependencies"):
        specs = pkg.get(section) or {}
        if not isinstance(specs, dict):
            reject(f"{section} must be an object")
        for name, spec in specs.items():
            if name not in allowed_names:
                reject(f"package not allowlisted: {name}")
            if not isinstance(spec, str) or not spec_re.match(spec):
                reject(f"non-registry-semver spec for {name}: {spec!r}")
            declared[name] = spec
    raw_lock = files.get("package-lock.json")
    if raw_lock is None:
        reject("package-lock.json missing (pinned lockfile required)")
    try:
        lock = json.loads(raw_lock or "")
    except Exception:  # noqa: BLE001 - converted to a policy rejection below
        reject("package-lock.json is not valid JSON")
    if lock.get("lockfileVersion") != 3:
        reject("package-lock.json must be lockfileVersion 3")
    packages = lock.get("packages") or {}
    if not isinstance(packages, dict) or not packages:
        reject("package-lock.json packages missing")
    root = packages.get("") or {}
    lock_declared = {
        **(root.get("dependencies") or {}),
        **(root.get("devDependencies") or {}),
    }
    if lock_declared != declared:
        reject("lockfile root dependencies do not match package.json")
    for path, meta in packages.items():
        if not isinstance(meta, dict):
            reject(f"lockfile entry {path!r} malformed")
        resolved = meta.get("resolved")
        if resolved is None:
            if path == "":
                continue
            reject(f"lockfile entry {path!r} has no resolved URL")
        parsed = urlparse(resolved)
        if parsed.scheme != "https" or parsed.hostname != ALLOWED_REGISTRY_HOST:
            reject(f"lockfile entry {path!r} resolved off-registry: {resolved!r}")
        integrity = meta.get("integrity") or ""
        if not re.match(r"^sha512-[A-Za-z0-9+/]+={0,2}$", integrity):
            reject(f"lockfile entry {path!r} missing/malformed sha512 integrity")
        # 9C-5E audit: no lockfile entry may carry an install script, with ONE
        # named exception — fsevents (optional macOS watcher dep in the
        # verified template tree; platform-skipped on Linux and suppressed by
        # --ignore-scripts regardless). Any other hasInstallScript = reject.
        if meta.get("hasInstallScript") and path != "node_modules/fsevents":
            reject(f"lockfile entry {path!r} carries an install script")


@dataclass
class BuilderJobOutcome:
    kind: str  # "artifact" (built) | "error"
    text: str
    message_id: int
    version_id: int | None = None
    version_number: int | None = None
    artifact_key: str | None = None
    preview_ref: str | None = None
    error_code: str | None = None
    plan: dict | None = None
    files: list[str] | None = None
    build: dict | None = None


_GAME_MARKER = "__ASSET_TRAVEL_GAME__"
_DEFAULT_GAME_TITLE = "B1 Travel Vocabulary: Matching Game"


def _game_title(request_text: str) -> str:
    import re

    m = re.search(r'title\s*(?:to|:|=)?\s*["\u201c]([^"\u201d\n]{1,80})["\u201d]', request_text, re.IGNORECASE)
    return m.group(1).strip() if m else _DEFAULT_GAME_TITLE


# Reference educational application (Phase 9C-6): a real, interactive
# matching game generated by the deterministic stub template. The LLM agent
# (settings-gated) can replace it with request-specific apps; the stub always
# delivers this functioning game instead of a placeholder page.
_GAME_TSX = '''import "./index.css";
import { useMemo, useState } from "react";
import type { CSSProperties } from "react";

// __ASSET_TRAVEL_GAME__
// Request: __REQUEST_LINE__
const TITLE = __TITLE_JSON__;

type WordItem = { word: string; definition: string; example: string };

const WORDS: WordItem[] = [
  { word: "itinerary", definition: "a plan of a journey, with dates and places", example: "Our itinerary includes three nights in Lisbon and two in Porto." },
  { word: "boarding pass", definition: "a card you show before you get on a plane", example: "Please have your boarding pass ready at the gate." },
  { word: "luggage", definition: "the bags you take with you when you travel", example: "My luggage is too heavy \\u2014 I need to remove something." },
  { word: "destination", definition: "the place you are going to on a journey", example: "Paris is our final destination on this trip." },
  { word: "accommodation", definition: "a place to stay, like a hotel or hostel", example: "We booked accommodation near the station." },
  { word: "departure", definition: "when a trip starts; the time a vehicle leaves", example: "The departure is at six in the morning." },
  { word: "passport", definition: "an official document that shows your identity abroad", example: "Do not forget your passport when you check in." },
];

const card = (active: boolean, done: boolean, wrongPick: boolean): CSSProperties => ({
  width: "100%", textAlign: "left", cursor: done ? "default" : "pointer",
  borderRadius: 12, padding: "12px 14px", fontSize: 16, fontFamily: "system-ui, sans-serif",
  background: done ? "#e7f6ec" : wrongPick ? "#fdecec" : active ? "#e8eefc" : "#ffffff",
  border: `2px solid ${done ? "#2e7d46" : wrongPick ? "#c62828" : active ? "#3b5bdb" : "#ccd4e0"}`,
  color: "#1a2333",
});

export default function App() {
  const [round, setRound] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  const [matched, setMatched] = useState<number[]>([]);
  const [wrong, setWrong] = useState<number | null>(null);
  const [score, setScore] = useState(0);
  const [mistakes, setMistakes] = useState(0);
  const [feedback, setFeedback] = useState("Choose a travel word, then choose its definition.");

  const defOrder = useMemo(() => {
    const order = WORDS.map((_, i) => i);
    for (let i = order.length - 1; i > 0; i--) {
      const j = (i * 7 + round * 3 + 1) % (i + 1);
      const t = order[i];
      order[i] = order[j];
      order[j] = t;
    }
    return order;
  }, [round]);

  const complete = matched.length === WORDS.length;

  function pickWord(i: number) {
    if (matched.includes(i)) return;
    setSelected(i);
    setWrong(null);
    setFeedback(`You chose "${WORDS[i].word}". Now find its definition.`);
  }

  function pickDef(i: number) {
    if (matched.includes(i)) return;
    if (selected === null) {
      setFeedback("Choose a word first, then its definition.");
      return;
    }
    if (i === selected) {
      setMatched([...matched, i]);
      setScore(score + 10);
      setWrong(null);
      setFeedback(`Correct! "${WORDS[i].word}" \\u2014 ${WORDS[i].example}`);
      setSelected(null);
    } else {
      setMistakes(mistakes + 1);
      setWrong(i);
      setFeedback(`Not quite. "${WORDS[i].definition}" is not "${WORDS[selected].word}". Try again!`);
    }
  }

  function replay() {
    setRound(round + 1);
    setSelected(null);
    setMatched([]);
    setWrong(null);
    setScore(0);
    setMistakes(0);
    setFeedback("Choose a travel word, then choose its definition.");
  }

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 960, margin: "0 auto", padding: "20px 16px", color: "#1a2333", background: "#f6f8fb", minHeight: "100vh", boxSizing: "border-box" }}>
      <h1 style={{ fontSize: 28, margin: "8px 0 4px" }}>{TITLE}</h1>
      <p style={{ marginTop: 0, color: "#4a5a74" }}>Match each travel word with its definition. Level B1.</p>
      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center", margin: "12px 0" }}>
        <strong>Score: {score}</strong>
        <span>Progress: {matched.length}/{WORDS.length}</span>
        <span>Mistakes: {mistakes}</span>
        <button type="button" onClick={replay} style={{ borderRadius: 999, padding: "8px 16px", border: "2px solid #3b5bdb", background: "#ffffff", cursor: "pointer", fontWeight: 700 }}>Play again</button>
      </div>
      <div style={{ height: 10, background: "#dfe6f2", borderRadius: 999, marginBottom: 16 }}>
        <div style={{ height: 10, borderRadius: 999, background: "#2e7d46", width: `${(matched.length / WORDS.length) * 100}%` }} />
      </div>
      <p role="status" style={{ minHeight: 24, fontWeight: 600 }}>{feedback}</p>
      {complete && (
        <div style={{ background: "#e7f6ec", border: "2px solid #2e7d46", borderRadius: 12, padding: 16, marginBottom: 16 }}>
          <strong>Well done \\u2014 you finished the game!</strong> Final score: {score} points with {mistakes} mistake{mistakes === 1 ? "" : "s"}.
          <div style={{ marginTop: 8 }}>
            <button type="button" onClick={replay} style={{ borderRadius: 999, padding: "8px 16px", border: "2px solid #2e7d46", background: "#ffffff", cursor: "pointer", fontWeight: 700 }}>Play again</button>
          </div>
        </div>
      )}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 20 }}>
        <section aria-label="Travel words" style={{ flex: "1 1 260px" }}>
          <h2 style={{ fontSize: 18 }}>Words</h2>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {WORDS.map((w, i) => (
              <button key={w.word} type="button" disabled={matched.includes(i)} onClick={() => pickWord(i)} style={card(selected === i, matched.includes(i), false)}>
                {matched.includes(i) ? "\\u2713 " : ""}{w.word}
              </button>
            ))}
          </div>
        </section>
        <section aria-label="Definitions" style={{ flex: "1 1 260px" }}>
          <h2 style={{ fontSize: 18 }}>Definitions</h2>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {defOrder.map((i) => (
              <button key={WORDS[i].word} type="button" disabled={matched.includes(i)} onClick={() => pickDef(i)} style={card(false, matched.includes(i), wrong === i)}>
                {matched.includes(i) ? "\\u2713 " : ""}{WORDS[i].definition}
                {matched.includes(i) && <span style={{ display: "block", fontSize: 13, color: "#37503f", marginTop: 4, fontStyle: "italic" }}>{WORDS[i].example}</span>}
              </button>
            ))}
          </div>
        </section>
      </div>
      <section aria-label="Words to remember" style={{ marginTop: 28 }}>
        <h2 style={{ fontSize: 18 }}>Words to remember</h2>
        <ul>
          {WORDS.map((w) => (
            <li key={w.word}><strong>{w.word}</strong> \\u2014 {w.definition}. <em>{w.example}</em></li>
          ))}
        </ul>
      </section>
    </main>
  );
}
'''


def _app_tsx(request_text: str, *, edit_note: str = "") -> str:
    one_line = " ".join(request_text[:200].split())
    out = _GAME_TSX.replace("__TITLE_JSON__", json.dumps(_game_title(request_text)))
    out = out.replace("__REQUEST_LINE__", one_line)
    if edit_note:
        out = f"// {edit_note}\n" + out
    return out


def _apply_stub_edit(existing: str, text: str) -> str:
    """Preserve the generated game on revision; apply only a requested title
    change and record the edit request. Targeted modification, no recreation."""
    import re

    out = existing
    if "title" in text.lower():
        title = _game_title(text)
        if title != _DEFAULT_GAME_TITLE:
            out = re.sub(r"const TITLE = .*?;", f"const TITLE = {json.dumps(title)};", out, count=1)
    one_line = " ".join(text[:200].split())
    return f"// Edit request: {one_line}\n" + out


def template_files(request_text: str) -> dict[str, str]:
    """The golden Vite+React+TS template file set (foundation stub content)."""
    return {
        "index.html": (
            "<!doctype html>\n<html lang=\"en\">\n  <head>\n"
            "    <meta charset=\"UTF-8\" />\n    <title>ASSET Studio App</title>\n"
            "  </head>\n  <body>\n    <div id=\"root\"></div>\n"
            "    <script type=\"module\" src=\"/src/main.tsx\"></script>\n"
            "  </body>\n</html>\n"
        ),
        "package.json": json.dumps(
            {
                "name": "asset-app",
                "private": True,
                "type": "module",
                "dependencies": TEMPLATE_DEPENDENCIES,
                "devDependencies": TEMPLATE_DEV_DEPENDENCIES,
                "scripts": {"build": "tsc -b && vite build"},
            },
            indent=2,
        )
        + "\n",
        "vite.config.ts": (
            "import react from '@vitejs/plugin-react'\n"
            "import { defineConfig } from 'vite'\n\n"
            "export default defineConfig({ plugins: [react()] })\n"
        ),
        "tsconfig.json": (
            '{\n  "files": [],\n  "references": [\n'
            '    { "path": "./tsconfig.app.json" },\n'
            '    { "path": "./tsconfig.node.json" }\n  ]\n}\n'
        ),
        "tsconfig.app.json": (
            '{\n  "compilerOptions": {\n'
            '    "tsBuildInfoFile": "./node_modules/.tmp/tsconfig.app.tsbuildinfo",\n'
            '    "target": "es2023", "lib": ["ES2023", "DOM"], "module": "esnext",\n'
            '    "types": ["vite/client"], "skipLibCheck": true,\n'
            '    "moduleResolution": "bundler", "allowImportingTsExtensions": true,\n'
            '    "verbatimModuleSyntax": true, "moduleDetection": "force",\n'
            '    "noEmit": true, "jsx": "react-jsx",\n'
            '    "noUnusedLocals": true, "noUnusedParameters": true,\n'
            '    "noFallthroughCasesInSwitch": true\n  },\n'
            '  "include": ["src"]\n}\n'
        ),
        "tsconfig.node.json": (
            '{\n  "compilerOptions": {\n'
            '    "tsBuildInfoFile": "./node_modules/.tmp/tsconfig.node.tsbuildinfo",\n'
            '    "target": "es2023", "lib": ["ES2023"], "types": ["node"],\n'
            '    "skipLibCheck": true, "module": "nodenext",\n'
            '    "allowImportingTsExtensions": true, "verbatimModuleSyntax": true,\n'
            '    "moduleDetection": "force", "noEmit": true,\n'
            '    "noUnusedLocals": true, "noUnusedParameters": true,\n'
            '    "noFallthroughCasesInSwitch": true\n  },\n'
            '  "include": ["vite.config.ts"]\n}\n'
        ),
        # Pinned by 9C-5D: every resolved URL is registry.npmjs.org with an
        # integrity hash (validated by validate_dependency_policy), so
        # `npm ci` fetches exactly these tarballs and nothing else.
        "package-lock.json": _load_template_lockfile(),
        "src/main.tsx": (
            'import React from "react";\nimport { createRoot } from "react-dom/client";\n'
            'import App from "./App";\n\n'
            'createRoot(document.getElementById("root")!).render(\n'
            "  <React.StrictMode><App /></React.StrictMode>,\n);\n"
        ),
        "src/App.tsx": _app_tsx(request_text),
        "src/index.css": "body { margin: 0; font-family: system-ui, sans-serif; }\n",
    }


def _stub_file_set(base_files: dict[str, str], text: str) -> dict[str, str]:
    """Deterministic foundation agent: create the reference game from the
    template; on revision preserve an existing game (targeted edit only)."""
    if not base_files:
        return template_files(text)
    files = dict(base_files)
    existing = files.get("src/App.tsx", "")
    if _GAME_MARKER in existing:
        files["src/App.tsx"] = _apply_stub_edit(existing, text)
    else:
        files["src/App.tsx"] = _app_tsx(text, edit_note=f"edit: {text[:120]}")
    return files


def _load_version_files(db: Session, version: StudioAppVersion) -> dict[str, str]:
    manifest: dict = json.loads(version.manifest_json or "{}")
    files: dict[str, str] = {}
    for path, meta in manifest.items():
        blob = db.get(StudioAppFileBlob, meta.get("sha256", ""))
        if blob is None:
            raise BuilderError("invalid_files", f"Missing stored file content for {path}")
        files[path] = blob.content
    return files


def _current_version(db: Session, project: StudioProject) -> StudioAppVersion | None:
    if project.current_app_version_id is None:
        return None
    version = db.get(StudioAppVersion, project.current_app_version_id)
    if version is None or version.project_id != project.id:
        return None
    return version


def _already_built(db: Session, job: StudioJob) -> StudioAppVersion | None:
    """Crash-recovery idempotency: a version built by this job already exists."""
    return db.scalar(
        select(StudioAppVersion).where(
            StudioAppVersion.project_id == job.project_id,
            StudioAppVersion.description.like(f"builder:{job.id}:%"),
        )
    )


def _save_assistant(db: Session, project: StudioProject, text: str, kind: str) -> int:
    row = chat_service.add_message(
        db, project.owner_id, project.chat_session_id, "agent", text, kind=kind
    )
    return row.id


def _error_outcome(db, project, message, code, user_text):
    message_id = _save_assistant(
        db, project, message, "studio_error"
    )
    return BuilderJobOutcome(
        kind="error", text=message, message_id=message_id, error_code=code
    )


def _enforce_writable_surface(base_files: dict[str, str], files: dict[str, str]) -> None:
    """Agents may only create/edit/delete under src/, public/, index.html,
    package.json. Template/toolchain files (vite.config.ts, tsconfigs,
    lockfile, .github/) are read-only to generated code — enforcing this
    server-side means a hostile agent cannot smuggle build-time code
    execution into the executor via config files (hardening from 9C-3A)."""
    def writable(path: str) -> bool:
        return path in ("index.html", "package.json") or path.startswith(("src/", "public/"))

    # Toolchain files shipped by the template itself are allowed verbatim
    # (creation case); any *deviation* from template content is rejected.
    template = template_files("")
    all_paths = set(base_files) | set(files)
    for path in all_paths:
        changed = base_files.get(path) != files.get(path)
        if changed and not writable(path) and files.get(path) != template.get(path):
            raise BuilderError(
                ERR_INVALID_FILES,
                f"Path is not writable by the builder agent: {path}",
            )


def execute_app_job(
    db: Session, job: StudioJob, project: StudioProject, owner: User, text: str,
    agent=None, artifact_store=None,
) -> BuilderJobOutcome:
    """Build (or rebuild) the app for one job. Persists a version only on success."""
    existing = _already_built(db, job)
    if existing is not None:
        # Recovery must not depend on the executor being available right now:
        # the build already succeeded; fall back to the logical preview ref.
        try:
            preview_ref = get_executor().publish_preview(
                project.id, existing.version_number, existing.artifact_key or ""
            )
        except BuilderError:
            preview_ref = f"preview://projects/{project.id}/versions/{existing.version_number}"
        return BuilderJobOutcome(
            kind="artifact",
            text="Recovered a completed build. The preview is ready.",
            message_id=_save_assistant(
                db, project, "Recovered a completed build from an interrupted job.", "studio_artifact"
            ),
            version_id=existing.id,
            version_number=existing.version_number,
            artifact_key=existing.artifact_key,
            preview_ref=preview_ref,
        )

    if not settings.studio_builder_enabled:
        return _error_outcome(
            db, project,
            "The application builder is currently disabled. Please try again later.",
            ERR_BUILDER_UNAVAILABLE, text,
        )

    current = _current_version(db, project)
    try:
        base_files = _load_version_files(db, current) if current else {}
    except BuilderError as exc:
        return _error_outcome(db, project, "The saved application files are incomplete. Please start a new project.", exc.code, text)

    # Agent selection: explicit injection (tests) > settings ("llm") > stub.
    agent_result = None
    if agent is None and (settings.studio_builder_agent or "stub").strip().lower() == "llm":
        from app.services.builder.agent import BuilderAgent

        agent = BuilderAgent()
    if agent is not None:
        # T1: on creation, seed the agent with the validated starter project
        # so it makes request-specific edits to working files instead of
        # recreating the toolchain (and its pinned lockfile) from scratch.
        # Enforcement below still uses the true base ({}), so starter files
        # pass only via the verbatim-template exemption.
        agent_base_files = dict(base_files)
        if current is None and not base_files:
            agent_base_files = template_files(text)
        try:
            agent_result = agent.run(
                base_files=agent_base_files, user_text=text,
                job_id=job.id, project_id=project.id, owner_id=owner.id,
            )
            files = agent_result.files
        except BuilderError as exc:
            message = {
                "build_failed": "The application could not be built successfully. Please rephrase the request.",
                "provider_invalid_response": "The AI provider returned an invalid response. Please try again.",
                "builder_unavailable": "The application builder is unavailable right now. Please try again later.",
            }.get(exc.code, "The application could not be built. Please try again.")
            return _error_outcome(db, project, message, exc.code, text)
    else:
        files = _stub_file_set(base_files, text)
    try:
        manifest = validate_files(files)
        _enforce_writable_surface(base_files, files)
        ensure_template_lockfile(files)
        validate_dependency_policy(files)
    except BuilderError as exc:
        return _error_outcome(
            db, project,
            "The generated application files were invalid and were not built.",
            exc.code, text,
        )

    try:
        executor = get_executor()
    except BuilderError as exc:
        return _error_outcome(
            db, project,
            "The application builder is unavailable right now. Please try again later.",
            exc.code, text,
        )

    request = BuildRequest(
        job_id=job.id,
        project_id=project.id,
        owner_id=owner.id,
        files=files,
        dependencies=dict(TEMPLATE_DEPENDENCIES),
    )
    # Reuse the agent's verified build when the final files are unchanged
    # since its successful run_build (avoids a duplicate identical build).
    manifest_hash = json.dumps(manifest, sort_keys=True)
    if (
        agent_result is not None
        and agent_result.final_build is not None
        and agent_result.build_manifest_hash == manifest_hash
    ):
        result = agent_result.final_build
    else:
        try:
            result = executor.execute(request)
        except BuilderError as exc:
            # Executor failures (dispatch/transport/timeout) are builder errors,
            # not unexpected job crashes: map to the taxonomy and fail the job
            # cleanly with no version persisted (9C-5C live finding).
            message = {
                "builder_unavailable": "The application builder is unavailable right now. Please try again later.",
                "build_failed": "The application failed to build and was not saved. Please rephrase the request.",
            }.get(exc.code, "The application could not be built. Please try again.")
            outcome = _error_outcome(db, project, message, exc.code, text)
            outcome.plan = {"title": project.title, "module_type": "app",
                            "executor": executor.name, "files": sorted(files)}
            outcome.files = sorted(files)
            outcome.build = {"status": "failed", "error_code": exc.code, "executor": executor.name}
            return outcome
    plan = {
        "title": project.title,
        "module_type": "app",
        "executor": result.executor,
        "files": sorted(files),
    }
    if not result.ok:
        logger.warning(
            "Studio app build failed",
            extra={"project_id": project.id, "error_code": result.error_code},
        )
        message = {
            "build_failed": "The application failed to build and was not saved. Please rephrase the request.",
            "dependency_install_failed": "The application dependencies could not be installed. Please try again.",
            "smoke_failed": "The built application failed its smoke test and was not saved.",
        }.get(result.error_code or "", "The application could not be built. Please try again.")
        outcome = _error_outcome(db, project, message, result.error_code or "build_failed", text)
        outcome.plan = plan
        outcome.files = sorted(files)
        outcome.build = {"status": "failed", "error_code": result.error_code, "executor": result.executor}
        return outcome

    # Persist the built artifact bytes (content-addressed store) before the
    # version row references them.
    if result.artifact_bytes:
        from app.services.builder.storage import get_artifact_store

        store = artifact_store or get_artifact_store(settings.studio_builder_artifact_dir or None)
        store.put(result.artifact_bytes)

    # Persist blobs (dedup by hash, owner-scoped rows) + version + pointer atomically.
    for content in files.values():
        digest = content_hash(content)
        if db.get(StudioAppFileBlob, digest) is None:
            db.add(StudioAppFileBlob(
                content_hash=digest,
                owner_id=owner.id,
                content=content,
                size_bytes=len(content.encode("utf-8")),
            ))
    next_number = (
        db.scalar(
            select(func.max(StudioAppVersion.version_number)).where(
                StudioAppVersion.project_id == project.id
            )
        )
        or 0
    ) + 1
    action = "created" if current is None else "edited"
    version = StudioAppVersion(
        project_id=project.id,
        version_number=next_number,
        manifest_json=json.dumps(manifest, sort_keys=True),
        template_version=TEMPLATE_VERSION,
        artifact_key=result.artifact_key,
        build_status="succeeded",
        build_log=(result.logs or "")[-65536:] or None,
        description=f"builder:{job.id}: {action} app",
        created_by=owner.id,
    )
    db.add(version)
    db.flush()
    project.current_app_version_id = version.id
    db.commit()
    db.refresh(version)

    preview_ref = executor.publish_preview(project.id, version.version_number, result.artifact_key or "")
    message_id = _save_assistant(
        db, project,
        f"Built the application. Version {version.version_number} is ready in the preview.",
        "studio_artifact",
    )
    return BuilderJobOutcome(
        kind="artifact",
        text=f"Built the application. Version {version.version_number} is ready in the preview.",
        message_id=message_id,
        version_id=version.id,
        version_number=version.version_number,
        artifact_key=result.artifact_key,
        preview_ref=preview_ref,
        plan=plan,
        files=sorted(files),
        build={"status": "succeeded", "artifact_key": result.artifact_key, "executor": result.executor},
    )


def list_app_versions(db: Session, project: StudioProject) -> list[StudioAppVersion]:
    return list(
        db.scalars(
            select(StudioAppVersion)
            .where(StudioAppVersion.project_id == project.id)
            .order_by(StudioAppVersion.version_number.desc())
        ).all()
    )


def get_app_version(db: Session, project: StudioProject, version_id: int) -> StudioAppVersion:
    version = db.get(StudioAppVersion, version_id)
    if version is None or version.project_id != project.id:
        raise HTTPException(status_code=404, detail="App version not found")
    return version


def get_app_file(db: Session, project: StudioProject, version_id: int, path: str) -> dict:
    version = get_app_version(db, project, version_id)
    manifest: dict = json.loads(version.manifest_json or "{}")
    meta = manifest.get(path)
    if meta is None:
        raise HTTPException(status_code=404, detail="File not found in this version")
    blob = db.get(StudioAppFileBlob, meta.get("sha256", ""))
    # Blobs are content-addressed by sha256: identical hash means identical
    # bytes regardless of which owner first stored them, so existence of the
    # row (as in _load_version_files) is sufficient — an owner check here
    # would 404 legitimate files deduped across owners (9C-3A fix).
    if blob is None:
        raise HTTPException(status_code=404, detail="File not found in this version")
    return {
        "path": path,
        "sha256": blob.content_hash,
        "size_bytes": blob.size_bytes,
        "content": blob.content,
    }


def restore_app_version(
    db: Session, project: StudioProject, owner: User, version_id: int
) -> StudioAppVersion:
    """Restore = append a new version copying the target manifest (never mutate history)."""
    target = get_app_version(db, project, version_id)
    if project.current_app_version_id == target.id:
        raise HTTPException(status_code=409, detail="That version is already current")
    next_number = (
        db.scalar(
            select(func.max(StudioAppVersion.version_number)).where(
                StudioAppVersion.project_id == project.id
            )
        )
        or 0
    ) + 1
    restored = StudioAppVersion(
        project_id=project.id,
        version_number=next_number,
        manifest_json=target.manifest_json,
        template_version=target.template_version,
        artifact_key=target.artifact_key,
        build_status="succeeded",
        build_log=target.build_log,
        description=f"Restored from v{target.version_number}",
        created_by=owner.id,
    )
    db.add(restored)
    db.flush()
    project.current_app_version_id = restored.id
    db.commit()
    db.refresh(restored)
    return restored


# --- Real preview delivery (Phase VPS-3) --------------------------------------
# Built artifacts (executor zips / mock tarballs) are persisted in the
# content-addressed store. The preview endpoint serves dist files from that
# store under short-lived, project+version-scoped HMAC URLs minted only for
# the project owner. The Studio iframe additionally sandboxes the document
# (see web AppEnvironment: sandbox="allow-scripts", no allow-same-origin),
# and responses carry a restrictive CSP (connect-src 'none') — generated code
# gets no credentials, no cookies, and no route to internal APIs.

PREVIEW_TOKEN_TTL_SECONDS = 600

_PREVIEW_MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}


def _preview_token(project_id: int, version_id: int, exp: int) -> str:
    import hashlib
    import hmac

    msg = f"studio-preview-v1|{project_id}|{version_id}|{exp}".encode()
    return hmac.new(settings.secret_key.encode(), msg, hashlib.sha256).hexdigest()


def mint_app_preview_url(db: Session, project: StudioProject, version_id: int) -> dict:
    """Owner-only: mint a short-lived signed path URL for one app version."""
    import time

    version = get_app_version(db, project, version_id)  # 404 cross-owner/unknown
    if not version.artifact_key:
        raise HTTPException(status_code=409, detail="This version has no built preview yet")
    exp = int(time.time()) + PREVIEW_TOKEN_TTL_SECONDS
    token = _preview_token(project.id, version.id, exp)
    url = (
        f"/api/v1/studio/projects/{project.id}/app/versions/{version.id}/preview"
        f"?exp={exp}&t={token}"
    )
    return {"url": url, "expires_at": exp, "version_id": version.id,
            "version_number": version.version_number}


def _preview_archive_members(raw: bytes) -> dict[str, bytes]:
    import io
    import tarfile
    import zipfile

    members: dict[str, bytes] = {}
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            for name in zf.namelist():
                if not name.endswith("/"):
                    members[name] = zf.read(name)
        return members
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as tf:
            for info in tf.getmembers():
                if info.isfile():
                    extracted = tf.extractfile(info)
                    if extracted is not None:
                        members[info.name] = extracted.read()
    except tarfile.TarError as exc:
        raise HTTPException(status_code=404, detail="Preview artifact unreadable") from exc
    return members


def read_app_preview_file(
    db: Session, project_id: int, version_id: int, path: str, exp: int, token: str
) -> tuple[bytes, str]:
    """Verify the signed URL, then serve one dist file from the stored artifact."""
    import hmac
    import time

    expected = _preview_token(project_id, version_id, exp)
    if int(exp) < int(time.time()) or not hmac.compare_digest(expected, token or ""):
        raise HTTPException(status_code=403, detail="Preview link expired or invalid")
    version = db.get(StudioAppVersion, version_id)
    if version is None or version.project_id != int(project_id):
        raise HTTPException(status_code=404, detail="App version not found")
    prefix = f"/api/v1/studio/projects/{project_id}/app/versions/{version_id}/preview"
    return _serve_version_file(db, version, path, prefix, f"exp={exp}&t={token}")


def _serve_version_file(
    db: Session, version: StudioAppVersion, path: str, prefix: str, asset_query: str
) -> tuple[bytes, str]:
    """Serve one dist file from a version's stored artifact (owner or public
    share-token callers). ``asset_query`` is appended to rewritten HTML asset
    URLs so subresources resolve under the same authorization scope."""
    import posixpath

    if not version.artifact_key:
        raise HTTPException(status_code=404, detail="No built preview for this version")
    from app.services.builder.storage import get_artifact_store

    raw = get_artifact_store(settings.studio_builder_artifact_dir or None).get(
        version.artifact_key
    )
    if not raw:
        raise HTTPException(status_code=404, detail="Preview artifact not found in storage")
    normalized = posixpath.normpath((path or "").replace("\\", "/").lstrip("/"))
    if normalized in ("", "."):
        normalized = "index.html"
    if normalized.startswith("../") or normalized == ".." or "/../" in f"/{normalized}/":
        raise HTTPException(status_code=404, detail="Preview file not found")
    members = _preview_archive_members(raw)
    for candidate in (f"dist/{normalized}", normalized):
        if candidate in members:
            suffix = "." + candidate.rsplit(".", 1)[-1].lower() if "." in candidate else ""
            data = members[candidate]
            if suffix == ".html":
                # Vite emits absolute /assets/... URLs; scope them under this
                # signed preview prefix (with the same token) so subresources
                # resolve inside the preview and stay authenticated.
                import re

                text = data.decode("utf-8", "replace")
                text = re.sub(
                    r'((?:src|href)=")/(?!/)',
                    rf'\1{prefix}/',
                    text,
                )
                # Append token query to rewritten asset URLs.
                text = re.sub(
                    rf'({re.escape(prefix)}[^"\'\s<>]*?)(")',
                    rf'\1?{asset_query}\2',
                    text,
                )
                data = text.encode("utf-8")
            return data, _PREVIEW_MEDIA_TYPES.get(suffix, "application/octet-stream")
    raise HTTPException(status_code=404, detail="Preview file not found")


# --- Built-app publication (Phase T2-A) -----------------------------------------
# Mirrors the content publishing conventions (publishing_service): an
# immutable version pointer + a capability share token on the project row.
# Builds never move the published pointer — only an explicit publish does —
# and unpublishing (clearing both fields) revokes public access instantly.
# Public serving reuses _serve_version_file with the share token as the
# subresource query scope; generated code stays sandboxed (CSP + iframe
# sandbox on the embedding side) with no credential or API access (T2-B
# scoring callbacks are a separate, later contract).


def _new_app_share_token(db: Session) -> str:
    import secrets

    for _ in range(5):
        token = secrets.token_urlsafe(32)
        existing = db.scalar(
            select(StudioProject.id).where(StudioProject.app_share_token == token)
        )
        if existing is None:
            return token
    raise HTTPException(status_code=500, detail="Share token generation failed")


def _publication_summary(db: Session, project: StudioProject) -> dict:
    published_number = None
    if project.published_app_version_id is not None:
        published = db.get(StudioAppVersion, project.published_app_version_id)
        published_number = published.version_number if published else None
    current_number = None
    if project.current_app_version_id is not None:
        current = db.get(StudioAppVersion, project.current_app_version_id)
        current_number = current.version_number if current else None
    return {
        "published": project.published_app_version_id is not None,
        "share_token": project.app_share_token if project.published_app_version_id else None,
        "published_version_id": project.published_app_version_id,
        "published_version_number": published_number,
        "current_version_id": project.current_app_version_id,
        "current_version_number": current_number,
        "is_current_published": (
            project.published_app_version_id is not None
            and project.published_app_version_id == project.current_app_version_id
        ),
    }


def get_app_publication(db: Session, project: StudioProject) -> dict:
    return _publication_summary(db, project)


def publish_app_version(
    db: Session, project: StudioProject, version_id: int | None = None
) -> dict:
    """Publish one successfully built version (default: current). Owner-only
    is enforced by the router's project loading; version scope is enforced
    here via get_app_version (404 cross-project)."""
    target_id = version_id if version_id is not None else project.current_app_version_id
    if target_id is None:
        raise HTTPException(status_code=409, detail="No built version to publish yet")
    version = get_app_version(db, project, target_id)
    if version.build_status != "succeeded" or not version.artifact_key:
        raise HTTPException(
            status_code=409, detail="Only a successfully built version can be published"
        )
    if not project.app_share_token:
        project.app_share_token = _new_app_share_token(db)
    project.published_app_version_id = version.id
    db.commit()
    db.refresh(project)
    summary = _publication_summary(db, project)
    summary["url"] = f"/api/v1/studio/public/apps/{project.app_share_token}"
    return summary


def unpublish_app(db: Session, project: StudioProject) -> dict:
    """Revoke public access immediately (pointer + token cleared together)."""
    project.published_app_version_id = None
    project.app_share_token = None
    db.commit()
    db.refresh(project)
    return _publication_summary(db, project)


def read_published_preview_file(
    db: Session, share_token: str, path: str
) -> tuple[bytes, str]:
    """Unauthenticated learner read: only the exact published version of the
    project owning this share token. Unknown/revoked references fail closed."""
    if not share_token:
        raise HTTPException(status_code=404, detail="Published application not found")
    project = db.scalar(
        select(StudioProject).where(StudioProject.app_share_token == share_token)
    )
    if project is None or project.published_app_version_id is None:
        raise HTTPException(status_code=404, detail="Published application not found")
    version = db.get(StudioAppVersion, project.published_app_version_id)
    if version is None or version.project_id != project.id:
        raise HTTPException(status_code=404, detail="Published application not found")
    prefix = f"/api/v1/studio/public/apps/{share_token}"
    return _serve_version_file(db, version, path, prefix, f"s={share_token}")


# --- Learner attempt reporting for published apps (Phase T2-B1) ------------------
# Contract: an authenticated learner obtains a short-lived capability scoped
# to (learner, project, published version) through the authenticated flow,
# then submits a completed attempt. The capability is NOT a credential
# substitute: submission still requires the learner's normal access token,
# and the generated app itself receives neither (CSP connect-src 'none'
# keeps generated code off internal APIs entirely; a trusted parent bridges
# completion reports when a learner UI embeds the app).
# Scores are client-reported and recorded as unverified — never fed into
# server-graded mastery (see StudioAppAttempt).

ATTEMPT_TOKEN_TTL_SECONDS = 900
_ATTEMPT_PAYLOAD_MAX_BYTES = 4096


def _attempt_capability(learner_id: int, project_id: int, version_id: int, exp: int) -> str:
    import hashlib
    import hmac

    msg = f"studio-attempt-v1|{learner_id}|{project_id}|{version_id}|{exp}".encode()
    return hmac.new(settings.secret_key.encode(), msg, hashlib.sha256).hexdigest()


def mint_attempt_token(db: Session, project_id: int, learner: User, ttl: int = ATTEMPT_TOKEN_TTL_SECONDS) -> dict:
    """Issue a scoped attempt capability for a currently published version.
    Any authenticated learner may mint for a *published* project; unpublished
    projects fail closed with the same 404 as unknown share references."""
    import time

    project = db.get(StudioProject, project_id)
    if project is None or project.published_app_version_id is None:
        raise HTTPException(status_code=404, detail="Published application not found")
    version_id = project.published_app_version_id
    exp = int(time.time()) + int(ttl)
    capability = _attempt_capability(learner.id, project.id, version_id, exp)
    return {
        "attempt_token": f"{version_id}.{exp}.{capability}",
        "project_id": project.id,
        "version_id": version_id,
        "expires_at": exp,
    }


def _attempt_summary(attempt: StudioAppAttempt, deduplicated: bool = False) -> dict:
    return {
        "attempt_id": attempt.id,
        "status": attempt.status,
        "verification": attempt.verification,
        "project_id": attempt.project_id,
        "version_id": attempt.app_version_id,
        "learner_id": attempt.learner_id,
        "client_score": attempt.client_score,
        "client_max_score": attempt.client_max_score,
        "completed": attempt.completed,
        "deduplicated": deduplicated,
        "created_at": attempt.created_at.isoformat() if attempt.created_at else None,
    }


def _resolve_attempt_scope(
    db: Session, share_token: str, learner: User, capability: str
) -> tuple[StudioProject, int]:
    """Shared T2-B1/B2 gate: published project + valid scoped capability.

    Returns (project, capability_version_id). Rejection taxonomy:
    unknown/unpublished share → 404; missing/invalid/expired capability or
    learner mismatch → 403; capability minted for a superseded published
    version → 409.
    """
    import hmac
    import time

    project = db.scalar(
        select(StudioProject).where(StudioProject.app_share_token == share_token)
    ) if share_token else None
    if project is None or project.published_app_version_id is None:
        raise HTTPException(status_code=404, detail="Published application not found")

    # Capability: "{version_id}.{exp}.{hmac}" bound to this learner+project.
    parts = (capability or "").split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=403, detail="Attempt capability invalid")
    try:
        cap_version_id, cap_exp = int(parts[0]), int(parts[1])
    except ValueError:
        raise HTTPException(status_code=403, detail="Attempt capability invalid") from None
    expected = _attempt_capability(learner.id, project.id, cap_version_id, cap_exp)
    if cap_exp < int(time.time()) or not hmac.compare_digest(expected, parts[2]):
        raise HTTPException(status_code=403, detail="Attempt capability invalid or expired")
    if cap_version_id != project.published_app_version_id:
        raise HTTPException(
            status_code=409, detail="Published version changed since this attempt began"
        )
    return project, cap_version_id


def submit_app_attempt(
    db: Session, share_token: str, learner: User, capability: str, payload: dict
) -> dict:
    """Validate and persist one unverified learner attempt (idempotent)."""
    project, _cap_version_id = _resolve_attempt_scope(db, share_token, learner, capability)

    # Payload bounds (schema also enforces; re-checked for direct callers).
    idempotency_key = str(payload.get("idempotency_key") or "")
    completed = payload.get("completed")
    client_score = payload.get("client_score")
    client_max = payload.get("client_max_score")
    extra_payload = payload.get("payload")
    payload_json = json.dumps(extra_payload) if extra_payload is not None else None
    if (
        not (8 <= len(idempotency_key) <= 128)
        or completed is not True
        or not isinstance(client_score, int) or isinstance(client_score, bool)
        or not (0 <= client_score <= 100000)
        or (client_max is not None and (
            not isinstance(client_max, int) or isinstance(client_max, bool)
            or not (0 <= client_max <= 100000) or client_score > client_max
        ))
        or (payload_json is not None and len(payload_json.encode()) > _ATTEMPT_PAYLOAD_MAX_BYTES)
    ):
        raise HTTPException(status_code=422, detail="Attempt payload invalid")

    existing = db.scalar(
        select(StudioAppAttempt).where(
            StudioAppAttempt.learner_id == learner.id,
            StudioAppAttempt.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return _attempt_summary(existing, deduplicated=True)

    attempt = StudioAppAttempt(
        learner_id=learner.id,
        project_id=project.id,
        app_version_id=project.published_app_version_id,
        status="submitted_unverified",
        verification="client_reported_unverified",
        client_score=client_score,
        client_max_score=client_max,
        completed=True,
        payload_json=payload_json,
        idempotency_key=idempotency_key,
    )
    db.add(attempt)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raced = db.scalar(
            select(StudioAppAttempt).where(
                StudioAppAttempt.learner_id == learner.id,
                StudioAppAttempt.idempotency_key == idempotency_key,
            )
        )
        if raced is not None:
            return _attempt_summary(raced, deduplicated=True)
        raise
    db.refresh(attempt)
    return _attempt_summary(attempt)


# --- Server-side grading for published apps (Phase T2-B2) -------------------------
# A grading manifest (GameV2 artifact incl. evaluation answer keys) is
# registered server-only against one immutable app version. Learners submit
# answers (never scores); the server grades with the existing GameV2
# evaluators, persists one server_graded attempt, and records per-round
# outcomes through progress_service.record_attempt inside ONE transaction
# (commit=False), so attempt + mastery updates commit or roll back together.


def _canonical_manifest(manifest: dict) -> tuple[str, str]:
    import hashlib

    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
    return canonical, hashlib.sha256(canonical.encode()).hexdigest()


def register_grading_manifest(
    db: Session, project: StudioProject, version_id: int, manifest: dict
) -> dict:
    """Owner-registered immutable grading manifest for one built version.

    Validates with the existing GameV2 parser; speaking-category manifests
    are rejected (no deterministic grader exists for speech). Re-registering
    the identical manifest is idempotent; a different one conflicts (409).
    """
    from app.services.game_artifact_service import parse_game_artifact

    version = get_app_version(db, project, version_id)  # 404 cross-project
    if version.build_status != "succeeded" or not version.artifact_key:
        raise HTTPException(
            status_code=409, detail="Only a successfully built version can be graded"
        )
    try:
        parsed = parse_game_artifact(manifest)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail=f"Invalid grading manifest: {str(exc)[:300]}"
        ) from exc
    if parsed.typed is not None and parsed.typed.category == "speaking":
        raise HTTPException(
            status_code=422,
            detail="Speaking activities cannot be server-graded deterministically",
        )
    if parsed.legacy is not None:
        for round_ in parsed.legacy.get("rounds") or []:
            if isinstance(round_, dict) and round_.get("mechanic") in ("speaking", "speech"):
                raise HTTPException(
                    status_code=422,
                    detail="Speaking activities cannot be server-graded deterministically",
                )
    canonical, digest = _canonical_manifest(manifest)
    if version.grading_manifest_hash:
        if version.grading_manifest_hash == digest:
            return {
                "version_id": version.id,
                "manifest_hash": digest,
                "already_registered": True,
            }
        raise HTTPException(
            status_code=409, detail="A different grading manifest is already registered"
        )
    version.grading_manifest_json = canonical
    version.grading_manifest_hash = digest
    db.commit()
    db.refresh(version)
    return {
        "version_id": version.id,
        "manifest_hash": digest,
        "already_registered": False,
    }


def _load_graded_rounds(version: StudioAppVersion):
    """Return (loaded_rounds, total_points, default_skill) for a version's
    manifest, verifying the pinned hash first (fail closed on mismatch)."""
    from app.services.game_artifact_service import parse_game_artifact
    from app.services.game_service import LoadedGameRound

    if not version.grading_manifest_json or not version.grading_manifest_hash:
        raise HTTPException(
            status_code=409, detail="This published version has no grading manifest"
        )
    canonical, digest = _canonical_manifest(json.loads(version.grading_manifest_json))
    if digest != version.grading_manifest_hash:
        raise HTTPException(
            status_code=409, detail="Grading manifest integrity check failed"
        )
    try:
        parsed = parse_game_artifact(json.loads(canonical))
    except ValueError as exc:
        raise HTTPException(
            status_code=409, detail="Grading manifest is invalid"
        ) from exc
    if parsed.typed is not None:
        typed = parsed.typed
        loaded = [
            LoadedGameRound(
                round_index=i,
                total_rounds=len(typed.rounds),
                typed_round=round_,
                game_type=typed.game_type,
            )
            for i, round_ in enumerate(typed.rounds)
        ]
        return loaded, sum(r.evaluation.points for r in typed.rounds), typed.skill
    legacy = parsed.legacy or {}
    rounds = legacy.get("rounds") or []
    loaded = [
        LoadedGameRound(round_index=i, total_rounds=len(rounds), legacy_round=r)
        for i, r in enumerate(rounds)
    ]
    return loaded, len(rounds), str(legacy.get("skill") or "game")


def _round_skill(loaded_round, default_skill: str) -> str:
    if loaded_round.legacy_round is not None:
        skill = loaded_round.legacy_round.get("skill")
        return str(skill) if skill else default_skill
    return default_skill


def _graded_summary(attempt: StudioAppAttempt, deduplicated: bool = False) -> dict:
    summary = _attempt_summary(attempt, deduplicated=deduplicated)
    summary["server_score"] = attempt.server_score
    summary["server_max_score"] = attempt.server_max_score
    try:
        summary["rounds"] = json.loads(attempt.round_results_json or "[]")
    except (TypeError, ValueError):
        summary["rounds"] = []
    return summary


def submit_graded_app_attempt(
    db: Session, share_token: str, learner: User, capability: str, payload: dict
) -> dict:
    """Grade learner answers server-side and persist atomically.

    The attempt row and every progress/mastery update commit together or
    not at all (progress_service.record_attempt(commit=False)); idempotent
    retries return the original record without duplicate progress writes.
    """
    from app.services import progress_service
    from app.services.game_service import evaluate_answer

    project, _cap_version_id = _resolve_attempt_scope(db, share_token, learner, capability)
    version = db.get(StudioAppVersion, project.published_app_version_id)
    loaded_rounds, max_score, default_skill = _load_graded_rounds(version)

    idempotency_key = str(payload.get("idempotency_key") or "")
    answers = payload.get("answers")
    if not (8 <= len(idempotency_key) <= 128) or not isinstance(answers, list) or not answers:
        raise HTTPException(status_code=422, detail="Attempt payload invalid")
    if len(json.dumps(answers).encode()) > 16384:
        raise HTTPException(status_code=422, detail="Attempt payload invalid")

    existing = db.scalar(
        select(StudioAppAttempt).where(
            StudioAppAttempt.learner_id == learner.id,
            StudioAppAttempt.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return _graded_summary(existing, deduplicated=True)

    total = len(loaded_rounds)
    by_index: dict[int, object] = {}
    for entry in answers:
        if not isinstance(entry, dict) or "round_index" not in entry or "answer" not in entry:
            raise HTTPException(status_code=422, detail="Attempt payload invalid")
        idx = entry["round_index"]
        if not isinstance(idx, int) or isinstance(idx, bool) or idx in by_index:
            raise HTTPException(status_code=422, detail="Attempt payload invalid")
        by_index[idx] = entry["answer"]
    if set(by_index) != set(range(total)):
        raise HTTPException(
            status_code=422, detail="Every round must be answered exactly once"
        )

    # Grade everything BEFORE any write.
    results = []
    server_score = 0
    for loaded in loaded_rounds:
        evaluation = evaluate_answer(loaded, by_index[loaded.round_index])
        server_score += evaluation.points_awarded
        results.append({
            "round_index": loaded.round_index,
            "correct": evaluation.is_correct,
            "points_awarded": evaluation.points_awarded,
        })

    attempt = StudioAppAttempt(
        learner_id=learner.id,
        project_id=project.id,
        app_version_id=version.id,
        status="submitted_verified",
        verification="server_graded",
        client_score=server_score,
        client_max_score=max_score,
        server_score=server_score,
        server_max_score=max_score,
        completed=True,
        payload_json=json.dumps({"answers": answers}),
        round_results_json=json.dumps(results),
        idempotency_key=idempotency_key,
    )
    db.add(attempt)
    try:
        db.flush()
        for loaded, result in zip(loaded_rounds, results):
            answer = by_index[loaded.round_index]
            given = answer if isinstance(answer, str) else json.dumps(answer)
            progress_service.record_attempt(
                db,
                learner_id=learner.id,
                is_correct=result["correct"],
                skill=_round_skill(loaded, default_skill),
                given_answer=given[:500],
                session_id=f"app-attempt:{attempt.id}",
                commit=False,
            )
        db.commit()
    except Exception:
        db.rollback()
        raced = db.scalar(
            select(StudioAppAttempt).where(
                StudioAppAttempt.learner_id == learner.id,
                StudioAppAttempt.idempotency_key == idempotency_key,
            )
        )
        if raced is not None and raced.verification == "server_graded":
            return _graded_summary(raced, deduplicated=True)
        raise
    db.refresh(attempt)
    return _graded_summary(attempt)

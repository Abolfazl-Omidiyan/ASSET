"""Background jobs for the teacher content pipeline (Agent Studio).

The Planner → Generator → Verifier pipeline is 2-4 buffered LLM calls; serving
it as a single JSON POST left the connection byte-silent for 1-8 minutes, long
enough for the tunnel to close it — figure 11: Agent Studio "does not respond
at all" (85% spinner forever). Jobs run in a daemon thread (the same shape as
``evals_service`` batches); the client polls a tiny status endpoint, which also
drives real stage progress instead of the old fake 65% bar.
"""

from __future__ import annotations

import itertools
import threading
import uuid
from typing import Any, Callable

from app.agents import moderation, orchestrator
from app.db.session import SessionLocal
from app.services import content_service, observability

_JOBS: dict[str, dict[str, Any]] = {}
# Reentrant: status reads nest a snapshot copy inside the lock.
_LOCK = threading.RLock()
_JOB_SEQ = itertools.count(1)  # reservation order, for traces

# Pipeline stage → what the teacher sees while it runs.
_STAGE_LABELS = {
    "started": "Waking the pipeline…",
    "plan": "Planning the module outline…",
    "generate": "Drafting the body and questions…",
    "regenerate": "Reworking the draft (verifier asked for changes)…",
    "verify": "Checking quality and level fit…",
    "moderation": "Screening content before review…",
    "persist": "Saving your draft…",
}

# Progress checkpoints (percent).
_STAGE_PROGRESS = {
    "started": 5,
    "plan": 35,
    "generate": 70,
    "regenerate": 70,
    "verify": 90,
    "moderation": 94,
    "persist": 97,
}


def _snapshot(job: dict[str, Any]) -> dict[str, Any]:
    """A poller-safe copy (module row is serialized by the route, lazily)."""
    with _LOCK:
        return {
            "job_id": job["job_id"],
            "status": job["status"],
            "progress": job["progress"],
            "stage": job["stage"],
            "module_id": job["module_id"],
            "error": job["error"],
            "steps": list(job["steps"]),
        }


def start_job(*, teacher_id: int, prompt: str, level: str, module_type: str, length: str | None = None, subject: str | None = None) -> dict[str, Any]:
    """Create the job and run the pipeline in a daemon thread."""
    job_id = f"cgj_{uuid.uuid4().hex[:20]}"
    with _LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "teacher_id": teacher_id,
            "status": "running",
            "progress": _STAGE_PROGRESS["started"],
            "stage": "started",
            "module_id": None,
            "error": None,
            "steps": [],
            "seq": next(_JOB_SEQ),
        }
    thread = threading.Thread(
        target=_run_job,
        args=(job_id, teacher_id, prompt, level, module_type, length, subject),
        name=f"content-job-{job_id}",
        daemon=True,
    )
    thread.start()
    return _snapshot(_JOBS[job_id])


def job_status(job_id: str, teacher_id: int) -> dict[str, Any] | None:
    """Status for the owner only; unknown id or another teacher's id → None."""
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None or job["teacher_id"] != teacher_id:
            return None
        return _snapshot(job)


def _advance(job_id: str, stage: str) -> Callable[[], None]:
    """Token so the pipeline's callback can move the visible stage forward."""

    def touch(step_info: dict[str, Any] | None = None) -> None:
        label = _STAGE_LABELS.get(stage, "Working…")
        progress = _STAGE_PROGRESS.get(stage)
        with _LOCK:
            job = _JOBS.get(job_id)
            if job is None:
                return
            job["stage"] = stage
            if progress is not None:
                job["progress"] = max(job["progress"], progress)
            if step_info is not None:
                job["steps"].append(step_info)

    return touch


def _run_job(job_id: str, teacher_id: int, prompt: str, level: str, module_type: str, length: str | None = None, subject: str | None = None) -> None:
    """The pipeline itself. Owns its DB session (the HTTP one is long gone)."""
    from app.schemas.agent import GenerateRequest  # local import: schema ↔ service is a cycle

    with SessionLocal() as db:
        try:
            if module_type == "listening":
                from app.services import listening_service

                track, agent_payload = listening_service.teacher_module(
                    db, level=level, prompt=prompt, length=length, subject=subject
                )
                _advance(job_id, "moderation")()
                verdict = moderation.check_agent_payload(agent_payload)
                if verdict.flagged:
                    raise ValueError(f"Moderation rejected the track: {verdict.reason}")
                _advance(job_id, "persist")()
                module = content_service.create_module(
                    db,
                    teacher_id=teacher_id,
                    prompt=f"listening:{track.key} · {prompt}",
                    module_type="listening",
                    level=level,
                    payload=agent_payload,
                    confidence=0.99,
                    status="pending",
                    verification=listening_service.teacher_verification(track),
                )

            elif module_type == "video":
                from app.services import video_service

                track, agent_payload = video_service.teacher_module(
                    db, level=level, prompt=prompt, length=length, subject=subject
                )
                _advance(job_id, "moderation")()
                verdict = moderation.check_agent_payload(agent_payload)
                if verdict.flagged:
                    raise ValueError(f"Moderation rejected the track: {verdict.reason}")
                _advance(job_id, "persist")()
                module = content_service.create_module(
                    db,
                    teacher_id=teacher_id,
                    prompt=f"video:{track.key} - {prompt}",
                    module_type="video",
                    level=level,
                    payload=agent_payload,
                    confidence=0.99,
                    status="pending",
                    verification=video_service.teacher_verification(track),
                )
            else:
                step_cb = observability.step_recorder(db, user_id=teacher_id, flow="content")

                def on_step(step_info: dict[str, Any]) -> None:
                    # Planner/Generator/Verifier each raise the bar when they finish.
                    stage = {
                        "plan": "generate",
                        "generate": "verify",
                        "regenerate": "verify",
                        "verify": "verify",
                    }.get(str(step_info.get("step")), "started")
                    _advance(job_id, stage)(step_info)
                    step_cb(step_info)

                _advance(job_id, "plan")()
                outcome = orchestrator.build_module(
                    prompt=prompt,
                    level=level,
                    module_type=module_type,
                    on_step=on_step,
                )

                _advance(job_id, "moderation")()
                content_verdict = moderation.check_agent_payload(outcome.payload)
                if content_verdict.flagged:
                    raise ValueError(
                        f"Generated content was rejected by moderation: {content_verdict.reason}"
                    )
                # Explicitly reject silent zero-question results for quiz/game types.
                if module_type in ("quiz", "game", "flashcards") and not outcome.payload.questions:
                    raise ValueError("Generated content contained no questions; treating as failure.")

                _advance(job_id, "persist")()
                module = content_service.create_module(
                    db,
                    teacher_id=teacher_id,
                    prompt=prompt,
                    module_type=module_type,
                    level=level,
                    payload=outcome.payload,
                    confidence=outcome.confidence,
                    status="pending",
                    verification={
                        "status": outcome.status,
                        "score": outcome.verification.score,
                        "issues": outcome.issues,
                        "plan": outcome.plan.model_dump(),
                    },
                )

            db.commit()
            with _LOCK:
                job = _JOBS.get(job_id)
                if job is not None:
                    job["module_id"] = module.id
                    job["progress"] = 100
                    job["stage"] = "done"
                    job["status"] = "done"
        except Exception as exc:  # noqa: BLE001 - any failure must reach the poller
            db.rollback()
            with _LOCK:
                job = _JOBS.get(job_id)
                if job is not None:
                    job["status"] = "error"
                    job["error"] = f"{type(exc).__name__}: {exc}"[:500]
                    job["stage"] = "error"

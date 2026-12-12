"""Background jobs for the teacher content pipeline (Agent Studio)."""
from __future__ import annotations
import itertools
import threading
import uuid
from typing import Any, Callable
from app.agents import moderation, orchestrator
from app.db.session import SessionLocal
from app.models.content_job import ContentJob
from app.services import content_service, observability

_JOBS: dict[str, dict[str, Any]] = {}
_LOCK = threading.RLock()
_JOB_SEQ = itertools.count(1)

_STAGE_LABELS = {
    "started": "Waking the pipeline…",
    "plan": "Planning the module outline…",
    "generate": "Drafting the body and questions…",
    "regenerate": "Reworking the draft (verifier asked for changes)…",
    "verify": "Checking quality and level fit…",
    "moderation": "Screening content before review…",
    "persist": "Saving your draft…",
}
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

def start_job(*, teacher_id: int, prompt: str, level: str, module_type: str, length: str | None = None, subject: str | None = None, game_type: str | None = None) -> dict[str, Any]:
    job_id = f"cgj_{uuid.uuid4().hex[:20]}"
    with SessionLocal() as db:
        db.add(ContentJob(id=job_id, teacher_id=teacher_id, prompt=prompt, level=level,
            module_type=module_type, length=length, subject=subject,
            status="running", progress=_STAGE_PROGRESS["started"], stage="started"))
        db.commit()
    with _LOCK:
        _JOBS[job_id] = {
            "job_id": job_id, "teacher_id": teacher_id, "status": "running",
            "progress": _STAGE_PROGRESS["started"], "stage": "started",
            "module_id": None, "error": None, "steps": [], "seq": next(_JOB_SEQ),
        }
    thread = threading.Thread(target=_run_job, args=(job_id, teacher_id, prompt, level, module_type, length, subject, game_type), name=f"content-job-{job_id}", daemon=True)
    thread.start()
    return _snapshot(_JOBS[job_id])

def job_status(job_id: str, teacher_id: int) -> dict[str, Any] | None:
    with SessionLocal() as db:
        cj = db.get(ContentJob, job_id)
        if cj is None or cj.teacher_id != teacher_id:
            return None
        snap = {"job_id": cj.id, "status": cj.status, "progress": cj.progress, "stage": cj.stage,
                "module_id": cj.module_id, "error": cj.error, "steps": []}
    with _LOCK:
        cached = _JOBS.get(job_id)
        if cached is not None:
            snap["steps"] = list(cached.get("steps", []))
    return snap

def _advance(job_id: str, stage: str) -> Callable[[], None]:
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
        with SessionLocal() as db:
            cj = db.get(ContentJob, job_id)
            if cj is not None:
                cj.stage = stage
                if progress is not None and progress > cj.progress:
                    cj.progress = progress
                db.commit()
    return touch

def _run_job(job_id, teacher_id, prompt, level, module_type, length, subject, game_type=None):
    from app.schemas.agent import GenerateRequest
    with SessionLocal() as db:
        try:
            if module_type == "listening":
                from app.services import listening_service
                track, agent_payload = listening_service.teacher_module(db, level=level, prompt=prompt, length=length, subject=subject)
                _advance(job_id, "moderation")()
                verdict = moderation.check_agent_payload(agent_payload)
                if verdict.flagged:
                    raise ValueError(f"Moderation rejected the track: {verdict.reason}")
                _advance(job_id, "persist")()
                module = content_service.create_module(db, teacher_id=teacher_id, prompt=f"listening:{track.key} · {prompt}", module_type="listening", level=level, payload=agent_payload, confidence=0.99, status="pending", verification=listening_service.teacher_verification(track))
            elif module_type == "video":
                from app.services import video_service
                track, agent_payload = video_service.teacher_module(db, level=level, prompt=prompt, length=length, subject=subject)
                _advance(job_id, "moderation")()
                verdict = moderation.check_agent_payload(agent_payload)
                if verdict.flagged:
                    raise ValueError(f"Moderation rejected the track: {verdict.reason}")
                _advance(job_id, "persist")()
                module = content_service.create_module(db, teacher_id=teacher_id, prompt=f"video:{track.key} - {prompt}", module_type="video", level=level, payload=agent_payload, confidence=0.99, status="pending", verification=video_service.teacher_verification(track))
            else:
                step_cb = observability.step_recorder(db, user_id=teacher_id, flow="content")
                def on_step(step_info):
                    stage = {"plan": "generate", "generate": "verify", "regenerate": "verify", "verify": "verify"}.get(str(step_info.get("step")), "started")
                    _advance(job_id, stage)(step_info)
                    step_cb(step_info)
                _advance(job_id, "plan")()
                outcome = orchestrator.build_module(
                    prompt=prompt,
                    level=level,
                    module_type=module_type,
                    game_type=game_type,
                    on_step=on_step,
                )
                _advance(job_id, "moderation")()
                content_verdict = moderation.check_agent_payload(outcome.payload)
                if content_verdict.flagged:
                    raise ValueError(f"Generated content was rejected by moderation: {content_verdict.reason}")
                requires_module_questions = module_type in ("quiz", "flashcard")
                if module_type == "game":
                    from app.services.game_artifact_service import is_typed_game

                    # Typed games carry their own round payload and do not need
                    # the legacy ModuleQuestion side channel.
                    requires_module_questions = not is_typed_game(
                        outcome.payload.artifact
                    )
                if requires_module_questions and not outcome.payload.questions:
                    raise ValueError(
                        "The AI returned an empty draft. Please try again, or rephrase the prompt."
                    )
                _TYPE_MAP = {"mini_app": "mini_app", "flashcard": "flashcard", "game": "game", "quiz": "quiz"}
                expected_artifact = _TYPE_MAP.get(module_type)
                if expected_artifact is not None:
                    art = outcome.payload.artifact
                    if not isinstance(art, dict) or art.get("type") != expected_artifact:
                        raise ValueError(
                            "The AI returned an incomplete draft. Please try again."
                        )
                _advance(job_id, "persist")()
                module = content_service.create_module(db, teacher_id=teacher_id, prompt=prompt, module_type=module_type, level=level, payload=outcome.payload, confidence=outcome.confidence, status="pending", verification={"status": outcome.status, "score": outcome.verification.score, "issues": outcome.issues, "plan": outcome.plan.model_dump()}, artifact=outcome.payload.artifact)
            db.commit()
            with SessionLocal() as sdb:
                cj = sdb.get(ContentJob, job_id)
                if cj is not None:
                    cj.module_id = module.id
                    cj.progress = 100
                    cj.stage = "done"
                    cj.status = "done"
                    sdb.commit()
            with _LOCK:
                job = _JOBS.get(job_id)
                if job is not None:
                    job["module_id"] = module.id
                    job["progress"] = 100
                    job["stage"] = "done"
                    job["status"] = "done"
        except Exception as exc:
            db.rollback()
            message = (
                str(exc)
                if isinstance(exc, ValueError)
                else f"{type(exc).__name__}: {exc}"
            )[:500]
            with SessionLocal() as sdb:
                cj = sdb.get(ContentJob, job_id)
                if cj is not None:
                    cj.status = "error"
                    cj.error = message
                    cj.stage = "error"
                    sdb.commit()
            with _LOCK:
                job = _JOBS.get(job_id)
                if job is not None:
                    job["status"] = "error"
                    job["error"] = message
                    job["stage"] = "error"
""
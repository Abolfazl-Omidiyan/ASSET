from __future__ import annotations
import json
from sqlalchemy.orm import Session
from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.models.assessment_attempt import AssessmentAttempt

def _questions(artifact: dict) -> list[dict]:
    atype = artifact.get("type")
    if atype == "quiz":
        return list(artifact.get("questions") or [])
    if atype == "exam":
        qs = []
        for s in artifact.get("sections") or []:
            qs.extend(s.get("questions") or [])
        return qs
    return []

def start_attempt(db: Session, token: str, learner_id: int) -> AssessmentAttempt:
    module = db.query(ContentModule).filter(ContentModule.share_token == token).first()
    if module is None or module.status != "published" or not module.published_version_id:
        raise ValueError("Activity not available")
    v = db.get(ContentModuleVersion, module.published_version_id)
    if v is None or v.module_id != module.id:
        raise ValueError("Invalid published version")
    artifact = json.loads(v.artifact_json) if v.artifact_json else {}
    if artifact.get("type") not in ("quiz", "exam"):
        raise ValueError("Unsupported assessment type")
    attempt = AssessmentAttempt(learner_id=learner_id, module_id=module.id, published_version_id=module.published_version_id, status="started")
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return attempt

def submit_attempt(db: Session, attempt_id: int, learner_id: int, answers: list[dict]) -> AssessmentAttempt:
    attempt = db.get(AssessmentAttempt, attempt_id)
    if attempt is None or attempt.learner_id != learner_id:
        raise ValueError("Attempt not found")
    if attempt.status != "started":
        # idempotent: return existing
        return attempt
    v = db.get(ContentModuleVersion, attempt.published_version_id)
    artifact = json.loads(v.artifact_json) if v.artifact_json else {}
    qs = _questions(artifact)
    qmap = {str(q.get("id")): q for q in qs}
    results = []
    correct_count = 0
    total = 0
    for a in answers:
        qid = str(a.get("question_id"))
        q = qmap.get(qid)
        if q is None:
            raise ValueError(f"Unknown question {qid}")
        total += 1
        given = str(a.get("answer", "")).strip().lower()
        expected = str(q.get("answer", "")).strip().lower()
        is_correct = given == expected and expected != ""
        if is_correct:
            correct_count += 1
        results.append({"question_id": qid, "given": a.get("answer"), "correct": is_correct})
    score = (correct_count / total) if total else 0.0
    attempt.answers_json = json.dumps(answers)
    attempt.result_json = json.dumps({"score": score, "correct": correct_count, "total": total, "results": results})
    attempt.score = score
    attempt.status = "graded"
    from datetime import datetime, timezone
    attempt.submitted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(attempt)
    return attempt

def get_attempt(db: Session, attempt_id: int, learner_id: int) -> AssessmentAttempt:
    attempt = db.get(AssessmentAttempt, attempt_id)
    if attempt is None or attempt.learner_id != learner_id:
        raise ValueError("Attempt not found")
    return attempt
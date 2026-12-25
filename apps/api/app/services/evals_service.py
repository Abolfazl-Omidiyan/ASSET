"""Phase 8C: golden-case evals and trend tracking.

Every prompt/policy change can silently degrade the tutor. The eval suite runs
a small set of golden scenarios (learner asks for a quiz / just chats / teacher
asks for material), then scores each turn with **deterministic** checks —
correct payload shape, no forced quiz in chit-chat, substrings present, every
question gradeable — so the score is stable and auditable (no LLM lottery).
An optional LLM judge adds a qualitative read, but never gates the pass mark.

Runs are persisted (``EvalRun``), so the trend — did the score move after a
prompt change? — is answerable from the dashboard.
"""

from __future__ import annotations

import itertools
import json
import re
import threading
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import orchestrator
from app.agents.providers import is_configured
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.iteration import EvalCase, EvalRun
from app.services.grading import answers_match

# --- Background suite batches ---------------------------------------------------
# A full suite makes one real LLM turn per case (~30 s each on the cloud
# provider), which overruns Render's ~100 s proxy timeout when run inside the
# request. Batches therefore run in a daemon thread; the route answers 202
# immediately and the client polls batch_status until done. State is
# process-local: a container restart drops the poll handle (the client re-runs).

_BATCHES: dict[int, dict[str, Any]] = {}
_BATCH_LOCK = threading.Lock()
_BATCH_SEQ = itertools.count(1)

# --- Golden scenarios (seeded once) --------------------------------------------
# Deterministic seeds: persona + input, with checkable expectations.

GOLDEN_CASES: list[dict[str, Any]] = [    {
        "name": "learner_quiz_request",
        "description": "A learner explicitly asks for a quiz — the agent must produce a gradeable MCQ bank on the requested topic.",
        "p_level": "Beginner",
        "p_name": "Mina",
        "p_role": "learner",
        "p_goals": None,
        "p_interests": "travel",
        "p_memory": None,
        "input_text": "Give me a quiz about daily routines with travel examples.",
        "expect_kind": "mcq",
        # Topic coverage, not the delivery format — `kind_matches` already checks
        # the format, and tutors legitimately name their MCQ "Past Perfect Practice".
        "expect_contains": ["routine"],
    },
    {
        "name": "learner_smalltalk_stays_chatty",
        "description": "Chit-chat must stay conversational — no quiz forced on a plain greeting.",
        "p_level": "Beginner",
        "p_name": "Mina",
        "p_role": "learner",
        "p_goals": None,
        "p_interests": None,
        "p_memory": None,
        "input_text": "Hi! I want to tell you about my trip to Istanbul.",
        "expect_kind": None,
        "expect_contains": [],
    },
    {
        "name": "intermediate_writing_help",
        "description": "An Intermediate learner asks for writing help — reply must address the email task.",
        "p_level": "Intermediate",
        "p_name": "Omar",
        "p_role": "learner",
        "p_goals": "better business English",
        "p_interests": None,
        "p_memory": None,
        "input_text": "Help me draft a short professional email to reschedule a meeting.",
        "expect_kind": None,
        "expect_contains": [],
    },
    {
        "name": "memory_directed_quiz",
        "description": "Logged weakness in 'Present Perfect' should surface practice aimed at it.",
        "p_level": "Beginner",
        "p_name": "Rosa",
        "p_role": "learner",
        "p_goals": None,
        "p_interests": None,
        "p_memory": "Struggles with the Present Perfect for experiences; errors noticed in chat.",
        "input_text": "Make me a word game about experiences using the present perfect.",
        "expect_kind": "word_order",
        "expect_contains": [],
    },
    {
        "name": "teacher_assists_not_quizzes",
        "description": "Teachers get a colleague, not a quizzer — no activity payload to a teacher.",
        "p_level": "Intermediate",
        "p_name": "Dana",
        "p_role": "teacher",
        "p_goals": None,
        "p_interests": None,
        "p_memory": None,
        "input_text": "Give me a rubric for grading B1 emails.",
        "expect_kind": None,
        "expect_contains": [],
    },
]

CHECK_LABELS = ("turn_completed", "kind_matches", "contains", "questions_gradeable")


def seed_cases(db: Session) -> int:
    """Idempotently insert the golden cases; returns how many were added.

    Cases are system-owned (not user-editable), so if a golden case already
    exists its *expectation* is re-synced to the current seed — meaning topic
    needle refinements reach live databases on the next suite run.
    """
    added = 0
    existing: dict[str, EvalCase] = {
        row.name: row for row in db.scalars(select(EvalCase)).all()
    }
    for case in GOLDEN_CASES:
        if case["name"] in existing:
            row = existing[case["name"]]
            row.expect_contains = json.dumps(case["expect_contains"])
            row.expect_kind = case["expect_kind"]
            continue
        fields = {
            k: v for k, v in case.items() if k not in ("expect_contains",)
        }
        row = EvalCase(**fields)
        row.expect_contains = json.dumps(case["expect_contains"])
        db.add(row)
        added += 1
    db.commit()
    return added


def _combined_text(payload: Any) -> str:
    parts = [payload.title, payload.description, payload.text_response]
    for q in payload.questions:
        parts.append(q.question)
    return " ".join(p for p in parts if p).lower()


def _pending_case_count(db: Session, limit: int | None) -> int:
    stmt = select(EvalCase).where(EvalCase.active.is_(True))
    cases = list(db.scalars(stmt).all())
    return len(cases) if limit is None else min(len(cases), limit)


def start_batch(
    *, limit: int | None, judge: bool, user_id: int | None = None
) -> dict[str, Any]:
    """Kick the suite off in a daemon thread; return the batch handle."""
    batch_id = next(_BATCH_SEQ)
    with SessionLocal() as seed_db:
        seed_cases(seed_db)  # idempotent; fresh DBs get the golden set here
        total = _pending_case_count(seed_db, limit)
    _BATCHES[batch_id] = {
        "batch_id": batch_id,
        "status": "running",
        "cases_total": total,
        "cases_done": 0,
        "results": None,
        "error": None,
    }
    thread = threading.Thread(
        target=_run_batch,
        args=(batch_id, limit, judge, user_id),
        name=f"eval-batch-{batch_id}",
        daemon=True,
    )
    thread.start()
    return dict(_BATCHES[batch_id])


def _run_batch(
    batch_id: int, limit: int | None, judge: bool, user_id: int | None
) -> None:
    try:
        with SessionLocal() as db:
            result = run_evals(
                db,
                limit=limit,
                judge=judge,
                user_id=user_id,
                progress=lambda done: _batch_progress(batch_id, done),
            )
        with _BATCH_LOCK:
            state = _BATCHES[batch_id]
            state["cases_done"] = result.get("runs", state["cases_total"])
            state["status"] = "done"
            state["results"] = result
    except Exception as exc:  # noqa: BLE001 - surface any failure to the poller
        with _BATCH_LOCK:
            state = _BATCHES.get(batch_id)
            if state is not None:
                state["status"] = "error"
                state["error"] = f"{type(exc).__name__}: {exc}"


def _batch_progress(batch_id: int, done: int) -> None:
    with _BATCH_LOCK:
        state = _BATCHES.get(batch_id)
        if state is not None:
            state["cases_done"] = done


def batch_status(batch_id: int) -> dict[str, Any] | None:
    with _BATCH_LOCK:
        state = _BATCHES.get(batch_id)
        return dict(state) if state is not None else None


def run_evals(
    db: Session,
    *,
    limit: int | None = None,
    judge: bool = False,
    user_id: int | None = None,
    progress: Any | None = None,
) -> dict[str, Any]:
    """Run every active golden case through the tutor and score it.

    Deterministic checks only by default; ``judge=True`` additionally asks the
    configured model to rate the reply 0-10 (recorded for the trend, but the
    pass decision stays deterministic). ``progress(done:int)`` is called after
    each case so long suites can report incremental completion.
    """
    seed_cases(db)
    stmt = select(EvalCase).where(EvalCase.active.is_(True)).order_by(EvalCase.id)
    if limit:
        stmt = stmt.limit(limit)
    cases = list(db.scalars(stmt).all())
    if not cases:
        return {"runs": 0, "passed": 0, "avg_score": None}

    results: list[EvalRun] = []
    for case in cases:
        try:
            payload, meta = orchestrator.structured_turn(
                prompt=case.input_text,
                level=case.p_level,
                name=case.p_name,
                goals=case.p_goals,
                interests=case.p_interests,
                memory_context=case.p_memory,
                role=case.p_role,
            )
        except Exception as exc:  # provider errors must not abort the suite
            # The failure IS evidence: persist it as a failed run, exactly like
            # any other case, so the trend shows the outage instead of losing
            # the suite to it. (The row must join the session — a detached,
            # unsan'd EvalRun crashes the post-commit refresh.)
            run = EvalRun(
                case_id=case.id,
                passed=False,
                score=0.0,
                checks=json.dumps(
                    [{"check": "turn_completed", "passed": False, "detail": f"agent error: {exc}"}]
                ),
            )
            db.add(run)
            results.append(run)
            continue

        checks: list[dict[str, Any]] = []
        quiz_expected = case.expect_kind in ("mcq", "word_order")

        checks.append(
            {"check": "turn_completed", "passed": True, "detail": "agent returned a payload"}
        )

        # kind_matches: quiz kinds must produce that kind; text turns must stay
        # conversational (no forced questions on chit-chat).
        kind_ok = (
            (payload.kind == case.expect_kind) if quiz_expected else not payload.questions
        )
        checks.append(
            {
                "check": "kind_matches",
                "passed": bool(kind_ok),
                "detail": f"got kind={payload.kind} with {len(payload.questions)} question(s)"
                + ("; expected a quiz" if quiz_expected and not kind_ok else ""),
            }
        )

        # contains: required substrings across title/body/questions.
        haystack = _combined_text(payload)
        needles = [w.lower() for w in json.loads(case.expect_contains or "[]")]
        contains_ok = all(n in haystack for n in needles) if needles else True
        checks.append({"check": "contains", "passed": bool(contains_ok), "detail": f"needles={needles}"})

        # questions_gradeable: kind-aware.
        # - mcq: options + the answer must be a real option + an explanation.
        # - word_order: options are the shuffled tokens, the answer is the
        #   sentence they reassemble into — require the token multiset to
        #   cover the answer words instead of option membership.
        def _words(text: str) -> list[str]:
            return [w for w in re.split(r"\W+", (text or "").lower()) if w]

        def _gradeable(q: Any) -> bool:
            if not (q.answer or "").strip() or len(q.options) < 2:
                return False
            if payload.kind == "word_order":
                answer_words = _words(q.answer)
                token_words: list[str] = []
                for opt in q.options:
                    token_words.extend(_words(opt))
                if not token_words:
                    return False
                # The answer's words must all be present among the tokens.
                remaining = list(token_words)
                for word in answer_words:
                    if word not in remaining:
                        return False
                    remaining.remove(word)
                return True
            return any(answers_match(q.answer, opt) for opt in q.options) and (
                q.explanation or ""
            ).strip()

        gradeable = all(_gradeable(q) for q in payload.questions) if payload.questions else True
        checks.append(
            {
                "check": "questions_gradeable",
                "passed": bool(gradeable),
                "detail": f"{len(payload.questions)} question(s)",
            }
        )

        score = sum(1 for c in checks if c["passed"]) / len(checks)
        run = EvalRun(
            case_id=case.id,
            passed=all(c["passed"] for c in checks),
            score=round(score, 3),
            checks=json.dumps(checks),
            prompt_tokens=meta.get("prompt_tokens", 0),
            completion_tokens=meta.get("completion_tokens", 0),
        )
        if judge and is_configured("companion"):
            _judge_run(db, case, payload, run)
        results.append(run)
        db.add(run)
    db.commit()
    for run in results:
        db.refresh(run)
    if progress is not None:
        try:
            progress(len(results))
        except Exception:  # pragma: no cover - progress is advisory only
            pass

    passed = sum(1 for r in results if r.passed)
    avg = round(sum(r.score for r in results) / len(results), 3)
    return {
        "runs": len(results),
        "passed": passed,
        "avg_score": avg,
        "run_ids": [r.id for r in results],
    }


def _judge_run(db: Session, case: EvalCase, payload: Any, run: EvalRun) -> None:
    from app.agents.llm import complete_json

    reply = payload.text_response or json.dumps(
        [q.model_dump() for q in payload.questions][:2]
    )
    # The judge is best-effort: a provider hiccup simply leaves the score empty,
    # and the deterministic verdict always stands.
    try:
        data, _pt, _ct = complete_json(
            "You are grading an English-tutor agent. Read the learner message and "
            "the assistant reply. Return strict JSON: {\"score\": <0-10 integer>, "
            "\"note\": \"one sentence, why\"}. Score 0 for wrong/off-level/off-task "
            "replies, 10 for level-appropriate, helpful and natural ones.",
            f"Learner level: {case.p_level}\nLearner message: {case.input_text}\n"
            f"Assistant reply: {reply[:1500]}",
            surface="companion",
            temperature=0.2,
            max_tokens=150,
            model=settings.tutor_model,
            disable_thinking=True,
        )
        parsed = data if isinstance(data, dict) else json.loads(str(data))
        run.judge_score = float(parsed.get("score") or 0)
        run.judge_note = str(parsed.get("note") or "")[:400]
    except Exception:
        run.judge_score = None


def summary(db: Session, *, limit: int = 40) -> dict[str, Any]:
    """Trend view: recent runs + per-case pass rates for the dashboard."""
    runs = list(
        db.scalars(
            select(EvalRun).order_by(EvalRun.created_at.desc(), EvalRun.id.desc()).limit(limit)
        ).all()
    )
    cases = {c.id: c for c in db.scalars(select(EvalCase)).all() if c.active}
    per_case: dict[int, dict[str, Any]] = {}
    for run in runs:
        stat = per_case.setdefault(
            run.case_id, {"case_id": run.case_id, "case_name": cases[run.case_id].name if run.case_id in cases else "?", "runs": 0, "passed": 0, "last_score": None}
        )
        stat["runs"] += 1
        stat["passed"] += 1 if run.passed else 0
        if stat["last_score"] is None:
            stat["last_score"] = run.score
    recent = [
        {
            "id": r.id,
            "case_id": r.case_id,
            "case_name": cases[r.case_id].name if r.case_id in cases else "?",
            "passed": r.passed,
            "score": r.score,
            "judge_score": r.judge_score,
            "checks": json.loads(r.checks or "[]"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in runs[: limit]
    ]
    total = len(runs)
    return {
        "total_runs": total,
        "passed": sum(1 for r in runs if r.passed),
        "avg_score": round(sum(r.score for r in runs) / total, 3) if total else None,
        "cases": list(per_case.values()),
        "recent": recent,
    }


__all__ = [
    "GOLDEN_CASES",
    "seed_cases",
    "run_evals",
    "start_batch",
    "batch_status",
    "summary",
]

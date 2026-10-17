"""Phase 8C reflection: mine production signals into improvement proposals.

The loop (run on demand from the improvements dashboard):

1. **Weak-skill policy (safe → auto-applies).** Skills whose learners average
   below 50/100 with at least ``WEAK_ATTEMPTS`` attempts get a small, clamped
   ``difficulty_bias`` bump; the resulting ``PolicyVersion`` is active
   immediately but every previous version stays revertible.
2. **Repeated error memory (safe → auto-applies).** Three or more ``error``
   memories in two weeks for one skill raise the same policy flag.
3. **Repeated 👎 (needs review).** Several thumbs-down on one skill or no
   skill at all mint a ``prompt_suggestion`` proposal — never auto-applied; a
   human writes the new template and applies it via the decide endpoint.

Every proposal carries its evidence so decisions stay auditable.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.iteration import ImprovementProposal
from app.models.progress import AgentMemory, SkillMastery
from app.services import feedback_service, iteration_service

WEAK_SCORE = 50  # average mastery below this counts as "needs focus"
WEAK_ATTEMPTS = 5  # minimum attempts before a skill signal is trusted
ERROR_MEMORIES_LIMIT = 3  # repeated-error threshold in the window
THUMBS_DOWN_LIMIT = 2  # repeated-dissatisfaction threshold in the window
WINDOW_DAYS = 14
OPEN_STATUSES = ("proposed", "applied_automatically")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _skill_stats(db: Session) -> dict[str, dict[str, float]]:
    """Aggregate SkillMastery per skill across all learners."""
    stats: dict[str, dict[str, float]] = defaultdict(lambda: {"attempts": 0, "score_x": 0.0})
    for row in db.scalars(select(SkillMastery)).all():
        s = stats[row.skill]
        s["attempts"] += row.attempts
        s["score_x"] += row.score * row.attempts
    out: dict[str, dict[str, float]] = {}
    for skill, s in stats.items():
        if s["attempts"] <= 0:
            continue
        out[skill] = {"attempts": s["attempts"], "avg_score": round(s["score_x"] / s["attempts"], 1)}
    return out


def _open_for(db: Session, *, kind: str, skill: str | None) -> bool:
    """True when a non-rejected proposal for this kind/skill already exists."""
    rows = db.scalars(
        select(ImprovementProposal).where(
            ImprovementProposal.status.in_(OPEN_STATUSES),
            ImprovementProposal.kind == kind,
        )
    ).all()
    for row in rows:
        payload = json.loads(row.payload or "{}")
        if payload.get("skill") == skill:
            return True
    return False


def _bias_for(avg_score: float) -> float:
    """Small clamped bump: the weaker the skill, the firmer the emphasis."""
    shortfall = max(0.0, WEAK_SCORE - avg_score)
    return round(min(iteration_service.MAX_BIAS, 0.15 + shortfall / 200.0), 2)


def reflect(db: Session, *, user_id: int | None = None) -> dict[str, Any]:
    """Mine signals → proposals; auto-apply the safe ones. Idempotent-ish."""
    created: list[ImprovementProposal] = []
    stats = _skill_stats(db)
    weak = {s: v for s, v in stats.items() if v["attempts"] >= WEAK_ATTEMPTS and v["avg_score"] < WEAK_SCORE}

    # 1. Weak skills → focus-weighted policy.
    for skill, info in sorted(weak.items()):
        if _open_for(db, kind="policy_focus", skill=skill):
            continue
        bias = _bias_for(info["avg_score"])
        proposal = ImprovementProposal(
            kind="policy_focus",
            rationale=(
                f"Learners average {info['avg_score']}/100 on '{skill}' across "
                f"{int(info['attempts'])} attempts — below the {WEAK_SCORE}/100 focus line."
            ),
            evidence=json.dumps(info),
            payload=json.dumps({"skill": skill, "bias": bias}),
            status="proposed",
        )
        db.add(proposal)
        db.flush()
        created.append(proposal)

    # 2. Repeated error memories → same focus policy (different evidence).
    since = _utcnow() - timedelta(days=WINDOW_DAYS)
    error_counts: dict[str, int] = defaultdict(int)
    for row in db.scalars(
        select(AgentMemory).where(
            AgentMemory.kind == "error", AgentMemory.created_at >= since, AgentMemory.skill.isnot(None)
        )
    ).all():
        error_counts[row.skill] += 1
    for skill, count in sorted(error_counts.items()):
        if count < ERROR_MEMORIES_LIMIT:
            continue
        if _open_for(db, kind="error_memory_focus", skill=skill):
            continue
        bias = _bias_for(min(stats.get(skill, {}).get("avg_score", 0), WEAK_SCORE))
        proposal = ImprovementProposal(
            kind="error_memory_focus",
            rationale=(
                f"{count} stored error memories for '{skill}' in the last "
                f"{WINDOW_DAYS} days — the tutor keeps hitting the same problem."
            ),
            evidence=json.dumps({"error_memories": count, "skill": skill}),
            payload=json.dumps({"skill": skill, "bias": bias}),
            status="proposed",
        )
        db.add(proposal)
        db.flush()
        created.append(proposal)

    # 3. Repeated 👎 → prompt suggestion (needs a human).
    downs = feedback_service.thumbs_down_since(db)
    if len(downs) >= THUMBS_DOWN_LIMIT and not _open_for(db, kind="prompt_suggestion", skill=None):
        excerpts = []
        skills = set()
        for row in downs[:10]:
            skills.add(row.skill or "")
            context = json.loads(row.context or "{}")
            excerpt = str(context.get("excerpt") or "")[:80]
            if excerpt:
                excerpts.append(excerpt)
        # A new prompt suggestion replaces any previous open one for the window.
        db.add(
            ImprovementProposal(
                kind="prompt_suggestion",
                rationale=(
                    f"{len(downs)} thumbs-down in the last {WINDOW_DAYS} days"
                    + (f" (skills: {', '.join(s for s in skills if s)})" if any(skills) else "")
                    + " — a prompt revision should be reviewed."
                ),
                evidence=json.dumps({"excerpts": excerpts, "count": len(downs)}),
                payload=json.dumps({"key": "tutor.rules", "skill": next((s for s in skills if s), None)}),
                status="proposed",
            )
        )

    db.commit()

    # Auto-apply the safe proposals (one merged policy per reflect call).
    policy_version_id: int | None = None
    applied_ids: list[int] = []
    safe = [
        p
        for p in db.scalars(
            select(ImprovementProposal).where(
                ImprovementProposal.status == "proposed",
                ImprovementProposal.kind.in_(("policy_focus", "error_memory_focus")),
            )
        ).all()
    ]
    if safe:
        merged_params: dict[str, Any] = dict(iteration_service.active_policy_params(db))
        bias_map: dict[str, float] = dict(merged_params.get("difficulty_bias") or {})
        adopted = []
        for proposal in safe:
            payload = json.loads(proposal.payload or "{}")
            skill = payload.get("skill")
            bias = float(payload.get("bias") or 0)
            if skill:
                bias_map[skill] = max(bias_map.get(skill, 0.0), bias)
                adopted.append(payload)
        if adopted:
            policy = iteration_service.upsert_policy(
                db,
                params={"difficulty_bias": bias_map},
                note=f"Reflected from {len(adopted)} mined proposal(s)",
                proposal_id=safe[0].id,
                user_id=user_id,
                activate=True,
            )
            policy_version_id = policy.id
            for proposal in safe:
                proposal.status = "applied_automatically"
                proposal.applied_policy_version_id = policy.id
            db.commit()
            applied_ids = [p.id for p in safe]

    return {
        "created": len(created),
        "applied_automatically": len(applied_ids),
        "policy_version_id": policy_version_id,
        "proposals": [
            {
                "id": p.id,
                "kind": p.kind,
                "status": p.status,
                "rationale": p.rationale,
            }
            for p in created
        ],
    }


def decide(
    db: Session,
    *,
    proposal_id: int,
    decision: str,
    user_id: int,
    template: str | None = None,
    notes: str | None = None,
) -> ImprovementProposal:
    """Human decision on a review-gated proposal (apply or reject)."""
    proposal = db.get(ImprovementProposal, proposal_id)
    if proposal is None:
        raise ValueError("Proposal not found")
    if proposal.status not in ("proposed",):
        raise ValueError(f"Proposal already {proposal.status}")

    if decision == "reject":
        proposal.status = "rejected"
        proposal.decided_by = user_id
        proposal.decided_at = _utcnow()
        db.commit()
        db.refresh(proposal)
        return proposal

    if decision != "apply":
        raise ValueError("decision must be 'apply' or 'reject'")

    if proposal.kind == "prompt_suggestion":
        if not template or not template.strip():
            raise ValueError("Applying a prompt suggestion requires a revised template")
        payload = json.loads(proposal.payload or "{}")
        key = payload.get("key") or "tutor.rules"
        version = iteration_service.create_version(
            db,
            key=key,
            template=template,
            notes=notes or f"Applied from proposal #{proposal.id}",
            activate=True,
            user_id=user_id,
        )
        proposal.applied_prompt_version_id = version.id
    elif proposal.kind in ("policy_focus", "error_memory_focus"):
        # Adopt the stored bias into a new policy version (still reversible).
        payload = json.loads(proposal.payload or "{}")
        params = dict(iteration_service.active_policy_params(db))
        bias_map = dict(params.get("difficulty_bias") or {})
        bias_map[payload["skill"]] = float(payload.get("bias") or 0)
        policy = iteration_service.upsert_policy(
            db,
            params={"difficulty_bias": bias_map},
            note=notes or f"Applied from proposal #{proposal.id}",
            proposal_id=proposal.id,
            user_id=user_id,
            activate=True,
        )
        proposal.applied_policy_version_id = policy.id
    else:
        raise ValueError(f"Unsupported proposal kind: {proposal.kind}")

    proposal.status = "applied"
    proposal.decided_by = user_id
    proposal.decided_at = _utcnow()
    db.commit()
    db.refresh(proposal)
    return proposal


def _proposal_out(row: ImprovementProposal) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "rationale": row.rationale,
        "evidence": json.loads(row.evidence or "null"),
        "payload": json.loads(row.payload or "null"),
        "applied_prompt_version_id": row.applied_prompt_version_id,
        "applied_policy_version_id": row.applied_policy_version_id,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def snapshot(db: Session) -> dict[str, Any]:
    """Everything the improvements dashboard needs in one call."""
    from app.services import evals_service

    proposals = list(
        db.scalars(
            select(ImprovementProposal).order_by(ImprovementProposal.id.desc()).limit(50)
        ).all()
    )
    return {
        "prompts": [
            {
                "id": row.id,
                "key": row.key,
                "version": row.version,
                "template": row.template,
                "notes": row.notes,
                "active": bool(row.active),
                "is_default": row.id is None,
            }
            for row in iteration_service.registry_overview(db)
        ],
        "policy": [
            {
                "id": row.id,
                "version": row.version,
                "params": json.loads(row.params or "{}"),
                "note": row.note,
                "active": bool(row.active),
            }
            for row in iteration_service.policy_history(db)
        ],
        "evals": evals_service.summary(db),
        "feedback": feedback_service.summary(db),
        "proposals": [_proposal_out(row) for row in proposals if row.status != "rejected"][:20]
        + [_proposal_out(row) for row in reversed(proposals) if row.status == "rejected"][:5],
    }


def list_proposals(db: Session) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(ImprovementProposal).order_by(ImprovementProposal.id.desc()).limit(50)
        ).all()
    )
    return [_proposal_out(row) for row in rows]


__all__ = ["reflect", "decide", "snapshot", "list_proposals"]

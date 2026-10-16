"""Agent memory: an append-only store the agent reads and writes (Phase 8).

Three responsibilities:

* **Capture** — :func:`add_memory` records an episode/fact/preference/error.
* **Retrieve** — :func:`retrieve` ranks a learner's memories by
  *recency × importance × relevance* so the tutor can be given a small, focused
  context block instead of its whole history.
* **Consolidate** — :func:`consolidate` collapses repeated mistakes into one
  semantic fact, so memory stays bounded as a learner keeps practising.

Everything here is deliberately deterministic (no LLM calls) so it is fast,
free and unit-testable. Ranking lives in pure helpers (:func:`_relevance`,
:func:`_recency`, :func:`score_memory`) so the policy can be tuned without
touching the database.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.progress import AgentMemory, SkillMastery

MEMORY_KINDS = ("episodic", "semantic", "preference", "error")

# A memory loses half its "freshness" weight every this many days.
RECENCY_HALF_LIFE_DAYS = 14.0
# Repeated mistakes for one skill become a single semantic fact at this count.
CONSOLIDATE_THRESHOLD = 3
# Deduping window: identical content within this many days is refreshed, not added.
DEDUPE_WINDOW_DAYS = 7

_WORD = re.compile(r"[a-z0-9']+")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; compare them safely against ``now``."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _tokens(text: str) -> set[str]:
    return {t for t in _WORD.findall((text or "").lower()) if len(t) > 2}


def _relevance(query: str | None, content: str) -> float:
    """Share of the query's content words that appear in the memory (0..1)."""
    if not query:
        return 1.0
    q, c = _tokens(query), _tokens(content)
    if not q or not c:
        return 0.0
    return len(q & c) / len(q)


def _recency(created_at: datetime, now: datetime) -> float:
    """Exponential decay: 1.0 today, 0.5 after one half-life."""
    age_days = max(0.0, (now - _as_aware(created_at)).total_seconds() / 86400.0)
    return 0.5 ** (age_days / RECENCY_HALF_LIFE_DAYS)


def score_memory(memory: AgentMemory, *, now: datetime, query: str | None = None) -> float:
    """Rank = (relevance, min 0.35) × importance weight × recency decay."""
    relevance = 0.35 + 0.65 * _relevance(query, memory.content)
    importance = 0.5 + 0.1 * max(1, min(5, memory.importance))
    return relevance * importance * _recency(memory.created_at, now)


# --- Capture -----------------------------------------------------------------


def add_memory(
    db: Session,
    *,
    learner_id: int,
    kind: str,
    content: str,
    skill: str | None = None,
    importance: int = 1,
    source_ref: str | None = None,
    tags: str | None = None,
    commit: bool = True,
) -> AgentMemory:
    """Record a memory, refreshing an identical recent one instead of duplicating."""
    content = (content or "").strip()
    if not content:
        raise ValueError("memory content must not be empty")
    if kind not in MEMORY_KINDS:
        raise ValueError(f"unknown memory kind: {kind!r}")

    now = _utcnow()
    cutoff = now - timedelta(days=DEDUPE_WINDOW_DAYS)
    existing = db.scalars(
        select(AgentMemory).where(
            AgentMemory.learner_id == learner_id,
            AgentMemory.kind == kind,
            AgentMemory.content == content,
        )
    ).all()
    for row in existing:
        if _as_aware(row.created_at) >= cutoff:
            row.importance = max(row.importance, importance)
            row.created_at = now  # refresh recency — this is still relevant today
            row.uses += 1
            if commit:
                db.commit()
                db.refresh(row)
            return row

    memory = AgentMemory(
        learner_id=learner_id,
        kind=kind,
        content=content,
        skill=skill,
        importance=max(1, min(5, importance)),
        source_ref=source_ref,
        tags=tags,
    )
    db.add(memory)
    if commit:
        db.commit()
        db.refresh(memory)
    else:
        db.flush()
    return memory


# --- Retrieve ----------------------------------------------------------------


def retrieve(
    db: Session,
    *,
    learner_id: int,
    query: str | None = None,
    kinds: tuple[str, ...] | None = None,
    limit: int = 5,
    touch: bool = True,
) -> list[AgentMemory]:
    """Top memories for a learner/prompt, best first. Bumps usage stats."""
    stmt = select(AgentMemory).where(AgentMemory.learner_id == learner_id)
    if kinds:
        stmt = stmt.where(AgentMemory.kind.in_(kinds))
    rows = list(db.scalars(stmt).all())
    if not rows:
        return []

    now = _utcnow()
    rows.sort(key=lambda m: score_memory(m, now=now, query=query), reverse=True)
    top = rows[: max(0, limit)]

    if touch and top:
        for memory in top:
            memory.uses += 1
            memory.last_used_at = now
        db.commit()
    return top


def due_skills(db: Session, *, learner_id: int, limit: int = 5) -> list[SkillMastery]:
    """Skills whose spaced-repetition interval has elapsed — review these today.

    Compared in Python (not SQL) so it is immune to how the dialect stores
    datetimes.
    """
    now = _utcnow()
    rows = db.scalars(
        select(SkillMastery).where(
            SkillMastery.learner_id == learner_id,
            SkillMastery.due_at.is_not(None),
        )
    ).all()
    due = [m for m in rows if _as_aware(m.due_at) <= now]
    due.sort(key=lambda m: _as_aware(m.due_at))
    return due[:limit]


def render_context(
    db: Session,
    *,
    learner_id: int,
    query: str | None = None,
    max_items: int = 4,
) -> str | None:
    """A compact, prompt-ready memory block (or ``None`` when we know nothing yet)."""
    parts: list[str] = []

    due = due_skills(db, learner_id=learner_id, limit=3)
    if due:
        labels = ", ".join(f"{m.skill} ({m.score}/100)" for m in due)
        parts.append(f"Due for review: {labels}")

    memories = retrieve(db, learner_id=learner_id, query=query, limit=max_items)
    for memory in memories:
        parts.append(memory.content)

    return " | ".join(parts) if parts else None


# --- Consolidate -------------------------------------------------------------


def consolidate(db: Session, *, learner_id: int) -> int:
    """Fold clusters of repeated errors into one semantic fact; returns clusters made."""
    errors = db.scalars(
        select(AgentMemory).where(
            AgentMemory.learner_id == learner_id,
            AgentMemory.kind == "error",
            AgentMemory.skill.is_not(None),
        )
    ).all()

    by_skill: dict[str, list[AgentMemory]] = {}
    for memory in errors:
        by_skill.setdefault(memory.skill or "", []).append(memory)

    made = 0
    for skill, items in by_skill.items():
        if len(items) < CONSOLIDATE_THRESHOLD:
            continue
        summary = f"Recurring difficulty with {skill} ({len(items)} recent mistakes)."
        add_memory(
            db,
            learner_id=learner_id,
            kind="semantic",
            content=summary,
            skill=skill,
            importance=4,
            tags="consolidated",
            commit=False,
        )
        for item in items:
            db.delete(item)
        made += 1

    if made:
        db.commit()
    return made

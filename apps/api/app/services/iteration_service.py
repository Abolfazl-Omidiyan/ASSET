"""Phase 8C: versioned prompts + policy parameters (the self-improvement loop).

Prompts used to be hardcoded strings inside :mod:`app.agents.orchestrator`;
they are now versioned data. The registry:

1. ships every template as an in-code default (bytewise identical to the
   previous hardcoded string, so behaviour is unchanged out of the box),
2. renders the *active* DB version when one exists — activation flips which
   rows the request path sees, and reverting is just re-activating v1,
3. refuses templates whose slots do not match what the code will inject, so an
   incompatible edit cannot ship silently.

Policy parameters work the same way: one active ``PolicyVersion`` row holds a
small JSON blob (today: per-skill ``difficulty_bias``) that the deterministic
directive builder folds into activity turns. Safe changes may be applied
automatically (by the 8C reflection miner); prompt rewrites stay review-gated.
"""

from __future__ import annotations

import json
import string
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.iteration import PolicyVersion, PromptVersion

PromptVars = dict[str, str]

# --- In-code defaults (v1, identical to the former hardcoded prompts) ----------

DEFAULT_TEMPLATES: dict[str, str] = {
    "tutor.persona": (
        "You are ASSET's AI Language Guide tutoring {name}.\n"
        "Learner level: {level} — {cefr}\n"
        "Speak like this: {voice}\n"
        "Pitch everything one small step above that level (i+1) so the "
        "conversation stretches the learner without losing them. If they write "
        "comfortably above their level, follow them up; if they struggle, drop "
        "back down immediately rather than repeating the same sentence.\n"
    ),
    "tutor.rules": (
        "\nHOW TO TUTOR — these rules outrank any background notes below:\n"
        "- Follow the learner's lead. If they want to talk about a story, a "
        "film, an idea, their work or their day, do exactly that — in English "
        "— and let the language work happen naturally inside the "
        "conversation.\n"
        "- Never steer the conversation back to word order, to a previous "
        "exercise, or to an earlier topic. Never ask whether they have 'a "
        "sentence to analyse'.\n"
        "- Never claim you can only produce word-order or grammar exercises. "
        "You can discuss literature, culture, science, business, or anything "
        "else the learner raises — at length if they want to.\n"
        "- Only offer or produce an exercise when the learner asks for one. If "
        "a requested activity is described below, that is them asking — follow "
        "it.\n"
        "- Answer the learner's actual message. Do not pad replies with "
        "unsolicited grammar tips or repeated example sentences.\n"
    ),
}

# Slots each key MUST support (the code supplies exactly these per request).
REQUIRED_SLOTS: dict[str, set[str]] = {
    "tutor.persona": {"name", "level", "cefr", "voice"},
    "tutor.rules": set(),
}

DEFAULT_POLICY: dict[str, Any] = {"difficulty_bias": {}}
MAX_BIAS = 0.5


def default_render(key: str, vars: PromptVars) -> str:
    """Render from the in-code defaults (no DB) — the zero-config fallback."""
    return DEFAULT_TEMPLATES.get(key, "").format(**vars)


def prompt_keys() -> list[str]:
    return list(DEFAULT_TEMPLATES)


def _template_slot_names(template: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(template) if f}


def render_prompt(db: Session, key: str, vars: PromptVars) -> str:
    """Render ``key`` for this request: active DB version, else code default.

    One tiny indexed SELECT per rendered prompt; malformed overrides fall back
    to the default rather than breaking a live request.
    """
    row = db.scalar(
        select(PromptVersion).where(PromptVersion.key == key, PromptVersion.active.is_(True))
    )
    if row is not None:
        try:
            return row.template.format(**vars)
        except Exception:
            pass  # a bad active row never gets to break a tutoring request
    return default_render(key, vars)


# --- Prompt version management -------------------------------------------------


def list_versions(db: Session, key: str | None = None) -> list[PromptVersion]:
    stmt = select(PromptVersion).order_by(PromptVersion.key, PromptVersion.version)
    if key:
        stmt = stmt.where(PromptVersion.key == key)
    return list(db.scalars(stmt).all())


def _defaults_snapshot() -> list[PromptVersion]:
    """Synthesised v1 rows for keys with no DB rows yet (never persisted)."""
    snapshot: list[PromptVersion] = []
    for key, template in DEFAULT_TEMPLATES.items():
        snapshot.append(
            PromptVersion(
                key=key,
                version=1,
                template=template,
                notes="In-code default (v1). Edit the default only in code.",
                active=True,
            )
        )
    return snapshot


def registry_overview(db: Session) -> list[PromptVersion]:
    """DB rows, plus an unsaved v1 stand-in for keys never versioned yet."""
    rows = list_versions(db)
    present = {r.key for r in rows}
    return rows + [row for row in _defaults_snapshot() if row.key not in present]


def next_version(db: Session, key: str) -> int:
    latest = db.scalar(
        select(PromptVersion.version)
        .where(PromptVersion.key == key)
        .order_by(PromptVersion.version.desc())
        .limit(1)
    )
    return (latest or 0) + 1


def create_version(
    db: Session,
    *,
    key: str,
    template: str,
    notes: str | None = None,
    activate: bool = True,
    user_id: int | None = None,
) -> PromptVersion:
    if key not in DEFAULT_TEMPLATES:
        raise HTTPException(status_code=400, detail=f"Unknown prompt key '{key}'")
    missing = REQUIRED_SLOTS[key] - _template_slot_names(template)
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Template is missing required slot(s): {', '.join(sorted(missing))}",
        )
    try:
        template.format(
            **{slot: f"<{slot}>" for slot in REQUIRED_SLOTS[key]}
        )  # smoke render to surface bad brace syntax immediately
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Template has invalid slot syntax: {exc}")

    version = PromptVersion(
        key=key,
        version=next_version(db, key),
        template=template,
        notes=notes,
        active=False,
        created_by=user_id,
    )
    db.add(version)
    db.flush()
    if activate:
        activate_version(db, key=key, version=version.version, user_id=user_id)
        db.refresh(version)
    db.commit()
    db.refresh(version)
    return version


def activate_version(db: Session, *, key: str, version: int, user_id: int | None = None) -> PromptVersion:
    row = db.scalar(
        select(PromptVersion).where(PromptVersion.key == key, PromptVersion.version == version)
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Prompt {key} v{version} not found")
    missing = REQUIRED_SLOTS[key] - _template_slot_names(row.template)
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"v{version} is missing required slot(s): {', '.join(sorted(missing))}",
        )
    for existing in db.scalars(select(PromptVersion).where(PromptVersion.key == key)).all():
        existing.active = existing.id == row.id
    db.commit()
    db.refresh(row)
    return row


# --- Policy parameters ---------------------------------------------------------


def _parse_params(raw: str | None) -> dict[str, Any]:
    try:
        params = json.loads(raw or "{}")
    except Exception:
        return dict(DEFAULT_POLICY)
    return params if isinstance(params, dict) else dict(DEFAULT_POLICY)


def active_policy(db: Session) -> PolicyVersion | None:
    return db.scalar(select(PolicyVersion).where(PolicyVersion.active.is_(True)))


def active_policy_params(db: Session) -> dict[str, Any]:
    """The effective parameters: active DB row overlaid on the defaults."""
    merged = json.loads(json.dumps(DEFAULT_POLICY))
    row = active_policy(db)
    if row is not None:
        merged.update(_parse_params(row.params))
    return merged


def upsert_policy(
    db: Session,
    *,
    params: dict[str, Any],
    note: str | None = None,
    proposal_id: int | None = None,
    user_id: int | None = None,
    activate: bool = True,
) -> PolicyVersion:
    """Store a new policy version (optionally activating it atomically)."""
    bias = params.get("difficulty_bias", {})
    if not isinstance(bias, dict):
        raise HTTPException(status_code=422, detail="difficulty_bias must be an object")
    clamped = {}
    for skill, value in bias.items():
        try:
            v = float(value)
        except (TypeError, ValueError):
            continue
        clamped[skill] = round(max(0.0, min(MAX_BIAS, v)), 2)
    clean = dict(params)
    clean["difficulty_bias"] = clamped

    previous = db.scalar(
        select(PolicyVersion.version)
        .order_by(PolicyVersion.version.desc())
        .limit(1)
    )
    row = PolicyVersion(
        version=(previous or 0) + 1,
        params=json.dumps(clean),
        note=note,
        proposal_id=proposal_id,
        created_by=user_id,
        active=False,
    )
    db.add(row)
    db.flush()
    if activate:
        for existing in db.scalars(
            select(PolicyVersion).order_by(PolicyVersion.id.desc()).limit(20)
        ).all():
            existing.active = existing.id == row.id
    db.commit()
    db.refresh(row)
    return row


def policy_directive(db: Session, *, skill: str | None, kind: str | None) -> str | None:
    """Fold the active policy into a directive line for structured turns."""
    if not skill:
        return None
    params = active_policy_params(db)
    bias = (params.get("difficulty_bias") or {}).get(skill)
    if not bias or float(bias) <= 0:
        return None
    row = active_policy(db)
    label = f"v{row.version}" if row else "v1"
    return (
        f"Policy {label} directive: centre this {kind or 'activity'} on the "
        f"'{skill}' skill ({float(bias):.0%} extra weight) — the improvement "
        "loop flagged it as the current bottleneck."
    )


def policy_history(db: Session, limit: int = 10) -> list[PolicyVersion]:
    return list(
        db.scalars(
            select(PolicyVersion).order_by(PolicyVersion.version.desc()).limit(limit)
        ).all()
    )


def activate_policy(db: Session, *, policy_id: int, user_id: int | None = None) -> PolicyVersion:
    row = db.get(PolicyVersion, policy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Policy version not found")
    for existing in db.scalars(select(PolicyVersion)).all():
        existing.active = existing.id == row.id
    db.commit()
    db.refresh(row)
    return row


__all__ = [
    "DEFAULT_TEMPLATES",
    "REQUIRED_SLOTS",
    "DEFAULT_POLICY",
    "MAX_BIAS",
    "default_render",
    "render_prompt",
    "prompt_keys",
    "registry_overview",
    "list_versions",
    "create_version",
    "activate_version",
    "next_version",
    "active_policy",
    "active_policy_params",
    "upsert_policy",
    "policy_directive",
    "policy_history",
    "activate_policy",
]

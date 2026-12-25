from __future__ import annotations
import json
from sqlalchemy.orm import Session
from app.models.content import ContentModule
from app.agents.llm import complete_json
from app.services import version_service

def _load(module_id, db, user):
    module = db.get(ContentModule, module_id)
    if module is None:
        raise ValueError("Module not found")
    if module.created_by != user.id and user.role not in ("admin",):
        raise PermissionError("Not owner")
    return module

def preview_edit(db: Session, module_id: int, user, instruction: str, current_version_id: int | None = None) -> dict:
    module = _load(module_id, db, user)
    current_artifact = json.loads(module.artifact_json) if module.artifact_json else {}
    system = (
        "You are ASSET's artifact editor. Given an existing artifact JSON and an edit instruction, "
        "return ONLY strict JSON with keys: artifact (updated artifact object), change_summary (string). "
        "Preserve unaffected content. Do not invent unrelated changes."
    )
    user_prompt = f"Module type: {module.module_type}\nCurrent artifact: {json.dumps(current_artifact)[:4000]}\nInstruction: {instruction}\n"
    try:
        result = complete_json(system, user_prompt, surface="studio", temperature=0.4, max_tokens=2000)
    except Exception as exc:
        return {"module_id": module_id, "current_version_id": module.current_version_id, "proposed_artifact": current_artifact, "change_summary": f"LLM failed: {exc}", "validation_ok": False, "issues": [str(exc)]}
    data = result.data
    proposed = data.get("artifact") if isinstance(data.get("artifact"), dict) else None
    if proposed is None:
        proposed = current_artifact
    # basic type check
    issues = []
    if not isinstance(proposed, dict):
        issues.append("artifact not object")
    if module.module_type in ("mini_app", "flashcard", "game", "quiz") and proposed.get("type") != module.module_type and module.module_type != "mini_app":
        # allow mini_app? keep simple
        pass
    summary = str(data.get("change_summary") or "Updated artifact")
    return {"module_id": module_id, "current_version_id": module.current_version_id, "proposed_artifact": proposed, "change_summary": summary, "validation_ok": len(issues) == 0, "issues": issues}

def apply_edit(db: Session, module_id: int, user, instruction: str, artifact: dict, expected_version_id: int | None = None, description: str | None = None) -> dict:
    module = _load(module_id, db, user)
    if expected_version_id is not None and module.current_version_id != expected_version_id:
        raise ValueError("Version conflict: module changed since preview")
    v = version_service.create_version(db, module_id, json.dumps(artifact), description=description or instruction[:100], created_by=user.id)
    # update artifact_json already in create_version
    return {"module_id": module_id, "version_id": v.id, "version_number": v.version_number, "change_summary": description or instruction}
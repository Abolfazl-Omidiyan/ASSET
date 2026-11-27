"""Versioning service for content modules."""
from __future__ import annotations
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion

def next_version_number(db: Session, module_id: int) -> int:
    current = db.scalar(select(func.max(ContentModuleVersion.version_number)).where(ContentModuleVersion.module_id == module_id))
    return (current or 0) + 1

def create_version(db: Session, module_id: int, artifact_json: str | None, description: str | None = None, created_by: int | None = None) -> ContentModuleVersion:
    module = db.get(ContentModule, module_id)
    if module is None:
        raise ValueError("Module not found")
    v = ContentModuleVersion(module_id=module_id, version_number=next_version_number(db, module_id), artifact_json=artifact_json, description=description, created_by=created_by)
    db.add(v)
    db.flush()
    module.current_version_id = v.id
    module.artifact_json = artifact_json
    db.commit()
    db.refresh(v)
    return v

def list_versions(db: Session, module_id: int) -> list[ContentModuleVersion]:
    return list(db.scalars(select(ContentModuleVersion).where(ContentModuleVersion.module_id == module_id).order_by(ContentModuleVersion.version_number.asc())).all())

def get_version(db: Session, module_id: int, version_number: int) -> ContentModuleVersion | None:
    return db.scalar(select(ContentModuleVersion).where(ContentModuleVersion.module_id == module_id, ContentModuleVersion.version_number == version_number))

def restore_version(db: Session, module_id: int, version_number: int, created_by: int | None = None) -> ContentModuleVersion:
    old = get_version(db, module_id, version_number)
    if old is None:
        raise ValueError("Version not found")
    return create_version(db, module_id, old.artifact_json, description=f"Restored from v{version_number}", created_by=created_by)
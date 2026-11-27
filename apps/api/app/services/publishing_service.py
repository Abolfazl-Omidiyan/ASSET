from __future__ import annotations
import secrets
from sqlalchemy.orm import Session
from app.models.content import ContentModule

def publish(db: Session, module_id: int, teacher, republish: bool = False) -> ContentModule:
    module = db.get(ContentModule, module_id)
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise ValueError("Module not found or not owner")
    if module.current_version_id is None:
        raise ValueError("No current version to publish")
    # validate version belongs
    from app.models.content_version import ContentModuleVersion
    v = db.get(ContentModuleVersion, module.current_version_id)
    if v is None or v.module_id != module.id:
        raise ValueError("Invalid version reference")
    module.published_version_id = module.current_version_id
    module.status = "published"
    if not module.share_token:
        # generate unique
        for _ in range(5):
            tok = secrets.token_urlsafe(32)
            existing = db.query(ContentModule).filter(ContentModule.share_token == tok).first()
            if existing is None:
                module.share_token = tok
                break
        else:
            raise ValueError("Token generation failed")
    db.commit()
    db.refresh(module)
    return module

def unpublish(db: Session, module_id: int, teacher) -> ContentModule:
    module = db.get(ContentModule, module_id)
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise ValueError("Module not found or not owner")
    module.status = "draft"
    module.share_token = None
    module.published_version_id = None
    db.commit()
    db.refresh(module)
    return module
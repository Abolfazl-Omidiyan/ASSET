from __future__ import annotations

import secrets

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.services import publication_snapshot


def _new_share_token(db: Session) -> str:
    for _ in range(5):
        token = secrets.token_urlsafe(32)
        existing = db.query(ContentModule).filter(ContentModule.share_token == token).first()
        if existing is None:
            return token
    raise ValueError("Token generation failed")


def _claim_publication(
    db: Session, *, module_id: int, version_id: int, share_token: str
) -> bool:
    """Conditionally point the module at ``version_id``.

    ``current_version_id`` is part of the WHERE clause so a draft edit that
    commits between snapshot construction and this update makes the claim fail
    instead of publishing a stale snapshot.
    """
    claimed = db.execute(
        update(ContentModule)
        .where(
            ContentModule.id == module_id,
            ContentModule.current_version_id == version_id,
        )
        .values(
            published_version_id=version_id,
            status="published",
            share_token=share_token,
        )
        .execution_options(synchronize_session=False)
    )
    return claimed.rowcount == 1


def publish(
    db: Session, module_id: int, teacher, republish: bool = False
) -> ContentModule:
    """Publish the current version together with its immutable snapshot.

    The module row is locked on databases that support ``FOR UPDATE`` (the
    production PostgreSQL path). The final conditional UPDATE additionally
    guarantees that ``current_version_id`` did not move between snapshot
    construction and publication, which also protects SQLite's no-op lock.
    """
    module = db.execute(
        select(ContentModule)
        .options(selectinload(ContentModule.questions))
        .where(ContentModule.id == module_id)
        .with_for_update()
    ).scalar_one_or_none()
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise ValueError("Module not found or not owner")

    version_id = module.current_version_id
    if version_id is None:
        raise ValueError("Module has no current version to publish")
    version = db.get(ContentModuleVersion, version_id)
    if version is None or version.module_id != module.id:
        raise ValueError("Invalid version reference")

    try:
        artifact = publication_snapshot.load_version_artifact(version)
        publication_snapshot.validate_artifact_for_module(
            module.module_type, artifact
        )

        if version.snapshot_json:
            # A version's snapshot is immutable. Republishing must not rewrite
            # what an earlier learner or pinned attempt already saw.
            snapshot = publication_snapshot.require_snapshot(version)
            if snapshot.module_type != module.module_type:
                raise ValueError(
                    "Publication snapshot does not match the module type"
                )
        else:
            snapshot = publication_snapshot.build_snapshot(module)
            version.snapshot_json = publication_snapshot.snapshot_json(snapshot)

        share_token = module.share_token or _new_share_token(db)
        if not _claim_publication(
            db,
            module_id=module.id,
            version_id=version.id,
            share_token=share_token,
        ):
            raise ValueError("Module changed during publication; retry")
        db.commit()
    except Exception:
        db.rollback()
        raise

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

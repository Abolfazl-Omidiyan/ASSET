"""Classroom endpoints: classes, enrollments, assignments and analytics."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_role
from app.models.user import User
from app.schemas.classroom import (
    AssignModuleRequest,
    AssignmentForStudent,
    AssignmentOut,
    ClassAnalytics,
    ClassCreate,
    ClassJoin,
    ClassOut,
)
from app.services import classroom_service

router = APIRouter(tags=["classroom"])

TeacherDep = Depends(require_role("teacher", "admin"))


# --- learner: must be declared before "/classes/{class_id}" -------------------

@router.get("/classes/mine", response_model=list[ClassOut])
def my_classes(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[ClassOut]:
    return classroom_service.list_my_classes(db, current_user)


@router.get("/assignments/mine", response_model=list[AssignmentForStudent])
def my_assignments(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[AssignmentForStudent]:
    return classroom_service.list_student_assignments(db, current_user)


@router.post("/classes/join", response_model=ClassOut)
def join_class(
    payload: ClassJoin,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClassOut:
    return classroom_service.join_class(db, current_user, payload.join_code)


# --- teacher -----------------------------------------------------------------

@router.post("/classes", response_model=ClassOut, status_code=status.HTTP_201_CREATED)
def create_class(
    payload: ClassCreate,
    teacher: User = TeacherDep,
    db: Session = Depends(get_db),
) -> ClassOut:
    return classroom_service.create_class(db, teacher, payload.name, payload.description)


@router.get("/classes", response_model=list[ClassOut])
def list_classes(teacher: User = TeacherDep, db: Session = Depends(get_db)) -> list[ClassOut]:
    return classroom_service.list_classes(db, teacher)


@router.get("/classes/{class_id}", response_model=ClassOut)
def get_class(
    class_id: int, teacher: User = TeacherDep, db: Session = Depends(get_db)
) -> ClassOut:
    return classroom_service.get_class(db, class_id, teacher)


@router.get("/classes/{class_id}/assignments", response_model=list[AssignmentOut])
def class_assignments(
    class_id: int, teacher: User = TeacherDep, db: Session = Depends(get_db)
) -> list[AssignmentOut]:
    return classroom_service.list_class_assignments(db, class_id, teacher)


@router.post(
    "/classes/{class_id}/assignments",
    response_model=AssignmentOut,
    status_code=status.HTTP_201_CREATED,
)
def assign_module(
    class_id: int,
    payload: AssignModuleRequest,
    teacher: User = TeacherDep,
    db: Session = Depends(get_db),
) -> AssignmentOut:
    return classroom_service.assign_module(
        db, teacher, class_id=class_id, module_id=payload.module_id, due_at=payload.due_at
    )


@router.get("/classes/{class_id}/analytics", response_model=ClassAnalytics)
def class_analytics(
    class_id: int, teacher: User = TeacherDep, db: Session = Depends(get_db)
) -> ClassAnalytics:
    return classroom_service.class_analytics(db, teacher, class_id)

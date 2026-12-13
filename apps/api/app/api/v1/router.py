"""Aggregate all v1 routers into a single router."""

from fastapi import APIRouter

from app.api.v1.routers import (
    admin,
    agents,
    auth,
    chat,
    classroom,
    content,
    feedback,
    iteration,
    listening,
    progress,
    quiz,
    studio,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(chat.router)
api_router.include_router(agents.router)
api_router.include_router(content.router)
api_router.include_router(studio.router)
api_router.include_router(quiz.router)
api_router.include_router(classroom.router)
api_router.include_router(progress.router)
api_router.include_router(listening.router)
api_router.include_router(iteration.router)
api_router.include_router(feedback.router)
api_router.include_router(admin.router)

"""Pydantic request/response schemas."""

from app.schemas.agent import (
    AgentPayload,
    GenerateRequest,
    GenerateResponse,
    Question,
)
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    SignupRequest,
    TokenPair,
)
from app.schemas.chat import (
    ChatMessageIn,
    ChatMessageOut,
    SessionSummary,
    TutorReply,
)
from app.schemas.content import (
    GenerateContentRequest,
    ModuleOut,
    PublishRequest,
    QuestionOut,
)
from app.schemas.progress import AttemptOut, MasteryOut, ProgressOut
from app.schemas.user import UserOut, UserUpdate

__all__ = [
    "AgentPayload",
    "GenerateRequest",
    "GenerateResponse",
    "Question",
    "AuthResponse",
    "LoginRequest",
    "RefreshRequest",
    "SignupRequest",
    "TokenPair",
    "ChatMessageIn",
    "ChatMessageOut",
    "SessionSummary",
    "TutorReply",
    "GenerateContentRequest",
    "ModuleOut",
    "PublishRequest",
    "QuestionOut",
    "AttemptOut",
    "MasteryOut",
    "ProgressOut",
    "UserOut",
    "UserUpdate",
]

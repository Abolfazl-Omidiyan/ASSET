"""Provider-neutral AI Studio builder foundation (Phase 9C-1).

The builder turns a user request into real project files, hands them to an
executor (mock today, isolated sandbox in 9C-2), and persists a version only
after a successful build. Executors never run inside the trusted API process
contractually: the mock executor writes files to a temp workspace but executes
nothing; the sandbox executor (future) runs builds in an isolated VM.
"""

from app.services.builder.executor import BuildExecutor, get_executor
from app.services.builder.types import (
    TEMPLATE_VERSION,
    BuilderError,
    BuildOutcome,
    BuildRequest,
)

__all__ = [
    "TEMPLATE_VERSION",
    "BuildExecutor",
    "BuildOutcome",
    "BuildRequest",
    "BuilderError",
    "get_executor",
]

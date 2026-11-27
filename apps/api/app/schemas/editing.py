from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class EditPreviewRequest(BaseModel):
    instruction: str = Field(min_length=3, max_length=4000)
    current_version_id: int | None = None

class EditApplyRequest(BaseModel):
    instruction: str = Field(min_length=3, max_length=4000)
    artifact: dict[str, Any]
    expected_version_id: int | None = None
    description: str | None = None

class EditPreviewResponse(BaseModel):
    module_id: int
    current_version_id: int | None = None
    proposed_artifact: dict[str, Any]
    change_summary: str
    validation_ok: bool
    issues: list[str] = Field(default_factory=list)

class EditApplyResponse(BaseModel):
    module_id: int
    version_id: int
    version_number: int
    change_summary: str
"""Requirements-analysis endpoint behaviour (Agent Studio "Analysis failed.")."""
from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.mark.anyio
async def test_analyze_falls_back_when_provider_fails(client, teacher_token):
    """A dead/truncated provider must not surface as an opaque 500."""
    with patch(
        "app.agents.planner.complete_json",
        side_effect=Exception("provider unavailable"),
    ):
        res = await client.post(
            "/api/v1/content/requirements/analyze",
            headers={"Authorization": f"Bearer {teacher_token}"},
            json={
                "prompt": "create a reading text for IELTS reading section 1 with strategies",
                "module_type": "quiz",
                "proficiency_level": "Intermediate",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["brief"]["analysis_method"] == "deterministic"
    assert body["status"] in ("ready", "needs_clarification")


@pytest.mark.anyio
async def test_analyze_rejects_unauthenticated(client):
    res = await client.post(
        "/api/v1/content/requirements/analyze",
        json={"prompt": "a quiz about graphs"},
    )
    assert res.status_code in (401, 403)

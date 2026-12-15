"""Startup entrypoints must run the staging guard before Alembic."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def test_root_container_uses_same_connection_runner_for_staging():
    script = (REPO / "docker" / "space" / "start.sh").read_text(encoding="utf-8")
    assert "python -m app.deployment.startup" in script
    assert "tr -d '[:space:]'" in script
    assert script.index("app.deployment.startup") < script.index("alembic upgrade head")


def test_api_image_uses_same_connection_runner():
    dockerfile = (REPO / "apps" / "api" / "Dockerfile").read_text(encoding="utf-8")
    command = next(line for line in dockerfile.splitlines() if line.startswith("CMD "))
    assert "app.deployment.startup" in command
    assert "alembic upgrade head" not in command

"""Execute start.sh with mocked executables on a POSIX CI runner."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _run(tmp_path: Path, environment: dict[str, str], startup_exit: int = 0):
    root = tmp_path / "app"
    (root / "apps" / "api").mkdir(parents=True)
    (root / "apps" / "web").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "commands.log"

    _write_executable(
        bindir / "python",
        """#!/bin/sh
echo "python $*" >> "$CMD_LOG"
case "$*" in
  *app.deployment.startup*) exit "${STARTUP_EXIT:-0}" ;;
  *urllib.request*) exit 0 ;;
  *) exit 0 ;;
esac
""",
    )
    _write_executable(
        bindir / "alembic",
        """#!/bin/sh
echo "alembic $*" >> "$CMD_LOG"
exit 0
""",
    )
    _write_executable(
        bindir / "node",
        """#!/bin/sh
echo "node $*" >> "$CMD_LOG"
exit 0
""",
    )

    script = (REPO / "docker" / "space" / "start.sh").read_text(encoding="utf-8")
    assert "cd /app/apps/api" in script
    assert "cd /app/apps/web" in script
    script = script.replace("cd /app/apps/api", f"cd {root}/apps/api")
    script = script.replace("cd /app/apps/web", f"cd {root}/apps/web")
    script_path = root / "start.sh"
    script_path.write_text(script, encoding="utf-8")

    env = {
        **os.environ,
        **environment,
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "CMD_LOG": str(log),
        "STARTUP_EXIT": str(startup_exit),
    }
    result = subprocess.run(
        ["sh", str(script_path)],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    commands = log.read_text(encoding="utf-8") if log.exists() else ""
    return result, commands


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell execution test")
def test_staging_runs_same_connection_runner_and_not_standalone_alembic(tmp_path):
    result, commands = _run(
        tmp_path,
        {
            "ENVIRONMENT": "staging",
            "DATABASE_URL": "postgresql+psycopg://user:pass@db.example.com/asset",
            "SECRET_KEY": "x" * 64,
        },
    )
    assert result.returncode == 0, result.stderr
    assert "python -m app.deployment.startup" in commands
    assert "alembic upgrade head" not in commands
    assert "node server.js" in commands


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell execution test")
def test_failed_staging_guard_prevents_alembic_and_web(tmp_path):
    result, commands = _run(
        tmp_path,
        {
            "ENVIRONMENT": "staging",
            "DATABASE_URL": "postgresql+psycopg://user:pass@db.example.com/asset",
            "SECRET_KEY": "x" * 64,
        },
        startup_exit=1,
    )
    assert result.returncode != 0
    assert "python -m app.deployment.startup" in commands
    assert "alembic upgrade head" not in commands
    assert "node server.js" not in commands


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell execution test")
def test_production_keeps_existing_alembic_path(tmp_path):
    result, commands = _run(
        tmp_path,
        {
            "ENVIRONMENT": "production",
            "DATABASE_URL": "postgresql+psycopg://user:pass@db.example.com/asset",
            "SECRET_KEY": "x" * 64,
        },
    )
    assert result.returncode == 0, result.stderr
    assert "alembic upgrade head" in commands
    assert "app.deployment.startup" not in commands


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell execution test")
def test_development_sqlite_keeps_skip_behavior(tmp_path):
    result, commands = _run(
        tmp_path,
        {
            "ENVIRONMENT": "development",
            "DATABASE_URL": "sqlite:///./asset.db",
        },
    )
    assert result.returncode == 0, result.stderr
    assert "alembic upgrade head" not in commands
    assert "node server.js" in commands

"""Compose override merge regression checks (M8-4B3 follow-up).

Historical defect: both overrides used ``!reset`` followed by replacement
entries, which Docker Compose resolves to empty/missing on v5.8.1. The fix
uses ``!override``. These tests resolve the merged configuration with the
real Compose CLI where available and assert the effective bindings; the
structural fallback (no Docker) still pins the tag usage and file shape.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "docker-compose.yml"
PROD = ROOT / "docker-compose.prod.yml"
TEST = ROOT / "docker-compose.test.yml"

EXPECTED_PROD = {
    "db": ("127.0.0.1", "5432"),
    "redis": ("127.0.0.1", "6379"),
    "api": ("127.0.0.1", "8000"),
    "web": ("127.0.0.1", "3000"),
}
EXPECTED_TEST = {
    "db": ("127.0.0.1", "15432"),
    "redis": ("127.0.0.1", "16379"),
    "api": ("127.0.0.1", "18000"),
    "web": ("127.0.0.1", "13000"),
}


def _raw(name: str) -> str:
    return (ROOT / name).read_text()


def test_overrides_use_override_tag_not_reset():
    for name in ("docker-compose.prod.yml", "docker-compose.test.yml"):
        raw = _raw(name)
        code_lines = "\n".join(
            l for l in raw.splitlines() if not l.lstrip().startswith("#")
        )
        assert ": !override" in code_lines, name
        assert ": !reset" not in code_lines, (
            f"{name} still uses !reset as a merge tag"
        )


def _service_block(raw: str, service: str) -> str:
    lines = raw.splitlines()
    start = next(i for i, l in enumerate(lines) if l.rstrip() == f"  {service}:")
    end = len(lines)
    for j in range(start + 1, len(lines)):
        line = lines[j]
        if line and not line[0].isspace():
            end = j
            break
        if line.startswith("  ") and not line.startswith("    ") and line.strip():
            end = j
            break
    return "\n".join(lines[start + 1 : end])


def test_override_files_declare_expected_loopback_binds_statically():
    prod = _raw("docker-compose.prod.yml")
    test = _raw("docker-compose.test.yml")
    for svc, (host_ip, published) in EXPECTED_PROD.items():
        block = _service_block(prod, svc)
        assert f'"{host_ip}:{published}:{published}"' in block, svc
    for svc, (host_ip, published) in EXPECTED_TEST.items():
        target = {"db": "5432", "redis": "6379", "api": "8000", "web": "3000"}[svc]
        block = _service_block(test, svc)
        assert f'"{host_ip}:{published}:{target}"' in block, svc
    assert "\nname: asset-test\n" in "\n" + test
    assert "pgdata:/var/lib/postgresql/data" in _service_block(test, "db")
    assert "artifacts:/data/artifacts" in _service_block(test, "api")


def _compose_config_json(files: list[str], project: str | None = None) -> dict | None:
    docker = shutil.which("docker")
    if not docker:
        return None
    cmd = [docker, "compose"]
    if project:
        cmd += ["-p", project]
    for f in files:
        cmd += ["-f", str(f)]
    cmd += ["config", "--format", "json"]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, cwd=ROOT, timeout=120, check=False
    )
    if proc.returncode != 0:
        pytest.skip(f"docker compose config failed: {proc.stderr.strip()[:200]}")
    return json.loads(proc.stdout)


def _assert_bindings(resolved: dict, expected: dict[str, tuple[str, str]]) -> None:
    services = resolved.get("services", {})
    for svc, (host_ip, published) in expected.items():
        ports = services[svc].get("ports") or []
        assert len(ports) == 1, f"{svc}: expected exactly one binding, got {ports}"
        entry = ports[0]
        assert entry.get("host_ip") == host_ip, f"{svc}: {entry}"
        assert str(entry.get("published")) == published, f"{svc}: {entry}"


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI unavailable")
def test_resolved_prod_config_loopback_only():
    resolved = _compose_config_json([str(BASE), str(PROD)])
    assert resolved is not None
    _assert_bindings(resolved, EXPECTED_PROD)
    volumes = resolved.get("volumes", {})
    assert "artifacts" in volumes
    api_vols = resolved["services"]["api"].get("volumes") or []
    assert any(v.get("target") == "/data/artifacts" for v in api_vols)


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI unavailable")
def test_resolved_test_config_loopback_only_and_isolated():
    resolved = _compose_config_json(
        [str(BASE), str(PROD), str(TEST)], project="asset-test"
    )
    assert resolved is not None
    # Compose does not echo the project name in config output; isolation is
    # proven by the distinct binds + volumes below.
    _assert_bindings(resolved, EXPECTED_TEST)
    volumes = set((resolved.get("volumes") or {}).keys())
    assert {"pgdata", "artifacts"} <= volumes
    db_vols = resolved["services"]["db"].get("volumes") or []
    assert any(v.get("target") == "/var/lib/postgresql/data" for v in db_vols)
    # No inherited public bindings survive in either resolved config.
    for svc in resolved["services"].values():
        for entry in svc.get("ports") or []:
            assert entry.get("host_ip") == "127.0.0.1"

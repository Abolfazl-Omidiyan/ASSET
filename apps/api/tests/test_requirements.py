"""Tests for requirements analysis."""
from __future__ import annotations
from unittest.mock import patch
from app.agents.planner import analyze_requirements

def test_deterministic_fallback(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "")
    # force provider failure by patching complete_json
    with patch("app.agents.planner.complete_json", side_effect=Exception("no provider")):
        brief = analyze_requirements("make a quiz", module_type=None, proficiency_level=None)
    assert brief.analysis_method == "deterministic"
    assert brief.status in ("needs_clarification", "ready")

def test_explicit_fields():
    with patch("app.agents.planner.complete_json", side_effect=Exception("no provider")):
        brief = analyze_requirements("make a quiz", module_type="quiz", proficiency_level="B2")
    assert brief.module_type == "quiz"
    assert brief.proficiency_level == "B2"
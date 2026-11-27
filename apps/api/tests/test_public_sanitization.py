"""Sanitization tests for all five artifact types."""
from __future__ import annotations
import pytest
from app.api.v1.routers.content import _sanitize_artifact

def test_sanitize_quiz_removes_answer():
    art = {"type": "quiz", "title": "Q", "questions": [{"id": "1", "question": "q", "options": ["a"], "answer": "a", "explanation": "e"}]}
    out = _sanitize_artifact(art, "quiz")
    assert "answer" not in str(out["questions"][0])
    assert out["questions"][0]["question"] == "q"

def test_sanitize_exam_removes_answer():
    art = {"type": "exam", "title": "E", "sections": [{"title": "S", "questions": [{"id": "1", "question": "q", "options": ["a"], "answer": "a"}]}]}
    out = _sanitize_artifact(art, "exam")
    assert "answer" not in str(out["sections"][0]["questions"][0])

def test_sanitize_flashcard_preserves():
    art = {"type": "flashcard", "title": "F", "cards": [{"front": "a", "back": "b"}]}
    out = _sanitize_artifact(art, "flashcard")
    assert out["cards"][0]["front"] == "a"

def test_sanitize_game_preserves():
    art = {"type": "game", "title": "G", "rounds": [{"prompt": "p", "answer": "a"}]}
    out = _sanitize_artifact(art, "game")
    assert out["rounds"][0]["prompt"] == "p"

def test_sanitize_miniapp_preserves():
    art = {"type": "mini_app", "title": "M", "task": "t", "visual": {"type": "bar"}}
    out = _sanitize_artifact(art, "mini_app")
    assert out["task"] == "t"
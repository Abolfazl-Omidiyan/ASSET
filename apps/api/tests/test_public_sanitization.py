"""Sanitization tests for all five artifact types."""

from __future__ import annotations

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

def test_sanitize_game_removes_answer():
    art = {"type": "game", "title": "G", "rounds": [{"prompt": "p", "answer": "a", "hint": "h"}]}
    out = _sanitize_artifact(art, "game")
    assert out["rounds"][0]["prompt"] == "p"
    assert out["rounds"][0]["hint"] == "h"
    assert "answer" not in out["rounds"][0]

def test_sanitize_miniapp_preserves():
    art = {"type": "mini_app", "title": "M", "task": "t", "visual": {"type": "bar"}}
    out = _sanitize_artifact(art, "mini_app")
    assert out["task"] == "t"


def test_sanitize_does_not_mutate_source():
    art = {"type": "game", "title": "G", "rounds": [{"prompt": "p", "answer": "a"}]}
    _sanitize_artifact(art, "game")
    assert art["rounds"][0]["answer"] == "a"


def test_sanitize_recurses_into_nested_structures():
    art = {
        "type": "quiz",
        "questions": [
            {
                "question": "q",
                "options": ["a", "b"],
                "hint": "keep hint",
                "metadata": {
                    "answer": "secret",
                    "nested": [{"explanation": "secret explanation", "note": "keep"}],
                },
                "accepted_answers": ["secret alternative"],
                "scoring": {"max": 10},
            }
        ],
    }
    out = _sanitize_artifact(art, "quiz")
    text = str(out)
    assert "secret" not in text
    assert "accepted_answers" not in text
    assert "scoring" not in text
    assert out["questions"][0]["hint"] == "keep hint"
    assert out["questions"][0]["metadata"]["nested"][0]["note"] == "keep"
    # Source remains untouched at every depth.
    assert art["questions"][0]["metadata"]["answer"] == "secret"


def test_sanitize_uses_module_type_when_artifact_type_mismatches():
    art = {
        "type": "flashcard",
        "questions": [
            {"question": "q", "answer": "secret", "nested": {"correct": True}}
        ],
    }
    out = _sanitize_artifact(art, "quiz")
    assert "secret" not in str(out)
    assert "correct" not in str(out)
    assert out["questions"][0]["question"] == "q"


def test_sanitize_game_alternatives_at_depth():
    art = {
        "type": "game",
        "rounds": [
            {
                "prompt": "p",
                "hint": "keep",
                "meta": {"accepted_answers": ["secret"], "alternatives": ["secret"]},
            }
        ],
    }
    out = _sanitize_artifact(art, "game")
    assert "secret" not in str(out)
    assert out["rounds"][0]["hint"] == "keep"
    assert out["rounds"][0]["prompt"] == "p"


def test_sanitize_preserves_only_exact_field_names():
    art = {
        "type": "quiz",
        "questions": [
            {
                "question": "q",
                "options": ["a"],
                "keyword": "keep",
                "monkey": "keep",
                "keys": ["keep"],
            }
        ],
    }
    out = _sanitize_artifact(art, "quiz")
    question = out["questions"][0]
    assert question["keyword"] == "keep"
    assert question["monkey"] == "keep"
    assert question["keys"] == ["keep"]
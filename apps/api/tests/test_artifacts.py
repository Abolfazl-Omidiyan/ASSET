"""Regression tests for typed Agent Studio artifacts."""
from __future__ import annotations
import json
from app.schemas.artifact import (MiniAppArtifact, FlashcardArtifact, Flashcard, GameArtifact, GameChallenge, QuizArtifact, QuizQuestion, ExamArtifact, ExamSection)
from app.services.grading import normalize_agent_payload
from app.agents.verifier import verify

def test_artifact_fixtures_validate():
    mini = MiniAppArtifact(title="T", task="do", visual={"type": "bar"})
    assert mini.type == "mini_app"
    fc = FlashcardArtifact(title="V", cards=[Flashcard(front="a", back="b")])
    assert len(fc.cards) == 1
    game = GameArtifact(title="G", rounds=[GameChallenge(prompt="p", answer="a")])
    assert game.type == "game"
    quiz = QuizArtifact(title="Q", questions=[QuizQuestion(id="1", question="q", answer="a")])
    assert quiz.type == "quiz"
    exam = ExamArtifact(title="E", sections=[ExamSection(title="S", questions=[QuizQuestion(id="1", question="q", answer="a")])])
    assert exam.type == "exam"

def test_normalize_extracts_artifact():
    raw = {"title": "T", "text_response": "body", "artifact": {"type": "flashcard", "title": "T", "cards": [{"front": "x", "back": "y"}]}}
    payload = normalize_agent_payload(raw)
    assert payload.artifact is not None
    assert payload.artifact["type"] == "flashcard"

def test_normalize_missing_artifact():
    raw = {"title": "T", "text_response": "body"}
    payload = normalize_agent_payload(raw)
    assert payload.artifact is None

def test_verifier_rejects_missing_artifact():
    from app.schemas.agent import AgentPayload
    payload = AgentPayload(title="T", text_response="body", questions=[], artifact=None)
    result = verify(payload=payload, level="Intermediate", module_type="mini_app")
    assert not result.passed
    assert any("artifact" in i.message.lower() for i in result.issues)

def test_verifier_accepts_valid_artifact():
    from app.schemas.agent import AgentPayload
    art = {"type": "mini_app", "title": "T"}
    payload = AgentPayload(title="T", text_response="body", questions=[], artifact=art)
    result = verify(payload=payload, level="Intermediate", module_type="mini_app")
    # may have warnings but no artifact error
    assert not any("invalid artifact" in i.message.lower() or "missing or invalid artifact" in i.message.lower() for i in result.issues)
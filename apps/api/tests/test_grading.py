"""Unit tests for the normalization + grading helpers."""

from __future__ import annotations

from app.services.grading import answers_match, normalize_agent_payload, resolve_correct_answer


def test_normalize_messy_payload():
    raw = {
        "reply": "Hello!",
        "quiz": [
            {"title": "Q1 txt", "choices": {"a": "one", "b": "two"}, "correct": "one", "reason": "because"},
        ],
    }
    payload = normalize_agent_payload(raw)
    assert payload.text_response == "Hello!"
    assert len(payload.questions) == 1
    q = payload.questions[0]
    assert q.question == "Q1 txt"
    assert q.options == ["one", "two"]
    assert q.answer == "one"
    assert q.explanation == "because"


def test_normalize_non_dict_is_safe():
    payload = normalize_agent_payload("plain string")
    assert payload.text_response == "plain string"
    assert payload.questions == []


def test_answer_matching_variants():
    assert answers_match("apple", "apple")
    assert answers_match("B) apple", "apple")
    assert answers_match("b", "B) apple")
    assert answers_match("Apple", "apple")
    assert not answers_match("orange", "apple")


def test_resolve_correct_answer_fallback_to_first_option():
    q = {"question": "x", "options": ["first", "second"]}
    assert resolve_correct_answer(q) == "first"

"""Phase 2A.2A: validated mini-game media and accessibility metadata."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.game import GameArtifactV2
from app.services import (
    content_service,
    game_artifact_service,
    publishing_service,
    version_service,
)
from app.services.artifact_projection import learner_safe_artifact

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _artifact(media: dict | None = None) -> dict:
    return {
        "type": "game",
        "schema_version": 2,
        "game_type": "vocab.picture_quiz",
        "category": "vocabulary",
        "skill": "Vocabulary",
        "title": "Media game",
        "instructions": "Look and answer.",
        "level": "A2",
        "media": media or {},
        "accessibility": {
            "instructions": "The image has a description.",
            "keyboard_hint": "Tab to an option and press Enter.",
        },
        "rounds": [
            {
                "mechanic": "choice",
                "prompt": "What is shown?",
                "interaction": {
                    "options": [
                        {"id": "a", "text": "Apple"},
                        {"id": "b", "text": "Pear"},
                    ],
                    "multi_select": False,
                },
                "evaluation": {"correct_option_ids": ["a"], "points": 1},
            }
        ],
    }


def test_managed_media_references_are_accepted():
    artifact = _artifact(
        {
            "image_url": "/games/apple.png",
            "image_alt": "A red apple",
            "audio_url": "/games/apple.mp3",
            "audio_transcript": "Listen to the word apple.",
        }
    )
    parsed = game_artifact_service.validate_game_artifact(artifact)
    assert parsed.typed is not None
    assert parsed.typed.media.image_alt == "A red apple"
    assert parsed.typed.media.audio_transcript == "Listen to the word apple."


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "file:///etc/passwd",
        "vbscript:msgbox(1)",
        "//evil.example/apple.png",
        "https://user:pass@cdn.example.com/apple.png",
    ],
)
def test_unsafe_url_forms_are_rejected(url):
    artifact = _artifact({"image_url": url, "image_alt": "Unsafe"})
    with pytest.raises((ValidationError, ValueError)):
        GameArtifactV2.model_validate(artifact)


def test_untrusted_external_hosts_are_rejected(monkeypatch):
    artifact = _artifact(
        {"image_url": "https://cdn.example.com/apple.png", "image_alt": "Apple"}
    )
    monkeypatch.setattr(settings, "game_media_allowed_hosts", [])
    with pytest.raises(ValueError):
        game_artifact_service.validate_game_artifact(artifact)

    monkeypatch.setattr(settings, "game_media_allowed_hosts", ["cdn.example.com"])
    game_artifact_service.validate_game_artifact(artifact)

    foreign = _artifact(
        {"image_url": "https://evil.example/apple.png", "image_alt": "Apple"}
    )
    with pytest.raises(ValueError):
        game_artifact_service.validate_game_artifact(foreign)


def test_invalid_media_file_types_are_rejected():
    with pytest.raises(ValueError):
        GameArtifactV2.model_validate(
            _artifact({"image_url": "/games/song.mp3", "image_alt": "Wrong type"})
        )
    with pytest.raises(ValueError):
        GameArtifactV2.model_validate(
            _artifact(
                {
                    "audio_url": "/games/picture.png",
                    "audio_transcript": "Wrong type",
                }
            )
        )


def test_image_description_is_required():
    with pytest.raises(ValueError, match="image_alt"):
        GameArtifactV2.model_validate(_artifact({"image_url": "/games/apple.png"}))
    with pytest.raises(ValueError, match="image_alt"):
        GameArtifactV2.model_validate(
            _artifact({"image_url": "/games/apple.png", "image_alt": "   "})
        )


def test_audio_transcript_is_required():
    with pytest.raises(ValueError, match="audio_transcript"):
        GameArtifactV2.model_validate(_artifact({"audio_url": "/games/apple.mp3"}))
    with pytest.raises(ValueError, match="audio_transcript"):
        GameArtifactV2.model_validate(
            _artifact({"audio_url": "/games/apple.mp3", "audio_transcript": "  "})
        )


@pytest.mark.parametrize(
    "media",
    [
        {"video_url": "https://cdn.example.com/video.mp4"},
        {"tts_text": "Say this aloud"},
    ],
)
def test_unsupported_media_fields_are_rejected(media):
    with pytest.raises(ValidationError):
        GameArtifactV2.model_validate(_artifact(media))


async def test_media_is_validated_during_publication(
    client, teacher_token, monkeypatch
):
    monkeypatch.setattr(settings, "game_media_allowed_hosts", [])
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        valid = _artifact({"image_url": "/games/apple.png", "image_alt": "Apple"})
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="media publication",
            module_type="game",
            level="Intermediate",
            payload=AgentPayload(
                title="Media game",
                text_response="body",
                questions=[],
                artifact=valid,
            ),
            status="pending",
            artifact=valid,
        )
        module = publishing_service.publish(db, created.id, owner)
        version_v1 = module.published_version_id
        assert version_v1

        unsafe = _artifact(
            {
                "image_url": "https://evil.example/apple.png",
                "image_alt": "Unsafe",
            }
        )
        version_service.create_version(
            db, created.id, json.dumps(unsafe), description="unsafe", created_by=owner.id
        )
        with pytest.raises(ValueError):
            publishing_service.publish(db, created.id, owner)
        db.rollback()
        module = db.get(ContentModule, created.id)
        assert module.published_version_id == version_v1
        assert module.status == "published"


def test_projection_preserves_safe_media_and_removes_evaluation():
    raw = _artifact(
        {
            "image_url": "/games/apple.png",
            "image_alt": "A red apple",
            "audio_url": "/games/apple.mp3",
            "audio_transcript": "Apple.",
        }
    )
    safe = learner_safe_artifact(raw, "game")
    assert safe["media"]["image_alt"] == "A red apple"
    assert safe["media"]["audio_transcript"] == "Apple."
    rendered = json.dumps(safe)
    assert "evaluation" not in rendered
    assert "correct_option_ids" not in rendered
    assert "points" not in rendered

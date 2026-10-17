"""Low-level OpenAI-compatible LLM helpers.

Wraps the provider client with:
- structured-JSON extraction (tolerates markdown fences and surrounding prose),
- bounded retries with backoff (``AGENT_MAX_RETRIES``),
- a streaming text iterator used by the SSE tutor endpoint.

Everything here is provider-agnostic: any OpenAI-compatible endpoint works by
setting ``AI_BASE_URL`` / ``AI_MODEL_NAME``.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from app.agents.providers import AgentError, get_client
from app.core.config import settings

logger = logging.getLogger("asset.agents.llm")

_JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```")


@dataclass
class LLMResult:
    """A structured completion plus the token usage we can observe."""

    data: dict[str, Any]
    text: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    attempts: int = 1
    raw_ok: bool = True
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def extract_json(raw: str) -> dict[str, Any]:
    """Best-effort JSON extraction; always returns a dict (never raises)."""
    text = (raw or "").strip()
    match = _JSON_FENCE.search(text)
    if match:
        text = match.group(1).strip()

    # Tolerate prose before/after the JSON object.
    if not text.startswith("{") and "{" in text:
        text = text[text.find("{") :]
    if not text.endswith("}") and "}" in text:
        text = text[: text.rfind("}") + 1]

    try:
        parsed = json.loads(text)
    except Exception:
        return {"text_response": raw, "questions": [], "_parse_error": True}

    if isinstance(parsed, dict):
        return parsed
    return {"text_response": str(parsed)}


def _message_content(message: Any) -> str:
    content = getattr(message, "content", None) or ""
    if not content:
        # Some reasoning models expose the answer here.
        content = getattr(message, "reasoning_content", None) or ""
    return str(content)


def _usage(completion: Any) -> tuple[int, int]:
    usage = getattr(completion, "usage", None)
    if usage is None:
        return 0, 0
    return int(getattr(usage, "prompt_tokens", 0) or 0), int(
        getattr(usage, "completion_tokens", 0) or 0
    )


def _messages(
    system_prompt: str,
    user_prompt: str,
    *,
    images: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Build the messages list, attaching images as multimodal content parts.

    ``images`` holds data URLs. When the model is text-only the provider will
    surface an error and callers fall back to the plain conversation path.
    """
    if not images:
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
    parts: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
    for data_url in images:
        parts.append(
            {"type": "image_url", "image_url": {"url": data_url, "detail": "auto"}}
        )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": parts},
    ]


def complete(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.6,
    max_tokens: int = 1500,
    model: str | None = None,
    disable_thinking: bool = False,
    images: list[str] | None = None,
) -> tuple[str, int, int]:
    """Single chat completion. Returns ``(content, prompt_tokens, completion_tokens)``."""
    client = get_client()
    extra_body = settings.llm_extra_body(disable_thinking=disable_thinking)
    try:
        completion = client.chat.completions.create(
            model=model or settings.ai_model_name,
            messages=_messages(system_prompt, user_prompt, images=images),
            temperature=temperature,
            max_tokens=max_tokens,
            **({"extra_body": extra_body} if extra_body else {}),
        )
    except Exception as exc:  # network, auth, provider errors
        raise AgentError(f"LLM provider error: {exc}") from exc

    content = _message_content(completion.choices[0].message)
    if not content:
        raise AgentError("The model returned an empty response.")
    prompt_tokens, completion_tokens = _usage(completion)
    return content, prompt_tokens, completion_tokens


def complete_json(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.6,
    max_tokens: int = 1500,
    retries: int | None = None,
    model: str | None = None,
    disable_thinking: bool = False,
) -> LLMResult:
    """Chat completion parsed into a dict, retried on transient failures."""
    attempts = (settings.agent_max_retries if retries is None else retries) + 1
    last_exc: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            content, pt, ct = complete(
                system_prompt,
                user_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                model=model,
                disable_thinking=disable_thinking,
            )
            data = extract_json(content)
            if data.get("_parse_error"):
                logger.warning("agent returned unparseable JSON (attempt %s/%s)", attempt, attempts)
            return LLMResult(
                data=data,
                text=content,
                prompt_tokens=pt,
                completion_tokens=ct,
                attempts=attempt,
                raw_ok=not data.get("_parse_error", False),
            )
        except AgentError as exc:
            last_exc = exc
            logger.warning("agent step failed (attempt %s/%s): %s", attempt, attempts, exc)
        except Exception as exc:  # pragma: no cover - defensive
            last_exc = AgentError(f"LLM provider error: {exc}")

        if attempt < attempts:
            time.sleep(settings.agent_retry_backoff_s * attempt)

    raise last_exc or AgentError("LLM call failed after retries.")


def stream(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    model: str | None = None,
    disable_thinking: bool = False,
    images: list[str] | None = None,
) -> Iterator[str]:
    """Yield incremental text deltas for a streaming completion."""
    client = get_client()
    extra_body = settings.llm_extra_body(disable_thinking=disable_thinking)
    try:
        stream = client.chat.completions.create(
            model=model or settings.ai_model_name,
            messages=_messages(system_prompt, user_prompt, images=images),
            temperature=temperature,
            max_tokens=max_tokens or settings.stream_max_tokens,
            stream=True,
            **({"extra_body": extra_body} if extra_body else {}),
        )
    except Exception as exc:
        raise AgentError(f"LLM provider error: {exc}") from exc

    try:
        for chunk in stream:
            try:
                delta = chunk.choices[0].delta
            except Exception:
                continue
            piece = getattr(delta, "content", None) or ""
            if piece:
                yield str(piece)
    except Exception as exc:  # pragma: no cover - mid-stream provider failure
        raise AgentError(f"LLM stream error: {exc}") from exc

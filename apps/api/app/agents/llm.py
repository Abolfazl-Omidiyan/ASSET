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
import queue
import random
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.agents.providers import AgentError, Surface, get_client, resolve_model_name
from app.core.config import settings

logger = logging.getLogger("asset.agents.llm")

_JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```")

# --- Model failover -----------------------------------------------------------
# NVIDIA retired nemotron-3-super mid-October 2026 and the live site started
# answering every turn with "Error code: 404 - Not found for account". Rather
# than a dead tutor waiting on a config change, a "model gone" error now walks
# the configured fallback chain (settings.ai_model_fallbacks) and the winner is
# remembered for the process, so the outage costs exactly one extra call.

_working_model_lock = threading.Lock()
# Proven-working model per surface: failover memory must never leak a Studio
# model choice into Companion calls (or vice versa).
_working_models: dict[str, str | None] = {"studio": None, "companion": None}


class _StreamPing:
    """A "provider is thinking, connection still alive" heartbeat marker.

    ``llm.stream`` yields this between silent stretches; SSE consumers respond
    with a keepalive comment so tunnels don't close an idle response, and any
    other consumer simply ignores it. A module singleton so identity checks
    stay cheap across generator boundaries.
    """

    _instance: "_StreamPing | None" = None

    def __new__(cls) -> "_StreamPing":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:  # pragma: no cover - debug nicety
        return "<STREAM_PING>"


STREAM_PING = _StreamPing()


def _model_candidates(
    requested: str | None,
    fallbacks: list[str] | None = None,
    surface: Surface = "companion",
) -> list[str]:
    """Ids to try, most preferred first (surface default when unrequested)."""
    chain: list[str] = [requested or resolve_model_name(surface)]
    for candidate in (fallbacks if fallbacks is not None else settings.ai_model_fallbacks):
        if candidate and candidate not in chain:
            chain.append(candidate)
    return chain


def _ordered_candidates(
    requested: str | None,
    fallbacks: list[str] | None = None,
    surface: Surface = "companion",
) -> list[str]:
    """Candidate chain with this surface's proven model hoisted to the front."""
    with _working_model_lock:
        proven = _working_models.get(surface)
    chain = _model_candidates(requested, fallbacks=fallbacks, surface=surface)
    if proven and proven in chain and proven != chain[0]:
        chain.remove(proven)
        chain.insert(0, proven)
    return chain


def _is_missing_model(exc: Exception) -> bool:
    """True only when the provider says this *model* no longer exists."""
    status = getattr(exc, "status_code", None)
    if status == 404:
        return True
    text = str(exc)
    return "404" in text and "not found" in text.lower()


def _chain(exc: BaseException):
    """The exception and its cause/context chain, without cycles."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _status_code(exc: BaseException) -> int | None:
    """The first HTTP status found on the exception or its chain."""
    for current in _chain(exc):
        status = getattr(current, "status_code", None)
        if isinstance(status, int):
            return status
        response = getattr(current, "response", None)
        code = getattr(response, "status_code", None)
        if isinstance(code, int):
            return code
    return None


def _is_transient_error(exc: BaseException) -> bool:
    """True only for failures worth retrying (network, 408/429, 5xx).

    Auth, validation, permission and unknown-model errors are permanent:
    retrying them burns provider quota and delays the real error. The cause
    chain is inspected because ``complete`` wraps provider errors in
    ``AgentError``.
    """
    for current in _chain(exc):
        if isinstance(
            current,
            (httpx.TimeoutException, httpx.TransportError, TimeoutError, ConnectionError),
        ):
            return True
        message = str(current).lower()
        if "timed out" in message or "timeout" in message or "temporarily unavailable" in message:
            return True
    code = _status_code(exc)
    if code is not None:
        return code in (408, 429) or code >= 500
    return False


# Substrings the provider uses for "capacity right now", not "broken".
_CAPACITY_MARKERS = ("queue max_wait", "at capacity", "overloaded")


def provider_error_code(exc: BaseException) -> str | None:
    """Stable, user-safe code for a provider failure (None = generic).

    Lets callers show an honest, recoverable message for capacity/rate
    limiting instead of a generic failure, without leaking provider internals.

    An explicit HTTP status anywhere on the cause chain always wins over
    message text: a 429 whose body mentions capacity is rate limiting, not
    saturation, and must be reported (and retried) as such.
    """
    status = _status_code(exc)
    if status == 429:
        return "provider_rate_limited"
    if status == 503:
        return "provider_capacity"
    if status == 408:
        return "provider_timeout"
    if status is not None and status >= 500:
        return "provider_unavailable"
    # No usable status: fall back to the provider's own wording across the
    # whole cause chain (``complete`` wraps failures in AgentError).
    text = " ".join(str(current) for current in _chain(exc)).lower()
    if any(marker in text for marker in _CAPACITY_MARKERS):
        return "provider_capacity"
    if "rate limit" in text or "rate_limited" in text or "too many requests" in text:
        return "provider_rate_limited"
    return None


# Hard cap on any single Retry-After sleep: a hostile/buggy provider header
# must never stall a request for minutes, and the turn deadline clamps
# further when one is bound.
_RETRY_AFTER_CAP_S = 60.0


def _parse_retry_after(raw: object) -> float | None:
    """Parse a Retry-After value: delta-seconds or an HTTP-date."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        from datetime import datetime, timezone
        from email.utils import parsedate_to_datetime

        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    delta = (when - datetime.now(timezone.utc)).total_seconds()
    return max(0.0, delta)


def _retry_after_seconds(exc: BaseException | None) -> float | None:
    """The provider's Retry-After hint (seconds), when it sent one.

    Looks at ``response.headers`` and, for SDK errors that expose headers
    directly, ``exc.headers`` across the whole cause chain. Pure parsing:
    no credential or surface is involved, and nothing is retried here.
    """
    if exc is None:
        return None
    for current in _chain(exc):
        headers = getattr(getattr(current, "response", None), "headers", None)
        if not headers:
            headers = getattr(current, "headers", None)
        if not headers:
            continue
        try:
            raw = headers.get("Retry-After") or headers.get("retry-after")
        except AttributeError:
            continue
        if raw is None:
            continue
        return _parse_retry_after(raw)
    return None


def _retry_delay(attempt: int) -> float:
    """Exponential backoff with jitter, capped so retries never hang a request."""
    base = max(0.0, float(settings.agent_retry_backoff_s)) * (2 ** (attempt - 1))
    return min(30.0, base) * random.uniform(0.5, 1.5)


class TurnControl:
    """Shared deadline + cancellation for one SSE-backed agent turn.

    The SSE keepalive wrapper creates it, attaches it to the worker thread
    (``bind_turn_control``) and cancels it when the client disconnects or the
    turn deadline expires. The retry loop consults it between attempts, so a
    turn never starts an attempt it has no time (or no client) for. An
    in-flight provider call still runs to its own timeout: Python threads
    cannot be interrupted safely.
    """

    def __init__(self, deadline_s: float | None) -> None:
        self.deadline_at = (
            time.monotonic() + deadline_s if deadline_s and deadline_s > 0 else None
        )
        self.cancelled = threading.Event()

    def remaining(self) -> float | None:
        if self.deadline_at is None:
            return None
        return self.deadline_at - time.monotonic()


_control = threading.local()


def bind_turn_control(control: TurnControl | None) -> None:
    _control.state = control


def current_turn_control() -> TurnControl | None:
    return getattr(_control, "state", None)


@dataclass
class LLMResult:
    """A structured completion plus the token usage we can observe."""

    data: dict[str, Any]
    text: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    attempts: int = 1
    raw_ok: bool = True
    surface: str = ""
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


def _chat_completions(client: Any, *, surface: Surface, **kwargs: Any) -> Any:
    """``chat.completions.create`` with model failover (per surface).

    A "model not found" failure moves to the next candidate; anything else
    (auth, network, quota — including HTTP 429) propagates untouched on the
    SAME client/credential: failover never switches surface or credential.
    The first working model is remembered per surface for the process, so a
    retired primary costs one extra call, ever.
    """
    last: Exception | None = None
    fallbacks = kwargs.pop("fallbacks", None)
    for candidate in _ordered_candidates(
        kwargs.get("model"), fallbacks=fallbacks, surface=surface
    ):
        kwargs["model"] = candidate
        try:
            response = client.chat.completions.create(**kwargs)
        except Exception as exc:
            if not _is_missing_model(exc):
                raise
            last = exc
            logger.warning("model '%s' is gone from the provider (%s); trying the next id", candidate, exc)
            with _working_model_lock:
                if _working_models.get(surface) == candidate:
                    _working_models[surface] = None
            continue
        with _working_model_lock:
            _working_models[surface] = candidate
        return response
    raise AgentError(f"LLM provider error: {last}") from last


def complete(
    system_prompt: str,
    user_prompt: str,
    *,
    surface: Surface,
    temperature: float = 0.6,
    max_tokens: int = 1500,
    model: str | None = None,
    disable_thinking: bool = False,
    images: list[str] | None = None,
    fallbacks: list[str] | None = None,
) -> tuple[str, int, int]:
    """Single chat completion on ``surface``'s credential.

    Returns ``(content, prompt_tokens, completion_tokens)``. ``surface`` is
    required so every call site classifies itself explicitly.
    """
    client = get_client(surface)
    extra_body = settings.llm_extra_body(disable_thinking=disable_thinking)
    try:
        completion = _chat_completions(
            client,
            surface=surface,
            model=model,
            messages=_messages(system_prompt, user_prompt, images=images),
            temperature=temperature,
            max_tokens=max_tokens,
            fallbacks=fallbacks,
            **({"extra_body": extra_body} if extra_body else {}),
        )
    except AgentError:
        raise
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
    surface: Surface,
    temperature: float = 0.6,
    max_tokens: int = 1500,
    retries: int | None = None,
    model: str | None = None,
    disable_thinking: bool = False,
) -> LLMResult:
    """Chat completion parsed into a dict, retried on transient failures.

    Unparseable output is retried too: on reasoning-capable models a first
    attempt can spend the whole completion budget on hidden reasoning tokens
    (``finish_reason=length``, no JSON at all), which is exactly how a quiz
    request ended up with zero questions. Retries force ``disable_thinking`` so
    the model answers directly instead of repeating the same truncation.
    """
    attempts = (settings.agent_max_retries if retries is None else retries) + 1
    last_exc: Exception | None = None
    last_result: LLMResult | None = None
    thinking_off = disable_thinking

    for attempt in range(1, attempts + 1):
        control = current_turn_control()
        if control is not None:
            if control.cancelled.is_set():
                raise AgentError("The request was cancelled.")
            remaining = control.remaining()
            if remaining is not None and remaining <= 0:
                raise AgentError("The AI took too long for this request — please try again.")
        try:
            content, pt, ct = complete(
                system_prompt,
                user_prompt,
                surface=surface,
                temperature=temperature,
                max_tokens=max_tokens,
                model=model,
                disable_thinking=thinking_off,
            )
            data = extract_json(content)
            last_result = LLMResult(
                data=data,
                text=content,
                prompt_tokens=pt,
                completion_tokens=ct,
                attempts=attempt,
                raw_ok=not data.get("_parse_error", False),
                surface=surface,
            )
            if not last_result.raw_ok:
                logger.warning(
                    "agent returned unparseable JSON (attempt %s/%s)", attempt, attempts
                )
                # Reclaim the completion budget from hidden reasoning on retry.
                thinking_off = True
            else:
                return last_result
        except AgentError as exc:
            if not _is_transient_error(exc):
                raise
            last_exc = exc
            logger.warning("agent step failed (attempt %s/%s): %s", attempt, attempts, exc)
        except Exception as exc:
            if not _is_transient_error(exc):
                raise AgentError(f"LLM provider error: {exc}") from exc
            # Keep the original exception: its cause chain carries the
            # provider status and Retry-After header for the next sleep.
            last_exc = exc
            logger.warning("agent step failed (attempt %s/%s): %s", attempt, attempts, exc)

        if attempt < attempts:
            delay = _retry_delay(attempt)
            retry_after = _retry_after_seconds(last_exc)
            if retry_after is not None:
                # Honor the provider's own backoff hint, bounded so a bad
                # header cannot stall the request for minutes.
                delay = max(delay, min(retry_after, _RETRY_AFTER_CAP_S))
            control = current_turn_control()
            remaining = control.remaining() if control is not None else None
            if remaining is not None:
                # Never sleep past the turn deadline: the next attempt would
                # be rejected anyway, and the client is waiting.
                delay = min(delay, max(0.0, remaining))
            time.sleep(delay)

    # Callers handle `_parse_error` themselves (deterministic fallbacks); keep
    # returning the last answer instead of raising after retries.
    if last_result is not None:
        return last_result
    if last_exc is not None:
        raise AgentError(f"LLM provider error: {last_exc}") from last_exc
    raise AgentError("LLM call failed after retries.")


def stream(
    system_prompt: str,
    user_prompt: str,
    *,
    surface: Surface,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    model: str | None = None,
    disable_thinking: bool = False,
    images: list[str] | None = None,
    fallbacks: list[str] | None = None,
) -> Iterator[str | object]:
    """Yield incremental text deltas for a streaming completion.

    Event-stream UX: ``STREAM_PING`` is yielded between chunks whenever the
    provider goes quiet, so the SSE caller can send keepalive bytes. Tunnels
    (Cloudflare/Render in front of the app) otherwise close a silent stream
    and the teacher is left staring at "Thinking…" forever — figure 10.

    Also owns the stall deadline itself: if no *content* arrives within
    ``ai_stream_silence_s`` (longer than the usual first-token wait on cold
    model queues), the attempt is abandoned with a clean AgentError instead of
    an ever-idling socket.
    """
    client = get_client(surface)
    extra_body = settings.llm_extra_body(disable_thinking=disable_thinking)

    inbox: queue.Queue = queue.Queue()
    _DONE = object()

    def feed() -> None:
        request_timeout = httpx.Timeout(
            None, connect=15.0, read=settings.ai_stream_read_timeout_s, write=30.0
        )
        try:
            completion_stream = _chat_completions(
                client,
                surface=surface,
                model=model,
                messages=_messages(system_prompt, user_prompt, images=images),
                temperature=temperature,
                max_tokens=max_tokens or settings.stream_max_tokens,
                fallbacks=fallbacks,
                stream=True,
                timeout=request_timeout,
                **({"extra_body": extra_body} if extra_body else {}),
            )
            for chunk in completion_stream:
                inbox.put(chunk)
        except BaseException as exc:  # noqa: BLE001 - forwarded to the consumer
            inbox.put(exc)
        inbox.put(_DONE)

    threading.Thread(target=feed, name="asset-llm-stream", daemon=True).start()

    heartbeat_s = float(settings.ai_stream_heartbeat_s)
    if heartbeat_s <= 0:
        heartbeat_s = 8.0
    last_content = time.monotonic()
    while True:
        try:
            item = inbox.get(timeout=heartbeat_s)
        except queue.Empty:
            if time.monotonic() - last_content > settings.ai_stream_silence_s:
                raise AgentError(
                    "The AI took too long to reply this time — please try again."
                ) from None
            yield STREAM_PING
            continue
        if item is _DONE:
            break
        if isinstance(item, BaseException):
            if isinstance(item, Exception):
                raise AgentError(f"LLM stream error: {item}") from item
            raise item
        try:
            delta = item.choices[0].delta
        except Exception:
            continue
        piece = getattr(delta, "content", None) or ""
        if piece:
            last_content = time.monotonic()
            yield str(piece)

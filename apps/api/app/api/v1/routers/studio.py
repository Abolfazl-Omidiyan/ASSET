"""Persistent AI Studio project and durable job APIs."""

from __future__ import annotations

import json
import logging
import queue
import threading

from fastapi import APIRouter, Body, Depends, Header, Query, Request, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.core.security import TokenError, decode_token
from app.db.session import SessionLocal
from app.models.studio_job import StudioJob
from app.models.user import User
from app.schemas.chat import ChatMessageOut
from app.schemas.studio import (
    StudioAppAttemptSubmit,
    StudioAppFileOut,
    StudioAppGradedAttemptSubmit,
    StudioAppSourceEditRequest,
    StudioAppVersionOut,
    StudioJobEventOut,
    StudioJobOut,
    StudioMessageCreate,
    StudioMessageOut,
    StudioProjectCreate,
    StudioProjectOut,
    StudioProjectUpdate,
    StudioStreamRequest,
    StudioVersionDetailOut,
    StudioVersionOut,
    StudioVersionRestoreOut,
)
from app.services import (
    observability,
    studio_job_service,
    studio_project_service,
    studio_version_service,
)
from app.services.builder import service as studio_builder_service

router = APIRouter(prefix="/studio", tags=["studio"])
logger = logging.getLogger("asset.studio")

# Seconds of worker silence before the SSE stream emits a comment ping.
# Kept well under client liveness watchdogs (e.g. 35s in the web client).
_STREAM_PING_SECONDS = 10


def _sse(event: str, data: dict, event_id: str | None = None) -> str:
    prefix = f"id: {event_id}\n" if event_id else ""
    return (
        f"{prefix}event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
    )


def _after_sequence(last_event_id: str | None, job_id: str) -> int:
    if not last_event_id:
        return 0
    value = last_event_id
    if ":" in value:
        prefix, _, seq = value.rpartition(":")
        if prefix != job_id:
            return 0
        value = seq
    try:
        return max(0, int(value))
    except ValueError:
        return 0


def _job_is_terminal(job_id: str) -> bool:
    """True when the durable job already reached a terminal state."""
    try:
        with SessionLocal() as db:
            job = db.get(StudioJob, job_id)
            if job is None:
                return True
            return job.status in studio_job_service.TERMINAL_STATES
    except Exception:  # noqa: BLE001 - a probe must never break the stream
        logger.exception("Studio job status probe failed", extra={"job_id": job_id})
        return False


def _job_stream_response(
    job_id: str, project_id: int, after: int = 0
) -> StreamingResponse:
    def event_stream():
        # iter_job_events blocks while the worker thinks (minutes, during
        # provider calls). Run it on a thread and emit SSE comment pings
        # while idle so client liveness watchdogs do not abort durable
        # jobs that are legitimately still running. Comments carry no
        # data and are ignored by the event parser.
        events: queue.Queue = queue.Queue()

        def produce() -> None:
            try:
                for item in studio_job_service.iter_job_events(job_id, after):
                    events.put(item)
            except Exception:  # noqa: BLE001 - stream must end, not hang
                logger.exception("Studio event producer failed", extra={"job_id": job_id})
            finally:
                events.put(None)

        threading.Thread(target=produce, daemon=True).start()
        last_seq = after
        delivered_terminator = False
        while True:
            try:
                item = events.get(timeout=_STREAM_PING_SECONDS)
            except queue.Empty:
                yield ": ping\n\n"
                continue
            if item is None:
                # The producer stopped (stream deadline reached, worker
                # disconnect or transient DB error). A job that is still
                # running and whose terminal event was never delivered is
                # recoverable: tell the browser where to resume instead of
                # letting it report a cut-off reply.
                if not delivered_terminator and not _job_is_terminal(job_id):
                    yield _sse(
                        "stream_reconnect",
                        {
                            "project_id": project_id,
                            "job_id": job_id,
                            "after": last_seq,
                            "detail": (
                                "The stream ended while this job is still "
                                "running; reconnect to keep receiving events."
                            ),
                        },
                        event_id=f"{job_id}:{last_seq}",
                    )
                return
            seq, event_type, payload = item
            last_seq = seq
            event_id = f"{job_id}:{seq}"
            if event_type in ("done", "error"):
                delivered_terminator = True
            yield _sse(
                event_type,
                {
                    "project_id": project_id,
                    "job_id": job_id,
                    "event_id": event_id,
                    **payload,
                },
                event_id=event_id,
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            # Name the durable job before the first event so a browser whose
            # stream dies immediately can resume this job instead of creating
            # a duplicate one.
            "X-Studio-Job-ID": job_id,
        },
    )


@router.post(
    "/projects",
    response_model=StudioProjectOut,
    status_code=status.HTTP_201_CREATED,
)
def create_project(
    payload: StudioProjectCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioProjectOut:
    return studio_project_service.create_project(db, user, payload)


@router.get("/projects", response_model=list[StudioProjectOut])
def list_projects(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StudioProjectOut]:
    return studio_project_service.list_projects(db, user)


@router.get("/projects/{project_id}", response_model=StudioProjectOut)
def get_project(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioProjectOut:
    return studio_project_service.get_project(db, project_id, user)


@router.patch("/projects/{project_id}", response_model=StudioProjectOut)
def update_project(
    project_id: int,
    payload: StudioProjectUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioProjectOut:
    return studio_project_service.update_project(db, project_id, user, payload)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    studio_project_service.delete_project(db, project_id, user)


@router.get("/projects/{project_id}/messages", response_model=list[ChatMessageOut])
def list_project_messages(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ChatMessageOut]:
    return studio_project_service.list_messages(db, project_id, user)


@router.post(
    "/projects/{project_id}/messages",
    response_model=StudioMessageOut,
    status_code=status.HTTP_201_CREATED,
)
def add_project_message(
    project_id: int,
    payload: StudioMessageCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioMessageOut:
    return studio_project_service.add_message(db, project_id, user, payload)


@router.get(
    "/projects/{project_id}/versions", response_model=list[StudioVersionOut]
)
def list_project_versions(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StudioVersionOut]:
    return studio_version_service.list_versions(db, project_id, user)


@router.get(
    "/projects/{project_id}/versions/{version_id}",
    response_model=StudioVersionDetailOut,
)
def get_project_version(
    project_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioVersionDetailOut:
    return studio_version_service.get_version(db, project_id, version_id, user)


@router.post(
    "/projects/{project_id}/versions/{version_id}/restore",
    response_model=StudioVersionRestoreOut,
)
def restore_project_version(
    project_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioVersionRestoreOut:
    return studio_version_service.restore_version(db, project_id, version_id, user)


@router.get(
    "/projects/{project_id}/app/versions",
    response_model=list[StudioAppVersionOut],
)
def list_project_app_versions(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StudioAppVersionOut]:
    project = studio_project_service.get_project(db, project_id, user)
    return [
        StudioAppVersionOut(
            id=v.id,
            project_id=v.project_id,
            version_number=v.version_number,
            template_version=v.template_version,
            artifact_key=v.artifact_key,
            build_status=v.build_status,
            description=v.description,
            is_current=v.id == project.current_app_version_id,
            created_at=v.created_at,
        )
        for v in studio_builder_service.list_app_versions(db, project)
    ]


@router.get(
    "/projects/{project_id}/app/versions/{version_id}/files/{path:path}",
    response_model=StudioAppFileOut,
)
def get_project_app_file(
    project_id: int,
    version_id: int,
    path: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioAppFileOut:
    project = studio_project_service.get_project(db, project_id, user)
    return StudioAppFileOut(
        **studio_builder_service.get_app_file(db, project, version_id, path)
    )


@router.post(
    "/projects/{project_id}/app/versions/{version_id}/restore",
    response_model=StudioAppVersionOut,
)
def restore_project_app_version(
    project_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioAppVersionOut:
    project = studio_project_service.get_project(db, project_id, user)
    restored = studio_builder_service.restore_app_version(db, project, user, version_id)
    return StudioAppVersionOut(
        id=restored.id,
        project_id=restored.project_id,
        version_number=restored.version_number,
        template_version=restored.template_version,
        artifact_key=restored.artifact_key,
        build_status=restored.build_status,
        description=restored.description,
        is_current=True,
        created_at=restored.created_at,
    )


@router.post("/projects/{project_id}/app/versions/{version_id}/preview-url")
def mint_project_app_preview_url(
    project_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Owner-only: mint a short-lived signed preview URL for one app version."""
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.mint_app_preview_url(db, project, version_id)


def _preview_csp() -> str:
    import re

    parent = (settings.studio_preview_parent_origin or "").strip().rstrip("/")
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d+)?", parent):
        parent = "'self'"
    # `sandbox allow-scripts` enforces the opaque-origin sandbox on the
    # preview document even if the URL is opened directly (top-level): it
    # cannot read Studio localStorage/cookies, navigate the top window, open
    # popups, submit forms, download files, or run plugins. The iframe in the
    # web app also carries sandbox="allow-scripts" as defense in depth.
    return (
        "sandbox allow-scripts; default-src 'none'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        "font-src 'self' data:; connect-src 'none'; object-src 'none'; "
        f"base-uri 'none'; form-action 'none'; frame-ancestors {parent}"
    )


def _preview_bytes_response(
    content: bytes, media_type: str, request: Request | None = None
) -> Response:
    headers = {
        "Content-Security-Policy": _preview_csp(),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": (
            "camera=(), microphone=(), geolocation=(), payment=(), usb=(), "
            "serial=(), bluetooth=(), display-capture=()"
        ),
    }
    # Sandboxed documents have the opaque origin serialized as "null". Module
    # scripts and other CORS-mode subresources request CORS-mode fetches from
    # that origin, so only reflect the literal opaque origin; never emit a
    # wildcard ACAO. The returned capability token is still required and CSP
    # connect-src 'none' blocks generated-code network access. (VPS-5A browser
    # playtest found assets fail without this CORS allowance.)
    origin = request.headers.get("origin") if request is not None else None
    if origin == "null":
        headers["Access-Control-Allow-Origin"] = "null"
        # Starlette versions differ on whether they add `Vary: Origin` for a
        # reflected opaque origin, so set it explicitly. Duplicate values from
        # CORSMiddleware are semantically harmless and prevent cache confusion.
        headers["Vary"] = "Origin"
    return Response(content=content, media_type=media_type, headers=headers)


def _preview_owner_id(request: Request, db: Session) -> int | None:
    """Resolve the signed-in user for a preview request without exposing data.

    Browser iframe navigation sends the HttpOnly refresh cookie; API clients
    may send a Bearer access token. Missing/invalid credentials return None so
    entry requests fail closed with a generic 403.
    """
    candidates: list[int] = []
    cookie = request.cookies.get(settings.refresh_cookie_name, "")
    if cookie:
        try:
            payload = decode_token(cookie, expected_type="refresh")
            candidates.append(int(payload["sub"]))
        except (TokenError, KeyError, TypeError, ValueError):
            pass
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            payload = decode_token(auth[7:].strip(), expected_type="access")
            candidates.append(int(payload["sub"]))
        except (TokenError, KeyError, TypeError, ValueError):
            pass
    if not candidates:
        return None
    if len(set(candidates)) > 1:
        return None
    user = db.get(User, candidates[0])
    return user.id if user is not None else None


def _preview_response(
    db: Session,
    project_id: int,
    version_id: int,
    path: str,
    t: str,
    exp: int,
    owner_id: int | None,
    request: Request,
) -> Response:
    content, media_type = studio_builder_service.read_app_preview_file(
        db, project_id, version_id, path, exp, t, owner_id=owner_id
    )
    return _preview_bytes_response(content, media_type, request)


@router.get("/projects/{project_id}/app/versions/{version_id}/preview")
def get_project_app_preview_index(
    project_id: int,
    version_id: int,
    request: Request,
    t: str = Query(default=""),
    exp: int = Query(default=0),
    db: Session = Depends(get_db),
):
    owner_id = _preview_owner_id(request, db)
    return _preview_response(db, project_id, version_id, "", t, exp, owner_id, request)


@router.get("/projects/{project_id}/app/versions/{version_id}/preview/{path:path}")
def get_project_app_preview_file(
    project_id: int,
    version_id: int,
    path: str,
    request: Request,
    t: str = Query(default=""),
    exp: int = Query(default=0),
    db: Session = Depends(get_db),
):
    owner_id = _preview_owner_id(request, db)
    return _preview_response(db, project_id, version_id, path, t, exp, owner_id, request)


# --- Built-app publication (T2-A): owner management + public read-only play ---


@router.get("/projects/{project_id}/app/publication")
def get_project_app_publication(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.get_app_publication(db, project)


@router.post("/projects/{project_id}/app/publish")
def publish_project_app(
    project_id: int,
    version_id: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.publish_app_version(db, project, version_id)


@router.post("/projects/{project_id}/app/unpublish")
def unpublish_project_app(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.unpublish_app(db, project)


@router.get("/projects/{project_id}/app/versions/{version_id}/source-files")
def list_project_app_source_files(
    project_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.list_app_source_files(db, project, version_id)


@router.get("/projects/{project_id}/app/versions/{version_id}/source-files/{path:path}")
def get_project_app_source_file(
    project_id: int,
    version_id: int,
    path: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.get_app_source_file(db, project, version_id, path)


@router.post("/projects/{project_id}/app/versions/{version_id}/source-edits")
def save_project_app_source_edit(
    project_id: int,
    version_id: int,
    payload: StudioAppSourceEditRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Save validated source edits as a NEW immutable built version.

    Build failures are reported in-band (ok=false) with the last successful
    version left current; access/validation failures are HTTP errors."""
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.save_source_edit(
        db, project, user, version_id, payload.edits, payload.idempotency_key
    )


@router.post("/projects/{project_id}/app/attempt-token")
def mint_project_app_attempt_token(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Authenticated learner: mint a short-lived attempt capability scoped to
    (learner, project, currently published version). Unpublished → 404."""
    return studio_builder_service.mint_attempt_token(db, project_id, user)


@router.post("/projects/{project_id}/app/versions/{version_id}/grading-manifest")
def register_project_app_grading_manifest(
    project_id: int,
    version_id: int,
    manifest: dict = Body(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Owner-only: register the immutable server-only grading manifest for
    one successfully built version (answer keys never leave the server)."""
    project = studio_project_service.get_project(db, project_id, user)
    return studio_builder_service.register_grading_manifest(db, project, version_id, manifest)


@router.post("/public/apps/{share_token}/attempts")
def submit_public_app_attempt(
    share_token: str,
    payload: StudioAppAttemptSubmit,
    x_attempt_token: str = Header(default=""),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Learner submits a completed attempt for a published app version.

    Requires the learner's normal access token (identity) plus the scoped
    attempt capability (scope). Scores are recorded as unverified
    client-reported results — never as server-graded correctness (T2-B1).
    """
    return studio_builder_service.submit_app_attempt(
        db, share_token, user, x_attempt_token, payload.model_dump()
    )


@router.post("/public/apps/{share_token}/attempts/graded")
def submit_public_app_attempt_graded(
    share_token: str,
    payload: StudioAppGradedAttemptSubmit,
    x_attempt_token: str = Header(default=""),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Learner answers (never scores) graded server-side against the
    published version's private manifest (T2-B2). Atomic with progress."""
    return studio_builder_service.submit_graded_app_attempt(
        db, share_token, user, x_attempt_token, payload.model_dump()
    )


@router.get("/public/apps/{share_token}/info")
def get_public_app_info(
    share_token: str,
    db: Session = Depends(get_db),
):
    """Learner-page bootstrap (no auth): routing facts only, fail-closed."""
    return studio_builder_service.public_app_info(db, share_token)


@router.get("/public/apps/{share_token}")
def get_public_app_index(
    share_token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    content, media_type = studio_builder_service.read_published_preview_file(
        db, share_token, ""
    )
    return _preview_bytes_response(content, media_type, request)


@router.get("/public/apps/{share_token}/{path:path}")
def get_public_app_file(
    share_token: str,
    path: str,
    request: Request,
    db: Session = Depends(get_db),
):
    content, media_type = studio_builder_service.read_published_preview_file(
        db, share_token, path
    )
    return _preview_bytes_response(content, media_type, request)


@router.get("/builder/bundles/{job_id}")
def download_builder_bundle(
    job_id: str,
    t: str = Query(default=""),
    exp: int = Query(default=0),
):
    """Signed, job-scoped source bundle for the GitHub Actions builder runner.

    The runner holds no ASSET token; the HMAC `t` (15-minute expiry, bound to
    this job_id) is its only credential. Expired/foreign tokens get 404 so job
    existence is not leaked.
    """
    from fastapi import HTTPException as _HTTPException
    from fastapi.responses import Response as _Response

    from app.services.builder.github_executor import pop_bundle, verify_bundle_token

    if not verify_bundle_token(job_id, exp, t):
        raise _HTTPException(status_code=404, detail="Bundle not found")
    data = pop_bundle(job_id)
    if data is None:
        raise _HTTPException(status_code=404, detail="Bundle not found")
    return _Response(content=data, media_type="application/gzip")


@router.get("/games/catalogue")
def list_games_catalogue(user: User = Depends(get_current_user)):
    """Authenticated catalogue listing for the Studio game picker (T2-C/Batch 1)."""
    from app.games.catalogue import catalogue_payload

    return {"games": catalogue_payload()}


@router.post("/projects/{project_id}/stream")
def stream_project_message(
    project_id: int,
    payload: StudioStreamRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    """Submit one durable Studio job and tail its replayable SSE events.

    Events: ``status``, ``delta``, ``plan``, ``clarification``, ``artifact``,
    ``version``, ``preview_ready``, ``error`` and ``done``. The browser may
    disconnect; the database-backed job continues.
    """
    project = studio_project_service.get_project(db, project_id, user)
    observability.check_ceiling(db, user.id, surface="studio")
    job, _created = studio_job_service.create_or_get_job(
        db, project, user, payload.text, payload.idempotency_key
    )
    return _job_stream_response(
        job.id, project_id, after=_after_sequence(last_event_id, job.id)
    )


@router.get(
    "/projects/{project_id}/jobs/active", response_model=StudioJobOut | None
)
def get_active_project_job(
    project_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioJobOut | None:
    return studio_job_service.active_job(db, project_id, user)


@router.post("/jobs/{job_id}/cancel", response_model=StudioJobOut)
def cancel_project_job(
    job_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioJobOut:
    return studio_job_service.cancel_job(db, job_id, user)


@router.get("/jobs/{job_id}", response_model=StudioJobOut)
def get_job(
    job_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudioJobOut:
    return studio_job_service.get_job(db, job_id, user)


@router.get("/jobs/{job_id}/events", response_model=list[StudioJobEventOut])
def get_job_events(
    job_id: str,
    after: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StudioJobEventOut]:
    events = studio_job_service.get_events(db, job_id, user, after=after)
    return [
        StudioJobEventOut(
            seq=event.seq,
            event_type=event.event_type,
            payload=json.loads(event.payload_json),
            created_at=event.created_at,
            cursor_gap=bool(getattr(event, "cursor_gap", False)),
        )
        for event in events
    ]


@router.post("/jobs/{job_id}/stream")
def reconnect_job_stream(
    job_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    job = studio_job_service.get_job(db, job_id, user)
    return _job_stream_response(
        job.id,
        job.project_id,
        after=_after_sequence(last_event_id, job.id),
    )

"""Safe media-reference parsing for mini-games.

Application-managed references are root-relative paths served from the Next.js
``public`` directory. External references are HTTPS URLs whose host must be
explicitly allow-listed by deployment configuration.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

_MANAGED_PATH = re.compile(r"^/[A-Za-z0-9._~/-]+$")
_EXTENSIONS = {
    "image": frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"}),
    "audio": frozenset({".mp3", ".ogg", ".wav", ".m4a", ".aac"}),
}
_MAX_URL_LENGTH = 2048


@dataclass(frozen=True)
class MediaReference:
    kind: str  # "managed" | "external"
    value: str
    host: str | None = None


def parse_media_reference(value: str, *, media_kind: str) -> MediaReference:
    """Validate reference syntax without deciding which external hosts to trust."""
    if media_kind not in _EXTENSIONS:
        raise ValueError(f"Unsupported media kind: {media_kind}")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Media reference is required")
    value = value.strip()
    if len(value) > _MAX_URL_LENGTH:
        raise ValueError("Media reference is too long")
    if any(ord(char) < 32 for char in value) or "\\" in value:
        raise ValueError("Media reference contains unsafe characters")

    if value.startswith("//"):
        raise ValueError("Protocol-relative media URLs are not allowed")

    if value.startswith("/"):
        if not _MANAGED_PATH.match(value) or "//" in value:
            raise ValueError("Unsafe application-managed media path")
        segments = value.split("/")
        if ".." in segments or "." in segments:
            raise ValueError("Media path traversal is not allowed")
        extension = posixpath.splitext(value)[1].lower()
        if extension not in _EXTENSIONS[media_kind]:
            raise ValueError(f"Unsupported {media_kind} file type")
        return MediaReference(kind="managed", value=value)

    split = urlsplit(value)
    if split.scheme.lower() != "https":
        raise ValueError("External media must use HTTPS")
    if split.username or split.password:
        raise ValueError("Media URLs cannot contain credentials")
    host = (split.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError("Media URL must include a host")
    try:
        port = split.port
    except ValueError as exc:
        raise ValueError("Media URL has an invalid port") from exc
    if port not in (None, 443):
        raise ValueError("Media URL must use the default HTTPS port")
    extension = posixpath.splitext(split.path)[1].lower()
    if extension and extension not in _EXTENSIONS[media_kind]:
        raise ValueError(f"Unsupported {media_kind} file type")
    return MediaReference(kind="external", value=value, host=host)


def validate_media_host(reference: MediaReference, allowed_hosts: tuple[str, ...]) -> None:
    """Reject external media unless its host is explicitly allow-listed."""
    if reference.kind == "managed":
        return
    hosts = {
        host.strip().lower().rstrip(".")
        for host in allowed_hosts
        if host and host.strip()
    }
    if not hosts:
        raise ValueError("External game media is disabled")
    if reference.host not in hosts:
        raise ValueError("External game media host is not allowed")

"""Provider-neutral artifact storage (Phase 9C-3).

Built bundles are content-addressed (sha256). The local-directory store is
the foundation default; an S3/R2-backed store implements the same Protocol
later without service changes. Source snapshots stay in PostgreSQL blobs
(9C-1 design) — this store holds only build outputs.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from typing import Protocol


class ArtifactStore(Protocol):
    def put(self, data: bytes) -> str: ...

    def get(self, key: str) -> bytes | None: ...


class LocalDirArtifactStore:
    def __init__(self, root: str | None = None) -> None:
        self.root = root or os.path.join(tempfile.gettempdir(), "asset-builder-artifacts")

    def _path(self, key: str) -> str:
        return os.path.join(self.root, key[:2], key)

    def put(self, data: bytes) -> str:
        key = hashlib.sha256(data).hexdigest()
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            tmp = path + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, path)
        return key

    def get(self, key: str) -> bytes | None:
        path = self._path(key)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as fh:
            return fh.read()


def get_artifact_store(root: str | None = None) -> ArtifactStore:
    return LocalDirArtifactStore(root or None)

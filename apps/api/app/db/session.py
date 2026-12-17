"""SQLAlchemy engine / session factory.

Supports SQLite for local development and PostgreSQL for production by switching
``DATABASE_URL``. Schema creation is handled by Alembic migrations, not at import
time.

For server databases, PostgreSQL sessions are pinned to UTC so the app's
timezone-aware datetimes and the (timezone-less) ``DateTime`` columns stay
consistent regardless of the server's default timezone.
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

_connect_args: dict = {}
_engine_kwargs: dict = {"pool_pre_ping": True, "future": True}

if settings.is_sqlite:
    _connect_args = {"check_same_thread": False}
else:
    _engine_kwargs.update(
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=1800,  # recycle before typical proxy/idle timeouts
    )
    if settings.database_url.startswith("postgresql"):
        _connect_args = {"options": "-c timezone=utc"}

engine = create_engine(
    settings.database_url,
    connect_args=_connect_args,
    **_engine_kwargs,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def safe_rollback(db) -> None:
    """Roll back, discarding the connection if the driver is desynchronized.

    A connection that cannot even execute ``ROLLBACK`` (e.g. psycopg
    ``received 2 results from command 'ROLLBACK'`` after a provider failure)
    is in an unknown protocol state and must never return to the pool. The
    original exception that led here is preserved: this helper never raises.
    """
    try:
        db.rollback()
    except Exception:  # noqa: BLE001 - the caller is already handling an error
        try:
            db.invalidate()
        except Exception:  # noqa: BLE001 - nothing else can be done safely
            db.close()


def commit_keep_state(db) -> None:
    """Commit without expiring loaded objects.

    The default ``expire_on_commit`` turns the next attribute read into a
    SELECT (or a DetachedInstanceError once the session closes). For rows we
    just wrote those values cannot have changed, so the reload is pure
    overhead. The session's own setting is restored afterwards.
    """
    expire = db.expire_on_commit
    db.expire_on_commit = False
    try:
        db.commit()
    finally:
        db.expire_on_commit = expire

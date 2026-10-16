# ASSET API (FastAPI)

Backend for the ASSET English-learning platform. Structured as thin routers over
service modules, with JWT auth, Alembic migrations and server-side grading.

## Layout

```
app/
  main.py            # app factory: middleware, router mounting, error mapping
  core/              # config (typed settings), security (JWT), deps (auth guards)
  db/                # engine/session + declarative Base
  models/            # SQLAlchemy models (user, chat, content, progress)
  schemas/           # Pydantic v2 request/response models
  api/v1/routers/    # auth, users, chat, agents, content, progress
  services/          # business logic (auth, chat, grading, content, progress)
  agents/            # LLM provider + orchestrator
alembic/             # migrations
tests/               # pytest suite
```

## Run (local dev)

```bash
# from apps/api
python -m venv .venv && .venv\Scripts\activate      # optional
pip install -r requirements/dev.txt

copy .env.example .env        # then edit values
uvicorn app.main:app --reload --port 8000
```

Health check: <http://127.0.0.1:8000/health> · API docs: <http://127.0.0.1:8000/docs>

## Database

- Local dev uses SQLite (`DATABASE_URL=sqlite:///./asset.db`); tables are
  auto-created in debug mode for convenience.
- Production uses Alembic:

```bash
alembic upgrade head
alembic revision --autogenerate -m "describe change"
```

## Tests

```bash
pytest
```

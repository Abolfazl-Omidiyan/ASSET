# Deploy ASSET AI on a free Hugging Face Space (24/7 public URL)

This deploys **web (Next.js) + API (FastAPI) in one container** on HF's free
`CPU Basic` hardware (2 vCPU / 16 GB RAM). The Space gets a permanent public
HTTPS URL like `https://<username>-asset-ai.hf.space`.

Architecture inside the container:

```
Browser ──► Next.js standalone server (0.0.0.0:7860)   ← HF proxies this port
              └─ /api/* rewrite ──► uvicorn FastAPI (127.0.0.1:8000)
                                       └─ SQLite asset.db (created on boot)
```

`Dockerfile` (repo root) builds it; `docker/space/start.sh` runs it;
`app_port: 7860` in `README.md` tells HF which port to expose.

---

## Step 1 — Create the Space (one-time, ~2 minutes)

1. Log in at <https://huggingface.co> (free account).
2. Click **New Space** (top-right of your profile).
3. Fill:
   - **Space name**: `asset-ai` (any name; it becomes part of the URL)
   - **SDK**: **Docker** → Template: **Blank**
   - **Hardware**: **CPU Basic · 2 vCPU · 16 GB · FREE**
   - **Visibility**: Public (free Spaces are public — the source, not your
     secrets, is visible)
4. Click **Create Space**. An empty Space with a stub README is created.

## Step 2 — Add your secrets and variables (before the first push)

Space → **Settings → Variables and secrets**. Secrets are never shown to
visitors; put anything sensitive there.

| Type | Name | Value | Why |
| --- | --- | --- | --- |
| Secret | `SECRET_KEY` | *a fresh 32-byte hex string* | Signs all tokens. The container refuses to boot in production without it. Generate your own: `python -c "import secrets; print(secrets.token_hex(32))"` |
| Secret | `AI_API_KEY` | your LLM provider key (same as local `.env`) | Needed for the AI tutor/agent |
| Secret | `ADMIN_EMAILS` | your email (e.g. `a.otryd@gmail.com`) | First signup with this email auto-becomes admin on the Space. Leave empty to skip. |
| Variable | `AI_BASE_URL` | same as local `.env` | Your OpenAI-compatible provider endpoint |
| Variable | `AI_MODEL_NAME` | same as local `.env` | e.g. `gpt-4o` or your local model |
| Variable | `AI_DISABLE_THINKING` | same as local `.env` | Latency guard for unsupported providers |
| Variable | `ENVIRONMENT` | `production` | Enables the SECRET_KEY safety check |
| Variable | `COOKIE_SECURE` | `true` | Space URL is HTTPS; hardens refresh cookies |

> **Fresh start:** the Space begins with an empty database (your local
> `apps/api/asset.db` is never uploaded — `.dockerignore` blocks it).
> On the public URL, sign up fresh: register with the `ADMIN_EMAILS` email to
> get the admin console, then create a teacher/class content as you like.

## Step 3 — Push the code (needs a write token, one-time)

1. Create a write token: <https://huggingface.co/settings/tokens> →
   **New token** → Create (fine-grained, with **write access to the repo**).
2. From `C:\ASSET` on your PC:

```powershell
git remote add hf https://<username>:<MY_WRITE_TOKEN>@huggingface.co/spaces/<username>/asset-ai
git push hf master:main
```

(Username and password? The username is your HF username, the password is the
token. Prefer not to embed the token in the remote URL? Run
`git remote add hf https://huggingface.co/spaces/<username>/asset-ai` instead —
git prompts for username/password.)

## Step 4 — First build & boot (5–10 minutes)

The Space page shows **Building** → **Running**. Track it in the **Logs** tab.
When it runs, open the Space URL and the platform appears. First visit needs
your AI keys to work — the tutor says so if a key is missing.

## Step 5 — Keep data alive (important for research data!)

The Space's disk is **ephemeral**: restarts, rebuilds, and the 2-day sleep
(after 48 h without visits — free tier) **wipe the SQLite database**. Pick one
mitigation to start:

1. **Best/cheapest**: point at a free Postgres — e.g. Supabase or Neon:
   - Space **Settings → Variables**: add `DATABASE_URL` = their connection
     string (the backend already ships a Postgres driver, no code change).
   - Then data survives restarts and sleep.
2. **Simplest**: before planned restarts (or after a research session), open
   **Admin ▸ Research** on the Space and download the dataset export.
3. **Later/upgradable**: attach persistent storage to the Space (paid, Pro).

## Step 6 — The everyday dev loop from your PC

```powershell
# 1. Develop + test locally (server + tunnel, exactly as before)
C:\ASSET\Start-ASSET.exe

# 2. Commit your work
git add -A
git commit -m "your change"

# 3. Release to the cloud Space (and optionally to GitHub)
git push hf master:main
# git push github master:main   ← if you also keep a GitHub remote
```

Every `git push hf master:main` rebuilds and releases the container — no
manual steps on the Space.

---

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Space crashes on boot, logs show `ERROR: SECRET_KEY is missing` | You set `ENVIRONMENT=production` but not `SECRET_KEY`. Add it as a Secret (Step 2), then **Factory reboot** from the Space menu. |
| Logs show `"database is locked"` | Two boots are racing (rare). Factory reboot once. |
| AI responses fail with auth errors | `AI_API_KEY` secret missing/typo, or `AI_BASE_URL` doesn't match the key's provider. |
| Space restarts but data vanished | Expected on the free tier — read Step 5. |
| Build fails in Logs on `npm ci` | Usually a bad package-lock — run `npm ci` locally in `apps/web` to reproduce. |
| Very slow first visit after sleep | The container boot ~30 s. Standby is normal on free hardware. |

## Notes

- Voice features (mic, pronunciation drill) run in the **browser**; users need
  Chrome or Edge and must allow the mic for `*.hf.space` (HTTPS is fine).
- Passwords stay bcrypt-hashed; tokens stay httpOnly; the Space's admin
  console, research exports, and audit trail behave exactly like local.
- Public Space = public *source*. Never put real secrets in the repo; keep
  them in Space **Secrets** (or your local `.env`, which git ignores).
- ngrok is local-only tooling — it is not needed (or used) on the Space.

# ASSET Web (Next.js 16)

Frontend for the ASSET English-learning platform.

## Structure

```
app/
  (marketing pages)     # page.tsx, about, privacy, terms
  login/, signup/       # auth
  dashboard/            # authenticated learner/teacher shell
  ai-studio/            # conversational app builder (project picker + workspace)
                        # legacy teacher-studio/ redirects here
lib/
  api.ts                # typed API client (Bearer auth, error handling)
  auth.ts               # session storage + auth cookie
proxy.ts                # Next.js 16 Proxy (route gating; formerly middleware)
```

## Development

```bash
npm install
npm run dev        # http://localhost:3000
npm run build      # production build (Turbopack)
npx tsc --noEmit   # type check
```

API requests go to same-origin `/api/v1/*` and are proxied to the FastAPI
backend via the rewrite in `next.config.ts` (`API_BASE_URL`, default
`http://127.0.0.1:8000`).

## Notes

- Next.js 16 renamed `middleware` → `proxy`; see `proxy.ts`.
- Version-matched framework docs live in `node_modules/next/dist/docs/`.
- `AGENTS.md` is managed by `next dev` — keep it committed.

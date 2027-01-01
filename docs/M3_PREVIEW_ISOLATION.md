# M3: Generated-app preview isolation and authorization

Baseline: `master` at `233fd915e484cb43f32de9b8d77ac690cfb8843f` (PR #25 / M2
merged). This document records the Phase 1 evidence and threat model behind the
repository-side M3 changes, the implemented isolation model, and the exact
deployment work still required for a dedicated preview origin.

## 1. Preview architecture (current trace)

1. `StudioProjectLoader` calls `POST /api/v1/studio/projects/{project_id}/app/versions/{version_id}/preview-url`
   with the user's Bearer access token.
2. The router loads the project through `studio_project_service.get_project`
   (owner-only; cross-owner/unknown projects return 404), then
   `mint_app_preview_url` signs an HMAC capability bound to
   `(owner_id, project_id, version_id, expiry, scope)`. TTL is 600 seconds.
3. `AppEnvironment` renders the preview URL in
   `<iframe sandbox="allow-scripts" referrerPolicy="no-referrer">` without
   `allow-same-origin`, top-navigation, popups, downloads, or forms.
4. The preview entry (`GET .../preview?exp=...&t=...`) is authorized by:
   - the signed **entry** capability (project/version/owner/expiry bound);
   - an active owner identity resolved server-side from the HttpOnly
     `asset_refresh` cookie (browser iframe navigation) or a valid Bearer
     access token (API clients). Conflicting identities fail closed.
5. The server reads the immutable artifact for that version, rewrites root
   `/assets/...` URLs under the preview prefix, and attaches a distinct
   **asset-scoped** capability to each rewritten URL. Existing query strings
   on asset URLs are preserved (`?v=1` becomes `?v=1&exp=...&t=...`).
6. Because the document and iframe are sandboxed without
   `allow-same-origin`, the generated document has an opaque (`null`) origin.
   Its module-font/script requests omit platform cookies and use the
   asset-scoped capability instead. Asset responses grant CORS only to the
   literal `null` origin (`Access-Control-Allow-Origin: null`, `Vary:
   Origin` via the app's CORS middleware), never `*`.
7. Public/published previews use the same headers/sandbox via
   `/api/v1/studio/public/apps/{share_token}`. They remain unauthenticated by
   design, are revocable through unpublish, and do not expose Studio session
   data.
8. `appAttemptBridge.ts` is the only parent `postMessage` receiver. It now
   verifies source window, literal `null` origin, exact message type, byte
   limit, idempotency-key bounds, bounded answers, and answer types. Parent
   scope `(projectId, shareToken, published)` is used; IDs from the frame are
   ignored. Replies target the opaque frame with `"*"` because an opaque
   origin cannot be named as `targetOrigin`; source + origin were verified
   first. Attempt capabilities are minted in the parent and never sent to the
   generated frame.

## 2. Threat model (12 categories)

| # | Category | Finding before M3 | M3 control / result | Evidence |
|---|---|---|---|---|
| 1 | Unauthorized direct preview access | Preview read endpoints trusted the signed URL alone; no owner session check, so a leaked URL worked for anyone until expiry. Direct top-level opening ran generated HTML on the Studio origin with no response-level sandbox. | Entry requires owner-bound HMAC **and** matching server-resolved owner identity. Preview responses now send `Content-Security-Policy: sandbox allow-scripts; ...`, so direct opening is still opaque-origin and cannot read Studio storage or navigate the opener/top-level. | `test_preview_entry_requires_owner_session_and_fails_closed`, `test_preview_headers_csp_mime_and_cors_restricted` |
| 2 | Cross-user preview access | Signed token was not bound to owner; any authenticated/other user with URL could read assets/entry. | HMAC v2 includes `owner_id`; cross-user session on entry or asset is rejected. Cross-owner mint remains uniform 404. | Same tests, `test_preview_tokens_are_owner_and_scope_bound` |
| 3 | Cross-project / cross-version IDOR & substitution | Token covered project/version/expiry, but read paths did not bind owner identity. | HMAC covers owner/project/version/expiry/scope; router always passes an explicit resolved identity; version ownership `version.project_id == project.id` is still checked before serving. Substituting path IDs or another project's token fails closed. | `test_preview_tokens_are_owner_and_scope_bound`, HTTP ID-substitution assertions |
| 4 | Token tampering, expiry, replay | HMAC existed but entry/asset scopes were identical and read authorization was URL-only. | Separate `entry` and `asset` HMAC domains; expiry enforced server-side; constant-time compare; tampered/expired tokens return 403. Entry token cannot fetch assets without the owner session. Asset token rejects a different signed-in user, while working cookie-less for the opaque-origin frame. | `test_preview_tokens_are_owner_and_scope_bound`, HTTP tampered/expired/tampered-asset assertions |
| 5 | Generated code executing with Studio origin / credential theft | Iframe was scripts-only, but direct navigation had no CSP sandbox; generated JS could potentially run same-origin and read `localStorage.asset_tokens` / cookie-visible state. | Response CSP `sandbox allow-scripts` + iframe `sandbox="allow-scripts"` (no `allow-same-origin`) -> opaque origin. `Referrer-Policy: no-referrer`, `Cache-Control: private, no-store`. No access/refresh token is placed in the preview URL or HTML. | Backend CSP tests; `AppPreview.test.tsx`, `PublicLearnerPage.test.tsx` |
| 6 | Privileged API access / network egress | CSP had `connect-src 'none'`; CORS on preview assets was wildcard `*`. Generated JS cannot use HTTP clients under `connect-src 'none'`, but wildcard ACAO was broader than needed. | CSP keeps `default-src 'none'`, `connect-src 'none'`; CORS now only reflects literal `Origin: null` for sandboxed module/style/font requests (and never for real origins). Other API endpoints still require Bearer auth and CORS allowlist. | `test_preview_headers_csp_mime_and_cors_restricted`, public preview test |
| 7 | Iframe capability abuse (navigation/popups/forms/downloads/permissions) | Sandbox was already `allow-scripts` only; permissions policy was absent. | Keep scripts-only sandbox on both Studio and public iframes; CSP `form-action 'none'`, `base-uri 'none'`, `object-src 'none'`; add `Permissions-Policy` denying camera/microphone/geolocation/payment/USB/serial/bluetooth/display-capture and matching iframe `allow` values. | Backend header test; `AppPreview.test.tsx`, `PublicLearnerPage.test.tsx` |
| 8 | Malicious `postMessage` origin/source/schema/size | Bridge checked source window and basic shape, but **not `event.origin`**, had no byte cap, did not validate answer element types/extra keys, and replied with wildcard target unconditionally. A navigated/foreign frame or malformed oversized payload could reach API attempts. | Verify `event.source === iframe.contentWindow` and `event.origin === "null"`; strict type/size/schema parsing (64 KiB total, 8-128 char key, 1-100 answers, exact entry keys, bounded string/list/map answers); ignore frame-supplied project/share IDs; only sanitized fields forwarded; parent uses its own scope and auth; reply only to the verified source window. | `appAttemptBridge.test.tsx` |
| 9 | Unsafe navigation / redirects | Preview responses had no redirects, but generated links/top-level navigation remained browser-controlled; no response sandbox. | CSP sandbox removes top-navigation/popup/download/form capabilities; response headers contain no `Location`; `Referrer-Policy: no-referrer`. Legitimate inline preview remains same-frame. | Header/Location assertions in `test_preview_headers_csp_mime_and_cors_restricted` |
| 10 | MIME sniffing / active content | `X-Content-Type-Options: nosniff` and explicit MIME map already existed. | Preserved and regression-tested for HTML, JS module, CSS, binary (`application/octet-stream`); CSP script rules disallow inline/eval. | Header/MIME assertions; public test |
| 11 | Token leakage via URL/referrer/logs/history | Preview tokens are query-string capabilities; app access log logs paths only, but `httpx`/`httpcore` INFO loggers could emit full URLs including query tokens; reverse-proxy logs are outside this repo. | Keep app middleware path-only; `uvicorn.access` disabled; third-party HTTP client loggers set to WARNING; `Referrer-Policy: no-referrer`; tests assert token/query absent from captured app/other logs. Proxy access-log redaction remains a deployment dependency. | `test_preview_access_log_does_not_leak_query_tokens` |
| 12 | Public preview abuse / revocation / deployment misconfiguration | Public routes intentionally unauthenticated; wildcard CORS; separate preview hostname does not exist in-repo; main-app headers / proxy assumptions unresolved. | Public routes share hardened sandbox/CSP/CORS/nosniff policy and still fail closed on unknown/unpublished tokens (existing unpublish test). Dedicated-origin dependencies are documented in §3; no hostname was silently configured. | `test_public_preview_remains_playable_with_hardened_headers`, existing publishing tests |

### Deliberate non-changes (avoid breaking legitimate previews)

- `style-src 'self' 'unsafe-inline'` is retained because generate React/Vite
  apps use inline styles; styles cannot read credentials or make network calls.
- No speculative extra `media-src` / `frame-src` / `worker-src` directives
  were added: `default-src 'none'` already blocks media and frames, while
  leaving the worker fallback to the existing script policy avoids
  unexpectedly breaking a legitimate same-origin worker. If audio/media is
  needed later, adding a deliberate `media-src` exception should be reviewed
  rather than assumed.
- `frame-ancestors` remains configurable through
  `STUDIO_PREVIEW_PARENT_ORIGIN` (validated to a bare `http(s)://host[:port]`;
  default `'self'`).
- Public share tokens keep their existing revocable contract; no schema
  migrations, new framework, or deployment changes were introduced.

## 3. Dedicated preview origin: exact deployment dependency

The repository has **no configured separate preview hostname** and M3 does not
invent one. The current same-origin deployment is protected in the browser by
the server CSP `sandbox allow-scripts` plus the iframe sandbox, which together
give generated content an opaque origin with no Studio storage/cookie/API
access.

To move previews to a dedicated origin (defense in depth, e.g. a future
`preview.<domain>` DNS record), the deployment must add all of the following:

1. **DNS + TLS**: create the preview hostname and certificate (e.g. Caddy site
   block / managed certificate). Keep it a distinct site/origin from the
   Studio host.
2. **Reverse proxy routing**: route the preview API/document paths to the API
   service on that origin. Pass `Origin`, `Referer`-free handling, and content
   type headers through; do not cache authenticated preview responses.
3. **Proxy log redaction**: configure Caddy/edge access logging to omit or
   redact query strings (`?exp=...&t=...`, public `s=...`) and never log
   preview/share tokens. Repository app logs already log path only, but the
   edge proxy is outside this repo.
4. **Preview-origin entry session bootstrap (code change required)**: the
   current entry check resolves the Studio `asset_refresh` HttpOnly cookie,
   which is **host-only** (no `Domain`) and therefore is not sent to a
   different preview hostname. A separate origin needs a scoped, short-lived
   entry credential/session bootstrap issued to that origin (for example an
   exchange of a one-time entry grant for a preview-origin HttpOnly cookie, or
   an equivalent server-side authorization handshake). Reusing Studio
   cookies on the preview origin would violate isolation and is not an option.
5. **Preview base URL configuration**: add an explicit API/web setting for the
   preview asset base URL, update URL minting and iframe `src` construction,
   and set `STUDIO_PREVIEW_PARENT_ORIGIN` to the Studio public origin so
   `frame-ancestors` permits only the Studio page. Keep CORS grant limited to
   `Origin: null` (or update deliberately if sandbox semantics change) and
   keep `connect-src 'none'`.
6. **Browser verification on the deployed origin**: verify in a real browser
   that the document's origin is opaque (`window.origin === "null"`), Studio
   `localStorage`/cookies are inaccessible, generated `fetch`/WebSocket calls
   are CSP-blocked, module assets load with `Origin: null` + matching ACAO,
   direct navigation cannot reach Studio storage, and no preview/share token
   appears in Caddy/API logs or referrers. These browser checks were not
   executed in this repository-only task.

## 4. Deterministic tests vs. deployed verification

Deterministic tests added/updated in this PR:

- `apps/api/tests/test_m3_preview_security.py` — server authorization
  (anonymous/cross-user/cross-project/tampered/expired/logout), scope
  separation, HTTP headers/CSP/MIME/CORS, query-preserving asset rewriting,
  public compatibility, and token-safe logging.
- `apps/web/components/studio/__tests__/appAttemptBridge.test.tsx` — message
  origin/source/type rejection, malformed/oversized payload rejection, parent
  scope ownership, no capability leakage, unauthenticated/unpublished failure.
- Existing preview tests updated only for the new API contract and extended
  for iframe permission restrictions.

Not covered by deterministic unit tests (require deployed browser/proxy
verification as listed in §3): actual browser CSP sandbox enforcement,
third-party proxy logs, real Caddy/TLS/headers, and a real dedicated preview
hostname (not present in this environment).

## 5. Residual risks / follow-up

- Same-origin hosting remains the current topology; opaque-origin CSP/iframe
  sandbox is the repository-side barricade until the dedicated-origin work in
  §3 is deployed and browser-verified.
- Preview capabilities are bearer query strings: entry is owner-session
  gated and expires in 600 seconds; asset capabilities are also expiry-bound
  and owner-bound in HMAC but are usable cookie-less by the opaque-origin
  document (narrow same-version capability, no platform secrets; cannot be
  leveraged for network egress under CSP). A stolen asset URL remains usable
  until its expiry; per-asset signing would further narrow it if needed.
- Logout clears the browser refresh cookie, blocking new entry requests.
  Existing access/refresh JWTs remain stateless until their own expiry (no
  server token denylist in this codebase); this is a pre-existing platform
  auth property, not changed here.
- Public share links are intentionally unauthenticated; revocation is via
  unpublish, and share tokens still travel in URLs (same URL/log hygiene
  dependency as previews).
- Browser engine behavior for CSP `sandbox` + opaque-origin CORS assets must
  be confirmed in the deployed browser matrix.

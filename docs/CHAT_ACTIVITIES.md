# Chat activities (quizzes & word games)

The AI Companion can attach an **interactive activity** to a chat reply. Two
kinds ship today:

| `kind` | Rendered as | Example |
| --- | --- | --- |
| `mcq` (default) | Multiple-choice buttons | "Quiz me on travel words" |
| `word_order` | Drag-and-drop (or click) word tiles | "Play a word game" |

## Bubbles are typed (Phase 13)

Every agent bubble now carries a coarse display `kind` persisted on
`chat_history`: `text` (default), `quiz`, `game` or `image`. The dashboard
renders each with its own chrome (icon badge + label), and the learner's photo
attachments render as clickable thumbnails on their own bubbles.

**History remembers quizzes.** A generated activity links its practice rows to
the introducing bubble via `quiz_group` (a short uuid stored on both
`chat_history` and `practice_questions`). When a session is reloaded,
`chat_service.get_history` rebuilds the original `PublicQuiz` from that group —
still answer-key-free — so old quizzes stay replayable after a page refresh.

## Memory-driven direction

Before every structured turn the router builds a memory directive
(`orchestrator.memory_directive`) from two real signals:

- the learner's **weakest skill** (lowest `score` among skills with attempts,
  from `progress_service.get_progress`) — the generated activity aims there;
- the **previous activity's kind** (`chat_service.last_activity_kind`) — the
  next one must differ in format and angle, so no two identical games in a row.

The directive travels into the generative tutor prompt only (deterministic
handlers like `math_drill` ignore it).

## Photo practice (image attachments)

`POST /chat/messages` and `/chat/stream` accept an optional `attachment`:

```json
{"text": "...", "attachment": {"name": "holiday.jpg", "mime": "image/jpeg", "data": "data:image/jpeg;base64,..."}}
```

Guardrails (enforced in the schema): `mime` must start with `image/`, `data`
must be a data URL, and the payload is capped at ~2M chars (~1.5 MB); the
client caps file size at ~1.4 MB and never persists the binary — history only
archives a `[Attached image: name]` note on the user turn. The agent gets a
multimodal prompt (`llm.complete`/`stream` accept `images` data URLs) and
reacts to the picture, then turns it into a describe-in-English moment. Without
an AI key the buffered path answers with a deterministic description-coach
reply (`kind: image`, `meta.skill == "image"`), so the photo flow never
hard-fails locally.

## Data flow

```
learner message
  │
  ├─ moderation + daily cost ceiling (unchanged)
  ├─ intent routing          app/agents/orchestrator.py  (wants_quiz / wants_game)
  ├─ structured agent turn   tutor_turn(mode="quiz" | "game")
  ├─ normalize + shuffle     app/services/grading.py      (kind-aware)
  ├─ persist (answer stays server-side)
  │                           app/services/quiz_service.py
  └─ SSE: status → delta → quiz → done
                              app/api/v1/routers/chat.py
  │
  └─ inline render (kind-aware)  apps/web/.../dashboard/page.tsx
       └─ POST /api/v1/quiz/practice/{id}/answer  → GradeResult
```

**The answer key never reaches the browser.** Word tokens are shuffled
server-side *from the stored answer*, so a solvable puzzle always exists and the
client only ever holds shuffled tiles + a question id.

## Reuse: no new table

A word-order item is stored in the existing `practice_questions` row:

| Column | MCQ | word_order |
| --- | --- | --- |
| `options` | four choices | shuffled word tokens (JSON) |
| `answer` | the correct option | the correct sentence |
| `question`, `skill`, `explanation`, `session_id` | same | same |

Grading reuses `POST /api/v1/quiz/practice/{id}/answer` with `selected` = the
assembled sentence; `answers_match` already handles case/prefix normalisation.
Mastery, XP, adaptive level and agent memory therefore work for games for free.

## Intent routing

`wants_quiz()` and `wants_game()` are deliberately **strict** — a bare
"practice" or "exercise" must not hijack a normal chat turn into the slower
structured path:

- quizzes: `quiz`, `test me`, `exam`, `grade me`, `multiple choice`, …
- games: `word game`, `hangman`, `unscramble`, `sentence builder`,
  `drag and drop`, `play a word`, …

`wants_quiz()` returns true for either (both use the structured path); the
`mode="game"` system prompt is chosen when `wants_game()` is true.

## Accessibility

The game is usable without a mouse: tiles are `<button>`s, so Tab + Enter/Space
places them, and clicking a placed tile returns it to the pool. HTML5 drag-and-
drop is layered on top for pointer users. Results are announced via
`aria-live="polite"`.

## SSE events

| Event | Payload | Meaning |
| --- | --- | --- |
| `status` | `{text}` | instant acknowledgement (shown next to the typing dots) |
| `delta` | `{text}` | streamed conversational text |
| `quiz` | `PublicQuiz` (incl. `kind`) | the activity to render |
| `done` | `{text}` | turn finished (persist + progress refresh) |
| `error` | `{detail, code}` | surfaced as a ⚠️ bubble |

## Adding a new activity kind

1. Add an alias in `_WORD_ORDER_ALIASES` (or a new set) + a prompt branch in
   `orchestrator._tutor_system_prompt`.
2. Teach `normalize_agent_payload` how to derive the client-visible tiles from
   the stored answer (never the reverse).
3. Branch on `quiz.kind` in the chat renderer and add a component under
   `apps/web/components/`.

Keep the answer on the server and grading on `quiz_service` — that invariant is
what makes new game types safe to add.

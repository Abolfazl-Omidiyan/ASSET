# Chat activities (quizzes & word games)

The AI Companion can attach an **interactive activity** to a chat reply. Two
kinds ship today:

| `kind` | Rendered as | Example |
| --- | --- | --- |
| `mcq` (default) | Multiple-choice buttons | "Quiz me on travel words" |
| `word_order` | Drag-and-drop (or click) word tiles | "Play a word game" |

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

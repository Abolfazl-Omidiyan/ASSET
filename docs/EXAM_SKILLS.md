# Exam-Skill Agents — roadmap & current state (Phase 14)

ASSET's exam track trains the four exam skills — **Listening, Reading, Writing, Speaking** —
each with a dedicated, memory-driven agent. This document tracks the design contract and
what ships when.

## Why per-skill agents

The chat tutor is a general conversationalist. Exam skills need *task pipelines* (audio with
questions, texts with comprehension checks, prompts with rubric feedback) plus the same
memory platform: selection influenced by the learner's level, interests and history, and
results flowing back into mastery records, XP and the weakest-skill signal.

Shared contract for every skill agent:

- **Selection is agentic and auditable** — the agent explains its pick in one line the UI shows
  verbatim (level fit, interest overlap, memory of what was already served).
- **Answers stay server-side** — questions are persisted as `PracticeQuestion` rows; the grading
  endpoint returns the correct response *and the reason* after each answer.
- **One funnel for growth** — grading calls `progress_service.award_xp` (+10 XP per correct,
  `XP_PER_CORRECT`) and updates the mastery record for that exact skill, so Progress &
  Analytics reflects every skill agent's work.
- **Never the same twice in a row** — served items are remembered per learner; repeats are
  penalized while untried alternatives exist.

## Speaking / Writing / Reading — planned

| Skill | Task pipeline (planned) | Grading surface |
| --- | --- | --- |
| Reading | Level-matched passage + MCQ / true-false bank, served from the agent's curated catalog, then generated variants | Same as Listening |
| Writing | Exam-style prompt + timer; LLM rubric feedback (task response, cohesion, lexis, grammar) with an actionable rewrite of one sentence | Structured feedback payload + XP for submission |
| Speaking | Prompt → microphone capture → pronunciation + fluency heuristics (browser Speech API) with LLM feedback on content | Same funnel |

## Listening — SHIPPED (Phase 14)

### The pick

`POST /api/v1/listening/start` (auth required) returns:

```json
{
  "track": {
    "id": "hare_tortoise",
    "title": "The Hare and the Tortoise",
    "author": "Aesop (transl. G. F. Townsend)",
    "mp3_url": "https://archive.org/download/aesop_fables_volume_five_librivox/fables_05_17_aesop.mp3",
    "seconds": 93,
    "level": 1,
    "topics": ["fables", "animals", "racing"],
    "source": "LibriVox - Aesop's Fables, Volume 5"
  },
  "quiz": { "kind": "mcq", "questions": [ ...no answer key... ] },
  "pick_reason": "The agent picked this because it is pitched at your Beginner listening level; ..."
}
```

- **The catalog** (`apps/api/app/services/listening_service.py`) is a curated set of nine
  public-domain recordings — Aesop's fables (Townsend translation) and Joseph Jacobs' English
  Fairy Tales — hosted by LibriVox on archive.org. Every URL was HEAD-verified (200,
  `audio/mpeg`) before shipping; durations sit between 1 and 7 minutes so each level gets an
  exam-plausible listen. Provenance is always shown to the learner.
- **Selection scoring**: level rank closeness (4/2/1) + 2 per matching interest topic
  (+ `user.interests`) + 1.5 fresh / −3 already-served (via the learner's stored listening
  questions). Ties break by catalog order — deterministic, testable.
- **Persistence**: `ensure_questions` stores each track's 3-question bank idempotently
  (`session_id="listening"`, `quiz_group="listening:<track>"`, `skill="Listening"`), so grading,
  XP, mastery and the weakest-skill memory signal all reuse `quiz_service` unchanged.

### The verdict

Each question is graded by `POST /quiz/practice/{id}/answer`, which replies with
`is_correct`, `correct_answer`, and an `explanation` — the *reason* the answer is right or
wrong. Listening comprehension therefore upskills the same mastery/XP rails as every other
activity, and adds a **Listening** bar to Progress & Analytics.

### The surface

The dashboard **Content Library** tab renders the **Listening Lab** (`ListeningLab.tsx`):
agent's pick card (title, author, duration, provenance, the pick reason) with an inline
player (`<audio controls>`), then the three questions — correct/incorrect verdict + reason
inline after each answer, plus an "Another track" button that asks the agent for the next pick.

### In-process enhancement notes

- Casual chat remains untouched: the tutor never needs to talk about the Lab unprompted.
- Audio never passes through our servers — the browser streams straight from archive.org.
- A track failing to stream at play time is a client retry: "Another track" re-picks.

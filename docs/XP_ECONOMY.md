# ASSET XP Economy (definition/roadmap)

XP is already earned by the grading pipeline (10 XP per correct graded answer,
`XP_PER_CORRECT` in `apps/api/app/services/progress_service.py`), and the
streak is derived from consecutive correct answers. **Today XP is display
only** — this document defines what it will *buy* so every future consumer
plugs into one coherent economy instead of inventing ad-hoc thresholds.

## Principles

1. **XP rewards correctness, not effort.** Only server-graded answers award
   XP; nothing else counts. This keeps it an honest signal of skill and is
   what lets other systems trust it (adaptive difficulty, teacher analytics).
2. **Varied practice is worth more than grinding one skill.** The bonus rules
   below deliberately value variety and retention, mirroring the spaced
   repetition model.
3. **XP never affects language level.** Level advancement stays driven by
   accuracy/mastery (`adaptive.evaluate_level_change`). XP is a meta-layer on
   top, never a shortcut.
4. **XP can never be lost.** Streaks break; XP balances never decrease.

## Tier definition (learner unlocks)

| Tier | XP required | Name | Unlocks |
|---|---|---|---|
| 0 | 0 | Explorer | Word-order games, chat quizzes, memory-tracked feedback |
| 1 | 300 | Steady | Photo practice (image attachment in chat), streak freeze on 1 missed day per week |
| 2 | 1,000 | Challenger | "Agent surprise" mode: the memory-driven planner picks the game the learner is avoiding; harder (B1+10) variants of every game kind |
| 3 | 2,500 | Anchor | Personal weakest-skill drill queue (spaced-review auto-assignments from progress agent insights) |
| 4 | 6,000 | Veteran | Teacher-referral badge + featured placements in classroom leaderboards (opt-in) |

## Bonus rules (award once per event, stack with the base 10)

| Event | Bonus | Rationale |
|---|---|---|
| Correct answer on the weakest skill | +10 | Rewards the agent's targeted direction, not comfort practice. |
| Practising a kind different from the previous activity | +5 | The memory-driven variety signal (`chat_service.last_activity_kind`) is worth saluting. |
| First attempt of a day | +5 | Habits beat cramming. |
| Photo-practice description accepted | +15 | Descriptive speaking/writing is the most expensive skill to get on your own. |
| All questions in one generated activity correct in a row | +25 | "Acing your own homework." |

## Future award sources (backlog, do not implement piecemeal)

--module completions assigned by a teacher (server-adjudicated, +20 per module),
- peer-review reactions in classes once classrooms get a social layer,
- auditability: every future award goes through `progress_service.award_xp(db,
  learner_id, amount, reason)` so the ledger stays one funnel and can be
  exported with the account data.

## Implementation status

- [x] Base XP: +10 per correct server-graded answer.
- [x] Photo practice shipped (chat attachments) — tier-1 gate can wire to
      `progress.xp >= 300` when unlock gating is added to the client.
- [ ] Tier gates in the client (`XP_TIERS` constant + gating in
      `HubTab`/`ProgressTab`).
- [ ] Bonus events writing through `progress_service.award_xp`.
- [ ] Parallel `TeacherEconomy` doc for teacher-side incentives.

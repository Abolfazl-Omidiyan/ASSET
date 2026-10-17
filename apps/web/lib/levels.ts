/**
 * The three proficiency levels — the single source of truth for how ASSET names,
 * colours and describes them.
 *
 * `detail` is the promise the Companion keeps: it is copied verbatim from the
 * tutor's voice rules in `apps/api/app/agents/orchestrator.py`, so the profile
 * screen can tell a learner exactly how their next reply will read.
 */

export type LevelTone = "success" | "brand" | "accent";

export interface LevelMeta {
  value: "Beginner" | "Intermediate" | "Advanced";
  cefr: string;
  tone: LevelTone;
  tagline: string;
  detail: string;
}

export const LEVELS: readonly LevelMeta[] = [
  {
    value: "Beginner",
    cefr: "A1–A2",
    tone: "success",
    tagline: "Short sentences, everyday words",
    detail:
      "The Companion keeps sentences to roughly a dozen words, uses high-frequency vocabulary and explains any new word inside the same sentence.",
  },
  {
    value: "Intermediate",
    cefr: "B1–B2",
    tone: "brand",
    tagline: "Everyday and professional language",
    detail:
      "The Companion mixes short and compound sentences, brings in about one idiom per reply and explains harder words in passing.",
  },
  {
    value: "Advanced",
    cefr: "C1–C2",
    tone: "accent",
    tagline: "Full nuance, idiom and register",
    detail:
      "Nothing is simplified. The Companion uses subordinate clauses and precise vocabulary, and pushes back on vague answers.",
  },
] as const;

/** Never throws: an unknown or missing level reads as Beginner. */
export function levelMeta(value?: string | null): LevelMeta {
  return LEVELS.find((level) => level.value === value) ?? LEVELS[0];
}

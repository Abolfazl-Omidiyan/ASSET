"use client";

/** A server-graded multiple-choice question, shared by the chat and the practice overlay. */

import { Loader2 } from "lucide-react";

import type { McqQuestion, QuestionState } from "./types";

/**
 * Normalise an option/answer for comparison: strip a leading "A) " marker and
 * ignore case and surrounding space. Models sometimes return the key as
 * "B) apple" while the options are plain "apple", which used to mean no option
 * was ever highlighted as correct.
 */
function normalize(value: string): string {
  return value.replace(/^[a-d0-9][).:\-\s]+/i, "").trim().toLowerCase();
}

export default function McqCard({
  question,
  index,
  state,
  onSelect,
  correctLabel = "🎉 Correct Answer!",
}: {
  question: McqQuestion;
  index: number;
  state?: QuestionState;
  onSelect: (option: string) => void;
  correctLabel?: string;
}) {
  const evaluated = Boolean(state?.evaluated);
  const pending = Boolean(state?.pending);
  const resolved = state?.resolvedAnswer ?? "";

  return (
    <div className="space-y-2.5 rounded-xl border border-indigo-500/30 bg-background/80 p-3.5">
      <p className="text-xs font-bold text-foreground">
        Q{index + 1}. {question.question}
      </p>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {question.options.map((opt, optIdx) => {
          let btnStyle =
            "border-border bg-surface text-muted hover:border-indigo-500/40 hover:bg-indigo-500/10";
          if (evaluated && !pending) {
            if (resolved && normalize(opt) === normalize(resolved)) {
              btnStyle =
                "border-emerald-500 bg-emerald-500/15 font-bold text-emerald-700 dark:text-emerald-300";
            } else if (opt === state?.selected) {
              btnStyle = "border-rose-500 bg-rose-500/15 text-rose-700 dark:text-rose-300";
            } else {
              btnStyle = "border-border bg-surface text-muted opacity-60";
            }
          } else if (pending && opt === state?.selected) {
            btnStyle =
              "border-indigo-500 bg-indigo-500/15 font-bold text-indigo-700 dark:text-indigo-200";
          }
          return (
            <button
              key={optIdx}
              type="button"
              disabled={evaluated}
              onClick={() => onSelect(opt)}
              className={`rounded-lg border px-3 py-2 text-left text-[11px] transition ${btnStyle}`}
            >
              {opt}
            </button>
          );
        })}
      </div>

      {pending && (
        <p className="flex items-center gap-1.5 pt-1 text-[11px] text-muted">
          <Loader2 className="h-3 w-3 animate-spin" />
          Grading your answer…
        </p>
      )}

      {evaluated && !pending && (
        <div className="mt-2 rounded-lg border border-border bg-surface-2 p-2.5 text-[11px]">
          <p
            className={`mb-0.5 font-bold ${
              state?.correct
                ? "text-emerald-600 dark:text-emerald-400"
                : "text-rose-600 dark:text-rose-400"
            }`}
          >
            {state?.correct
              ? correctLabel
              : `❌ Incorrect. Correct answer: ${resolved || "—"}`}
          </p>
          {state?.explanation && (
            <p className="mt-1 text-muted">
              <strong className="text-foreground">Explanation:</strong> {state.explanation}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

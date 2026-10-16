"use client";

/** A server-graded multiple-choice question, shared by the chat and the practice overlay. */

import type { McqQuestion, QuestionState } from "./types";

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
  return (
    <div className="space-y-2.5 rounded-xl border border-indigo-500/30 bg-background/80 p-3.5">
      <p className="text-xs font-bold text-foreground">
        Q{index + 1}. {question.question}
      </p>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {question.options.map((opt, optIdx) => {
          let btnStyle =
            "border-border bg-surface text-muted hover:border-indigo-500/40 hover:bg-indigo-500/10";
          if (state?.evaluated) {
            if (opt === state.resolvedAnswer) {
              btnStyle =
                "border-emerald-500 bg-emerald-500/15 font-bold text-emerald-700 dark:text-emerald-300";
            } else if (opt === state.selected) {
              btnStyle = "border-rose-500 bg-rose-500/15 text-rose-700 dark:text-rose-300";
            } else {
              btnStyle = "border-border bg-surface text-muted opacity-60";
            }
          }
          return (
            <button
              key={optIdx}
              type="button"
              disabled={Boolean(state?.evaluated)}
              onClick={() => onSelect(opt)}
              className={`rounded-lg border px-3 py-2 text-left text-[11px] transition ${btnStyle}`}
            >
              {opt}
            </button>
          );
        })}
      </div>

      {state?.evaluated && (
        <div className="mt-2 rounded-lg border border-border bg-surface-2 p-2.5 text-[11px]">
          <p
            className={`mb-0.5 font-bold ${
              state.correct
                ? "text-emerald-600 dark:text-emerald-400"
                : "text-rose-600 dark:text-rose-400"
            }`}
          >
            {state.correct ? correctLabel : `❌ Incorrect. Correct answer: ${state.resolvedAnswer}`}
          </p>
          {state.explanation && (
            <p className="mt-1 text-muted">
              <strong className="text-foreground">Explanation:</strong> {state.explanation}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

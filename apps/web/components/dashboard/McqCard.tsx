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
    <div className="space-y-2.5 rounded-xl border border-border bg-surface-2 p-3.5">
      <p className="text-xs font-bold text-foreground">
        <span className="me-1.5 font-mono text-[10px] text-muted">Q{index + 1}</span>
        {question.question}
      </p>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {question.options.map((opt, optIdx) => {
          let btnStyle =
            "border-border bg-surface text-muted hover:border-brand/40 hover:bg-brand-soft hover:text-foreground";
          if (evaluated && !pending) {
            if (resolved && normalize(opt) === normalize(resolved)) {
              btnStyle = "border-success bg-success-soft font-bold text-success";
            } else if (opt === state?.selected) {
              btnStyle = "border-danger bg-danger-soft text-danger";
            } else {
              btnStyle = "border-border bg-surface text-muted opacity-60";
            }
          } else if (pending && opt === state?.selected) {
            btnStyle = "border-brand bg-brand-soft font-bold text-brand-ink";
          }
          return (
            <button
              key={optIdx}
              type="button"
              disabled={evaluated}
              onClick={() => onSelect(opt)}
              className={`rounded-lg border px-3 py-2 text-start text-[11px] transition disabled:cursor-default ${btnStyle}`}
            >
              {opt}
            </button>
          );
        })}
      </div>

      {pending && (
        <p className="flex items-center gap-1.5 pt-1 text-[11px] text-muted" role="status">
          <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
          Grading your answer…
        </p>
      )}

      {evaluated && !pending && (
        <div className="mt-2 rounded-lg border border-border bg-surface p-2.5 text-[11px]">
          <p className={`mb-0.5 font-bold ${state?.correct ? "text-success" : "text-danger"}`}>
            {state?.correct
              ? correctLabel
              : resolved
                ? `❌ Incorrect. Correct answer: ${resolved}`
                : "❌ Incorrect."}
          </p>
          {state?.acceptedAlternative && (
            <p className="mt-1 text-success">
              Your order differs from the suggested one but reads grammatically — accepted.
            </p>
          )}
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

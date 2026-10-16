'use client';

import React, { useMemo, useState } from 'react';

import type { PublicQuestion } from '@/lib/api';

export interface WordOrderState {
  selected: string;
  evaluated: boolean;
  correct: boolean;
  resolvedAnswer: string;
  explanation?: string | null;
}

interface WordOrderGameProps {
  question: PublicQuestion;
  index: number;
  state?: WordOrderState;
  onSubmit: (sentence: string) => void;
}

/**
 * Drag-and-drop word-order game rendered inline in a chat bubble.
 *
 * Learners drag (or click, for keyboard/touch users) shuffled word tiles into
 * the answer strip to rebuild a sentence. The answer key never reaches the
 * browser: the assembled sentence is posted to the server for grading.
 */
export default function WordOrderGame({ question, index, state, onSubmit }: WordOrderGameProps) {
  const tokens = question.options;
  const [placed, setPlaced] = useState<number[]>([]);
  const [dragIdx, setDragIdx] = useState<number | null>(null);

  const evaluated = Boolean(state?.evaluated);
  const pool = useMemo(
    () => tokens.map((_, i) => i).filter((i) => !placed.includes(i)),
    [tokens, placed],
  );

  const place = (i: number) => {
    if (evaluated) return;
    setPlaced((prev) => (prev.includes(i) ? prev : [...prev, i]));
  };
  const remove = (i: number) => {
    if (evaluated) return;
    setPlaced((prev) => prev.filter((x) => x !== i));
  };

  const handleDrop = (e: React.DragEvent, target: 'answer' | 'pool') => {
    e.preventDefault();
    const raw = dragIdx ?? Number(e.dataTransfer.getData('text/plain'));
    setDragIdx(null);
    if (raw === null || Number.isNaN(raw)) return;
    if (target === 'answer') place(raw);
    else remove(raw);
  };

  const sentence = placed.map((i) => tokens[i]).join(' ');
  const canCheck = !evaluated && placed.length > 0 && pool.length === 0;

  const chipBase =
    'border px-2.5 py-1 rounded-lg text-[11px] font-medium transition select-none ' +
    'focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400';
  const poolChip = `${chipBase} bg-surface hover:bg-indigo-500/15 border-border text-foreground cursor-grab active:cursor-grabbing`;
  const placedChip = `${chipBase} ${
    evaluated
      ? state?.correct
        ? 'bg-emerald-500/20 border-emerald-500/60 text-emerald-700 dark:text-emerald-200'
        : 'bg-rose-500/20 border-rose-500/50 text-rose-700 dark:text-rose-200'
      : 'bg-indigo-500/20 border-indigo-500/40 text-indigo-700 dark:text-indigo-100 cursor-grabbing'
  }`;

  return (
    <div className="space-y-2.5 rounded-xl border border-indigo-500/30 bg-background/80 p-3.5">
      <p className="text-xs font-bold text-foreground">
        🧩 Q{index + 1}. {question.question || 'Arrange the words to make a sentence.'}
      </p>

      {/* Answer strip */}
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => handleDrop(e, 'answer')}
        aria-label="Your sentence"
        className={`min-h-[44px] flex flex-wrap items-center gap-1.5 p-2 rounded-lg border border-dashed transition ${
          evaluated
            ? 'border-transparent bg-surface-2'
            : 'border-indigo-500/40 bg-surface-2 hover:border-indigo-400/70'
        }`}
      >
        {placed.length === 0 && (
          <span className="px-1 text-[11px] text-muted">
            Drag words here, or tap them below — in the right order.
          </span>
        )}
        {placed.map((i) => (
          <button
            key={i}
            type="button"
            onClick={() => remove(i)}
            disabled={evaluated}
            aria-label={`Remove ${tokens[i]}`}
            className={placedChip}
          >
            {tokens[i]}
          </button>
        ))}
      </div>

      {/* Word pool */}
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => handleDrop(e, 'pool')}
        aria-label="Words to arrange"
        className="flex flex-wrap gap-1.5"
      >
        {pool.map((i) => (
          <button
            key={i}
            type="button"
            draggable={!evaluated}
            onDragStart={(e) => {
              setDragIdx(i);
              e.dataTransfer.setData('text/plain', String(i));
              e.dataTransfer.effectAllowed = 'move';
            }}
            onDragEnd={() => setDragIdx(null)}
            onClick={() => place(i)}
            disabled={evaluated}
            className={poolChip}
          >
            {tokens[i]}
          </button>
        ))}
      </div>

      {!evaluated && (
        <div className="flex items-center gap-2 pt-0.5">
          <button
            type="button"
            disabled={!canCheck}
            onClick={() => onSubmit(sentence)}
            className="px-3 py-1.5 rounded-lg text-[11px] font-bold bg-indigo-600 text-white hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed transition"
          >
            Check order
          </button>
          <button
            type="button"
            onClick={() => setPlaced([])}
            className="px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-surface-2 hover:bg-surface-2/70 border border-border text-muted transition"
          >
            Clear
          </button>
        </div>
      )}

      {state?.evaluated && (
        <div
          aria-live="polite"
          className="mt-1 p-2.5 bg-surface-2 border border-border rounded-lg text-[11px]"
        >
          <p className={`font-bold mb-0.5 ${state.correct ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>
            {state.correct
              ? '🎉 Perfect order!'
              : `❌ Not quite. Correct sentence: ${state.resolvedAnswer}`}
          </p>
          {state.explanation && (
            <p className="mt-1 text-muted">
              <strong className="text-foreground">Why:</strong> {state.explanation}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

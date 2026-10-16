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
  const poolChip = `${chipBase} bg-slate-900 hover:bg-indigo-600/30 border-white/10 text-slate-200 cursor-grab active:cursor-grabbing`;
  const placedChip = `${chipBase} ${
    evaluated
      ? state?.correct
        ? 'bg-emerald-600/25 border-emerald-500/60 text-emerald-200'
        : 'bg-rose-600/20 border-rose-500/50 text-rose-200'
      : 'bg-indigo-600/25 border-indigo-500/40 text-indigo-100 cursor-grabbing'
  }`;

  return (
    <div className="bg-slate-950/80 border border-indigo-500/30 p-3.5 rounded-xl space-y-2.5">
      <p className="font-bold text-white text-xs">
        🧩 Q{index + 1}. {question.question || 'Arrange the words to make a sentence.'}
      </p>

      {/* Answer strip */}
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => handleDrop(e, 'answer')}
        aria-label="Your sentence"
        className={`min-h-[44px] flex flex-wrap items-center gap-1.5 p-2 rounded-lg border border-dashed transition ${
          evaluated
            ? 'border-transparent bg-slate-900/60'
            : 'border-indigo-500/40 bg-slate-900/60 hover:border-indigo-400/70'
        }`}
      >
        {placed.length === 0 && (
          <span className="text-[11px] text-slate-500 px-1">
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
            className="px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 border border-white/10 text-slate-300 transition"
          >
            Clear
          </button>
        </div>
      )}

      {state?.evaluated && (
        <div
          aria-live="polite"
          className="mt-1 p-2.5 bg-slate-900 border border-white/10 rounded-lg text-[11px]"
        >
          <p className={`font-bold mb-0.5 ${state.correct ? 'text-emerald-400' : 'text-rose-400'}`}>
            {state.correct
              ? '🎉 Perfect order!'
              : `❌ Not quite. Correct sentence: ${state.resolvedAnswer}`}
          </p>
          {state.explanation && (
            <p className="text-slate-400 mt-1">
              <strong className="text-slate-300">Why:</strong> {state.explanation}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

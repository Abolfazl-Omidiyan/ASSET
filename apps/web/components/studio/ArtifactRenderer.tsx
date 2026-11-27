'use client';
import { useState } from 'react';

type Artifact = Record<string, unknown> | null | undefined;

export function ArtifactRenderer({ artifact, moduleType }: { artifact: Artifact; moduleType: string }) {
  if (!artifact) return <div className="text-xs text-muted">No structured artifact.</div>;
  const type = String(artifact.type ?? moduleType);
  if (type === 'flashcard') {
    const cards = (artifact.cards as { front: string; back: string }[]) ?? [];
    return (
      <div className="space-y-2">
        {cards.map((c, i) => (
          <div key={i} className="rounded-xl border border-border bg-surface-2 p-3">
            <div className="text-xs font-bold">{c.front}</div>
            <div className="text-xs text-muted">{c.back}</div>
          </div>
        ))}
      </div>
    );
  }
  if (type === 'quiz') {
    const qs = (artifact.questions as { question: string; options?: string[] }[]) ?? [];
    return (
      <div className="space-y-2">
        {qs.map((q, i) => (
          <div key={i} className="rounded-xl border border-border bg-surface-2 p-3">
            <div className="text-xs font-bold">{q.question}</div>
            <ul className="mt-1 list-disc pl-4 text-xs text-muted">
              {(q.options ?? []).map((o, j) => <li key={j}>{o}</li>)}
            </ul>
          </div>
        ))}
      </div>
    );
  }
  if (type === 'game') {
    const rounds = (artifact.rounds as { prompt: string; answer: string }[]) ?? [];
    return (
      <div className="space-y-2">
        <div className="text-xs font-bold">{String(artifact.title ?? 'Game')}</div>
        <div className="text-xs text-muted">{String(artifact.rules ?? '')}</div>
        {rounds.map((r, i) => (
          <div key={i} className="rounded-xl border border-border bg-surface-2 p-3">
            <div className="text-xs">{r.prompt}</div>
            <div className="text-xs text-muted">Answer: {r.answer}</div>
          </div>
        ))}
      </div>
    );
  }
  if (type === 'exam') {
    const sections = (artifact.sections as { title: string; questions?: { question: string }[] }[]) ?? [];
    return (
      <div className="space-y-2">
        {sections.map((s, i) => (
          <div key={i} className="rounded-xl border border-border bg-surface-2 p-3">
            <div className="text-xs font-bold">{s.title}</div>
            {(s.questions ?? []).map((q, j) => <div key={j} className="text-xs text-muted">{q.question}</div>)}
          </div>
        ))}
      </div>
    );
  }
  // mini_app
  return (
    <div className="space-y-2">
      <div className="text-xs font-bold">{String(artifact.title ?? 'Mini-App')}</div>
      <div className="text-xs text-muted">{String(artifact.task ?? '')}</div>
      <pre className="overflow-auto rounded-xl border border-border bg-surface-2 p-3 text-[10px]">{JSON.stringify(artifact, null, 2)}</pre>
    </div>
  );
}
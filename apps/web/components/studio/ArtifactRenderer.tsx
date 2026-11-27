'use client';
import { useState } from 'react';

type Artifact = Record<string, unknown> | null | undefined;

function Flashcards({ cards }: { cards: { front: string; back: string }[] }) {
  const [idx, setIdx] = useState(0);
  const [flipped, setFlipped] = useState(false);
  if (!cards.length) return <div className="text-xs text-muted">No cards.</div>;
  const c = cards[idx];
  return (
    <div className="space-y-3">
      <div onClick={() => setFlipped(!flipped)} className="cursor-pointer rounded-2xl border border-border bg-surface-2 p-6 text-center">
        <div className="text-sm font-bold">{flipped ? c.back : c.front}</div>
        <div className="mt-2 text-[10px] text-muted">{flipped ? 'Back' : 'Front'} — click to flip</div>
      </div>
      <div className="flex items-center justify-between text-xs">
        <button onClick={() => { setIdx(Math.max(0, idx - 1)); setFlipped(false); }} disabled={idx === 0} className="rounded-lg border border-border px-3 py-1 disabled:opacity-40">Prev</button>
        <span className="text-muted">{idx + 1}/{cards.length}</span>
        <button onClick={() => { setIdx(Math.min(cards.length - 1, idx + 1)); setFlipped(false); }} disabled={idx === cards.length - 1} className="rounded-lg border border-border px-3 py-1 disabled:opacity-40">Next</button>
      </div>
    </div>
  );
}

function Game({ artifact }: { artifact: Record<string, unknown> }) {
  const rounds = (artifact.rounds as { prompt: string; answer: string }[]) ?? [];
  const [i, setI] = useState(0);
  const [input, setInput] = useState('');
  const [score, setScore] = useState(0);
  const [feedback, setFeedback] = useState('');
  const [done, setDone] = useState(false);
  if (!rounds.length) return <div className="text-xs text-muted">No rounds.</div>;
  if (done) return (
    <div className="space-y-2 text-center">
      <div className="text-sm font-bold">Finished! Score {score}/{rounds.length}</div>
      <button onClick={() => { setI(0); setInput(''); setScore(0); setFeedback(''); setDone(false); }} className="rounded-lg border border-border px-3 py-1 text-xs">Restart</button>
    </div>
  );
  const r = rounds[i];
  const submit = () => {
    if (input.trim().toLowerCase() === r.answer.trim().toLowerCase()) { setScore(score + 1); setFeedback('Correct!'); }
    else { setFeedback(`Wrong. Answer: ${r.answer}`); }
    if (i + 1 < rounds.length) setI(i + 1); else setDone(true);
    setInput('');
  };
  return (
    <div className="space-y-3">
      <div className="text-xs font-bold">{String(artifact.title ?? 'Game')}</div>
      <div className="text-xs text-muted">{String(artifact.rules ?? '')}</div>
      <div className="rounded-xl border border-border bg-surface-2 p-4">
        <div className="text-sm">{r.prompt}</div>
        <input value={input} onChange={(e) => setInput(e.target.value)} className="mt-2 w-full rounded-lg border border-border bg-surface px-3 py-1 text-xs" />
        <button onClick={submit} className="mt-2 rounded-lg border border-border px-3 py-1 text-xs">Submit</button>
        {feedback && <div className="mt-2 text-xs">{feedback}</div>}
      </div>
      <div className="text-xs text-muted">Round {i + 1}/{rounds.length} · Score {score}</div>
    </div>
  );
}

export function ArtifactRenderer({ artifact, moduleType }: { artifact: Artifact; moduleType: string }) {
  if (!artifact) return <div className="text-xs text-muted">No structured artifact.</div>;
  const type = String(artifact.type ?? moduleType);
  if (type === 'flashcard') {
    const cards = (artifact.cards as { front: string; back: string }[]) ?? [];
    return <Flashcards cards={cards} />;
  }
  if (type === 'game') return <Game artifact={artifact} />;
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
  const vocab = (artifact.vocabulary as { term?: string; definition?: string }[]) ?? [];
  return (
    <div className="space-y-3">
      <div className="text-sm font-bold">{String(artifact.title ?? 'Mini-App')}</div>
      <div className="text-xs text-muted">{String(artifact.instructions ?? artifact.task ?? '')}</div>
      {vocab.length > 0 && (
        <div className="rounded-xl border border-border bg-surface-2 p-3">
          <div className="text-xs font-bold mb-1">Vocabulary</div>
          <ul className="list-disc pl-4 text-xs text-muted">
            {vocab.map((v, i) => <li key={i}>{String(v.term)}: {String(v.definition)}</li>)}
          </ul>
        </div>
      )}
      {artifact.visual ? <pre className="overflow-auto rounded-xl border border-border bg-surface-2 p-3 text-[10px]">{JSON.stringify(artifact.visual)}</pre> : null}
    </div>
  );
}
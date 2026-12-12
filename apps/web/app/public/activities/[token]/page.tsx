'use client';
import { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api, type AssessmentResult, type PublicActivityResponse } from '@/lib/api';
import { isAuthenticated } from '@/lib/auth';
import { ArtifactRenderer } from '@/components/studio/ArtifactRenderer';

export default function PublicActivityPage() {
  const params = useParams();
  const token = String(params?.token ?? '');
  const [data, setData] = useState<PublicActivityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [attemptId, setAttemptId] = useState<number | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<AssessmentResult | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!token) return;
    let active = true;
    api.content.publicActivity(token).then((d) => { if (active) setData(d); }).catch(() => { if (active) setError('Activity not found or unavailable.'); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  const isAssessment = data?.module_type === 'quiz' || data?.module_type === 'exam';
  const questions = (data?.artifact?.questions as { id: string; question: string; options?: string[] }[]) ?? [];

  const start = async () => {
    if (!isAuthenticated()) { window.location.href = `/login?next=/public/activities/${token}`; return; }
    if (!data) return;
    try {
      const res = await api.content.startAssessment(token, data.published_version_id);
      setAttemptId(res.attempt_id);
    } catch {
      setError('Could not start assessment.');
    }
  };

  const submit = async () => {
    if (!attemptId) return;
    setSubmitting(true);
    try {
      const ans = Object.entries(answers).map(([question_id, answer]) => ({ question_id, answer }));
      const res = await api.content.submitAssessment(attemptId, ans);
      setResult(res.result);
    } catch {
      setError('Submission failed.');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) return <div className="p-6 text-xs text-muted">Loading…</div>;
  if (error || !data) return <div className="p-6 text-xs text-muted">{error || 'Activity not found.'}</div>;

  return (
    <div className="mx-auto max-w-3xl p-6 space-y-4">
      <h1 className="text-lg font-bold">{data.title}</h1>
      <div className="text-xs text-muted">{data.level} · {data.module_type}</div>
      {data.body && <div className="text-xs whitespace-pre-wrap">{data.body}</div>}
      {data.artifact && (
        <ArtifactRenderer
          artifact={data.artifact}
          moduleType={data.module_type}
          mode="learner"
          evaluateGameRound={(roundIndex, answer) => api.content.evaluateGameRound(token, roundIndex, answer, data.published_version_id)}
        />
      )}

      {isAssessment && !attemptId && !result && (
        <button onClick={start} className="rounded-xl border border-border bg-surface-2 px-4 py-2 text-xs font-semibold">Start assessment</button>
      )}

      {attemptId && !result && (
        <div className="space-y-3">
          {questions.map((q) => (
            <div key={q.id} className="rounded-xl border border-border bg-surface-2 p-3">
              <div className="text-xs font-bold">{q.question}</div>
              <div className="mt-2 space-y-1">
                {(q.options ?? []).map((o, i) => (
                  <label key={i} className="flex items-center gap-2 text-xs">
                    <input type="radio" name={q.id} value={o} checked={answers[q.id] === o} onChange={() => setAnswers((p) => ({ ...p, [q.id]: o }))} />
                    {o}
                  </label>
                ))}
              </div>
            </div>
          ))}
          <button onClick={submit} disabled={submitting} className="rounded-xl border border-border bg-surface-2 px-4 py-2 text-xs font-semibold disabled:opacity-50">{submitting ? 'Submitting…' : 'Submit'}</button>
        </div>
      )}

      {result && (
        <div className="rounded-xl border border-border bg-surface-2 p-4 text-xs">
          <div className="font-bold">Result</div>
          <div>Score: {Math.round((result.score ?? 0) * 100)}%</div>
        </div>
      )}
    </div>
  );
}
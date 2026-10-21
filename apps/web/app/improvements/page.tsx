'use client';

/**
 * Agent Self-Improvement console (Phase 8C/8D).
 *
 * Teachers/admins see the whole loop in one place: captured feedback signals,
 * mined proposal statuses, golden-eval trends and — the core of 8C — the
 * versioned prompt registry and active policy parameters. Safe graduated
 * proposals apply automatically; prompt rewrites wait here for a human.
 */

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  CircleCheck,
  CircleX,
  Gauge,
  Play,
  RefreshCw,
  ShieldQuestion,
  Wand2,
} from 'lucide-react';

import { api, ApiError, isEvalBatchStart, type ImprovementsSnapshot } from '@/lib/api';
import { isAuthenticated } from '@/lib/auth';
import AppShell from '@/components/layout/AppShell';
import { Card, CardHeader } from '@/components/ui/Card';
import Button from '@/components/ui/Button';
import Badge from '@/components/ui/Badge';
import Alert from '@/components/ui/Alert';
import EmptyState from '@/components/ui/EmptyState';
import IconTile from '@/components/ui/IconTile';
import PageHeader from '@/components/ui/PageHeader';
import ProgressBar from '@/components/ui/ProgressBar';

const PROPOSAL_TONES: Record<string, 'brand' | 'success' | 'warning' | 'neutral' | 'danger'> = {
  proposed: 'warning',
  applied_automatically: 'success',
  applied: 'success',
  rejected: 'neutral',
};

const KIND_LABELS: Record<string, string> = {
  policy_focus: 'Focus policy',
  error_memory_focus: 'Error-memory policy',
  prompt_suggestion: 'Prompt revision (needs review)',
};

export default function ImprovementsPage() {
  const router = useRouter();
  const [snapshot, setSnapshot] = useState<ImprovementsSnapshot | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [templateDraft, setTemplateDraft] = useState<{ id: number; key: string; text: string } | null>(null);

  const load = useCallback(async () => {
    setError('');
    try {
      const data = await api.improvements.snapshot();
      setSnapshot(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load the improvement state.');
    }
  }, []);

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace('/login');
      return;
    }
    // Data load must set state only in the continuation (react-hooks lint).
    let alive = true;
    api.improvements
      .snapshot()
      .then((data) => {
        if (alive) setSnapshot(data);
      })
      .catch((err) => {
        if (alive) {
          setError(err instanceof ApiError ? err.message : 'Could not load the improvement state.');
        }
      });
    return () => {
      alive = false;
    };
  }, [router]);

  const run = async (key: string, todo: () => Promise<void>) => {
    setBusy(key);
    setError('');
    setNotice('');
    try {
      await todo();
    } finally {
      setBusy('');
    }
  };

  const reflect = () =>
    run('reflect', async () => {
      const result = await api.improvements.reflect();
      setNotice(
        `Reflection complete: ${result.created} new proposal(s), ${result.applied_automatically} applied automatically.`,
      );
      await load();
    });

  const runEvals = () =>
    run('evals', async () => {
      const started = await api.improvements.runEvals({ judge: false });
      if (!isEvalBatchStart(started)) {
        setNotice(
          `Eval suite: ${started.passed}/${started.runs} golden cases passed (avg ${started.avg_score ?? '—'}).`,
        );
        await load();
        return;
      }
      // Full suite: cases run one real model turn each, so the suite lives in
      // a background batch and the page follows it until it settles.
      setNotice(`Eval suite running: 0/${started.cases_total} cases…`);
      for (;;) {
        await new Promise((resolve) => setTimeout(resolve, 2000));
        const state = await api.improvements.evalBatch(started.batch_id);
        if (state.status === 'error') {
          throw new Error(state.error || 'The eval suite failed.');
        }
        if (state.status === 'running') {
          setNotice(`Eval suite running: ${state.cases_done}/${state.cases_total} cases…`);
          continue;
        }
        const done = state.results;
        setNotice(
          done
            ? `Eval suite: ${done.passed}/${done.runs} golden cases passed (avg ${done.avg_score ?? '—'}).`
            : 'Eval suite finished.',
        );
        break;
      }
      await load();
    });

  const decide = async (proposalId: number, decision: 'apply' | 'reject', template?: string, notes?: string) =>
    run(`decide-${proposalId}`, async () => {
      await api.improvements.decide({ proposal_id: proposalId, decision, template, notes });
      setNotice(decision === 'apply' ? 'Proposal applied and versioned.' : 'Proposal rejected.');
      setTemplateDraft(null);
      await load();
    });

  const activatePrompt = (key: string, version: number) =>
    run(`prompt-${key}-${version}`, async () => {
      await api.improvements.activatePrompt(key, version);
      setNotice(`Prompt ${key} v${version} is now active.`);
      await load();
    });

  const evals = snapshot?.evals;
  const passRate =
    evals && evals.total_runs > 0 ? Math.round((evals.passed / evals.total_runs) * 100) : null;

  return (
    <AppShell active="improvements">
      <PageHeader
        className="mb-6"
        title="Agent Self-Improvement"
        subtitle="The loop that makes the tutor measurably better: capture feedback, golden-test changes, and version every prompt and policy it ships."
        actions={
          <>
            <Button
              size="sm"
              variant="secondary"
              onClick={runEvals}
              loading={busy === 'evals'}
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              Run evals
            </Button>
            <Button size="sm" onClick={reflect} loading={busy === 'reflect'}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Reflect on signals
            </Button>
          </>
        }
      />

      {error && (
        <div className="mb-4">
          <Alert tone="error">{error}</Alert>
        </div>
      )}
      {notice && (
        <div className="mb-4">
          <Alert tone="success">{notice}</Alert>
        </div>
      )}

      {!snapshot ? (
        <Card className="p-6">
          <EmptyState
            icon={<Gauge className="h-6 w-6" aria-hidden="true" />}
            title="Loading the improvement state…"
            description="Fetching feedback counts, proposals, eval trends and the prompt registry."
          />
        </Card>
      ) : (
        <div className="space-y-6">
          {/* Trend strip */}
          <div className="grid gap-4 md:grid-cols-3">
            <Card className="p-5">
              <div className="flex items-center gap-3">
                <IconTile tone="brand">
                  <Gauge className="h-5 w-5" aria-hidden="true" />
                </IconTile>
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-wider text-muted">
                    Golden-eval pass rate
                  </p>
                  <p className="text-xl font-extrabold text-foreground">
                    {passRate === null ? '—' : `${passRate}%`}
                  </p>
                  <p className="text-[11px] text-muted">
                    {evals?.passed ?? 0}/{evals?.total_runs ?? 0} runs passed
                    {evals?.avg_score != null ? ` · avg ${evals.avg_score}` : ''}
                  </p>
                </div>
              </div>
            </Card>
            <Card className="p-5">
              <div className="flex items-center gap-3">
                <IconTile tone="success">
                  <CircleCheck className="h-5 w-5" aria-hidden="true" />
                </IconTile>
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-wider text-muted">
                    14-day feedback
                  </p>
                  <p className="text-xl font-extrabold text-foreground">
                    👍 {snapshot.feedback.by_kind.thumb_up ?? 0} · 👎 {snapshot.feedback.by_kind.thumb_down ?? 0}
                  </p>
                  <p className="text-[11px] text-muted">{snapshot.feedback.total} event(s) captured</p>
                </div>
              </div>
            </Card>
            <Card className="p-5">
              <div className="flex items-center gap-3">
                <IconTile tone="warning">
                  <ShieldQuestion className="h-5 w-5" aria-hidden="true" />
                </IconTile>
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-wider text-muted">
                    Open proposals
                  </p>
                  <p className="text-xl font-extrabold text-foreground">
                    {snapshot.proposals.filter((p) => p.status === 'proposed').length}
                  </p>
                  <p className="text-[11px] text-muted">
                    {snapshot.proposals.filter((p) => p.status === 'applied_automatically').length} auto-applied
                  </p>
                </div>
              </div>
            </Card>
          </div>

          {/* Proposals */}
          <Card className="p-6">
            <CardHeader
              icon={<Wand2 className="h-5 w-5" aria-hidden="true" />}
              title={<span className="text-base">Improvement proposals</span>}
              description="Mined from mastery scores, stored error memories and thumbs-down waves. Policy changes apply automatically (reversible); prompt rewrites wait for your review."
            />
            {snapshot.proposals.length === 0 ? (
              <div className="mt-5">
                <EmptyState
                  icon={<RefreshCw className="h-6 w-6" aria-hidden="true" />}
                  title="No proposals yet"
                  description="Run “Reflect on signals” after learners have been practising — the miner needs outcomes to point at."
                />
              </div>
            ) : (
              <ul className="mt-5 space-y-3">
                {snapshot.proposals.map((p) => (
                  <li key={p.id} className="rounded-2xl border border-border bg-surface-2 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-2">
                        <Badge tone={PROPOSAL_TONES[p.status] ?? 'neutral'}>{p.status.replace('_', ' ')}</Badge>
                        <span className="text-xs font-bold text-foreground">
                          {KIND_LABELS[p.kind] ?? p.kind}
                          {p.payload?.skill ? ` · ${p.payload.skill}` : ''}
                        </span>
                      </div>
                      {p.status === 'proposed' && (
                        <div className="flex items-center gap-2">
                          {p.kind === 'prompt_suggestion' ? (
                            busy !== `decide-${p.id}` && (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() =>
                                  setTemplateDraft({ id: p.id, key: String(p.payload?.key ?? 'tutor.rules'), text: '' })
                                }
                              >
                                Review &amp; revise
                              </Button>
                            )
                          ) : (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => decide(p.id, 'apply')}
                              loading={busy === `decide-${p.id}`}
                            >
                              Apply
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => decide(p.id, 'reject')}
                            loading={busy === `decide-${p.id}`}
                          >
                            <CircleX className="h-3.5 w-3.5" aria-hidden="true" />
                            Reject
                          </Button>
                        </div>
                      )}
                    </div>
                    <p className="mt-2 text-[11px] leading-relaxed text-muted">{p.rationale}</p>
                    {templateDraft?.id === p.id && (
                      <div className="mt-3 space-y-2">
                        <label className="block text-[10px] font-bold uppercase tracking-wider text-muted">
                          New {templateDraft.key} template
                        </label>
                        <textarea
                          value={templateDraft.text}
                          onChange={(e) => setTemplateDraft({ ...templateDraft, text: e.target.value })}
                          rows={6}
                          className="w-full rounded-xl border border-border bg-surface p-3 text-xs text-foreground outline-none focus:border-brand"
                        />
                        <div className="flex items-center gap-2">
                          <Button
                            size="sm"
                            onClick={() =>
                              decide(p.id, 'apply', templateDraft.text, 'Applied from improvements console')
                            }
                            disabled={!templateDraft.text.trim()}
                            loading={busy === `decide-${p.id}`}
                          >
                            Apply versioned template
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => setTemplateDraft(null)}>
                            Cancel
                          </Button>
                        </div>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {/* Golden evals */}
          <Card className="p-6">
            <CardHeader
              icon={<Play className="h-5 w-5" aria-hidden="true" />}
              title={<span className="text-base">Golden-eval cases</span>}
              description="Each run scores deterministic checks on the tutor's real turns — payload shape, no forced quizzes, gradeable questions. A failed run points at the live regression."
            />
            {evals && evals.cases.length > 0 ? (
              <div className="mt-5 space-y-4">
                <ul className="space-y-2">
                  {evals.cases.map((c) => (
                    <li
                      key={c.case_id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border px-4 py-2.5"
                    >
                      <span className="text-xs font-semibold text-foreground">{c.case_name}</span>
                      <span className="flex items-center gap-3 text-[11px] text-muted">
                        <span>
                          {c.passed}/{c.runs} passed
                        </span>
                        <span className="font-mono">last {c.last_score ?? '—'}</span>
                        <Badge tone={c.runs > 0 && c.passed === c.runs ? 'success' : 'warning'}>
                          {c.runs === 0 ? 'not run' : c.passed === c.runs ? 'stable' : 'flaky'}
                        </Badge>
                      </span>
                    </li>
                  ))}
                </ul>
                {evals.recent.length > 0 && (
                  <div>
                    <h4 className="mb-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
                      Recent runs
                    </h4>
                    <ul className="space-y-2">
                      {evals.recent.slice(0, 8).map((r) => (
                        <li
                          key={r.id}
                          className="rounded-xl border border-border px-4 py-2.5 text-[11px] text-muted"
                        >
                          <span className="me-2 font-semibold text-foreground">{r.case_name}</span>
                          <span className="me-2 font-mono">score {r.score}</span>
                          {r.checks.map((chk) => (
                            <span
                              key={chk.check}
                              className={`me-2 ${chk.passed ? 'text-success' : 'text-danger'}`}
                            >
                              {chk.passed ? '✓' : '✗'}
                              {chk.check}
                            </span>
                          ))}
                          <span className="text-muted/70">{r.created_at?.slice(0, 19).replace('T', ' ')}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <div className="mt-5">
                <EmptyState
                  icon={<Play className="h-6 w-6" aria-hidden="true" />}
                  title="No eval runs yet"
                  description="Run the suite — five golden cases exercise the tutor's chat, quiz and teacher paths."
                />
              </div>
            )}
          </Card>

          {/* Prompt registry */}
          <Card className="p-6">
            <CardHeader
              icon={<Wand2 className="h-5 w-5" aria-hidden="true" />}
              title={<span className="text-base">Versioned prompt registry</span>}
              description="Prompts are data now. The live version renders at request time; activating another version reverts instantly."
            />
            <div className="mt-5 space-y-3">
              {snapshot.prompts.length === 0 && (
                <p className="text-[11px] text-muted">Registry seeded on first eval/reflect run.</p>
              )}
              {Object.entries(
                snapshot.prompts.reduce<Record<string, typeof snapshot.prompts>>((acc, row) => {
                  acc[row.key] = acc[row.key] ? [...acc[row.key], row] : [row];
                  return acc;
                }, {}),
              ).map(([key, rows]) => (
                <div key={key} className="rounded-2xl border border-border p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[11px] font-bold text-foreground">{key}</span>
                    {rows.map((row) => (
                      <button
                        key={`${row.key}-${row.version}-${row.id ?? 'default'}`}
                        type="button"
                        disabled={row.active}
                        onClick={() => row.id && activatePrompt(key, row.version)}
                        className={`rounded-lg border px-2.5 py-1 text-[10px] font-semibold transition ${
                          row.active
                            ? 'border-brand bg-brand-soft text-brand-ink'
                            : 'border-border text-muted hover:border-brand/40 hover:text-brand-ink disabled:cursor-default'
                        }`}
                      >
                        v{row.version}
                        {row.id === null ? ' (code)' : ''}
                        {row.active ? ' · live' : ''}
                      </button>
                    ))}
                  </div>
                  <pre className="mt-2 max-h-24 overflow-y-auto whitespace-pre-wrap rounded-xl bg-surface-2 p-3 text-[10px] leading-relaxed text-muted">
                    {(rows.find((r) => r.active) ?? rows[0]).template}
                  </pre>
                </div>
              ))}
            </div>
          </Card>

          {/* Policy history */}
          <Card className="p-6">
            <CardHeader
              icon={<RefreshCw className="h-5 w-5" aria-hidden="true" />}
              title={<span className="text-base">Policy versions</span>}
              description="Small, clamped per-skill focus bias that steers generated activities. The active row is what the directive builder reads."
            />
            {snapshot.policy.length === 0 ? (
              <p className="mt-5 text-[11px] text-muted">
                No policy versions yet — reflecting after practice accumulates will mint v1.
              </p>
            ) : (
              <ul className="mt-5 space-y-2">
                {snapshot.policy.map((row) => {
                  const bias = row.params.difficulty_bias ?? {};
                  const topSkills = Object.entries(bias)
                    .sort((a, b) => b[1] - a[1])
                    .slice(0, 4);
                  return (
                    <li
                      key={row.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border px-4 py-2.5"
                    >
                      <span className="flex items-center gap-2 text-xs text-foreground">
                        <Badge tone={row.active ? 'success' : 'neutral'}>
                          {row.active ? 'live' : 'v' + row.version}
                        </Badge>
                        <span className="font-mono text-[11px]">v{row.version}</span>
                        <span className="text-[11px] text-muted">
                          {topSkills.map(([s, v]) => `${s} +${Math.round(v * 100)}%`).join(' · ') || 'no biases'}
                        </span>
                      </span>
                      {row.note && (
                        <span className="max-w-[40ch] truncate text-[10px] text-muted">{row.note}</span>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          <ProgressBar value={100} tone="brand" size="sm" label="8C/8D loop online" />
        </div>
      )}
    </AppShell>
  );
}

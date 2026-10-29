'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { BarChart2, ClipboardList, Plus, RefreshCw, Users } from 'lucide-react';

import {
  api,
  ApiError,
  type Assignment,
  type ClassAnalytics,
  type Classroom,
  type ContentModule,
} from '@/lib/api';
import { getUser, isAuthenticated } from '@/lib/auth';
import { useI18n } from '@/lib/i18n/provider';
import AppShell from '@/components/layout/AppShell';
import { Card, CardHeader, StatCard } from '@/components/ui/Card';
import Button from '@/components/ui/Button';
import Badge from '@/components/ui/Badge';
import Alert from '@/components/ui/Alert';
import EmptyState from '@/components/ui/EmptyState';
import PageHeader from '@/components/ui/PageHeader';
import { SelectField, TextField } from '@/components/ui/Field';

export default function ClassroomPage() {
  const router = useRouter();
  const { t } = useI18n();

  const [classes, setClasses] = useState<Classroom[]>([]);
  const [modules, setModules] = useState<ContentModule[]>([]);
  const [selected, setSelected] = useState<Classroom | null>(null);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [analytics, setAnalytics] = useState<ClassAnalytics | null>(null);

  const [newName, setNewName] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [moduleToAssign, setModuleToAssign] = useState<string>('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace('/login');
      return;
    }
    const user = getUser();
    if (user && !['teacher', 'admin'].includes(String(user.role))) {
      router.replace('/dashboard');
      return;
    }
  }, [router]);

  const refreshClasses = useCallback(async () => {
    try {
      const list = await api.classroom.list();
      setClasses(list);
      return list;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load classes.');
      return [];
    }
  }, []);

  const loadClassDetail = useCallback(async (classroom: Classroom) => {
    setSelected(classroom);
    setAnalytics(null);
    setAssignments([]);
    try {
      const [a, an] = await Promise.all([
        api.classroom.assignments(classroom.id),
        api.classroom.analytics(classroom.id),
      ]);
      setAssignments(a);
      setAnalytics(an);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load class details.');
    }
  }, []);

  useEffect(() => {
    void (async () => {
      const list = await refreshClasses();
      try {
        const all = await api.content.list();
        setModules(all.filter((m) => m.status === 'published'));
      } catch {
        /* best effort */
      }
      if (list.length > 0) await loadClassDetail(list[0]);
    })();
  }, [refreshClasses, loadClassDetail]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setBusy(true);
    setError('');
    try {
      const created = await api.classroom.create({ name: newName, description: newDesc });
      setNewName('');
      setNewDesc('');
      await refreshClasses();
      await loadClassDetail(created);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not create the class.');
    } finally {
      setBusy(false);
    }
  };

  const handleAssign = async () => {
    if (!selected || !moduleToAssign) return;
    setBusy(true);
    setError('');
    try {
      await api.classroom.assign(selected.id, { module_id: Number(moduleToAssign) });
      setModuleToAssign('');
      await loadClassDetail(selected);
      await refreshClasses();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not assign the module.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <AppShell active="classroom">
      <PageHeader
        className="mb-6"
        title={t('classroom.title', 'Classroom Control')}
        subtitle="Create classes, assign published modules and monitor real analytics"
        actions={
          <Badge tone="brand">
            <Users className="h-3 w-3" />
            {classes.length} {classes.length === 1 ? 'class' : 'classes'}
          </Badge>
        }
      />

      {error && (
        <Alert tone="error" className="mb-6">
          {error}
        </Alert>
      )}

      <Card className="mb-6 p-5">
        <CardHeader
          icon={<Users className="h-4 w-4" />}
          title={<span className="text-sm">How to connect with learners</span>}
        />
        <ol className="mt-3 space-y-2 text-xs leading-relaxed text-muted">
          <li><strong className="text-foreground">1. Create a class</strong> — give it a name (e.g. &quot;Business English A2&quot;) and an optional description.</li>
          <li><strong className="text-foreground">2. Share the class code</strong> — learners enter it in their Learning Hub to join.</li>
          <li><strong className="text-foreground">3. Generate &amp; publish modules</strong> — use the Teacher Studio to create quizzes, readings, listening, flashcards or mini-apps, then publish them.</li>
          <li><strong className="text-foreground">4. Assign modules</strong> — pick a published module from the dropdown below and click Assign. It appears in every learner&apos;s hub.</li>
          <li><strong className="text-foreground">5. Track progress</strong> — the Assignments card shows completion rates and learner counts per module.</li>
        </ol>
      </Card>

      <main className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {/* Left: classes + create */}
          <section className="space-y-6">
            <Card className="p-5">
              <CardHeader
                icon={<Plus className="h-4 w-4" />}
                title={<span className="text-sm">New class</span>}
              />
              <form onSubmit={handleCreate} className="mt-4 space-y-3">
                <TextField
                  id="class-name"
                  label="Class name"
                  placeholder="e.g. Business English A2"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                />
                <TextField
                  id="class-desc"
                  label="Short description"
                  placeholder="Optional"
                  value={newDesc}
                  onChange={(e) => setNewDesc(e.target.value)}
                />
                <Button type="submit" loading={busy} size="lg">
                  Create class
                </Button>
              </form>
            </Card>

            <Card className="p-5">
              <CardHeader
                icon={<Users className="h-4 w-4" />}
                title={<span className="text-sm">Your classes</span>}
                actions={<Badge tone="neutral">{classes.length}</Badge>}
              />
              <div className="mt-4 space-y-2">
                {classes.length === 0 && (
                  <p className="text-xs text-muted">
                    No classes yet — create one to get a join code.
                  </p>
                )}
                {classes.map((c) => {
                  const active = selected?.id === c.id;
                  return (
                    <button
                      key={c.id}
                      onClick={() => loadClassDetail(c)}
                      aria-current={active || undefined}
                      className={`w-full rounded-xl border p-3 text-start transition ${
                        active
                          ? 'border-indigo-500/50 bg-indigo-500/10'
                          : 'border-border bg-surface-2 hover:border-indigo-500/30 hover:bg-surface'
                      }`}
                    >
                      <p className="truncate text-sm font-semibold text-foreground">{c.name}</p>
                      <p className="mt-0.5 font-mono text-[11px] text-muted">
                        code{' '}
                        <span className="font-bold text-emerald-600 dark:text-emerald-300">
                          {c.join_code}
                        </span>{' '}
                        · {c.learner_count} learners · {c.assignment_count} assignments
                      </p>
                    </button>
                  );
                })}
              </div>
            </Card>
          </section>

          {/* Right: detail + analytics */}
          <section className="space-y-6 lg:col-span-2">
            {!selected ? (
              <EmptyState
                icon={<ClipboardList className="h-5 w-5" />}
                title="No class selected"
                description="Choose a class on the left to manage assignments and view analytics."
              />
            ) : (
              <>
                <Card className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-bold text-foreground">{selected.name}</h2>
                      <p className="text-xs text-muted">
                        {selected.description || 'No description'}
                      </p>
                    </div>
                    <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3 py-2 text-end">
                      <p className="font-mono text-[10px] uppercase tracking-wider text-muted">
                        Join code
                      </p>
                      <p className="font-mono text-lg font-black tracking-widest text-emerald-600 dark:text-emerald-300">
                        {selected.join_code}
                      </p>
                    </div>
                  </div>

                  <div className="mt-5 flex flex-wrap items-end gap-3">
                    <div className="min-w-[220px] flex-1">
                      <SelectField
                        id="assign-module"
                        label="Assign a module"
                        value={moduleToAssign}
                        onChange={(e) => setModuleToAssign(e.target.value)}
                      >
                        <option value="">Select a published module…</option>
                        {modules.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.title} ({m.module_type}, {m.level})
                          </option>
                        ))}
                      </SelectField>
                    </div>
                    <Button
                      variant="success"
                      onClick={handleAssign}
                      loading={busy}
                      disabled={busy || !moduleToAssign}
                    >
                      <ClipboardList className="h-4 w-4" />
                      Assign
                    </Button>
                  </div>
                  {modules.length === 0 && (
                    <p className="mt-3 text-[11px] text-amber-600 dark:text-amber-400">
                      No published modules yet — generate and publish one in the Teacher Studio
                      first.
                    </p>
                  )}
                </Card>

                <Card className="p-5">
                  <CardHeader
                    icon={<ClipboardList className="h-4 w-4" />}
                    title={<span className="text-sm">Assignments</span>}
                    actions={<Badge tone="neutral">{assignments.length}</Badge>}
                  />
                  <div className="mt-4 space-y-2">
                    {assignments.length === 0 && (
                      <p className="text-xs text-muted">Nothing assigned yet.</p>
                    )}
                    {assignments.map((a) => (
                      <div
                        key={a.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface-2 p-3"
                      >
                        <div>
                          <p className="text-sm font-semibold text-foreground">{a.module_title}</p>
                          <p className="text-[11px] text-muted">
                            {a.module_type} · {a.level} · {a.question_count} questions
                          </p>
                        </div>
                        <div className="text-end">
                          <p className="text-xs font-bold text-emerald-600 dark:text-emerald-300">
                            {a.completion_rate}% complete
                          </p>
                          <p className="text-[11px] text-muted">{a.learner_count} learners</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </Card>

                {analytics && (
                  <Card className="space-y-6 p-5">
                    <CardHeader
                      icon={<BarChart2 className="h-4 w-4" />}
                      title={<span className="text-sm">Class analytics</span>}
                      actions={
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => loadClassDetail(selected)}
                          aria-label="Refresh analytics"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                        </Button>
                      }
                    />

                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      <StatCard label="Learners" value={analytics.learner_count} className="p-3" />
                      <StatCard label="Attempts" value={analytics.total_attempts} className="p-3" />
                      <StatCard label="Avg accuracy" value={`${analytics.avg_accuracy}%`} className="p-3" />
                      <StatCard label="Completion" value={`${analytics.completion_rate}%`} className="p-3" />
                    </div>

                    {analytics.skills.length > 0 && (
                      <div>
                        <p className="mb-2 text-xs font-semibold text-muted">
                          Skill mastery (class average)
                        </p>
                        <div className="space-y-2">
                          {analytics.skills.map((s) => (
                            <div key={s.skill} className="flex items-center gap-3 text-xs">
                              <span className="w-40 truncate text-foreground">{s.skill}</span>
                              <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2">
                                <div
                                  className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-rose-500"
                                  style={{ width: `${s.avg_score}%` }}
                                />
                              </div>
                              <span className="w-10 text-end font-mono text-indigo-600 dark:text-indigo-300">
                                {s.avg_score}%
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {analytics.hardest_items.length > 0 && (
                      <div>
                        <p className="mb-2 text-xs font-semibold text-muted">Hardest items</p>
                        <div className="space-y-2">
                          {analytics.hardest_items.slice(0, 4).map((i) => (
                            <div
                              key={i.question_id}
                              className="rounded-xl border border-border bg-surface-2 p-2.5 text-xs"
                            >
                              <p className="text-foreground">{i.question}</p>
                              <p className="mt-0.5 text-[11px] text-muted">
                                {i.module_title} · {i.attempts} attempts ·{' '}
                                <span className="font-semibold text-rose-600 dark:text-rose-400">
                                  {i.accuracy}% correct
                                </span>
                              </p>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    <div>
                      <p className="mb-2 text-xs font-semibold text-muted">
                        At-risk learners ({analytics.at_risk.length})
                      </p>
                      {analytics.at_risk.length === 0 ? (
                        <p className="text-xs text-emerald-600 dark:text-emerald-400">
                          No at-risk learners detected. 🎉
                        </p>
                      ) : (
                        <div className="space-y-2">
                          {analytics.at_risk.map((s) => (
                            <div
                              key={s.learner_id}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-500/20 bg-rose-500/10 p-2.5 text-xs"
                            >
                              <span className="text-foreground">{s.name}</span>
                              <span className="font-mono text-rose-600 dark:text-rose-300">
                                {s.accuracy}% · {s.attempts} attempts
                                {s.weakest_skill ? ` · weak: ${s.weakest_skill}` : ''}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {analytics.roster.length > 0 && (
                      <div>
                        <p className="mb-2 text-xs font-semibold text-muted">Roster</p>
                        <div className="overflow-x-auto">
                          <table className="w-full text-xs">
                            <thead className="text-start text-muted">
                              <tr>
                                <th className="py-1 text-start font-semibold">Learner</th>
                                <th className="text-start font-semibold">Level</th>
                                <th className="text-end font-semibold">Attempts</th>
                                <th className="text-end font-semibold">Accuracy</th>
                              </tr>
                            </thead>
                            <tbody className="text-foreground">
                              {analytics.roster.map((r) => (
                                <tr key={r.learner_id} className="border-t border-border">
                                  <td className="py-1.5">{r.name}</td>
                                  <td className="text-muted">{r.level}</td>
                                  <td className="text-end font-mono">{r.attempts}</td>
                                  <td className="text-end font-mono">{r.accuracy}%</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </Card>
                )}
              </>
            )}
          </section>
        </main>
    </AppShell>
  );
}

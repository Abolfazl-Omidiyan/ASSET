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
import LocaleSwitcher from '@/components/LocaleSwitcher';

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
    <div className="min-h-screen bg-slate-950 text-white p-6 lg:p-10">
      <nav className="max-w-6xl mx-auto w-full flex flex-wrap justify-between items-center gap-3 mb-8 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold text-indigo-400">
            ASSET | {t('classroom.title', 'Classroom Control')}
          </h1>
          <p className="text-xs text-slate-400">
            Create classes, assign published modules and monitor real analytics
          </p>
        </div>
        <div className="flex items-center gap-2">
          <LocaleSwitcher />
          <button
            onClick={() => router.push('/teacher-studio')}
            className="text-sm bg-slate-900 border border-slate-800 px-4 py-2 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800 transition"
          >
            Teacher Studio
          </button>
          <button
            onClick={() => router.push('/dashboard')}
            className="text-sm bg-slate-900 border border-slate-800 px-4 py-2 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800 transition"
          >
            {t('classroom.backToDashboard', 'Dashboard')}
          </button>
        </div>
      </nav>

      {error && (
        <div
          role="alert"
          className="max-w-6xl mx-auto mb-6 bg-red-500/10 border border-red-500/30 text-red-400 p-3 rounded-xl text-xs"
        >
          {error}
        </div>
      )}

      <main id="main-content" className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: classes + create */}
        <section className="space-y-6">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <h2 className="text-sm font-bold text-indigo-300 mb-3 flex items-center gap-2">
              <Plus className="w-4 h-4" /> New class
            </h2>
            <form onSubmit={handleCreate} className="space-y-3">
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                aria-label="Class name"
                placeholder="Class name (e.g. Business English A2)"
                className="w-full bg-slate-950 border border-slate-800 rounded-xl p-3 text-sm focus:outline-none focus:border-indigo-500"
              />
              <input
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                aria-label="Short description (optional)"
                placeholder="Short description (optional)"
                className="w-full bg-slate-950 border border-slate-800 rounded-xl p-3 text-sm focus:outline-none focus:border-indigo-500"
              />
              <button
                type="submit"
                disabled={busy}
                className="w-full bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 py-3 rounded-xl text-sm font-semibold transition"
              >
                Create class
              </button>
            </form>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
            <h2 className="text-sm font-bold text-indigo-300 mb-3 flex items-center gap-2">
              <Users className="w-4 h-4" /> Your classes ({classes.length})
            </h2>
            <div className="space-y-2">
              {classes.length === 0 && (
                <p className="text-xs text-slate-500">No classes yet — create one to get a join code.</p>
              )}
              {classes.map((c) => (
                <button
                  key={c.id}
                  onClick={() => loadClassDetail(c)}
                  className={`w-full text-left p-3 rounded-xl border transition ${
                    selected?.id === c.id
                      ? 'bg-indigo-600/20 border-indigo-500/40'
                      : 'bg-white/[0.03] border-white/5 hover:bg-white/[0.07]'
                  }`}
                >
                  <p className="text-sm font-semibold text-white truncate">{c.name}</p>
                  <p className="text-[11px] text-slate-400 font-mono">
                    code <span className="text-emerald-300">{c.join_code}</span> · {c.learner_count} learners ·{' '}
                    {c.assignment_count} assignments
                  </p>
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* Right: detail + analytics */}
        <section className="lg:col-span-2 space-y-6">
          {!selected ? (
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-10 text-center text-slate-400 text-sm">
              Select a class to manage assignments and view analytics.
            </div>
          ) : (
            <>
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
                <div className="flex flex-wrap justify-between items-center gap-3 mb-4">
                  <div>
                    <h2 className="text-lg font-bold text-white">{selected.name}</h2>
                    <p className="text-xs text-slate-400">{selected.description || 'No description'}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-[10px] uppercase text-slate-500 font-mono">Join code</p>
                    <p className="text-xl font-black text-emerald-300 tracking-widest">{selected.join_code}</p>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2 items-center">
                  <select
                    value={moduleToAssign}
                    onChange={(e) => setModuleToAssign(e.target.value)}
                    className="flex-1 min-w-[220px] bg-slate-950 border border-slate-800 rounded-xl p-3 text-sm focus:outline-none focus:border-indigo-500"
                  >
                    <option value="">Select a published module…</option>
                    {modules.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.title} ({m.module_type}, {m.level})
                      </option>
                    ))}
                  </select>
                  <button
                    onClick={handleAssign}
                    disabled={busy || !moduleToAssign}
                    className="bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-4 py-3 rounded-xl text-sm font-semibold transition flex items-center gap-2"
                  >
                    <ClipboardList className="w-4 h-4" /> Assign
                  </button>
                </div>
                {modules.length === 0 && (
                  <p className="text-[11px] text-amber-400 mt-2">
                    No published modules yet — generate and publish one in the Teacher Studio first.
                  </p>
                )}
              </div>

              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
                <h3 className="text-sm font-bold text-indigo-300 mb-3">Assignments ({assignments.length})</h3>
                <div className="space-y-2">
                  {assignments.length === 0 && <p className="text-xs text-slate-500">Nothing assigned yet.</p>}
                  {assignments.map((a) => (
                    <div
                      key={a.id}
                      className="flex justify-between items-center bg-slate-950/60 border border-white/5 rounded-xl p-3"
                    >
                      <div>
                        <p className="text-sm font-semibold text-white">{a.module_title}</p>
                        <p className="text-[11px] text-slate-400">
                          {a.module_type} · {a.level} · {a.question_count} questions
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="text-xs text-emerald-300 font-bold">{a.completion_rate}% complete</p>
                        <p className="text-[11px] text-slate-400">{a.learner_count} learners</p>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {analytics && (
                <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-5">
                  <h3 className="text-sm font-bold text-indigo-300 flex items-center gap-2">
                    <BarChart2 className="w-4 h-4" /> Class analytics
                    <button
                      onClick={() => loadClassDetail(selected)}
                      className="ml-auto text-slate-400 hover:text-white"
                      aria-label="Refresh analytics"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                    </button>
                  </h3>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    {[
                      { label: 'Learners', value: analytics.learner_count },
                      { label: 'Attempts', value: analytics.total_attempts },
                      { label: 'Avg accuracy', value: `${analytics.avg_accuracy}%` },
                      { label: 'Completion', value: `${analytics.completion_rate}%` },
                    ].map((s) => (
                      <div key={s.label} className="bg-slate-950/60 border border-white/5 rounded-xl p-3 text-center">
                        <p className="text-lg font-black text-white">{s.value}</p>
                        <p className="text-[10px] uppercase tracking-wider text-slate-400">{s.label}</p>
                      </div>
                    ))}
                  </div>

                  {analytics.skills.length > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-slate-300 mb-2">Skill mastery (class average)</p>
                      <div className="space-y-1.5">
                        {analytics.skills.map((s) => (
                          <div key={s.skill} className="flex items-center gap-3 text-xs">
                            <span className="w-40 truncate text-slate-300">{s.skill}</span>
                            <div className="flex-1 bg-slate-950 h-2 rounded-full overflow-hidden">
                              <div className="h-full bg-indigo-500" style={{ width: `${s.avg_score}%` }} />
                            </div>
                            <span className="w-10 text-right font-mono text-indigo-300">{s.avg_score}%</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {analytics.hardest_items.length > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-slate-300 mb-2">Hardest items</p>
                      <div className="space-y-1.5">
                        {analytics.hardest_items.slice(0, 4).map((i) => (
                          <div key={i.question_id} className="text-xs bg-slate-950/60 rounded-lg p-2.5 border border-white/5">
                            <p className="text-slate-200">{i.question}</p>
                            <p className="text-[11px] text-slate-500 mt-0.5">
                              {i.module_title} · {i.attempts} attempts ·{' '}
                              <span className="text-rose-400 font-semibold">{i.accuracy}% correct</span>
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <div>
                    <p className="text-xs font-semibold text-slate-300 mb-2">
                      At-risk learners ({analytics.at_risk.length})
                    </p>
                    {analytics.at_risk.length === 0 ? (
                      <p className="text-xs text-emerald-400">No at-risk learners detected. 🎉</p>
                    ) : (
                      <div className="space-y-1.5">
                        {analytics.at_risk.map((s) => (
                          <div key={s.learner_id} className="flex justify-between text-xs bg-rose-500/10 border border-rose-500/20 rounded-lg p-2.5">
                            <span className="text-slate-200">{s.name}</span>
                            <span className="text-rose-300 font-mono">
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
                      <p className="text-xs font-semibold text-slate-300 mb-2">Roster</p>
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs">
                          <thead className="text-slate-500 text-left">
                            <tr>
                              <th className="py-1">Learner</th>
                              <th>Level</th>
                              <th className="text-right">Attempts</th>
                              <th className="text-right">Accuracy</th>
                            </tr>
                          </thead>
                          <tbody className="text-slate-300">
                            {analytics.roster.map((r) => (
                              <tr key={r.learner_id} className="border-t border-white/5">
                                <td className="py-1.5">{r.name}</td>
                                <td>{r.level}</td>
                                <td className="text-right font-mono">{r.attempts}</td>
                                <td className="text-right font-mono">{r.accuracy}%</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      </main>
    </div>
  );
}

'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  Activity,
  BookOpen,
  LayoutDashboard,
  ScrollText,
  ShieldCheck,
  Users,
} from 'lucide-react';

import {
  api,
  ApiError,
  type AdminStats,
  type AuditLogEntry,
  type ContentModule,
  type UsageRow,
} from '@/lib/api';
import { getUser, isAuthenticated, type AuthUser } from '@/lib/auth';
import LocaleSwitcher from '@/components/LocaleSwitcher';

type Tab = 'overview' | 'users' | 'content' | 'audit';

const ROLE_OPTIONS = ['learner', 'teacher', 'admin'];
const STATUS_OPTIONS = ['draft', 'pending', 'published'];

export default function AdminPage() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>('overview');
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [usage, setUsage] = useState<UsageRow[]>([]);
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [modules, setModules] = useState<ContentModule[]>([]);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);

  const guard = useCallback(() => {
    if (!isAuthenticated()) {
      router.replace('/login');
      return false;
    }
    const user = getUser();
    if (!user || user.role !== 'admin') {
      router.replace('/dashboard');
      return false;
    }
    return true;
  }, [router]);

  const fetchData = useCallback(async () => {
    const [s, u, m, lg, us] = await Promise.all([
      api.admin.stats(),
      api.admin.users({ limit: 100 }),
      api.admin.modules(),
      api.admin.auditLogs(100),
      api.admin.usage(14),
    ]);
    return { stats: s, users: u.items, modules: m, logs: lg, usage: us };
  }, []);

  const applyData = useCallback(
    (data: Awaited<ReturnType<typeof fetchData>>) => {
      setStats(data.stats);
      setUsers(data.users);
      setModules(data.modules);
      setLogs(data.logs);
      setUsage(data.usage);
    },
    [],
  );

  const refresh = useCallback(async () => {
    setError('');
    try {
      applyData(await fetchData());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load admin data.');
    }
  }, [applyData, fetchData]);

  useEffect(() => {
    if (!guard()) return;
    let cancelled = false;
    void (async () => {
      try {
        const data = await fetchData();
        if (!cancelled) applyData(data);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Could not load admin data.');
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [guard, fetchData, applyData]);

  const changeRole = async (userId: number, role: string) => {
    setBusyId(userId);
    setError('');
    try {
      const updated = await api.admin.updateUser(userId, { role });
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      void refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not update the user.');
    } finally {
      setBusyId(null);
    }
  };

  const changeStatus = async (moduleId: number, status: string) => {
    setBusyId(moduleId);
    setError('');
    try {
      const updated = await api.admin.setModuleStatus(moduleId, status);
      setModules((prev) => prev.map((m) => (m.id === moduleId ? { ...m, status: updated.status } : m)));
      void refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not update the module.');
    } finally {
      setBusyId(null);
    }
  };

  const tabs: { id: Tab; label: string; icon: typeof LayoutDashboard }[] = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'users', label: 'Users', icon: Users },
    { id: 'content', label: 'Content', icon: BookOpen },
    { id: 'audit', label: 'Audit log', icon: ScrollText },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-white p-6 lg:p-10">
      <nav className="max-w-6xl mx-auto w-full flex flex-wrap justify-between items-center gap-3 mb-8 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold text-indigo-400 flex items-center gap-2">
            <ShieldCheck className="w-5 h-5" aria-hidden="true" />
            ASSET | Admin Console
          </h1>
          <p className="text-xs text-slate-400">
            Platform stats, user administration, content moderation and the audit trail
          </p>
        </div>
        <div className="flex items-center gap-3">
          <LocaleSwitcher />
          <button
            onClick={() => router.push('/dashboard')}
            className="text-sm bg-slate-900 border border-slate-800 px-4 py-2 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800 transition"
          >
            Dashboard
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

      <div className="max-w-6xl mx-auto flex flex-wrap gap-2 mb-6">
        {tabs.map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => setTab(item.id)}
              aria-current={active ? 'page' : undefined}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition ${
                active
                  ? 'bg-indigo-600 text-white'
                  : 'bg-slate-900 border border-slate-800 text-slate-300 hover:text-white hover:bg-slate-800'
              }`}
            >
              <Icon className="w-4 h-4" aria-hidden="true" />
              {item.label}
            </button>
          );
        })}
      </div>

      <main id="main-content" className="max-w-6xl mx-auto space-y-6">
        {tab === 'overview' && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <StatCard label="Users" value={stats?.total_users ?? 0} />
              <StatCard label="Modules" value={stats?.total_modules ?? 0} />
              <StatCard label="Published" value={stats?.published_modules ?? 0} />
              <StatCard label="Classes" value={stats?.total_classes ?? 0} />
              <StatCard label="Attempts" value={stats?.total_attempts ?? 0} />
              <StatCard label="Agent runs today" value={stats?.agent_runs_today ?? 0} />
              <StatCard label="Tokens today" value={stats?.tokens_today ?? 0} />
              <StatCard
                label="Admins"
                value={stats?.users_by_role?.admin ?? 0}
              />
            </div>

            <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5">
              <h2 className="text-sm font-bold text-indigo-300 mb-3 flex items-center gap-2">
                <Activity className="w-4 h-4" aria-hidden="true" /> LLM usage (last 14 days)
              </h2>
              {usage.length === 0 ? (
                <p className="text-xs text-slate-400">No agent activity recorded yet.</p>
              ) : (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-slate-400 uppercase tracking-wider">
                      <th className="py-2">Day (UTC)</th>
                      <th className="py-2">Runs</th>
                      <th className="py-2">Prompt tokens</th>
                      <th className="py-2">Completion tokens</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usage.map((row) => (
                      <tr key={row.day} className="border-t border-white/5">
                        <td className="py-2 font-mono">{row.day}</td>
                        <td className="py-2">{row.runs}</td>
                        <td className="py-2">{row.prompt_tokens}</td>
                        <td className="py-2">{row.completion_tokens}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </>
        )}

        {tab === 'users' && (
          <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 overflow-x-auto">
            <h2 className="text-sm font-bold text-indigo-300 mb-3">Users ({users.length})</h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-slate-400 uppercase tracking-wider">
                  <th className="py-2">Name</th>
                  <th className="py-2">Email</th>
                  <th className="py-2">Level</th>
                  <th className="py-2">Role</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className="border-t border-white/5">
                    <td className="py-2">{u.name}</td>
                    <td className="py-2 font-mono text-slate-400">{u.email}</td>
                    <td className="py-2">{u.level}</td>
                    <td className="py-2">
                      <label className="sr-only" htmlFor={`role-${u.id}`}>
                        Role for {u.name}
                      </label>
                      <select
                        id={`role-${u.id}`}
                        value={u.role}
                        disabled={busyId === u.id}
                        onChange={(e) => changeRole(u.id, e.target.value)}
                        className="bg-slate-950 border border-slate-800 rounded-lg px-2 py-1 text-xs text-white focus:outline-none focus:border-indigo-500"
                      >
                        {ROLE_OPTIONS.map((role) => (
                          <option key={role} value={role}>
                            {role}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {tab === 'content' && (
          <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 overflow-x-auto">
            <h2 className="text-sm font-bold text-indigo-300 mb-3">Modules ({modules.length})</h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-slate-400 uppercase tracking-wider">
                  <th className="py-2">Title</th>
                  <th className="py-2">Type</th>
                  <th className="py-2">Level</th>
                  <th className="py-2">Confidence</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {modules.map((m) => (
                  <tr key={m.id} className="border-t border-white/5">
                    <td className="py-2">{m.title}</td>
                    <td className="py-2">{m.module_type}</td>
                    <td className="py-2">{m.level}</td>
                    <td className="py-2 font-mono">{Math.round(m.confidence * 100)}%</td>
                    <td className="py-2">
                      <label className="sr-only" htmlFor={`status-${m.id}`}>
                        Status for {m.title}
                      </label>
                      <select
                        id={`status-${m.id}`}
                        value={m.status}
                        disabled={busyId === m.id}
                        onChange={(e) => changeStatus(m.id, e.target.value)}
                        className="bg-slate-950 border border-slate-800 rounded-lg px-2 py-1 text-xs text-white focus:outline-none focus:border-indigo-500"
                      >
                        {STATUS_OPTIONS.map((status) => (
                          <option key={status} value={status}>
                            {status}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        {tab === 'audit' && (
          <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 overflow-x-auto">
            <h2 className="text-sm font-bold text-indigo-300 mb-3">Audit log (latest {logs.length})</h2>
            {logs.length === 0 ? (
              <p className="text-xs text-slate-400">No audit entries yet.</p>
            ) : (
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left text-slate-400 uppercase tracking-wider">
                    <th className="py-2">When (UTC)</th>
                    <th className="py-2">Actor</th>
                    <th className="py-2">Action</th>
                    <th className="py-2">Target</th>
                    <th className="py-2">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((log) => (
                    <tr key={log.id} className="border-t border-white/5">
                      <td className="py-2 font-mono whitespace-nowrap">
                        {log.created_at ? new Date(log.created_at).toISOString().replace('T', ' ').slice(0, 19) : '—'}
                      </td>
                      <td className="py-2">{log.actor_id ?? 'system'}</td>
                      <td className="py-2">{log.action}</td>
                      <td className="py-2 font-mono">
                        {log.target_type ? `${log.target_type}#${log.target_id}` : '—'}
                      </td>
                      <td className="py-2 text-slate-400">{log.detail ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )}
      </main>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: number }) {
  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 text-center">
      <p className="text-2xl font-black text-white">{value}</p>
      <p className="text-[11px] uppercase tracking-wider text-slate-400 mt-1">{label}</p>
    </div>
  );
}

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
import Brand from '@/components/Brand';
import LocaleSwitcher from '@/components/LocaleSwitcher';
import ThemeToggle from '@/components/ThemeToggle';
import { Card, CardHeader, StatCard } from '@/components/ui/Card';
import Button from '@/components/ui/Button';
import Badge from '@/components/ui/Badge';
import Alert from '@/components/ui/Alert';
import PageHeader from '@/components/ui/PageHeader';

type Tab = 'overview' | 'users' | 'content' | 'audit';

const ROLE_OPTIONS = ['learner', 'teacher', 'admin'];
const STATUS_OPTIONS = ['draft', 'pending', 'published'];

const SELECT_CLASS =
  'rounded-lg border border-border bg-background px-2 py-1 font-mono text-[11px] text-foreground outline-none transition focus:border-indigo-500 disabled:opacity-50';

const TH_CLASS = 'py-2 text-start text-[10px] font-semibold uppercase tracking-wider text-muted';
const TD_CLASS = 'py-2 align-middle';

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

  const applyData = useCallback((data: Awaited<ReturnType<typeof fetchData>>) => {
    setStats(data.stats);
    setUsers(data.users);
    setModules(data.modules);
    setLogs(data.logs);
    setUsage(data.usage);
  }, []);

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
      setModules((prev) =>
        prev.map((m) => (m.id === moduleId ? { ...m, status: updated.status } : m)),
      );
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
    <div className="min-h-screen bg-background text-foreground">
      <div className="mx-auto flex min-h-screen w-full max-w-6xl flex-col px-5 py-8 sm:px-8">
        <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <Brand />
          <div className="flex flex-wrap items-center gap-2">
            <LocaleSwitcher />
            <ThemeToggle />
            <Button variant="secondary" size="sm" onClick={() => router.push('/dashboard')}>
              Dashboard
            </Button>
          </div>
        </header>

        <PageHeader
          className="mb-6"
          title={
            <span className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-indigo-600 dark:text-indigo-400" aria-hidden="true" />
              Admin Console
            </span>
          }
          subtitle="Platform stats, user administration, content moderation and the audit trail"
          actions={<Badge tone="warning">Restricted</Badge>}
        />

        {error && (
          <Alert tone="error" className="mb-6">
            {error}
          </Alert>
        )}

        <div
          role="tablist"
          aria-label="Admin sections"
          className="mb-6 flex flex-wrap gap-2"
        >
          {tabs.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                role="tab"
                aria-selected={active}
                onClick={() => setTab(item.id)}
                className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                  active
                    ? 'bg-gradient-to-r from-indigo-600 to-rose-600 text-white shadow-lg shadow-indigo-600/25'
                    : 'border border-border bg-surface text-muted hover:bg-surface-2 hover:text-foreground'
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {item.label}
              </button>
            );
          })}
        </div>

        <main id="main-content" className="flex-1 space-y-6">
          {tab === 'overview' && (
            <>
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <StatCard label="Users" value={stats?.total_users ?? 0} />
                <StatCard label="Modules" value={stats?.total_modules ?? 0} />
                <StatCard label="Published" value={stats?.published_modules ?? 0} />
                <StatCard label="Classes" value={stats?.total_classes ?? 0} />
                <StatCard label="Attempts" value={stats?.total_attempts ?? 0} />
                <StatCard label="Agent runs today" value={stats?.agent_runs_today ?? 0} />
                <StatCard label="Tokens today" value={stats?.tokens_today ?? 0} />
                <StatCard label="Admins" value={stats?.users_by_role?.admin ?? 0} />
              </div>

              <Card className="overflow-x-auto p-5">
                <CardHeader
                  icon={<Activity className="h-4 w-4" />}
                  title={<span className="text-sm">LLM usage (last 14 days)</span>}
                />
                {usage.length === 0 ? (
                  <p className="mt-4 text-xs text-muted">No agent activity recorded yet.</p>
                ) : (
                  <table className="mt-4 w-full text-xs">
                    <thead>
                      <tr>
                        <th className={TH_CLASS}>Day (UTC)</th>
                        <th className={TH_CLASS}>Runs</th>
                        <th className={TH_CLASS}>Prompt tokens</th>
                        <th className={TH_CLASS}>Completion tokens</th>
                      </tr>
                    </thead>
                    <tbody>
                      {usage.map((row) => (
                        <tr key={row.day} className="border-t border-border">
                          <td className={`${TD_CLASS} font-mono`}>{row.day}</td>
                          <td className={TD_CLASS}>{row.runs}</td>
                          <td className={TD_CLASS}>{row.prompt_tokens}</td>
                          <td className={TD_CLASS}>{row.completion_tokens}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>
            </>
          )}

          {tab === 'users' && (
            <Card className="overflow-x-auto p-5">
              <CardHeader
                icon={<Users className="h-4 w-4" />}
                title={<span className="text-sm">Users</span>}
                actions={<Badge tone="neutral">{users.length}</Badge>}
              />
              <table className="mt-4 w-full text-xs">
                <thead>
                  <tr>
                    <th className={TH_CLASS}>Name</th>
                    <th className={TH_CLASS}>Email</th>
                    <th className={TH_CLASS}>Level</th>
                    <th className={TH_CLASS}>Role</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id} className="border-t border-border">
                      <td className={`${TD_CLASS} text-foreground`}>{u.name}</td>
                      <td className={`${TD_CLASS} font-mono text-muted`}>{u.email}</td>
                      <td className={`${TD_CLASS} text-muted`}>
                        {u.role === 'learner' ? u.level : '—'}
                      </td>
                      <td className={TD_CLASS}>
                        <label className="sr-only" htmlFor={`role-${u.id}`}>
                          Role for {u.name}
                        </label>
                        <select
                          id={`role-${u.id}`}
                          value={u.role}
                          disabled={busyId === u.id}
                          onChange={(e) => changeRole(u.id, e.target.value)}
                          className={SELECT_CLASS}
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
            </Card>
          )}

          {tab === 'content' && (
            <Card className="overflow-x-auto p-5">
              <CardHeader
                icon={<BookOpen className="h-4 w-4" />}
                title={<span className="text-sm">Modules</span>}
                actions={<Badge tone="neutral">{modules.length}</Badge>}
              />
              <table className="mt-4 w-full text-xs">
                <thead>
                  <tr>
                    <th className={TH_CLASS}>Title</th>
                    <th className={TH_CLASS}>Type</th>
                    <th className={TH_CLASS}>Level</th>
                    <th className={TH_CLASS}>Confidence</th>
                    <th className={TH_CLASS}>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {modules.map((m) => (
                    <tr key={m.id} className="border-t border-border">
                      <td className={`${TD_CLASS} text-foreground`}>{m.title}</td>
                      <td className={`${TD_CLASS} text-muted`}>{m.module_type}</td>
                      <td className={`${TD_CLASS} text-muted`}>{m.level}</td>
                      <td className={`${TD_CLASS} font-mono text-muted`}>
                        {Math.round(m.confidence * 100)}%
                      </td>
                      <td className={TD_CLASS}>
                        <label className="sr-only" htmlFor={`status-${m.id}`}>
                          Status for {m.title}
                        </label>
                        <select
                          id={`status-${m.id}`}
                          value={m.status}
                          disabled={busyId === m.id}
                          onChange={(e) => changeStatus(m.id, e.target.value)}
                          className={SELECT_CLASS}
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
            </Card>
          )}

          {tab === 'audit' && (
            <Card className="overflow-x-auto p-5">
              <CardHeader
                icon={<ScrollText className="h-4 w-4" />}
                title={<span className="text-sm">Audit log (latest {logs.length})</span>}
              />
              {logs.length === 0 ? (
                <p className="mt-4 text-xs text-muted">No audit entries yet.</p>
              ) : (
                <table className="mt-4 w-full text-xs">
                  <thead>
                    <tr>
                      <th className={TH_CLASS}>When (UTC)</th>
                      <th className={TH_CLASS}>Actor</th>
                      <th className={TH_CLASS}>Action</th>
                      <th className={TH_CLASS}>Target</th>
                      <th className={TH_CLASS}>Detail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {logs.map((log) => (
                      <tr key={log.id} className="border-t border-border">
                        <td className={`${TD_CLASS} whitespace-nowrap font-mono text-muted`}>
                          {log.created_at
                            ? new Date(log.created_at).toISOString().replace('T', ' ').slice(0, 19)
                            : '—'}
                        </td>
                        <td className={TD_CLASS}>{log.actor_id ?? 'system'}</td>
                        <td className={`${TD_CLASS} text-foreground`}>{log.action}</td>
                        <td className={`${TD_CLASS} font-mono text-muted`}>
                          {log.target_type ? `${log.target_type}#${log.target_id}` : '—'}
                        </td>
                        <td className={`${TD_CLASS} text-muted`}>{log.detail ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          )}
        </main>
      </div>
    </div>
  );
}

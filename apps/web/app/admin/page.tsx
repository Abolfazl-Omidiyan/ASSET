'use client';

import { Fragment, useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  Activity,
  BarChart3,
  BookOpen,
  ChevronDown,
  ChevronRight,
  FlaskConical,
  LayoutDashboard,
  ScrollText,
  ShieldCheck,
  Users,
} from 'lucide-react';

import {
  api,
  ApiError,
  type AdminStats,
  type AgentRunEntry,
  type AuditLogEntry,
  type ConversationMessage,
  type ContentModule,
  type UsageRow,
  type UserUsageRow,
} from '@/lib/api';
import { getUser, isAuthenticated, type AuthUser } from '@/lib/auth';
import AppShell from '@/components/layout/AppShell';
import { Card, CardHeader, StatCard } from '@/components/ui/Card';
import Badge from '@/components/ui/Badge';
import Alert from '@/components/ui/Alert';
import PageHeader from '@/components/ui/PageHeader';

type Tab = 'overview' | 'usage' | 'users' | 'content' | 'research' | 'audit';

const ROLE_OPTIONS = ['learner', 'teacher', 'admin'];
const STATUS_OPTIONS = ['draft', 'pending', 'published'];

const SELECT_CLASS =
  'rounded-lg border border-border bg-background px-2 py-1 font-mono text-[11px] text-foreground outline-none transition focus:border-indigo-500 disabled:opacity-50';

const TH_CLASS = 'py-2 text-start text-[10px] font-semibold uppercase tracking-wider text-muted';
const TD_CLASS = 'py-2 align-middle';

const fmtWhen = (iso: string | null) =>
  iso ? new Date(iso).toISOString().replace('T', ' ').slice(0, 16) : '—';

const USAGE_DAY_OPTIONS = [7, 14, 30, 90];

export default function AdminPage() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>('overview');
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [usage, setUsage] = useState<UsageRow[]>([]);
  const [userUsage, setUserUsage] = useState<UserUsageRow[]>([]);
  const [usageDays, setUsageDays] = useState(14);
  const [runsFor, setRunsFor] = useState<number | null>(null);
  const [runs, setRuns] = useState<AgentRunEntry[]>([]);
  const [transcriptFor, setTranscriptFor] = useState('');
  const [transcript, setTranscript] = useState<ConversationMessage[]>([]);
  const [exporting, setExporting] = useState<'' | 'identified' | 'anonymized'>('');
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
    const [s, u, m, lg, us, uu] = await Promise.all([
      api.admin.stats(),
      api.admin.users({ limit: 100 }),
      api.admin.modules(),
      api.admin.auditLogs(100),
      api.admin.usage(14),
      api.admin.usageByUsers(usageDays),
    ]);
    return { stats: s, users: u.items, modules: m, logs: lg, usage: us, userUsage: uu };
  }, [usageDays]);

  const applyData = useCallback((data: Awaited<ReturnType<typeof fetchData>>) => {
    setStats(data.stats);
    setUsers(data.users);
    setModules(data.modules);
    setLogs(data.logs);
    setUsage(data.usage);
    setUserUsage(data.userUsage);
  }, []);

  const toggleRuns = useCallback(
    async (userId: number) => {
      const closing = runsFor === userId;
      setRunsFor(closing ? null : userId);
      if (closing) return;
      setRuns([]);
      setBusyId(userId);
      try {
        setRuns(await api.admin.userRuns(userId, 50));
      } catch (err) {
        setError(err instanceof ApiError ? err.message : 'Could not load the run log.');
      } finally {
        setBusyId(null);
      }
    },
    [runsFor],
  );

  const loadTranscript = useCallback(async (userId: string) => {
    setTranscriptFor(userId);
    setTranscript([]);
    const parsed = Number(userId);
    if (!parsed) return;
    setBusyId(parsed);
    try {
      setTranscript(await api.admin.userConversations(parsed));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load the transcript.');
    } finally {
      setBusyId(null);
    }
  }, []);

  const downloadExport = useCallback(async (anonymize: boolean) => {
    setExporting(anonymize ? 'anonymized' : 'identified');
    setError('');
    try {
      const data = await api.admin.researchExport(anonymize);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      const suffix = anonymize ? 'anonymized' : 'full';
      anchor.href = url;
      anchor.download = `asset-research-${suffix}-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not build the export.');
    } finally {
      setExporting('');
    }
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

  const windowTokens = userUsage.reduce((sum, r) => sum + r.tokens_total, 0);

  const tabs: { id: Tab; label: string; icon: typeof LayoutDashboard }[] = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'usage', label: 'Usage', icon: BarChart3 },
    { id: 'users', label: 'Users', icon: Users },
    { id: 'content', label: 'Content', icon: BookOpen },
    { id: 'research', label: 'Research', icon: FlaskConical },
    { id: 'audit', label: 'Audit log', icon: ScrollText },
  ];

  return (
    <AppShell active="admin">
      <PageHeader
        className="mb-6"
        title={
          <span className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-brand-ink" aria-hidden="true" />
            Admin Console
          </span>
        }
        subtitle="Platform stats, user administration, per-user AI token usage, content moderation and the audit trail"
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

          {tab === 'usage' && (
            <Card className="overflow-x-auto p-5">
              <CardHeader
                icon={<BarChart3 className="h-4 w-4" />}
                title={<span className="text-sm">Per-user AI token usage &amp; activity</span>}
                actions={
                  <label className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-wider text-muted">
                    Window
                    <select
                      value={usageDays}
                      onChange={(e) => setUsageDays(Number(e.target.value))}
                      className={SELECT_CLASS}
                    >
                      {USAGE_DAY_OPTIONS.map((d) => (
                        <option key={d} value={d}>
                          {d} days
                        </option>
                      ))}
                    </select>
                  </label>
                }
              />
              <p className="mt-2 text-xs text-muted">
                {windowTokens.toLocaleString()} AI tokens over the last {usageDays} days, user by
                user. Click a row to see the exact agent steps that learner triggered — each
                peek is recorded in the audit trail. Passwords are hashed (they can never be
                shown, only reset) and login tokens never leave the device; session events live
                in the Audit log tab.
              </p>
              {userUsage.length === 0 ? (
                <p className="mt-4 text-xs text-muted">No users yet.</p>
              ) : (
                <table className="mt-4 w-full text-xs">
                  <thead>
                    <tr>
                      <th className={TH_CLASS}>User</th>
                      <th className={TH_CLASS}>Role</th>
                      <th className={TH_CLASS}>Tokens</th>
                      <th className={TH_CLASS}>Runs</th>
                      <th className={TH_CLASS}>Chats</th>
                      <th className={TH_CLASS}>Attempts</th>
                      <th className={TH_CLASS}>Last active (UTC)</th>
                      <th className={TH_CLASS}>
                        <span className="sr-only">Agent run log</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {userUsage.map((row) => (
                      <Fragment key={row.user_id}>
                        <tr
                          className={`cursor-pointer border-t border-border hover:bg-surface-2 ${
                            runsFor === row.user_id ? 'bg-surface-2' : ''
                          }`}
                          onClick={() => toggleRuns(row.user_id)}
                        >
                          <td className={TD_CLASS}>
                            <span className="text-foreground">{row.name}</span>
                            <span className="block font-mono text-[10px] text-muted">
                              {row.email}
                            </span>
                          </td>
                          <td className={`${TD_CLASS} text-muted`}>{row.role}</td>
                          <td className={`${TD_CLASS} font-mono`} title={`${row.prompt_tokens} prompt / ${row.completion_tokens} completion`}>
                            {row.tokens_total.toLocaleString()}
                          </td>
                          <td className={TD_CLASS}>{row.runs}</td>
                          <td className={TD_CLASS}>{row.chat_messages}</td>
                          <td className={TD_CLASS}>{row.attempts}</td>
                          <td className={`${TD_CLASS} whitespace-nowrap font-mono text-muted`}>
                            {fmtWhen(row.last_activity)}
                          </td>
                          <td className={TD_CLASS}>
                            <button
                              type="button"
                              disabled={busyId === row.user_id}
                              aria-expanded={runsFor === row.user_id}
                              aria-label={`Agent run log for ${row.name}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                void toggleRuns(row.user_id);
                              }}
                              className="text-muted transition hover:text-foreground"
                            >
                              {runsFor === row.user_id ? (
                                <ChevronDown className="h-4 w-4" aria-hidden="true" />
                              ) : (
                                <ChevronRight className="h-4 w-4" aria-hidden="true" />
                              )}
                            </button>
                          </td>
                        </tr>
                        {runsFor === row.user_id && (
                          <tr>
                            <td colSpan={8} className="border-t border-border bg-surface-2/60 px-2 py-3">
                              {runs.length === 0 ? (
                                <p className="text-xs text-muted">No agent runs in the log yet.</p>
                              ) : (
                                <table className="w-full text-xs">
                                  <thead>
                                    <tr>
                                      <th className={TH_CLASS}>When (UTC)</th>
                                      <th className={TH_CLASS}>Flow</th>
                                      <th className={TH_CLASS}>Step</th>
                                      <th className={TH_CLASS}>Agent</th>
                                      <th className={TH_CLASS}>Status</th>
                                      <th className={TH_CLASS}>Tokens</th>
                                      <th className={TH_CLASS}>Latency</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {runs.map((r) => (
                                      <tr key={r.id} className="border-t border-border">
                                        <td className={`${TD_CLASS} font-mono text-muted`}>
                                          {fmtWhen(r.created_at)}
                                        </td>
                                        <td className={`${TD_CLASS} text-muted`}>{r.flow}</td>
                                        <td className={`${TD_CLASS} text-foreground`}>{r.step}</td>
                                        <td className={`${TD_CLASS} text-muted`}>{r.agent}</td>
                                        <td className={TD_CLASS}>
                                          <Badge tone={r.status === 'ok' ? 'success' : 'warning'}>
                                            {r.status}
                                          </Badge>
                                        </td>
                                        <td className={`${TD_CLASS} font-mono`}>
                                          {r.prompt_tokens + r.completion_tokens}
                                        </td>
                                        <td className={`${TD_CLASS} font-mono text-muted`}>
                                          {r.latency_ms} ms
                                        </td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              )}
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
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

          {tab === 'research' && (
            <>
              <Card className="p-5">
                <CardHeader
                  icon={<FlaskConical className="h-4 w-4" />}
                  title={<span className="text-sm">Case-study dataset</span>}
                  actions={
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={exporting !== ''}
                        onClick={() => void downloadExport(false)}
                        className="rounded-lg bg-gradient-to-r from-indigo-600 to-rose-600 px-3 py-1.5 text-[11px] font-semibold text-white shadow-md shadow-indigo-600/25 transition hover:opacity-90 disabled:opacity-50"
                      >
                        {exporting === 'identified' ? 'Preparing…' : 'Download full dataset (JSON)'}
                      </button>
                      <button
                        type="button"
                        disabled={exporting !== ''}
                        onClick={() => void downloadExport(true)}
                        className="rounded-lg border border-border bg-surface px-3 py-1.5 text-[11px] font-semibold text-foreground transition hover:bg-surface-2 disabled:opacity-50"
                      >
                        {exporting === 'anonymized' ? 'Preparing…' : 'Download anonymized (P001, P002…)'}
                      </button>
                    </div>
                  }
                />
                <p className="mt-2 text-xs text-muted">
                  Everything every participant did with the agent — full
                  conversations, graded attempts, agent steps, thumbs-up/down
                  feedback, mastery scores and classes — in one JSON file for
                  case-study research. The anonymized variant replaces each
                  person with a stable pseudonym and drops names/emails, ready
                  for publication. Passwords and tokens are never exported.
                  Every download is recorded in the audit trail.
                </p>
              </Card>

              <Card className="p-5">
                <CardHeader
                  icon={<Activity className="h-4 w-4" />}
                  title={<span className="text-sm">Conversation transcripts</span>}
                  actions={
                    <label className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-wider text-muted">
                      Person
                      <select
                        value={transcriptFor}
                        onChange={(e) => void loadTranscript(e.target.value)}
                        className={SELECT_CLASS}
                      >
                        <option value="">Choose a person…</option>
                        {users
                          .slice()
                          .sort((a, b) => a.name.localeCompare(b.name))
                          .map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.name} ({u.role})
                            </option>
                          ))}
                      </select>
                    </label>
                  }
                />
                {transcriptFor === '' ? (
                  <p className="mt-4 text-xs text-muted">
                    Pick a participant to read their full dialogue with ASSET AI.
                  </p>
                ) : transcript.length === 0 ? (
                  <p className="mt-4 text-xs text-muted" aria-live="polite">
                    {busyId !== null ? 'Loading…' : 'No conversations recorded for this person yet.'}
                  </p>
                ) : (
                  <ol className="mt-4 space-y-2">
                    {transcript.map((m) => (
                      <li
                        key={m.id}
                        className="rounded-xl border border-border bg-surface px-4 py-3"
                      >
                        <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-wider">
                          <Badge tone={m.sender === 'user' ? 'brand' : 'success'}>
                            {m.sender === 'user' ? 'They said' : 'ASSET AI'}
                          </Badge>
                          {m.kind && m.kind !== 'text' && (
                            <span className="text-muted">{m.kind}</span>
                          )}
                          {m.quiz_group && (
                            <span className="font-mono text-muted">{m.quiz_group}</span>
                          )}
                          <span className="ms-auto font-mono text-muted">
                            {new Date(m.created_at).toISOString().replace('T', ' ').slice(0, 16)}
                          </span>
                        </div>
                        <p className="mt-2 whitespace-pre-wrap text-xs text-foreground">{m.text}</p>
                      </li>
                    ))}
                  </ol>
                )}
              </Card>
            </>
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
    </AppShell>
  );
}

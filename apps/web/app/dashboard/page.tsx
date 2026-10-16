'use client';

import React, { useState, useRef, useEffect, useCallback } from 'react';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import ReactMarkdown from 'react-markdown';
import {
  Home,
  BookOpen,
  Bot,
  BarChart2,
  Settings,
  Flame,
  Zap,
  Award,
  Menu,
  X,
  Send,
  Clock,
  Sparkles,
  Play,
  ShieldCheck,
  UserCheck,
  PlusCircle,
  CheckCircle2,
  LogOut,
  Loader2,
  Users,
  ClipboardList,
  Download,
  Trash2,
} from 'lucide-react';

import {
  api,
  ApiError,
  type ContentModule,
  type Progress,
  type PublicQuiz,
  type SessionSummary,
  type StudentAssignment,
} from '@/lib/api';
import { clearSession, getUser, setUser, isAuthenticated, type AuthUser } from '@/lib/auth';
import { useI18n } from '@/lib/i18n/provider';
import LocaleSwitcher from '@/components/LocaleSwitcher';
import WordOrderGame from '@/components/WordOrderGame';

type Tab = 'hub' | 'library' | 'companion' | 'progress' | 'profile' | 'settings';

interface ChatMessage {
  id: string;
  sender: string;
  text: string;
  quiz?: PublicQuiz;
}

/** Stable client-side id for a chat message (used to stream into the right bubble). */
let messageSeq = 0;
function makeMessageId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  messageSeq += 1;
  return `msg-${Date.now()}-${messageSeq}`;
}

interface QuizState {
  [key: string]: {
    selected: string;
    evaluated: boolean;
    correct: boolean;
    resolvedAnswer: string;
    explanation?: string | null;
  };
}

interface PanelState {
  selected: string;
  evaluated: boolean;
  correct: boolean;
  resolvedAnswer: string;
  explanation?: string | null;
}

export default function DashboardPage() {
  const router = useRouter();
  const { t } = useI18n();
  const [activeTab, setActiveTab] = useState<Tab>('hub');
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const [user, setUserState] = useState<AuthUser>({
    id: 0,
    name: 'Learner',
    email: '',
    role: 'learner',
    level: 'Beginner',
    goals: '',
    interests: '',
  });
  const avatar = user.name
    ? user.name.split(' ').map((n) => n[0]).join('').toUpperCase().slice(0, 2)
    : 'LU';

  const [editGoals, setEditGoals] = useState('');
  const [editInterests, setEditInterests] = useState('');
  const [savingProfile, setSavingProfile] = useState(false);
  const [dataBusy, setDataBusy] = useState(false);
  const [dataMsg, setDataMsg] = useState('');
  const [dataError, setDataError] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);

  const [pipelineItems, setPipelineItems] = useState<ContentModule[]>([]);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [assignments, setAssignments] = useState<StudentAssignment[]>([]);
  const [joinCode, setJoinCode] = useState('');
  const [joinBusy, setJoinBusy] = useState(false);

  const [practiceModule, setPracticeModule] = useState<ContentModule | null>(null);
  const [panelState, setPanelState] = useState<Record<number, PanelState>>({});

  const [currentSessionId, setCurrentSessionId] = useState<string>('main_session');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [quizState, setQuizState] = useState<QuizState>({});
  const [inputMessage, setInputMessage] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const [agentStatus, setAgentStatus] = useState('');
  const [chatHistoryOpen, setChatHistoryOpen] = useState(false);
  const [pastSessions, setPastSessions] = useState<SessionSummary[]>([]);

  const chatFeedRef = useRef<HTMLDivElement>(null);
  const streamingIdRef = useRef<string | null>(null);

  useEffect(() => {
    const el = chatFeedRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
  }, [messages, isTyping, activeTab]);

  const loadContent = useCallback(async () => {
    try {
      setPipelineItems(await api.content.list());
    } catch {
      /* library is best-effort */
    }
  }, []);

  const loadProgress = useCallback(async () => {
    try {
      setProgress(await api.progress.me());
    } catch {
      /* analytics is best-effort */
    }
  }, []);

  const loadAssignments = useCallback(async () => {
    try {
      setAssignments(await api.classroom.myAssignments());
    } catch {
      /* assignments are best-effort (learners with no classes get []) */
    }
  }, []);

  const switchSession = useCallback(async (sessionId: string) => {
    setCurrentSessionId(sessionId);
    setChatHistoryOpen(false);
    try {
      const history = await api.chat.messages(sessionId);
      setMessages(
        history.length > 0
          ? history.map((h) => ({ id: makeMessageId(), sender: h.sender, text: h.text }))
          : [{ id: makeMessageId(), sender: 'ai', text: 'Welcome back! What would you like to practice?' }],
      );
    } catch {
      setMessages([{ id: makeMessageId(), sender: 'ai', text: "Let's continue practicing!" }]);
    }
  }, []);

  const loadSessions = useCallback(async () => {
    try {
      const sessions = await api.chat.sessions();
      setPastSessions(sessions);
      if (sessions.length > 0) {
        await switchSession(sessions[sessions.length - 1].session_id);
      }
    } catch {
      /* start fresh silently */
    }
  }, [switchSession]);

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace('/login');
      return;
    }
    const current = getUser();
    if (current) {
      // localStorage is only available on the client, so this sync happens in an
      // effect by necessity (a lazy initializer would break SSR hydration).
      /* eslint-disable react-hooks/set-state-in-effect */
      setUserState(current);
      setEditGoals(current.goals || '');
      setEditInterests(current.interests || '');
      /* eslint-enable react-hooks/set-state-in-effect */
    }
    void Promise.allSettled([loadSessions(), loadContent(), loadProgress(), loadAssignments()]);
  }, [router, loadSessions, loadContent, loadProgress, loadAssignments]);

  const startNewSession = () => {
    const newId = 'session_' + Math.floor(Math.random() * 10000000);
    setCurrentSessionId(newId);
    setMessages([
      {
        id: makeMessageId(),
        sender: 'ai',
        text: `Hello **${user.name}**! 👋 I'm your Personal Learning Guide. Ask a question or tap a quick action below to practice.`,
      },
    ]);
    setPastSessions((prev) => [{ session_id: newId, title: 'New Conversation' }, ...prev]);
    setChatHistoryOpen(false);
  };

  const handleOptionClick = async (
    qKey: string,
    selectedOption: string,
    question: PublicQuiz['questions'][number],
  ) => {
    // Optimistically lock the question, then let the server grade it.
    setQuizState((prev) => ({
      ...prev,
      [qKey]: {
        selected: selectedOption,
        evaluated: true,
        correct: false,
        resolvedAnswer: '',
      },
    }));

    try {
      const result = await api.quiz.answerPractice(question.id, selectedOption);
      setQuizState((prev) => ({
        ...prev,
        [qKey]: {
          selected: selectedOption,
          evaluated: true,
          correct: result.is_correct,
          resolvedAnswer: result.correct_answer,
          explanation: result.explanation,
        },
      }));
      void loadProgress();
      if (result.level_changed) {
        setUserState((prev) => {
          const next = { ...prev, level: result.level };
          setUser(next);
          return next;
        });
      }
    } catch {
      setQuizState((prev) => ({
        ...prev,
        [qKey]: {
          selected: selectedOption,
          evaluated: true,
          correct: false,
          resolvedAnswer: '',
          explanation: 'Grading failed — please try again.',
        },
      }));
    }
  };

  const handleSendMessage = async (textToSend?: string) => {
    const text = (textToSend ?? inputMessage).trim();
    if (!text) return;

    if (!textToSend) setInputMessage('');
    setMessages((prev) => [...prev, { id: makeMessageId(), sender: 'user', text }]);
    setIsTyping(true);
    setAgentStatus('');
    // The AI reply accumulates into a single bubble identified by this id.
    streamingIdRef.current = makeMessageId();

    await api.chat.stream(text, currentSessionId, {
      onStatus: (status) => setAgentStatus(status),
      onDelta: (delta) => {
        setAgentStatus('');
        const streamId = streamingIdRef.current;
        if (!streamId) return;
        setMessages((prev) => {
          if (!prev.some((m) => m.id === streamId)) {
            return [...prev, { id: streamId, sender: 'ai', text: delta }];
          }
          return prev.map((m) => (m.id === streamId ? { ...m, text: m.text + delta } : m));
        });
      },
      onQuiz: (quiz) => {
        const streamId = streamingIdRef.current;
        if (!streamId) return;
        setMessages((prev) => {
          if (!prev.some((m) => m.id === streamId)) {
            return [
              ...prev,
              { id: streamId, sender: 'ai', text: quiz.description || 'Here is your quiz.', quiz },
            ];
          }
          return prev.map((m) =>
            m.id === streamId ? { ...m, quiz: { ...quiz, questions: [...quiz.questions] } } : m,
          );
        });
      },
      onError: (message) => {
        setMessages((prev) => [
          ...prev,
          { id: makeMessageId(), sender: 'ai', text: `⚠️ ${message}` },
        ]);
        setIsTyping(false);
        setAgentStatus('');
      },
      onDone: () => {
        setIsTyping(false);
        setAgentStatus('');
        streamingIdRef.current = null;
        void api.chat.sessions().then(setPastSessions).catch(() => {});
        void loadProgress();
      },
    });

    setIsTyping(false);
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const updated = await api.updateMe({ goals: editGoals, interests: editInterests });
      setUserState(updated);
      setUser(updated);
    } catch {
      /* surface silently for now */
    } finally {
      setSavingProfile(false);
    }
  };

  const handlePipelineAction = async (id: number, newStatus: string) => {
    const backendStatus = newStatus === 'Approved' ? 'published' : 'pending';
    try {
      const updated = await api.content.setStatus(id, backendStatus);
      setPipelineItems((prev) => prev.map((item) => (item.id === id ? updated : item)));
    } catch {
      /* ignore */
    }
  };

  const handleJoinClass = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!joinCode.trim()) return;
    setJoinBusy(true);
    try {
      await api.classroom.join(joinCode.trim().toUpperCase());
      setJoinCode('');
      await loadAssignments();
    } catch {
      /* invalid code surfaced by empty list */
    } finally {
      setJoinBusy(false);
    }
  };

  const openPractice = async (moduleId: number) => {
    try {
      const mod = await api.content.get(moduleId);
      setPanelState({});
      setPracticeModule(mod);
    } catch {
      /* ignore */
    }
  };

  const handlePanelOption = async (questionId: number, selectedOption: string) => {
    setPanelState((prev) => ({
      ...prev,
      [questionId]: {
        selected: selectedOption,
        evaluated: true,
        correct: false,
        resolvedAnswer: '',
      },
    }));
    try {
      const result = await api.quiz.answerModule(questionId, selectedOption);
      setPanelState((prev) => ({
        ...prev,
        [questionId]: {
          selected: selectedOption,
          evaluated: true,
          correct: result.is_correct,
          resolvedAnswer: result.correct_answer,
          explanation: result.explanation,
        },
      }));
      void loadProgress();
      void loadAssignments();
      if (result.level_changed) {
        setUserState((prev) => {
          const next = { ...prev, level: result.level };
          setUser(next);
          return next;
        });
      }
    } catch {
      /* leave the optimistic state */
    }
  };

  const handleLogout = () => {
    clearSession();
    router.replace('/login');
  };

  const handleExportData = async () => {
    setDataBusy(true);
    setDataError('');
    setDataMsg('');
    try {
      const payload = await api.exportMyData();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `asset-export-user-${user.id}.json`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setDataMsg('Your data export has been downloaded.');
    } catch (err) {
      setDataError(err instanceof ApiError ? err.message : 'Could not export your data.');
    } finally {
      setDataBusy(false);
    }
  };

  const handleDeleteAccount = async () => {
    setDataBusy(true);
    setDataError('');
    try {
      await api.deleteMyAccount();
      clearSession();
      router.replace('/login');
    } catch (err) {
      setDataError(err instanceof ApiError ? err.message : 'Could not delete your account.');
      setDataBusy(false);
    }
  };

  const skillColor = (index: number) =>
    ['bg-indigo-500', 'bg-purple-500', 'bg-emerald-500', 'bg-amber-500'][index % 4];

  const navItems: { id: Tab; labelKey: string; label: string; icon: typeof Home }[] = [
    { id: 'hub', labelKey: 'nav.hub', label: 'Learning Hub', icon: Home },
    { id: 'library', labelKey: 'nav.library', label: 'Content Library & Quality', icon: BookOpen },
    { id: 'companion', labelKey: 'nav.companion', label: 'AI Companion', icon: Bot },
    { id: 'progress', labelKey: 'nav.progress', label: 'Progress & Analytics', icon: BarChart2 },
    { id: 'profile', labelKey: 'nav.profile', label: 'Learner Profile & Goals', icon: UserCheck },
    { id: 'settings', labelKey: 'nav.settings', label: 'Settings', icon: Settings },
  ];

  return (
    <div className="h-screen w-screen bg-[#030712] text-slate-100 flex overflow-hidden font-sans selection:bg-indigo-500 selection:text-white">
      {/* Sidebar Navigation */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 bg-slate-950/95 border-r border-white/10 flex flex-col justify-between transition-transform duration-300 md:static md:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="p-6">
          <div className="flex items-center justify-between mb-8">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-rose-500 flex items-center justify-center font-black text-white shadow-lg shadow-indigo-500/25 ring-1 ring-white/20">
                A
              </div>
              <span className="text-sm font-extrabold tracking-wider text-white">
                ASSET <span className="text-rose-400 font-normal">AI</span>
              </span>
            </div>
            <button
              onClick={() => setSidebarOpen(false)}
              aria-label={t('dash.closeSidebar', 'Close sidebar')}
              className="md:hidden text-slate-400 hover:text-white"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>

          <nav className="space-y-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => {
                    setActiveTab(item.id);
                    setSidebarOpen(false);
                  }}
                  aria-current={isActive ? 'page' : undefined}
                  className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-semibold transition ${
                    isActive
                      ? 'bg-gradient-to-r from-indigo-600 to-purple-600 text-white shadow-lg shadow-indigo-600/25 ring-1 ring-indigo-400/30'
                      : 'text-slate-400 hover:bg-white/[0.04] hover:text-white'
                  }`}
                >
                  <Icon className="w-4 h-4" aria-hidden="true" />
                  <span>{t(item.labelKey, item.label)}</span>
                </button>
              );
            })}
          </nav>

          {(user.role === 'teacher' || user.role === 'admin') && (
            <button
              onClick={() => router.push('/classroom')}
              className="mt-4 w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-semibold text-emerald-300 bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/20 transition"
            >
              <Users className="w-4 h-4" aria-hidden="true" />
              <span>{t('dash.classroom', 'Classroom Control')}</span>
            </button>
          )}

          {user.role === 'admin' && (
            <button
              onClick={() => router.push('/admin')}
              className="mt-2 w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-semibold text-amber-200 bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/20 transition"
            >
              <ShieldCheck className="w-4 h-4" aria-hidden="true" />
              <span>Admin Console</span>
            </button>
          )}
        </div>

        <div className="p-4 m-4 bg-slate-900/60 border border-white/10 rounded-2xl">
          <div className="flex items-center gap-3 mb-2">
            <div className="w-9 h-9 rounded-full bg-indigo-600 flex items-center justify-center font-bold text-xs text-white ring-2 ring-indigo-400/40">
              {avatar}
            </div>
            <div className="overflow-hidden">
              <p className="text-[10px] uppercase font-mono text-indigo-400 tracking-wider">{t('dash.loggedInAs', 'Logged in as')}</p>
              <p className="text-xs font-bold text-white truncate">{user.name}</p>
            </div>
          </div>
          <div className="pt-2 border-t border-white/5 flex justify-between items-center text-[10px] text-slate-400 font-mono">
            <span className="capitalize">{user.role}</span>
            <span className="text-emerald-400 font-bold">{user.level}</span>
          </div>
          <button
            onClick={handleLogout}
            className="mt-3 w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-[11px] font-semibold text-slate-300 hover:text-white bg-white/[0.03] hover:bg-rose-600/20 border border-white/10 transition"
          >
            <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
            {t('dash.logout', 'Log out')}
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col h-screen min-w-0 overflow-hidden bg-gradient-to-b from-[#030712] via-[#090d1a] to-[#04060f]">
        <header className="shrink-0 z-40 bg-slate-950/70 border-b border-white/10 px-6 lg:px-8 py-3.5 flex flex-col sm:flex-row justify-between items-center gap-4">
          <div className="flex items-center gap-4 w-full sm:w-auto">
            <button
              onClick={() => setSidebarOpen(true)}
              aria-label={t('dash.openSidebar', 'Open sidebar')}
              className="md:hidden text-slate-300 hover:text-white"
            >
              <Menu className="w-6 h-6" aria-hidden="true" />
            </button>
            <div>
              <h1 className="text-sm font-bold text-white">
                {t('dash.welcome', 'Welcome back, {name}! 🚀', { name: user.name })}
              </h1>
              <p className="text-[11px] text-slate-400">
                {t('dash.agentActive', 'Autonomous Pedagogical Agent Active')}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-4 w-full sm:w-auto justify-between sm:justify-end">
            <LocaleSwitcher />
            <div className="flex items-center gap-3 bg-slate-900/90 border border-white/10 px-4 py-1.5 rounded-2xl shadow-inner text-xs font-mono">
              <div className="flex items-center gap-1.5 text-amber-400">
                <Flame className="w-4 h-4 fill-amber-400" />
                <span className="font-bold">{progress?.streak ?? 0} Day{progress?.streak === 1 ? '' : 's'}</span>
              </div>
              <span className="text-slate-700">|</span>
              <div className="flex items-center gap-1.5 text-cyan-400">
                <Zap className="w-4 h-4 fill-cyan-400" />
                <span className="font-bold">{progress?.xp ?? 0} XP</span>
              </div>
              <span className="text-slate-700">|</span>
              <div className="flex items-center gap-1.5 text-rose-400">
                <Award className="w-4 h-4" />
                <span className="font-bold">{user.level}</span>
              </div>
            </div>
          </div>
        </header>

        <main
          id="main-content"
          className={`flex-1 min-h-0 ${
            activeTab === 'companion' ? 'overflow-hidden p-4 sm:p-6 flex flex-col' : 'overflow-y-auto p-6 lg:p-10'
          }`}
        >
          {/* TAB: HUB */}
          {activeTab === 'hub' && (
            <div className="max-w-6xl mx-auto space-y-8">
              <div className="bg-slate-900/60 border border-white/10 rounded-3xl p-6 backdrop-blur-xl shadow-xl flex flex-col md:flex-row justify-between items-start md:items-center gap-6">
                <div className="space-y-2">
                  <span className="text-xs font-mono bg-indigo-500/15 text-indigo-300 px-3 py-1 rounded-md ring-1 ring-indigo-500/30 font-bold">
                    Active Profile: {user.level} ({user.role})
                  </span>
                  <h3 className="text-base font-bold text-white">
                    Learning Goal: <span className="text-slate-300 font-normal">{user.goals || '—'}</span>
                  </h3>
                  <p className="text-xs text-slate-400">
                    Focus Interests: <span className="text-indigo-300">{user.interests || '—'}</span>
                  </p>
                </div>
                <button
                  onClick={() => setActiveTab('profile')}
                  className="px-4 py-2 bg-white/[0.05] hover:bg-white/[0.1] border border-white/10 text-xs font-semibold rounded-xl transition text-slate-200 shrink-0"
                >
                  Edit Profile &amp; Goals
                </button>
              </div>

              <div className="relative bg-gradient-to-r from-indigo-950/80 via-purple-950/60 to-slate-900/90 border border-indigo-500/30 rounded-3xl p-6 sm:p-8 shadow-2xl backdrop-blur-xl overflow-hidden">
                <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-6 relative z-10">
                  <div className="space-y-2">
                    <div className="flex items-center gap-2">
                      <span className="text-[10px] font-mono font-bold uppercase tracking-wider text-rose-400 bg-rose-500/10 px-3 py-1 rounded-full ring-1 ring-rose-500/20">
                        ⚡ Daily Practice
                      </span>
                      <span className="text-[10px] font-mono bg-emerald-500/10 text-emerald-300 px-2.5 py-0.5 rounded ring-1 ring-emerald-500/20 flex items-center gap-1">
                        <ShieldCheck className="w-3 h-3 text-emerald-400" />
                        Accuracy: {progress?.accuracy ?? 0}%
                      </span>
                    </div>
                    <h2 className="text-2xl font-black text-white">Practice with your AI Companion</h2>
                    <p className="text-slate-300 text-xs sm:text-sm max-w-xl leading-relaxed">
                      Ask for a lesson, a word game or a quiz. The agent adapts to your level and records
                      every answer to track your mastery.
                    </p>
                  </div>
                  <button
                    onClick={() => setActiveTab('companion')}
                    className="px-6 py-3.5 bg-white text-slate-950 text-xs font-extrabold rounded-2xl hover:bg-slate-200 shadow-xl transition flex items-center gap-2 shrink-0"
                  >
                    <Play className="w-4 h-4 fill-slate-950" />
                    <span>Launch AI Companion</span>
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                {[
                  { label: 'Attempts', value: progress?.total_attempts ?? 0 },
                  { label: 'Correct', value: progress?.correct_attempts ?? 0 },
                  { label: 'Accuracy', value: `${progress?.accuracy ?? 0}%` },
                ].map((s) => (
                  <div key={s.label} className="bg-slate-900/60 border border-white/10 rounded-2xl p-5 text-center">
                    <p className="text-2xl font-black text-white">{s.value}</p>
                    <p className="text-[11px] uppercase tracking-wider text-slate-400 mt-1">{s.label}</p>
                  </div>
                ))}
              </div>

              {/* Assignments from classes */}
              <div className="bg-slate-900/60 border border-white/10 rounded-3xl p-6">
                <div className="flex items-center gap-2 mb-4">
                  <ClipboardList className="w-4 h-4 text-emerald-400" />
                  <h3 className="text-sm font-bold text-white">Your assignments</h3>
                  <span className="text-[11px] text-slate-400">
                    {assignments.length > 0 ? `${assignments.length} from your classes` : ''}
                  </span>
                </div>

                {assignments.length === 0 ? (
                  <div className="flex flex-col sm:flex-row items-start sm:items-center gap-3">
                    <p className="text-xs text-slate-400 flex-1">
                      No assignments yet. Join a class with the code from your teacher.
                    </p>
                    <form onSubmit={handleJoinClass} className="flex gap-2 w-full sm:w-auto">
                      <input
                        value={joinCode}
                        onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                        aria-label="Class code"
                        placeholder="CLASS CODE"
                        maxLength={12}
                        className="w-36 bg-slate-950 border border-white/10 rounded-xl px-3 py-2 text-xs font-mono tracking-widest text-white placeholder-slate-600 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                      />
                      <button
                        type="submit"
                        disabled={joinBusy || !joinCode.trim()}
                        className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-bold rounded-xl transition"
                      >
                        Join
                      </button>
                    </form>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {assignments.map((a) => (
                      <div
                        key={a.id}
                        className="flex flex-col sm:flex-row justify-between sm:items-center gap-3 bg-slate-950/60 border border-white/5 rounded-2xl p-4"
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-[10px] font-mono text-indigo-300 bg-indigo-500/10 px-2 py-0.5 rounded ring-1 ring-indigo-500/20">
                              {a.class_name}
                            </span>
                            {a.completed && (
                              <span className="text-[10px] font-mono text-emerald-300 bg-emerald-500/10 px-2 py-0.5 rounded ring-1 ring-emerald-500/20 flex items-center gap-1">
                                <CheckCircle2 className="w-3 h-3" /> Completed
                              </span>
                            )}
                          </div>
                          <p className="text-sm font-bold text-white mt-1">{a.module_title}</p>
                          <p className="text-[11px] text-slate-400">
                            {a.module_type} · {a.level} · {a.question_count} questions ·{' '}
                            {a.attempts > 0 ? `${a.accuracy}% accuracy` : 'not started'}
                          </p>
                        </div>
                        <button
                          onClick={() => openPractice(a.module_id)}
                          className="px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold rounded-xl transition shrink-0"
                        >
                          {a.attempts > 0 ? 'Continue practice' : 'Start practice'}
                        </button>
                      </div>
                    ))}
                    <form onSubmit={handleJoinClass} className="flex gap-2 pt-1">
                      <input
                        value={joinCode}
                        onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                        aria-label="Join another class (code)"
                        placeholder="Join another class (code)"
                        maxLength={12}
                        className="flex-1 bg-slate-950 border border-white/10 rounded-xl px-3 py-2 text-xs font-mono tracking-widest text-white placeholder-slate-600 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                      />
                      <button
                        type="submit"
                        disabled={joinBusy || !joinCode.trim()}
                        className="px-4 py-2 bg-white/[0.06] hover:bg-white/[0.12] border border-white/10 text-slate-200 text-xs font-bold rounded-xl transition"
                      >
                        Join
                      </button>
                    </form>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB: LIBRARY */}
          {activeTab === 'library' && (
            <div className="max-w-6xl mx-auto space-y-6">
              <div>
                <h2 className="text-xl font-bold text-white">Content Library &amp; Quality Assurance</h2>
                <p className="text-xs text-slate-400">
                  Review AI-generated curriculum items, confidence ratings and pipeline statuses.
                </p>
              </div>

              {pipelineItems.length === 0 ? (
                <div className="bg-slate-900/60 border border-white/10 rounded-3xl p-10 text-center">
                  <BookOpen className="w-8 h-8 text-slate-500 mx-auto mb-3" />
                  <p className="text-sm text-slate-300">No modules yet.</p>
                  <p className="text-xs text-slate-500 mt-1">
                    {user.role === 'teacher'
                      ? 'Generate your first module in the Teacher Studio.'
                      : 'Published lessons will appear here once a teacher approves them.'}
                  </p>
                  {user.role === 'teacher' && (
                    <button
                      onClick={() => router.push('/teacher-studio')}
                      className="mt-5 px-5 py-2.5 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold rounded-xl transition"
                    >
                      Open Teacher Studio
                    </button>
                  )}
                </div>
              ) : (
                <div className="space-y-4">
                  {pipelineItems.map((item) => {
                    const confidencePct = Math.round(item.confidence * 100);
                    const published = item.status === 'published';
                    return (
                      <div
                        key={item.id}
                        className="bg-slate-900/70 border border-white/10 p-6 rounded-3xl backdrop-blur-xl flex flex-col md:flex-row justify-between items-start md:items-center gap-4 shadow-xl"
                      >
                        <div className="space-y-1.5">
                          <div className="flex items-center gap-2">
                            <span className="text-[10px] font-mono text-indigo-400 bg-indigo-500/10 px-2.5 py-0.5 rounded-md ring-1 ring-indigo-500/20">
                              {item.module_type}
                            </span>
                            <span className="text-[10px] font-mono text-emerald-400 bg-emerald-500/10 px-2.5 py-0.5 rounded-md ring-1 ring-emerald-500/20 flex items-center gap-1">
                              <ShieldCheck className="w-3 h-3" /> AI Confidence: {confidencePct}%
                            </span>
                          </div>
                          <h4 className="text-base font-bold text-white">{item.title}</h4>
                          <p className="text-xs text-slate-400">
                            Pipeline Status:{' '}
                            <span className={published ? 'text-emerald-400 font-semibold' : 'text-amber-400 font-semibold'}>
                              {published ? 'Published' : 'Pending Teacher Review'}
                            </span>
                          </p>
                        </div>

                        {user.role === 'teacher' ? (
                          <div className="flex items-center gap-2">
                            {!published ? (
                              <button
                                onClick={() => handlePipelineAction(item.id, 'Approved')}
                                className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold rounded-xl transition"
                              >
                                Approve Module
                              </button>
                            ) : (
                              <button
                                onClick={() => handlePipelineAction(item.id, 'Pending Teacher Review')}
                                className="px-4 py-2 bg-amber-600/30 hover:bg-amber-600 border border-amber-500/40 text-amber-300 hover:text-white text-xs font-bold rounded-xl transition"
                              >
                                Revoke Approval
                              </button>
                            )}
                          </div>
                        ) : (
                          <span className="px-3 py-1.5 bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 text-xs font-bold rounded-xl flex items-center gap-1.5">
                            <CheckCircle2 className="w-4 h-4 text-emerald-400" /> Teacher Verified
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* TAB: AI COMPANION */}
          {activeTab === 'companion' && (
            <div className="flex-1 min-h-0 flex flex-col max-w-5xl mx-auto w-full">
              <div className="shrink-0 flex justify-between items-center bg-slate-900/60 border border-white/10 px-4 py-2.5 rounded-2xl mb-3">
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-xl bg-indigo-500/20 border border-indigo-500/30 flex items-center justify-center text-indigo-300 font-bold">
                    🤖
                  </div>
                  <div>
                    <h3 className="text-xs font-bold text-white">Personalized Learning Guide</h3>
                    <p className="text-[10px] text-emerald-400 flex items-center gap-1">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                      Active • Validated Pedagogical Engine
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    onClick={startNewSession}
                    className="px-3 py-1.5 bg-indigo-600/20 hover:bg-indigo-600/30 border border-indigo-500/30 text-indigo-300 text-xs font-semibold rounded-xl transition flex items-center gap-1.5"
                  >
                    <PlusCircle className="w-3.5 h-3.5" />
                    <span>New Chat</span>
                  </button>
                  <button
                    onClick={() => setChatHistoryOpen(!chatHistoryOpen)}
                    className="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 border border-white/10 text-slate-300 text-xs font-semibold rounded-xl transition flex items-center gap-1.5"
                  >
                    <Clock className="w-3.5 h-3.5" />
                    <span>Past Sessions ({pastSessions.length})</span>
                  </button>
                </div>
              </div>

              <div className="flex-1 min-h-0 flex gap-4 overflow-hidden relative">
                <div className="flex-1 min-h-0 bg-slate-900/50 border border-white/10 rounded-2xl flex flex-col justify-between p-4 overflow-hidden shadow-2xl">
                  <div ref={chatFeedRef} className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-2 overscroll-contain">
                    {messages.map((msg) => (
                      <div key={msg.id} className={`flex ${msg.sender === 'user' ? 'justify-end' : 'justify-start'}`}>
                        <div
                          className={`max-w-[85%] rounded-2xl px-4 py-3.5 text-xs leading-relaxed ${
                            msg.sender === 'user'
                              ? 'bg-indigo-600 text-white rounded-br-none shadow-md'
                              : 'bg-slate-800/95 text-slate-200 border border-white/10 rounded-bl-none shadow-md'
                          }`}
                        >
                          <div className="prose prose-invert prose-xs max-w-none">
                            <ReactMarkdown>{msg.text}</ReactMarkdown>
                          </div>

                          {msg.quiz && msg.quiz.questions && msg.quiz.questions.length > 0 && (
                            <div className="mt-4 space-y-4 pt-3 border-t border-white/10">
                              {msg.quiz.title && (
                                <div className="flex items-center gap-2 text-indigo-300 font-bold text-xs">
                                  <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
                                  <span>{msg.quiz.title}</span>
                                </div>
                              )}

                              {msg.quiz.questions.map((q, qIdx) => {
                                const qKey = `${msg.id}_${q.id}`;
                                const state = quizState[qKey];

                                if (msg.quiz?.kind === 'word_order') {
                                  return (
                                    <WordOrderGame
                                      key={qKey}
                                      question={q}
                                      index={qIdx}
                                      state={state}
                                      onSubmit={(selected) => handleOptionClick(qKey, selected, q)}
                                    />
                                  );
                                }

                                return (
                                  <div key={qKey} className="bg-slate-950/80 border border-indigo-500/30 p-3.5 rounded-xl space-y-2.5">
                                    <p className="font-bold text-white text-xs">
                                      Q{qIdx + 1}. {q.question}
                                    </p>

                                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                                      {q.options.map((opt, optIdx) => {
                                        let btnStyle = 'bg-slate-900 hover:bg-indigo-600/30 border-white/10 text-slate-300';
                                        if (state?.evaluated) {
                                          if (opt === state.resolvedAnswer) {
                                            btnStyle = 'bg-emerald-600/30 border-emerald-500 text-emerald-300 font-bold';
                                          } else if (opt === state.selected) {
                                            btnStyle = 'bg-rose-600/30 border-rose-500 text-rose-300';
                                          }
                                        }
                                        return (
                                          <button
                                            key={optIdx}
                                            disabled={Boolean(state?.evaluated)}
                                            onClick={() => handleOptionClick(qKey, opt, q)}
                                            className={`border text-left py-2 px-3 rounded-lg text-[11px] transition ${btnStyle}`}
                                          >
                                            {opt}
                                          </button>
                                        );
                                      })}
                                    </div>

                                    {state?.evaluated && (
                                      <div className="mt-2 p-2.5 bg-slate-900 border border-white/10 rounded-lg text-[11px]">
                                        <p className={`font-bold mb-0.5 ${state.correct ? 'text-emerald-400' : 'text-rose-400'}`}>
                                          {state.correct
                                            ? '🎉 Correct Answer!'
                                            : `❌ Incorrect. Correct answer: ${state.resolvedAnswer}`}
                                        </p>
                                        {state.explanation && (
                                          <p className="text-slate-400 mt-1">
                                            <strong className="text-slate-300">Explanation:</strong> {state.explanation}
                                          </p>
                                        )}
                                      </div>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}

                    {isTyping && (
                      <div className="flex justify-start">
                        <div className="bg-slate-800 border border-white/10 rounded-2xl px-4 py-2.5 flex items-center gap-2">
                          <span className="flex items-center gap-1.5">
                            <span className="w-1.5 h-1.5 bg-indigo-400 rounded-full animate-bounce" />
                            <span className="w-1.5 h-1.5 bg-indigo-400 rounded-full animate-bounce [animation-delay:0.2s]" />
                            <span className="w-1.5 h-1.5 bg-indigo-400 rounded-full animate-bounce [animation-delay:0.4s]" />
                          </span>
                          {agentStatus && (
                            <span className="text-[11px] text-slate-400">{agentStatus}</span>
                          )}
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="shrink-0 pt-2.5 pb-1 flex flex-wrap gap-2">
                    {['🗣️ Practice Speaking', '🎮 Play Word Game', '📝 Quiz Me'].map((pill, i) => (
                      <button
                        key={i}
                        onClick={() => handleSendMessage(pill.replace(/^[^\w\s]+/, '').trim())}
                        className="text-[11px] font-semibold bg-white/[0.04] hover:bg-indigo-600/20 border border-white/10 hover:border-indigo-500/30 px-3 py-1 rounded-full text-slate-300 transition"
                      >
                        {pill}
                      </button>
                    ))}
                  </div>

                  <div className="shrink-0 pt-2 border-t border-white/10 flex gap-2">
                    <input
                      type="text"
                      value={inputMessage}
                      onChange={(e) => setInputMessage(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleSendMessage()}
                      aria-label="Message the AI companion"
                      placeholder="Ask your guide anything (e.g. 'Play Word Game', 'Give me a quiz')..."
                      className="flex-1 bg-slate-950/80 border border-white/10 rounded-xl px-4 py-2.5 text-xs text-white placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                    <button
                      onClick={() => handleSendMessage()}
                      className="px-4 py-2.5 bg-indigo-600 hover:bg-indigo-500 text-white rounded-xl shadow-md transition"
                    >
                      <Send className="w-4 h-4" />
                    </button>
                  </div>
                </div>

                <AnimatePresence>
                  {chatHistoryOpen && (
                    <motion.div
                      initial={{ width: 0, opacity: 0 }}
                      animate={{ width: 280, opacity: 1 }}
                      exit={{ width: 0, opacity: 0 }}
                      className="bg-slate-900/95 border border-white/10 rounded-2xl p-4 overflow-hidden flex flex-col shadow-2xl shrink-0"
                    >
                      <div className="flex justify-between items-center mb-4 pb-2 border-b border-white/10">
                        <span className="text-xs font-bold text-white">Saved Chat Threads</span>
                        <button onClick={() => setChatHistoryOpen(false)} className="text-slate-400 hover:text-white">
                          <X className="w-4 h-4" />
                        </button>
                      </div>
                      <div className="space-y-2 overflow-y-auto flex-1">
                        {pastSessions.length > 0 ? (
                          pastSessions.map((session) => (
                            <div
                              key={session.session_id}
                              onClick={() => switchSession(session.session_id)}
                              className={`p-3 border rounded-xl cursor-pointer transition ${
                                currentSessionId === session.session_id
                                  ? 'bg-indigo-600/20 border-indigo-500/40 text-white font-semibold'
                                  : 'bg-white/[0.03] hover:bg-white/[0.07] border-white/5 text-slate-300'
                              }`}
                            >
                              <p className="text-xs truncate">{session.title}</p>
                            </div>
                          ))
                        ) : (
                          <p className="text-xs text-slate-500 text-center mt-4">No past sessions.</p>
                        )}
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            </div>
          )}

          {/* TAB: PROGRESS */}
          {activeTab === 'progress' && (
            <div className="max-w-6xl mx-auto space-y-8">
              <div>
                <h2 className="text-xl font-bold text-white">Strengths &amp; Weaknesses Analysis</h2>
                <p className="text-xs text-slate-400">
                  Real performance metrics recorded by the agent as you answer.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div className="bg-slate-900/60 border border-white/10 p-6 rounded-3xl backdrop-blur-xl shadow-xl space-y-5">
                  <h3 className="text-sm font-bold text-white mb-2">Skill Mastery Breakdown</h3>
                  {progress && progress.skills.length > 0 ? (
                    progress.skills.map((item, idx) => (
                      <div key={item.skill} className="space-y-1.5">
                        <div className="flex justify-between text-xs font-semibold">
                          <span className="text-slate-300">{item.skill}</span>
                          <span className="text-indigo-300 font-mono">{item.score}%</span>
                        </div>
                        <div className="w-full bg-slate-950 h-2.5 rounded-full overflow-hidden p-0.5 ring-1 ring-white/10">
                          <div style={{ width: `${item.score}%` }} className={`h-full rounded-full ${skillColor(idx)}`} />
                        </div>
                      </div>
                    ))
                  ) : (
                    <p className="text-xs text-slate-500">
                      No data yet — complete a quiz with the AI Companion to build your mastery profile.
                    </p>
                  )}
                </div>

                <div className="bg-slate-900/60 border border-white/10 p-6 rounded-3xl backdrop-blur-xl shadow-xl flex flex-col justify-between">
                  <div>
                    <div className="flex items-center gap-2 text-rose-400 mb-3">
                      <Sparkles className="w-5 h-5" />
                      <h3 className="text-sm font-bold text-white">Overall Performance</h3>
                    </div>
                    <p className="text-xs text-slate-300 leading-relaxed">
                      You have completed <strong className="text-white">{progress?.total_attempts ?? 0}</strong>{' '}
                      attempts with an accuracy of <strong className="text-white">{progress?.accuracy ?? 0}%</strong>{' '}
                      and a current streak of <strong className="text-white">{progress?.streak ?? 0}</strong>.
                    </p>
                  </div>
                  <button
                    onClick={() => setActiveTab('companion')}
                    className="mt-6 w-full py-3 bg-gradient-to-r from-rose-500 to-indigo-600 text-white text-xs font-bold rounded-xl shadow-lg transition"
                  >
                    Practice with AI Companion
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* TAB: PROFILE */}
          {activeTab === 'profile' && (
            <div className="max-w-2xl mx-auto space-y-6">
              <div className="bg-slate-900/60 border border-white/10 p-8 rounded-3xl backdrop-blur-xl shadow-2xl">
                <div className="flex items-center gap-4 mb-6">
                  <div className="w-14 h-14 rounded-2xl bg-indigo-600 flex items-center justify-center font-black text-xl text-white shadow-lg">
                    {avatar}
                  </div>
                  <div>
                    <h2 className="text-lg font-bold text-white">{user.name}</h2>
                    <p className="text-xs text-indigo-400 font-mono">
                      Logged-in Profile • Role: <span className="uppercase">{user.role}</span>
                    </p>
                  </div>
                </div>

                <form onSubmit={handleSaveProfile} className="space-y-4 text-xs">
                  <div>
                    <label htmlFor="profile-level" className="block font-semibold text-slate-400 uppercase mb-1">Current Proficiency Level</label>
                    <input
                      id="profile-level"
                      type="text"
                      disabled
                      value={user.level}
                      className="w-full bg-slate-950 border border-white/10 rounded-xl p-3 text-slate-400 font-mono cursor-not-allowed"
                    />
                  </div>
                  <div>
                    <label htmlFor="profile-goals" className="block font-semibold text-slate-400 uppercase mb-1">Personal Learning Goals</label>
                    <textarea
                      id="profile-goals"
                      rows={3}
                      value={editGoals}
                      onChange={(e) => setEditGoals(e.target.value)}
                      className="w-full bg-slate-950 border border-white/10 rounded-xl p-3 text-white focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                  </div>
                  <div>
                    <label htmlFor="profile-interests" className="block font-semibold text-slate-400 uppercase mb-1">Personal Interests</label>
                    <input
                      id="profile-interests"
                      type="text"
                      value={editInterests}
                      onChange={(e) => setEditInterests(e.target.value)}
                      className="w-full bg-slate-950 border border-white/10 rounded-xl p-3 text-white focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={savingProfile}
                    className="w-full py-3 bg-indigo-600 hover:bg-indigo-500 text-white font-bold rounded-xl shadow-md transition disabled:opacity-50 flex items-center justify-center gap-2"
                  >
                    {savingProfile && <Loader2 className="w-4 h-4 animate-spin" />}
                    {savingProfile ? 'Saving...' : 'Save Profile & Goals'}
                  </button>
                </form>
              </div>
            </div>
          )}

          {/* TAB: SETTINGS */}
          {activeTab === 'settings' && (
            <div className="max-w-2xl mx-auto space-y-6">
              <div className="bg-slate-900/60 border border-white/10 p-8 rounded-3xl backdrop-blur-xl shadow-2xl">
                <h2 className="text-lg font-bold text-white mb-2">Platform Settings</h2>
                <p className="text-xs text-slate-400 mb-6">Configure interface appearance and agent response telemetry.</p>
                <div className="space-y-4 text-xs text-slate-300">
                  <p>
                    • Autonomous Agent Pipeline: <span className="text-emerald-400 font-bold">Enabled</span>
                  </p>
                  <p>
                    • Quality Review Threshold:{' '}
                    <span className="text-indigo-400 font-bold">90% Confidence Score</span>
                  </p>
                  <p>
                    • Session:{' '}
                    <span className="text-emerald-400 font-bold">
                      Authenticated as {user.email || user.name}
                    </span>
                  </p>
                </div>
              </div>

              <div className="bg-slate-900/60 border border-white/10 p-8 rounded-3xl backdrop-blur-xl shadow-2xl">
                <h2 className="text-lg font-bold text-white mb-2">Data &amp; privacy</h2>
                <p className="text-xs text-slate-400 mb-6">
                  Download a copy of everything we store about you, or permanently erase your
                  account and personal data. Erasure is irreversible.
                </p>

                {dataError && (
                  <p
                    role="alert"
                    className="mb-4 text-xs text-red-400 bg-red-500/10 border border-red-500/30 rounded-xl p-3"
                  >
                    {dataError}
                  </p>
                )}
                {dataMsg && (
                  <p className="mb-4 text-xs text-emerald-400 bg-emerald-500/10 border border-emerald-500/30 rounded-xl p-3">
                    {dataMsg}
                  </p>
                )}

                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={handleExportData}
                    disabled={dataBusy}
                    aria-busy={dataBusy}
                    className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white transition"
                  >
                    <Download aria-hidden="true" className="w-3.5 h-3.5" />
                    Download my data
                  </button>

                  {!confirmDelete ? (
                    <button
                      type="button"
                      onClick={() => setConfirmDelete(true)}
                      disabled={dataBusy}
                      className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-red-600/90 hover:bg-red-500 disabled:opacity-50 text-white transition"
                    >
                      <Trash2 aria-hidden="true" className="w-3.5 h-3.5" />
                      Delete my account
                    </button>
                  ) : (
                    <span className="flex flex-wrap items-center gap-3">
                      <span className="text-xs text-slate-300">Delete permanently?</span>
                      <button
                        type="button"
                        onClick={handleDeleteAccount}
                        disabled={dataBusy}
                        aria-busy={dataBusy}
                        className="px-3 py-2 rounded-xl text-xs font-bold bg-red-600 hover:bg-red-500 disabled:opacity-50 text-white transition"
                      >
                        Yes, erase everything
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(false)}
                        disabled={dataBusy}
                        className="px-3 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-slate-200 transition"
                      >
                        Cancel
                      </button>
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}
        </main>
      </div>

      {/* Practice overlay for assigned modules (server-graded, no answer key) */}
      <AnimatePresence>
        {practiceModule && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[60] bg-black/70 backdrop-blur-sm flex items-center justify-center p-4"
            onClick={() => setPracticeModule(null)}
          >
            <motion.div
              initial={{ scale: 0.96, y: 10 }}
              animate={{ scale: 1, y: 0 }}
              exit={{ scale: 0.96, opacity: 0 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-2xl max-h-[85vh] overflow-y-auto bg-slate-900 border border-white/10 rounded-3xl p-6 shadow-2xl"
            >
              <div className="flex justify-between items-start gap-4 mb-4">
                <div>
                  <h3 className="text-base font-bold text-white">{practiceModule.title}</h3>
                  <p className="text-[11px] text-slate-400">
                    {practiceModule.module_type} · {practiceModule.level} · {practiceModule.questions.length} questions
                  </p>
                </div>
                <button
                  onClick={() => setPracticeModule(null)}
                  className="text-slate-400 hover:text-white shrink-0"
                  aria-label="Close practice"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="space-y-4">
                {practiceModule.questions.map((q, qIdx) => {
                  const state = panelState[q.id];
                  return (
                    <div key={q.id} className="bg-slate-950/80 border border-indigo-500/20 rounded-2xl p-4 space-y-2.5">
                      <p className="text-xs font-bold text-white">
                        Q{qIdx + 1}. {q.question}
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {q.options.map((opt) => {
                          let btn = 'bg-slate-900 hover:bg-indigo-600/30 border-white/10 text-slate-300';
                          if (state?.evaluated) {
                            if (opt === state.resolvedAnswer)
                              btn = 'bg-emerald-600/30 border-emerald-500 text-emerald-300 font-bold';
                            else if (opt === state.selected)
                              btn = 'bg-rose-600/30 border-rose-500 text-rose-300';
                          }
                          return (
                            <button
                              key={opt}
                              disabled={Boolean(state?.evaluated)}
                              onClick={() => handlePanelOption(q.id, opt)}
                              className={`border text-left py-2 px-3 rounded-lg text-[11px] transition ${btn}`}
                            >
                              {opt}
                            </button>
                          );
                        })}
                      </div>
                      {state?.evaluated && (
                        <div className="p-2.5 bg-slate-900 border border-white/10 rounded-lg text-[11px]">
                          <p className={`font-bold ${state.correct ? 'text-emerald-400' : 'text-rose-400'}`}>
                            {state.correct ? '🎉 Correct!' : `❌ Incorrect. Correct answer: ${state.resolvedAnswer}`}
                          </p>
                          {state.explanation && (
                            <p className="text-slate-400 mt-1">
                              <strong className="text-slate-300">Explanation:</strong> {state.explanation}
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

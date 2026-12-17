'use client';

/**
 * Learner dashboard — the app shell plus one active tab.
 *
 * This file owns all state and side-effects; presentation lives in
 * `components/dashboard/*`. The tabs are pure views driven by props.
 */

import { useState, useRef, useEffect, useCallback, useSyncExternalStore } from 'react';
import { useRouter } from 'next/navigation';
import { BarChart2, BookOpen, Bot, Home, Settings, UserCheck } from 'lucide-react';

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
import { markChatEvent } from '@/lib/chatMetrics';

import Sidebar from '@/components/dashboard/Sidebar';
import TopBar from '@/components/dashboard/TopBar';
import HubTab from '@/components/dashboard/HubTab';
import LibraryTab from '@/components/dashboard/LibraryTab';
import CompanionTab from '@/components/dashboard/CompanionTab';
import ProgressTab from '@/components/dashboard/ProgressTab';
import ProfileTab from '@/components/dashboard/ProfileTab';
import SettingsTab from '@/components/dashboard/SettingsTab';
import PracticeModal from '@/components/dashboard/PracticeModal';
import type {
  ChatMessageItem,
  DashboardTab,
  NavItem,
  QuestionState,
  QuestionStateMap,
} from '@/components/dashboard/types';

/** Which Companion conversation was last open, restored after a refresh. */
const CHAT_SESSION_KEY = 'asset_chat_session';

/** Stable client-side id for a chat message (used to stream into the right bubble). */
let messageSeq = 0;
function makeMessageId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  messageSeq += 1;
  return `msg-${Date.now()}-${messageSeq}`;
}

/**
 * Desktop sidebar rail state, persisted per device. An external store read
 * through `useSyncExternalStore` keeps SSR/hydration safe (server sees the
 * default: open) and satisfies the no-setState-in-effect lint rule.
 */
const sidebarStore = {
  listeners: new Set<() => void>(),
  memory: null as boolean | null,
  subscribe(listener: () => void): () => void {
    sidebarStore.listeners.add(listener);
    return () => {
      sidebarStore.listeners.delete(listener);
    };
  },
  getSnapshot(): boolean {
    if (sidebarStore.memory !== null) return sidebarStore.memory;
    try {
      return window.localStorage.getItem('asset_sidebar_collapsed') === '1';
    } catch {
      return false; // storage blocked — default (open) holds
    }
  },
  getServerSnapshot(): boolean {
    return false; // open by default
  },
  set(next: boolean): void {
    sidebarStore.memory = next;
    try {
      window.localStorage.setItem('asset_sidebar_collapsed', next ? '1' : '0');
    } catch {
      /* persisting is best-effort; the in-memory value already holds */
    }
    sidebarStore.listeners.forEach((listener) => listener());
  },
};

export default function DashboardPage() {
  const router = useRouter();
  const [activeTab, setActiveTab] = useState<DashboardTab>('hub');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  // Desktop rail: open by default, remembered per device.
  const sidebarCollapsed = useSyncExternalStore(
    sidebarStore.subscribe,
    sidebarStore.getSnapshot,
    sidebarStore.getServerSnapshot,
  );
  const toggleSidebarCollapsed = useCallback(() => {
    sidebarStore.set(!sidebarStore.getSnapshot());
  }, []);

  const [user, setUserState] = useState<AuthUser>({
    id: 0,
    name: 'Learner',
    email: '',
    role: 'learner',
    level: 'Beginner',
    level_locked: false,
    goals: '',
    interests: '',
  });
  const [editLevel, setEditLevel] = useState('Beginner');
  const [autoLevel, setAutoLevel] = useState(true);
  const [editGoals, setEditGoals] = useState('');
  const [editInterests, setEditInterests] = useState('');
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileMsg, setProfileMsg] = useState('');
  const [profileError, setProfileError] = useState('');
  const [editName, setEditName] = useState('');
  const [accountBusy, setAccountBusy] = useState(false);
  const [accountMsg, setAccountMsg] = useState('');
  const [accountError, setAccountError] = useState('');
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
  const [panelState, setPanelState] = useState<Record<number, QuestionState>>({});

  const [currentSessionId, setCurrentSessionId] = useState<string>('main_session');
  /** Latest session id for stream callbacks (state is stale inside closures). */
  const currentSessionRef = useRef(currentSessionId);
  /** Monotonic token so a slow history fetch cannot overwrite a newer switch. */
  const sessionRequestRef = useRef(0);
  /** Synchronous in-flight flag: state updates are too late for double clicks. */
  const sendingRef = useRef(false);
  /** Request id of the current stream, for first-visible-token timing. */
  const streamRequestIdRef = useRef<string | null>(null);
  const visibleTokenMarkedRef = useRef(false);
  useEffect(() => {
    currentSessionRef.current = currentSessionId;
  }, [currentSessionId]);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [quizState, setQuizState] = useState<QuestionStateMap>({});
  const [inputMessage, setInputMessage] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const [agentStatus, setAgentStatus] = useState('');
  const [chatHistoryOpen, setChatHistoryOpen] = useState(false);
  const [pastSessions, setPastSessions] = useState<SessionSummary[]>([]);
  /** Image waiting to be sent with the next chat message (data URL). */
  const [pendingAttachment, setPendingAttachment] = useState<{
    name: string;
    mime: string;
    data: string;
  } | null>(null);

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

  const startNewSession = () => {
    const newId = 'session_' + Math.floor(Math.random() * 10000000);
    setCurrentSessionId(newId);
    try {
      window.localStorage.setItem(CHAT_SESSION_KEY, newId);
    } catch {
      /* storage is best-effort */
    }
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

  const deleteSession = useCallback(async (sessionId: string) => {
    if (!window.confirm('Delete this conversation? This cannot be undone.')) return;
    try {
      await api.chat.deleteSession(sessionId);
      setPastSessions((prev) => prev.filter((s) => s.session_id !== sessionId));
      if (currentSessionId === sessionId) {
        startNewSession();
      }
    } catch {
      alert('Failed to delete conversation.');
    }
  }, [currentSessionId, startNewSession]);

  const switchSession = useCallback(async (sessionId: string) => {
    const requestId = ++sessionRequestRef.current;
    setCurrentSessionId(sessionId);
    try {
      window.localStorage.setItem(CHAT_SESSION_KEY, sessionId);
    } catch {
      /* storage is best-effort */
    }
    setChatHistoryOpen(false);
    try {
      const history = await api.chat.messages(sessionId);
      // A newer switch (or a refreshed list) won the race: drop this result.
      if (sessionRequestRef.current !== requestId) return;
      setMessages(
        history.length > 0
          ? history.map((h) => ({
              id: makeMessageId(),
              sender: h.sender,
              text: h.text,
              kind: h.kind ?? null,
              quiz: h.quiz ?? undefined,
              plan: h.plan ?? undefined,
            }))
          : [{ id: makeMessageId(), sender: 'ai', text: 'Welcome back! What would you like to practice?' }],
      );
    } catch {
      if (sessionRequestRef.current !== requestId) return;
      setMessages([{ id: makeMessageId(), sender: 'ai', text: "Let's continue practicing!" }]);
    }
  }, []);

  const loadSessions = useCallback(async () => {
    try {
      const sessions = await api.chat.sessions();
      setPastSessions(sessions);
      if (sessions.length > 0) {
        // Restore the conversation the user was in before a refresh; only
        // fall back to the most recent one when it no longer exists.
        let stored: string | null = null;
        try {
          stored = window.localStorage.getItem(CHAT_SESSION_KEY);
        } catch {
          /* storage is best-effort */
        }
        const target =
          (stored && sessions.find((s) => s.session_id === stored)?.session_id) ||
          sessions[sessions.length - 1].session_id;
        await switchSession(target);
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
      setEditLevel(current.level || 'Beginner');
      setAutoLevel(!current.level_locked);
      setEditGoals(current.goals || '');
      setEditInterests(current.interests || '');
      setEditName(current.name);
      /* eslint-enable react-hooks/set-state-in-effect */
    }
    // Re-read the profile from the server: the cached copy can predate a level
    // change made in another tab, and it carries the authoritative level/level_locked.
    void api
      .me()
      .then((fresh) => {
        setUserState(fresh);
        setUser(fresh);
        setEditLevel(fresh.level || 'Beginner');
        setAutoLevel(!fresh.level_locked);
        setEditGoals(fresh.goals || '');
        setEditInterests(fresh.interests || '');
        setEditName(fresh.name);
      })
      .catch(() => {});
    void Promise.allSettled([loadSessions(), loadContent(), loadProgress(), loadAssignments()]);
  }, [router, loadSessions, loadContent, loadProgress, loadAssignments]);

  const handleOptionClick = async (
    qKey: string,
    selectedOption: string,
    question: PublicQuiz['questions'][number],
  ) => {
    // Lock the question while the server grades it. The verdict is genuinely
    // unknown until the response arrives, so show a pending state instead of
    // optimistically declaring the answer incorrect (which briefly rendered
    // "❌ Incorrect. Correct answer:" with nothing after it).
    setQuizState((prev) => ({
      ...prev,
      [qKey]: {
        selected: selectedOption,
        pending: true,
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
          pending: false,
          evaluated: true,
          correct: result.is_correct,
          resolvedAnswer: result.correct_answer,
          acceptedAlternative: Boolean(result.accepted_alternative),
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
          pending: false,
          evaluated: true,
          correct: false,
          resolvedAnswer: '',
          explanation: 'Grading failed — please try again.',
        },
      }));
    }
  };

  const handleSendMessage = async (textToSend?: string) => {
    // One in-flight turn per conversation: ignore duplicate submissions
    // (double click / Enter while the stream is still running).
    if (sendingRef.current) return;
    const text = (textToSend ?? inputMessage).trim();
    if (!text && !pendingAttachment) return;
    sendingRef.current = true;
    visibleTokenMarkedRef.current = false;
    streamRequestIdRef.current = null;
    const sendSession = currentSessionId;

    const attachment = pendingAttachment;
    // The thumbnail is shown on the user's bubble without the full payload.
    const attachmentPreview = attachment
      ? { name: attachment.name, url: attachment.data }
      : undefined;

    if (!textToSend) setInputMessage('');
    setPendingAttachment(null);
    setMessages((prev) => [
      ...prev,
      { id: makeMessageId(), sender: 'user', text, attachment: attachmentPreview },
    ]);
    setIsTyping(true);
    setAgentStatus('');
    // The AI reply accumulates into a single bubble identified by this id.
    streamingIdRef.current = makeMessageId();

    await api.chat.stream(
      text || 'I attached a photo — help me talk about it.',
      currentSessionId,
      {
      onRequestId: (requestId) => {
        streamRequestIdRef.current = requestId;
      },
      onStatus: (status) => {
        if (currentSessionRef.current === sendSession) setAgentStatus(status);
      },
      onDelta: (delta) => {
        if (currentSessionRef.current !== sendSession) return;
        setAgentStatus('');
        const streamId = streamingIdRef.current;
        if (!streamId) return;
        setMessages((prev) => {
          if (!prev.some((m) => m.id === streamId)) {
            return [...prev, { id: streamId, sender: 'ai', text: delta }];
          }
          return prev.map((m) => (m.id === streamId ? { ...m, text: m.text + delta } : m));
        });
        // First assistant text actually painted: measured one frame after the
        // state update commits. Only for the request that produced it.
        const requestId = streamRequestIdRef.current;
        if (requestId && !visibleTokenMarkedRef.current) {
          visibleTokenMarkedRef.current = true;
          requestAnimationFrame(() => markChatEvent(requestId, 'first_visible_token'));
        }
      },
      onQuiz: (quiz) => {
        if (currentSessionRef.current !== sendSession) return;
        const streamId = streamingIdRef.current;
        if (!streamId) return;
        setMessages((prev) => {
          const kind = quiz.kind === 'word_order' ? 'game' : 'quiz';
          if (!prev.some((m) => m.id === streamId)) {
            return [
              ...prev,
              {
                id: streamId,
                sender: 'ai',
                text: quiz.description || 'Here is your quiz.',
                kind,
                quiz,
              },
            ];
          }
          return prev.map((m) =>
            m.id === streamId
              ? { ...m, kind, quiz: { ...quiz, questions: [...quiz.questions] } }
              : m,
          );
        });
      },
      onPlan: (plan) => {
        if (currentSessionRef.current !== sendSession) return;
        const streamId = streamingIdRef.current;
        if (!streamId) return;
        setMessages((prev) => {
          if (!prev.some((m) => m.id === streamId)) {
            return [
              ...prev,
              {
                id: streamId,
                sender: 'ai',
                text: plan.text_response || plan.title,
                kind: 'lesson_plan',
                plan,
              },
            ];
          }
          return prev.map((m) =>
            m.id === streamId ? { ...m, kind: 'lesson_plan', plan } : m,
          );
        });
      },
      onError: (message) => {
        if (currentSessionRef.current === sendSession) {
          setMessages((prev) => [
            ...prev,
            { id: makeMessageId(), sender: 'ai', text: `⚠️ ${message}` },
          ]);
        }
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
    }, attachment);

    sendingRef.current = false;
    setIsTyping(false);
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setProfileMsg('');
    setProfileError('');
    try {
      const isLearner = String(user?.role ?? '').toLowerCase() === 'learner';
      const updated = await api.updateMe({
        goals: editGoals,
        interests: editInterests,
        // Only learners carry a proficiency level. `level_locked` is always sent
        // explicitly so the switch — not the server default — decides whether
        // performance may move the level later.
        ...(isLearner ? { level: editLevel, level_locked: !autoLevel } : {}),
      });
      setUserState(updated);
      setUser(updated);
      setEditLevel(updated.level || 'Beginner');
      setAutoLevel(!updated.level_locked);
      setProfileMsg(
        isLearner
          ? 'Saved. Your next reply from the Companion uses this level.'
          : 'Saved.',
      );
    } catch {
      setProfileError('Could not save your profile. Please try again.');
    } finally {
      setSavingProfile(false);
    }
  };

  /** The Settings tab lets the learner rename themselves; backend enforces 1–100 chars. */
  const handleSaveAccount = async () => {
    const name = editName.trim();
    if (!name) {
      setAccountMsg('');
      setAccountError('Please enter a name first.');
      return;
    }
    setAccountBusy(true);
    setAccountMsg('');
    setAccountError('');
    try {
      const updated = await api.updateMe({ name });
      setUserState(updated);
      setUser(updated); // keeps the sidebar chip and TopBar greeting in sync
      setEditName(updated.name);
      setAccountMsg('Saved. Your name is now used everywhere in the app.');
    } catch {
      setAccountError('Could not save your name. Please try again.');
    } finally {
      setAccountBusy(false);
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
    const publishedVersionId = practiceModule?.published_version_id;
    if (!publishedVersionId) return;
    setPanelState((prev) => ({
      ...prev,
      [questionId]: {
        selected: selectedOption,
        pending: true,
        evaluated: true,
        correct: false,
        resolvedAnswer: '',
      },
    }));
    try {
      const result = await api.quiz.answerModule(questionId, selectedOption, publishedVersionId);
      setPanelState((prev) => ({
        ...prev,
        [questionId]: {
          selected: selectedOption,
          pending: false,
          evaluated: true,
          correct: result.is_correct,
          resolvedAnswer: result.correct_answer,
          acceptedAlternative: Boolean(result.accepted_alternative),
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
    void api.logout(); // also clears the httpOnly refresh cookie server-side
    clearSession();
    window.location.href = "/login";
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

  const navItems: NavItem[] = [
    { id: 'hub', labelKey: 'nav.hub', label: user.role === 'learner' ? 'Learning Hub' : 'Teaching Hub', icon: Home },
    { id: 'library', labelKey: 'nav.library', label: 'Content Library & Quality', icon: BookOpen },
    { id: 'companion', labelKey: 'nav.companion', label: 'AI Companion', icon: Bot },
    { id: 'progress', labelKey: 'nav.progress', label: 'Progress & Analytics', icon: BarChart2 },
    { id: 'profile', labelKey: 'nav.profile', label: 'Learner Profile & Goals', icon: UserCheck },
    { id: 'settings', labelKey: 'nav.settings', label: 'Settings', icon: Settings },
  ];

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background font-sans text-foreground selection:bg-indigo-500 selection:text-white">
      <Sidebar
        open={sidebarOpen}
        collapsed={sidebarCollapsed}
        user={user}
        navItems={navItems}
        activeTab={activeTab}
        onSelect={(tab) => {
          setActiveTab(tab);
          setSidebarOpen(false);
        }}
        onClose={() => setSidebarOpen(false)}
        onToggleCollapse={toggleSidebarCollapsed}
        onNavigate={(path) => router.push(path)}
        onLogout={handleLogout}
      />

      <div className="flex h-screen min-w-0 flex-1 flex-col overflow-hidden dark:bg-gradient-to-b dark:from-[#030712] dark:via-[#090d1a] dark:to-[#04060f]">
        <TopBar
          user={user}
          progress={progress}
          onOpenSidebar={() => setSidebarOpen(true)}
          sidebarCollapsed={sidebarCollapsed}
          onToggleSidebar={toggleSidebarCollapsed}
        />

        <main
          id="main-content"
          className={`min-h-0 flex-1 ${
            activeTab === 'companion'
              ? 'flex flex-col overflow-hidden p-4 sm:p-6'
              : 'overflow-y-auto p-6 lg:p-10'
          }`}
        >
          {activeTab === 'hub' && (
            <HubTab
              user={user}
              progress={progress}
              assignments={assignments}
              joinCode={joinCode}
              joinBusy={joinBusy}
              onJoinCodeChange={setJoinCode}
              onJoinClass={handleJoinClass}
              onOpenPractice={openPractice}
              onEditProfile={() => setActiveTab('profile')}
              onOpenCompanion={() => setActiveTab('companion')}
              onStartActivity={(prompt) => {
                setActiveTab('companion');
                void handleSendMessage(prompt);
              }}
            />
          )}

          {activeTab === 'library' && (
            <LibraryTab
              items={pipelineItems}
              role={user.role}
              onAction={handlePipelineAction}
              onOpen={openPractice}
              onOpenStudio={() => router.push('/ai-studio')}
            />
          )}

          {activeTab === 'companion' && (
            <CompanionTab
              messages={messages}
              quizState={quizState}
              isTyping={isTyping}
              agentStatus={agentStatus}
              feedRef={chatFeedRef}
              inputMessage={inputMessage}
              attachment={pendingAttachment}
              pastSessions={pastSessions}
              currentSessionId={currentSessionId}
              historyOpen={chatHistoryOpen}
              role={user.role}
              onInputChange={setInputMessage}
              onAttachmentChange={setPendingAttachment}
              onSend={handleSendMessage}
              onNewSession={startNewSession}
              onToggleHistory={() => setChatHistoryOpen(!chatHistoryOpen)}
              onCloseHistory={() => setChatHistoryOpen(false)}
              onSwitchSession={switchSession}
               onDeleteSession={deleteSession}
              onAnswer={handleOptionClick}
            />
          )}

          {activeTab === 'progress' && (
            <ProgressTab
              progress={progress}
              onPractice={() => setActiveTab('companion')}
              onStartActivity={(prompt) => {
                setActiveTab('companion');
                void handleSendMessage(prompt);
              }}
            />
          )}

          {activeTab === 'profile' && (
            <ProfileTab
              user={user}
              editLevel={editLevel}
              autoLevel={autoLevel}
              editGoals={editGoals}
              editInterests={editInterests}
              savingProfile={savingProfile}
              profileMsg={profileMsg}
              profileError={profileError}
              onLevelChange={(value) => {
                setEditLevel(value);
                setProfileMsg('');
                setProfileError('');
              }}
              onAutoLevelChange={(value) => {
                setAutoLevel(value);
                setProfileMsg('');
                setProfileError('');
              }}
              onGoalsChange={setEditGoals}
              onInterestsChange={setEditInterests}
              onSave={handleSaveProfile}
            />
          )}

          {activeTab === 'settings' && (
            <SettingsTab
              user={user}
              editName={editName}
              onNameChange={(value) => {
                setEditName(value);
                setAccountMsg('');
                setAccountError('');
              }}
              onSaveAccount={handleSaveAccount}
              accountBusy={accountBusy}
              accountMsg={accountMsg}
              accountError={accountError}
              dataBusy={dataBusy}
              dataMsg={dataMsg}
              dataError={dataError}
              confirmDelete={confirmDelete}
              onExport={handleExportData}
              onDelete={handleDeleteAccount}
              onCancelDelete={() => setConfirmDelete(false)}
              onRequestDelete={() => setConfirmDelete(true)}
            />
          )}
        </main>
      </div>

      {/* Practice overlay for assigned modules (server-graded, no answer key) */}
      <PracticeModal
        module={practiceModule}
        state={panelState}
        onSelect={handlePanelOption}
        onClose={() => setPracticeModule(null)}
      />
    </div>
  );
}

"use client";

/** AI Companion tab: streaming chat, inline quizzes/games and the saved-thread drawer.
 *
 * For teachers the same surface becomes a teaching assistant: the learner practice
 * pills are replaced with planning/feedback prompts, and the learner progress
 * framing is dropped.
 */

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { RefObject } from "react";
import { AnimatePresence, motion } from "framer-motion";
import ReactMarkdown from "react-markdown";
import { Clock, Mic, MicOff, PlusCircle, Send, Sparkles, Volume2, VolumeX, X } from "lucide-react";

import WordOrderGame from "@/components/WordOrderGame";
import { useI18n } from "@/lib/i18n/provider";
import type { PublicQuiz, SessionSummary } from "@/lib/api";
import {
  createRecognition,
  isSpeechRecognitionSupported,
  isSpeechSynthesisSupported,
  speak,
  speechErrorMessage,
  speechLangFor,
  stopSpeaking,
  type SpeechRecognitionLike,
} from "@/lib/speech";
import McqCard from "./McqCard";
import type { ChatMessageItem, QuestionStateMap } from "./types";

interface QuickAction {
  emoji: string;
  label: string;
  prompt: string;
  /** Prefill the composer instead of sending immediately (used to finish a phrase). */
  prefill?: boolean;
  /** Turn spoken replies on and treat this as the start of a speaking session. */
  speaking?: boolean;
}

const LEARNER_ACTIONS: QuickAction[] = [
  {
    emoji: "🗣️",
    label: "Practice Speaking",
    prompt:
      "I'd like to practise speaking English. Start an interesting conversation with me and ask me a question.",
    speaking: true,
  },
  { emoji: "🧩", label: "Word Order Game", prompt: "Play Word Order Game" },
  { emoji: "✏️", label: "Fill in the blank", prompt: "Give me a fill in the blank exercise" },
  { emoji: "📝", label: "Quiz Me", prompt: "Quiz Me" },
  { emoji: "📖", label: "Reading", prompt: "Give me reading comprehension practice" },
  { emoji: "🔤", label: "Vocabulary", prompt: "Vocabulary practice" },
];

const TEACHER_ACTIONS: QuickAction[] = [
  { emoji: "📋", label: "Lesson plan", prompt: "Draft a lesson plan for ", prefill: true },
  { emoji: "🧪", label: "Make a quiz", prompt: "Create a class quiz on ", prefill: true },
  {
    emoji: "✍️",
    label: "Student feedback",
    prompt: "Help me write feedback on a student's writing:\n\n",
    prefill: true,
  },
  { emoji: "📚", label: "Adapt a text", prompt: "Adapt this text for a lower level:\n\n", prefill: true },
];

/** A never-changing subscription, used only to detect the client snapshot. */
const emptySubscribe = () => () => {};

export default function CompanionTab({
  messages,
  quizState,
  isTyping,
  agentStatus,
  feedRef,
  inputMessage,
  pastSessions,
  currentSessionId,
  historyOpen,
  role,
  onInputChange,
  onSend,
  onNewSession,
  onToggleHistory,
  onCloseHistory,
  onSwitchSession,
  onAnswer,
}: {
  messages: ChatMessageItem[];
  quizState: QuestionStateMap;
  isTyping: boolean;
  agentStatus: string;
  feedRef: RefObject<HTMLDivElement | null>;
  inputMessage: string;
  pastSessions: SessionSummary[];
  currentSessionId: string;
  historyOpen: boolean;
  role: string;
  onInputChange: (value: string) => void;
  onSend: (text?: string) => void;
  onNewSession: () => void;
  onToggleHistory: () => void;
  onCloseHistory: () => void;
  onSwitchSession: (sessionId: string) => void;
  onAnswer: (qKey: string, option: string, question: PublicQuiz["questions"][number]) => void;
}) {
  const { locale } = useI18n();
  const speechLang = speechLangFor(locale);
  const isTeacher = role === "teacher" || role === "admin";
  const actions = isTeacher ? TEACHER_ACTIONS : LEARNER_ACTIONS;

  // Browser capabilities are only knowable on the client. `useSyncExternalStore`
  // reports the client snapshot after hydration — no setState-in-effect, and no
  // server/client markup mismatch.
  const mounted = useSyncExternalStore(emptySubscribe, () => true, () => false);
  const canRecognise = mounted && isSpeechRecognitionSupported();
  const canSynthesise = mounted && isSpeechSynthesisSupported();

  const [listening, setListening] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(false);
  const [speechError, setSpeechError] = useState("");
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const wasTypingRef = useRef(false);

  // Release the microphone and any in-flight speech when the tab unmounts.
  useEffect(
    () => () => {
      recognitionRef.current?.abort();
      stopSpeaking();
    },
    [],
  );

  // Read the finished reply aloud once the stream stops.
  useEffect(() => {
    if (wasTypingRef.current && !isTyping && speakReplies) {
      const lastAgent = [...messages].reverse().find((message) => message.sender !== "user");
      if (lastAgent?.text) speak(lastAgent.text, speechLang);
    }
    wasTypingRef.current = isTyping;
  }, [isTyping, messages, speakReplies, speechLang]);

  const stopListening = () => {
    recognitionRef.current?.stop();
    recognitionRef.current = null;
    setListening(false);
  };

  const startListening = () => {
    const recognition = createRecognition(speechLang);
    if (!recognition) {
      setSpeechError("Voice input isn't supported in this browser. Chrome or Edge works best.");
      return;
    }
    setSpeechError("");
    recognitionRef.current = recognition;
    recognition.onresult = (event) => {
      let interim = "";
      let final = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal) final += result[0].transcript;
        else interim += result[0].transcript;
      }
      if (final.trim()) {
        onInputChange("");
        onSend(final.trim());
      } else {
        onInputChange(interim);
      }
    };
    recognition.onerror = (event) => {
      setSpeechError(speechErrorMessage(event.error));
      setListening(false);
    };
    recognition.onend = () => setListening(false);
    setListening(true);
    try {
      recognition.start();
    } catch {
      setListening(false);
      setSpeechError("Couldn't start the microphone — please try again.");
    }
  };

  const toggleListening = () => (listening ? stopListening() : startListening());

  const toggleSpeakReplies = () => {
    setSpeakReplies((prev) => {
      if (prev) stopSpeaking();
      return !prev;
    });
  };

  const runAction = (action: QuickAction) => {
    setSpeechError("");
    if (action.prefill) {
      onInputChange(action.prompt);
      return;
    }
    if (action.speaking) setSpeakReplies(true);
    onSend(action.prompt);
  };

  return (
    <div className="mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col">
      <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-indigo-500/30 bg-indigo-500/20 font-bold text-indigo-600 dark:text-indigo-300">
            {isTeacher ? "🧑‍🏫" : "🤖"}
          </div>
          <div>
            <h3 className="text-xs font-bold text-foreground">
              {isTeacher ? "Teaching Assistant" : "Personalized Learning Guide"}
            </h3>
            <p className="flex items-center gap-1 text-[10px] text-emerald-600 dark:text-emerald-400">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500 dark:bg-emerald-400" />
              {isTeacher ? "Co-teacher mode • Planning & feedback" : "Active • Validated Pedagogical Engine"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={onNewSession}
            className="flex items-center gap-1.5 rounded-xl border border-indigo-500/30 bg-indigo-500/15 px-3 py-1.5 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-500/25 dark:text-indigo-300"
          >
            <PlusCircle className="h-3.5 w-3.5" />
            <span>New Chat</span>
          </button>
          <button
            onClick={onToggleHistory}
            className="flex items-center gap-1.5 rounded-xl border border-border bg-surface-2 px-3 py-1.5 text-xs font-semibold text-muted transition hover:text-foreground"
          >
            <Clock className="h-3.5 w-3.5" />
            <span>Past Sessions ({pastSessions.length})</span>
          </button>
        </div>
      </div>

      <div className="relative flex min-h-0 flex-1 gap-4 overflow-hidden">
        <div className="flex min-h-0 flex-1 flex-col justify-between overflow-hidden rounded-2xl border border-border bg-surface p-4 shadow-sm dark:shadow-2xl">
          <div
            ref={feedRef}
            className="flex-1 space-y-4 overflow-y-auto overscroll-contain pe-2"
          >
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex ${msg.sender === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3.5 text-xs leading-relaxed ${
                    msg.sender === "user"
                      ? "rounded-br-none bg-indigo-600 text-white shadow-md"
                      : "rounded-bl-none border border-border bg-surface-2 text-foreground shadow-md"
                  }`}
                >
                  <div className="prose prose-xs max-w-none dark:prose-invert">
                    <ReactMarkdown>{msg.text}</ReactMarkdown>
                  </div>

                  {msg.quiz && msg.quiz.questions && msg.quiz.questions.length > 0 && (
                    <div className="mt-4 space-y-4 border-t border-border pt-3">
                      {msg.quiz.title && (
                        <div className="flex items-center gap-2 text-xs font-bold text-indigo-600 dark:text-indigo-300">
                          <Sparkles className="h-3.5 w-3.5 text-indigo-500 dark:text-indigo-400" />
                          <span>{msg.quiz.title}</span>
                        </div>
                      )}

                      {msg.quiz.questions.map((q, qIdx) => {
                        const qKey = `${msg.id}_${q.id}`;
                        const state = quizState[qKey];

                        if (msg.quiz?.kind === "word_order") {
                          return (
                            <WordOrderGame
                              key={qKey}
                              question={q}
                              index={qIdx}
                              state={state}
                              onSubmit={(selected) => onAnswer(qKey, selected, q)}
                            />
                          );
                        }

                        return (
                          <McqCard
                            key={qKey}
                            question={q}
                            index={qIdx}
                            state={state}
                            onSelect={(option) => onAnswer(qKey, option, q)}
                          />
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            ))}

            {isTyping && (
              <div className="flex justify-start">
                <div className="flex items-center gap-2 rounded-2xl border border-border bg-surface-2 px-4 py-2.5">
                  <span className="flex items-center gap-1.5">
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-indigo-500 dark:bg-indigo-400" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-indigo-500 [animation-delay:0.2s] dark:bg-indigo-400" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-indigo-500 [animation-delay:0.4s] dark:bg-indigo-400" />
                  </span>
                  {agentStatus && <span className="text-[11px] text-muted">{agentStatus}</span>}
                </div>
              </div>
            )}
          </div>

          <div className="flex shrink-0 flex-wrap gap-2 pb-1 pt-2.5">
            {actions.map((action) => (
              <button
                key={action.label}
                onClick={() => runAction(action)}
                className="rounded-full border border-border bg-surface-2 px-3 py-1 text-[11px] font-semibold text-muted transition hover:border-indigo-500/40 hover:bg-indigo-500/10 hover:text-indigo-600 dark:hover:text-indigo-300"
              >
                {action.emoji} {action.label}
              </button>
            ))}
          </div>

          {speechError && (
            <p className="shrink-0 pb-1 text-[11px] text-rose-600 dark:text-rose-400" role="status">
              {speechError}
            </p>
          )}

          {mounted && !isTeacher && !canRecognise && (
            <p className="shrink-0 pb-1 text-[10px] text-muted">
              Voice input needs a browser with speech recognition (Chrome or Edge). You can always type.
            </p>
          )}

          <div className="flex shrink-0 gap-2 border-t border-border pt-2">
            <input
              type="text"
              value={inputMessage}
              onChange={(e) => onInputChange(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && onSend()}
              aria-label={isTeacher ? "Message the teaching assistant" : "Message the AI companion"}
              placeholder={
                isTeacher
                  ? "Ask your assistant to draft a lesson, a quiz or feedback…"
                  : "Ask anything — or tap the mic and speak (e.g. 'Play Word Order Game')…"
              }
              className="flex-1 rounded-xl border border-border bg-background px-4 py-2.5 text-xs text-foreground outline-none placeholder:text-muted/70 focus:ring-1 focus:ring-indigo-500"
            />

            {mounted && canSynthesise && (
              <button
                type="button"
                onClick={toggleSpeakReplies}
                aria-pressed={speakReplies}
                aria-label={speakReplies ? "Turn spoken replies off" : "Turn spoken replies on"}
                title={speakReplies ? "Spoken replies: on" : "Spoken replies: off"}
                className={`rounded-xl border px-3 py-2.5 transition ${
                  speakReplies
                    ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-600 dark:text-emerald-300"
                    : "border-border bg-surface-2 text-muted hover:text-foreground"
                }`}
              >
                {speakReplies ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
              </button>
            )}

            {mounted && canRecognise && (
              <button
                type="button"
                onClick={toggleListening}
                aria-pressed={listening}
                aria-label={listening ? "Stop voice input" : "Start voice input"}
                title={listening ? "Listening… tap to stop" : "Speak your message"}
                className={`rounded-xl border px-3 py-2.5 transition ${
                  listening
                    ? "animate-pulse border-rose-500/60 bg-rose-500/15 text-rose-600 dark:text-rose-300"
                    : "border-border bg-surface-2 text-muted hover:text-foreground"
                }`}
              >
                {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
            )}

            <button
              onClick={() => onSend()}
              aria-label="Send message"
              className="rounded-xl bg-indigo-600 px-4 py-2.5 text-white shadow-md transition hover:bg-indigo-500"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </div>

        <AnimatePresence>
          {historyOpen && (
            <motion.div
              initial={{ width: 0, opacity: 0 }}
              animate={{ width: 280, opacity: 1 }}
              exit={{ width: 0, opacity: 0 }}
              className="flex shrink-0 flex-col overflow-hidden rounded-2xl border border-border bg-surface p-4 shadow-sm dark:shadow-2xl"
            >
              <div className="mb-4 flex items-center justify-between border-b border-border pb-2">
                <span className="text-xs font-bold text-foreground">Saved Chat Threads</span>
                <button
                  onClick={onCloseHistory}
                  aria-label="Close history"
                  className="text-muted transition hover:text-foreground"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="flex-1 space-y-2 overflow-y-auto">
                {pastSessions.length > 0 ? (
                  pastSessions.map((session) => (
                    <div
                      key={session.session_id}
                      onClick={() => onSwitchSession(session.session_id)}
                      className={`cursor-pointer rounded-xl border p-3 transition ${
                        currentSessionId === session.session_id
                          ? "border-indigo-500/40 bg-indigo-500/15 font-semibold text-foreground"
                          : "border-border bg-surface-2 text-muted hover:bg-surface-2/70"
                      }`}
                    >
                      <p className="truncate text-xs">{session.title}</p>
                    </div>
                  ))
                ) : (
                  <p className="mt-4 text-center text-xs text-muted">No past sessions.</p>
                )}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

"use client";

/** AI Companion tab: streaming chat, inline quizzes/games and the saved-thread drawer. */

import type { RefObject } from "react";
import { AnimatePresence, motion } from "framer-motion";
import ReactMarkdown from "react-markdown";
import { Clock, PlusCircle, Send, Sparkles, X } from "lucide-react";

import WordOrderGame from "@/components/WordOrderGame";
import type { PublicQuiz, SessionSummary } from "@/lib/api";
import McqCard from "./McqCard";
import type { ChatMessageItem, QuestionStateMap } from "./types";

const QUICK_ACTIONS = ["🗣️ Practice Speaking", "🎮 Play Word Game", "📝 Quiz Me"];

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
  onInputChange: (value: string) => void;
  onSend: (text?: string) => void;
  onNewSession: () => void;
  onToggleHistory: () => void;
  onCloseHistory: () => void;
  onSwitchSession: (sessionId: string) => void;
  onAnswer: (qKey: string, option: string, question: PublicQuiz["questions"][number]) => void;
}) {
  return (
    <div className="mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col">
      <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-indigo-500/30 bg-indigo-500/20 font-bold text-indigo-600 dark:text-indigo-300">
            🤖
          </div>
          <div>
            <h3 className="text-xs font-bold text-foreground">Personalized Learning Guide</h3>
            <p className="flex items-center gap-1 text-[10px] text-emerald-600 dark:text-emerald-400">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500 dark:bg-emerald-400" />
              Active • Validated Pedagogical Engine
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
            {QUICK_ACTIONS.map((pill) => (
              <button
                key={pill}
                onClick={() => onSend(pill.replace(/^[^\w\s]+/, "").trim())}
                className="rounded-full border border-border bg-surface-2 px-3 py-1 text-[11px] font-semibold text-muted transition hover:border-indigo-500/40 hover:bg-indigo-500/10 hover:text-indigo-600 dark:hover:text-indigo-300"
              >
                {pill}
              </button>
            ))}
          </div>

          <div className="flex shrink-0 gap-2 border-t border-border pt-2">
            <input
              type="text"
              value={inputMessage}
              onChange={(e) => onInputChange(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && onSend()}
              aria-label="Message the AI companion"
              placeholder="Ask your guide anything (e.g. 'Play Word Game', 'Give me a quiz')..."
              className="flex-1 rounded-xl border border-border bg-background px-4 py-2.5 text-xs text-foreground outline-none placeholder:text-muted/70 focus:ring-1 focus:ring-indigo-500"
            />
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

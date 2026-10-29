"use client";

/** Full-screen practice overlay for an assigned module (server-graded, no answer key). */

import { motion } from "framer-motion";
import { FileText, Headphones, Play, X } from "lucide-react";

import type { ContentModule } from "@/lib/api";
import McqCard from "./McqCard";
import { MiniAppChart } from "./MiniAppChart";
import type { QuestionState } from "./types";

export default function PracticeModal({
  module,
  state,
  onSelect,
  onClose,
}: {
  module: ContentModule | null;
  state: Record<number, QuestionState>;
  onSelect: (questionId: number, option: string) => void;
  onClose: () => void;
}) {
  return (
    <>
      {module && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          onClick={onClose}
        >
          <motion.div
            initial={{ scale: 0.96, y: 10 }}
            animate={{ scale: 1, y: 0 }}
            onClick={(e) => e.stopPropagation()}
            className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-3xl border border-border bg-surface p-6 shadow-2xl"
          >
            <div className="mb-4 flex items-start justify-between gap-4">
              <div>
                <h3 className="text-base font-bold text-foreground">{module.title}</h3>
                <p className="text-[11px] text-muted">
                  {module.module_type} · {module.level} · {module.questions.length} questions
                </p>
              </div>
              <button
                onClick={onClose}
                className="shrink-0 text-muted transition hover:text-foreground"
                aria-label="Close practice"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="space-y-4">
              {module.module_type === "listening" && isAudioUrl(module.body) && (
                <div className="rounded-2xl border border-border bg-brand/5 p-4">
                  <div className="mb-2 flex items-center gap-2 text-xs font-bold text-foreground">
                    <Headphones className="h-4 w-4" aria-hidden="true" />
                    Listen first, then answer
                  </div>
                  <audio
                    controls
                    preload="metadata"
                    src={module.body}
                    className="w-full"
                    aria-label="Listening module audio"
                  />
                </div>
              )}

              {module.module_type === "reading" && module.body && (
                <div className="rounded-2xl border border-border bg-brand/5 p-4">
                  <div className="mb-2 flex items-center gap-2 text-xs font-bold text-foreground">
                    <FileText className="h-4 w-4" aria-hidden="true" />
                    Read the passage, then answer
                  </div>
                  <div className="whitespace-pre-wrap text-xs leading-relaxed text-foreground">
                    {module.body}
                  </div>
                </div>
              )}

              {module.module_type === "video" && module.body && (
                <div className="rounded-2xl border border-border bg-brand/5 p-4">
                  <div className="mb-2 flex items-center gap-2 text-xs font-bold text-foreground">
                    <Play className="h-4 w-4" aria-hidden="true" />
                    Watch the video, then answer
                  </div>
                  <div className="aspect-video w-full overflow-hidden rounded-xl">
                    <iframe
                      src={module.body.replace("watch?v=", "embed/")}
                      title={module.title}
                      className="h-full w-full"
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                      allowFullScreen
                    />
                  </div>
                </div>
              )}

               {module.module_type === "flashcard" ? (
                module.questions.map((q, qIdx) => (
                  <div
                    key={q.id}
                    className="rounded-2xl border border-border bg-surface-2 p-5"
                  >
                    <div className="mb-2 flex items-center gap-2">
                      <span className="font-mono text-[10px] font-bold text-muted">#{qIdx + 1}</span>
                    </div>
                    <p className="text-sm font-bold text-foreground">{q.question}</p>
                    <details className="mt-3">
                      <summary className="cursor-pointer text-xs font-semibold text-brand">
                        Reveal answer
                      </summary>
                      <p className="mt-2 text-xs text-muted">{q.answer}</p>
                      {q.explanation && (
                        <p className="mt-1 text-[10px] italic text-muted">{q.explanation}</p>
                      )}
                    </details>
                  </div>
                ))
              ) : module.module_type === "mini_app" ? (
                <div className="space-y-3">
                  <MiniAppChart body={module.body ?? ""} />
                  <div className="rounded-2xl border border-border bg-surface-2 p-5">
                    <div className="whitespace-pre-wrap text-xs leading-relaxed text-foreground">
                      {module.body}
                    </div>
                  </div>
                </div>
              ) : (
                module.questions.map((q, qIdx) => (
                  <McqCard
                    key={q.id}
                    question={q}
                    index={qIdx}
                    state={state[q.id]}
                    correctLabel="🎉 Correct!"
                    onSelect={(option) => onSelect(q.id, option)}
                  />
                ))
              )}
            </div>
          </motion.div>
        </motion.div>
      )}
    </>
  );
}

function isAudioUrl(value: string | null | undefined): value is string {
  return Boolean(value && /^https?:\/\/[^\s]+\.(mp3|ogg|wav|m4a)(\?.*)?$/i.test(value.trim()));
}

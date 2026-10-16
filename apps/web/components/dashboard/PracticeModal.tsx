"use client";

/** Full-screen practice overlay for an assigned module (server-graded, no answer key). */

import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";

import type { ContentModule } from "@/lib/api";
import McqCard from "./McqCard";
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
    <AnimatePresence>
      {module && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          onClick={onClose}
        >
          <motion.div
            initial={{ scale: 0.96, y: 10 }}
            animate={{ scale: 1, y: 0 }}
            exit={{ scale: 0.96, opacity: 0 }}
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
              {module.questions.map((q, qIdx) => (
                <McqCard
                  key={q.id}
                  question={q}
                  index={qIdx}
                  state={state[q.id]}
                  correctLabel="🎉 Correct!"
                  onSelect={(option) => onSelect(q.id, option)}
                />
              ))}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

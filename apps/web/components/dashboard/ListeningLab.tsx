/**
 * Listening Lab — the listening agent's surface.
 *
 * One card, one flow: the agent picks an appropriately-leveled public-domain
 * mp3 (its reasoning is shown), the learner plays it, answers 3 exam-style
 * comprehension questions, and every answer is graded server-side with the
 * correct response *and the reason* — the phase-14 listening skill.
 */

"use client";

import { useCallback, useEffect, useState } from "react";
import { AudioLines, Brain, RefreshCw, Sparkles } from "lucide-react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import LevelBadge from "@/components/ui/LevelBadge";
import { api, type PublicQuiz } from "@/lib/api";
import McqCard from "./McqCard";
import type { McqQuestion, QuestionState } from "./types";

interface ListeningTrack {
  id: string;
  title: string;
  author: string;
  mp3_url: string;
  seconds: number;
  level: number;
  topics: string[];
  source: string;
}

const LEVELTB = ["", "Beginner", "Intermediate", "Advanced"];

export default function ListeningLab() {
  const [track, setTrack] = useState<ListeningTrack | null>(null);
  const [quiz, setQuiz] = useState<PublicQuiz | null>(null);
  const [reason, setReason] = useState("");
  const [states, setStates] = useState<Record<string, QuestionState>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    setBusy(true);
    try {
      const result = await api.listening.start();
      setTrack(result.track);
      setQuiz(result.quiz);
      setReason(result.pick_reason);
      setStates({});
    } catch {
      setError("The listening agent is unavailable right now — try again shortly.");
    } finally {
      setBusy(false);
      setLoading(false);
    }
  }, []);

  // First pick. Mirrors the dashboard's data-load effect: state changes happen
  // inside the promise continuation, never synchronously within the effect.
  useEffect(() => {
    let cancelled = false;
    void api
      .listening
      .start()
      .then((result) => {
        if (cancelled) return;
        setTrack(result.track);
        setQuiz(result.quiz);
        setReason(result.pick_reason);
      })
      .catch(() => {
        if (!cancelled) {
          setError("The listening agent is unavailable right now — try again shortly.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const reload = () => {
    void load();
  };

  const answer = async (qKey: string, option: string, question: McqQuestion) => {
    if (states[qKey]?.evaluated) return;
    setStates((prev) => ({ ...prev, [qKey]: { selected: option, pending: true, evaluated: false, correct: false, resolvedAnswer: "" } }));
    try {
      const result = await api.quiz.answerPractice(question.id, option);
      setStates((prev) => ({
        ...prev,
        [qKey]: {
          selected: option,
          pending: false,
          evaluated: true,
          correct: result.is_correct,
          resolvedAnswer: result.correct_answer,
          acceptedAlternative: Boolean(result.accepted_alternative),
          explanation: result.explanation,
        },
      }));
    } catch {
      setStates((prev) => ({
        ...prev,
        [qKey]: {
          selected: option,
          pending: false,
          evaluated: true,
          correct: false,
          resolvedAnswer: "",
          explanation: "Grading failed — please try again.",
        },
      }));
    }
  };

  return (
    <Card className="space-y-5 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand to-accent text-white shadow-lg shadow-brand/30">
            <AudioLines className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h3 className="flex items-center gap-2 text-sm font-bold text-foreground">
              Listening Lab
              <Badge tone="brand">agent-driven</Badge>
            </h3>
            <p className="mt-1 text-[11px] text-muted">
              Exam-style listening: play the track, answer three questions, see every
              verdict with its reason.
            </p>
          </div>
        </div>
        <Button variant="ghost" size="sm" onClick={reload} disabled={busy}>
          <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden="true" />
          {busy ? "Choosing…" : "Another track"}
        </Button>
      </div>

      {loading ? (
        <p className="py-8 text-center text-xs text-muted">The listening agent is picking a track…</p>
      ) : error ? (
        <p className="py-6 text-center text-xs text-muted">{error}</p>
      ) : track && quiz ? (
        <div className="space-y-4">
          {/* agent's pick, with its judgement visible */}
          <div className="rounded-2xl border border-border bg-surface-2 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-bold text-foreground">{track.title}</p>
                <p className="truncate text-[10px] font-medium text-muted">
                  {track.author} · {Math.round(track.seconds / 60)} min{track.seconds % 60 ? ` ${track.seconds % 60}s` : ""} · {track.source}
                </p>
              </div>
              <LevelBadge level={LEVELTB[track.level] || "Beginner"} showCefr={false} />
            </div>
            <p className="mt-2.5 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-muted">
              <Brain className="mt-0.5 h-3 w-3 shrink-0 text-accent" aria-hidden="true" />
              {reason}
            </p>
            <audio
              controls
              preload="none"
              src={track.mp3_url}
              className="mt-3 h-10 w-full"
              aria-label={`Listen to ${track.title}`}
            />
          </div>

          {/* exam-style comprehension: server-graded with reasons */}
          <div className="space-y-4">
            {quiz.questions.map((q, index) => {
              const qKey = `${track.id}_${q.id}`;
              return (
                <div key={qKey}>
                  <p className="mb-2 flex items-center gap-1.5 font-mono text-[9px] font-bold uppercase tracking-wider text-muted">
                    <Sparkles className="h-3 w-3 text-accent" aria-hidden="true" />
                    Question {index + 1} of {quiz.questions.length} · {q.skill}
                  </p>
                  <McqCard
                    question={q}
                    index={index}
                    state={states[qKey]}
                    onSelect={(option) => void answer(qKey, option, q)}
                  />
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </Card>
  );
}

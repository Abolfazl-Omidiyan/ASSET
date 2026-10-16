"use client";

/** Learning Hub tab: profile summary, daily-practice CTA, stats and class assignments. */

import { CheckCircle2, ClipboardList, Play, ShieldCheck } from "lucide-react";

import type { AuthUser } from "@/lib/auth";
import type { Progress, StudentAssignment } from "@/lib/api";
import { Card, StatCard } from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";

export default function HubTab({
  user,
  progress,
  assignments,
  joinCode,
  joinBusy,
  onJoinCodeChange,
  onJoinClass,
  onOpenPractice,
  onEditProfile,
  onOpenCompanion,
}: {
  user: AuthUser;
  progress: Progress | null;
  assignments: StudentAssignment[];
  joinCode: string;
  joinBusy: boolean;
  onJoinCodeChange: (value: string) => void;
  onJoinClass: (e: React.FormEvent) => void;
  onOpenPractice: (moduleId: number) => void;
  onEditProfile: () => void;
  onOpenCompanion: () => void;
}) {
  const isLearner = user.role === "learner";
  const stats = [
    { label: "Attempts", value: progress?.total_attempts ?? 0 },
    { label: "Correct", value: progress?.correct_attempts ?? 0 },
    { label: "Accuracy", value: `${progress?.accuracy ?? 0}%` },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-8">
      {/* Profile summary */}
      <Card className="flex flex-col items-start justify-between gap-6 p-6 md:flex-row md:items-center">
        <div className="space-y-2">
          <Badge tone="brand">
            {isLearner ? `Learner · ${user.level}` : "Teaching account"}
          </Badge>
          <h3 className="text-base font-bold text-foreground">
            {isLearner ? "Learning goal" : "Working goal"}:{" "}
            <span className="font-normal text-muted">{user.goals || "—"}</span>
          </h3>
          <p className="text-xs text-muted">
            Focus interests:{" "}
            <span className="text-indigo-600 dark:text-indigo-300">{user.interests || "—"}</span>
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={onEditProfile} className="shrink-0">
          Edit profile
        </Button>
      </Card>

      {/* Daily practice hero */}
      <div className="relative overflow-hidden rounded-3xl border border-indigo-500/30 bg-gradient-to-r from-indigo-50 via-purple-50 to-slate-50 p-6 shadow-lg sm:p-8 dark:from-indigo-950/80 dark:via-purple-950/60 dark:to-slate-900/90 dark:shadow-2xl">
        <div className="relative z-10 flex flex-col items-start justify-between gap-6 md:flex-row md:items-center">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-rose-500/10 px-3 py-1 font-mono text-[10px] font-bold uppercase tracking-wider text-rose-600 ring-1 ring-rose-500/20 dark:text-rose-400">
                ⚡ Daily Practice
              </span>
              <span className="flex items-center gap-1 rounded bg-emerald-500/10 px-2.5 py-0.5 font-mono text-[10px] text-emerald-700 ring-1 ring-emerald-500/20 dark:text-emerald-300">
                <ShieldCheck className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                Accuracy: {progress?.accuracy ?? 0}%
              </span>
            </div>
            <h2 className="text-2xl font-black text-foreground">Practice with your AI Companion</h2>
            <p className="max-w-xl text-xs leading-relaxed text-muted sm:text-sm">
              Ask for a lesson, a word-order game or a quiz. The agent adapts to your level and records every
              answer to track your mastery.
            </p>
          </div>
          <Button
            onClick={onOpenCompanion}
            className="shrink-0 bg-none bg-slate-900 text-white shadow-xl hover:bg-slate-800 dark:bg-white dark:text-slate-950 dark:hover:bg-slate-200"
          >
            <Play className="h-4 w-4 fill-current" />
            Launch AI Companion
          </Button>
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {stats.map((s) => (
          <StatCard key={s.label} label={s.label} value={s.value} className="text-center" />
        ))}
      </div>

      {/* Assignments */}
      <Card className="p-6">
        <div className="mb-4 flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
          <h3 className="text-sm font-bold text-foreground">Your assignments</h3>
          <span className="text-[11px] text-muted">
            {assignments.length > 0 ? `${assignments.length} from your classes` : ""}
          </span>
        </div>

        {assignments.length === 0 ? (
          <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center">
            <p className="flex-1 text-xs text-muted">
              No assignments yet. Join a class with the code from your teacher.
            </p>
            <form onSubmit={onJoinClass} className="flex w-full gap-2 sm:w-auto">
              <input
                value={joinCode}
                onChange={(e) => onJoinCodeChange(e.target.value.toUpperCase())}
                aria-label="Class code"
                placeholder="CLASS CODE"
                maxLength={12}
                className="w-36 rounded-xl border border-border bg-background px-3 py-2 font-mono text-xs tracking-widest text-foreground outline-none placeholder:text-muted/70 focus:ring-1 focus:ring-emerald-500"
              />
              <Button
                type="submit"
                variant="success"
                size="sm"
                loading={joinBusy}
                disabled={joinBusy || !joinCode.trim()}
              >
                Join
              </Button>
            </form>
          </div>
        ) : (
          <div className="space-y-3">
            {assignments.map((a) => (
              <div
                key={a.id}
                className="flex flex-col justify-between gap-3 rounded-2xl border border-border bg-surface-2 p-4 sm:flex-row sm:items-center"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded bg-indigo-500/10 px-2 py-0.5 font-mono text-[10px] text-indigo-700 ring-1 ring-indigo-500/20 dark:text-indigo-300">
                      {a.class_name}
                    </span>
                    {a.completed && (
                      <span className="flex items-center gap-1 rounded bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-700 ring-1 ring-emerald-500/20 dark:text-emerald-300">
                        <CheckCircle2 className="h-3 w-3" /> Completed
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-sm font-bold text-foreground">{a.module_title}</p>
                  <p className="text-[11px] text-muted">
                    {a.module_type} · {a.level} · {a.question_count} questions ·{" "}
                    {a.attempts > 0 ? `${a.accuracy}% accuracy` : "not started"}
                  </p>
                </div>
                <Button size="sm" className="shrink-0" onClick={() => onOpenPractice(a.module_id)}>
                  {a.attempts > 0 ? "Continue practice" : "Start practice"}
                </Button>
              </div>
            ))}
            <form onSubmit={onJoinClass} className="flex gap-2 pt-1">
              <input
                value={joinCode}
                onChange={(e) => onJoinCodeChange(e.target.value.toUpperCase())}
                aria-label="Join another class (code)"
                placeholder="Join another class (code)"
                maxLength={12}
                className="flex-1 rounded-xl border border-border bg-background px-3 py-2 font-mono text-xs tracking-widest text-foreground outline-none placeholder:text-muted/70 focus:ring-1 focus:ring-emerald-500"
              />
              <Button
                type="submit"
                variant="secondary"
                size="sm"
                loading={joinBusy}
                disabled={joinBusy || !joinCode.trim()}
              >
                Join
              </Button>
            </form>
          </div>
        )}
      </Card>
    </div>
  );
}

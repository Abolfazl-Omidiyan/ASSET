"use client";

/**
 * Learning Hub: the landing tab of the dashboard.
 *
 * A hero card frames today's practice, six one-tap activities start a real
 * request in the Companion, and the class assignments sit underneath.
 */

import {
  BookOpen,
  CheckCircle2,
  ClipboardList,
  Flame,
  Lock,
  MessagesSquare,
  PencilLine,
  Play,
  Repeat,
  Shuffle,
  Sparkles,
  Target,
  Wand2,
  Zap,
  type LucideIcon,
} from "lucide-react";

import type { AuthUser } from "@/lib/auth";
import type { Progress, StudentAssignment } from "@/lib/api";
import { Card, StatCard } from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import IconTile, { type IconTileTone } from "@/components/ui/IconTile";
import LevelBadge from "@/components/ui/LevelBadge";
import ProgressBar from "@/components/ui/ProgressBar";
import Ring from "@/components/ui/Ring";
import SectionHeading from "@/components/ui/SectionHeading";

interface Activity {
  icon: LucideIcon;
  tone: IconTileTone;
  title: string;
  blurb: string;
  /** Sent to the Companion verbatim — it answers with a real exercise. */
  prompt: string;
}

const LEARNER_ACTIVITIES: Activity[] = [
  {
    icon: Shuffle,
    tone: "brand",
    title: "Word-order challenge",
    blurb: "Rebuild a scrambled sentence — any valid order is accepted.",
    prompt: "Give me a word-order challenge at my level.",
  },
  {
    icon: PencilLine,
    tone: "accent",
    title: "Fill in the blank",
    blurb: "One missing word per sentence, graded by the agent.",
    prompt: "Give me a fill-in-the-blank exercise at my level.",
  },
  {
    icon: BookOpen,
    tone: "success",
    title: "Guided reading",
    blurb: "A passage at your level with comprehension questions.",
    prompt: "Give me a short reading passage with questions, at my level.",
  },
  {
    icon: Sparkles,
    tone: "warning",
    title: "Vocabulary drill",
    blurb: "New words in context, then a quick check.",
    prompt: "Quiz me on five new words at my level.",
  },
  {
    icon: Repeat,
    tone: "brand",
    title: "Sentence transformation",
    blurb: "Rewrite a sentence in another tense, voice or register.",
    prompt: "Give me a sentence transformation exercise at my level.",
  },
  {
    icon: MessagesSquare,
    tone: "accent",
    title: "Role-play",
    blurb: "Practise a real conversation — turn on the microphone to speak.",
    prompt: "Start a role-play conversation with me at my level.",
  },
];

const TEACHER_ACTIVITIES: Activity[] = [
  {
    icon: Wand2,
    tone: "brand",
    title: "Draft a lesson",
    blurb: "Objectives, staging and materials for a topic you pick.",
    prompt: "Draft a lesson plan for a topic my class needs next week.",
  },
  {
    icon: ClipboardList,
    tone: "accent",
    title: "Build a quiz",
    blurb: "Level-aware questions you can review and publish.",
    prompt: "Draft a B1 quiz with an answer key that I can review.",
  },
  {
    icon: MessagesSquare,
    tone: "success",
    title: "Differentiate a text",
    blurb: "One reading, adapted for three proficiency levels.",
    prompt: "Adapt one short text for A2, B1 and B2 learners.",
  },
  {
    icon: PencilLine,
    tone: "warning",
    title: "Feedback on student work",
    blurb: "Mark a piece of writing against a rubric.",
    prompt: "Help me write feedback on a student's essay using a clear rubric.",
  },
];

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
  onStartActivity,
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
  onStartActivity: (prompt: string) => void;
}) {
  const isLearner = user.role === "learner";
  const activities = isLearner ? LEARNER_ACTIVITIES : TEACHER_ACTIVITIES;
  const accuracy = progress?.accuracy ?? 0;

  const stats = [
    { label: "Attempts", value: progress?.total_attempts ?? 0, icon: ClipboardList },
    { label: "Correct", value: progress?.correct_attempts ?? 0, icon: CheckCircle2 },
    { label: "Streak", value: progress?.streak ?? 0, icon: Flame },
    { label: "XP", value: progress?.xp ?? 0, icon: Zap },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-8">
      {/* Hero */}
      <section className="relative overflow-hidden rounded-3xl border border-border bg-surface p-6 shadow-sm sm:p-8">
        <span className="absolute inset-0 bg-grid opacity-70" aria-hidden="true" />
        <span
          className="absolute -end-24 -top-24 h-64 w-64 rounded-full bg-brand/25 blur-3xl"
          aria-hidden="true"
        />
        <span
          className="absolute -bottom-32 start-1/3 h-64 w-64 rounded-full bg-accent/15 blur-3xl"
          aria-hidden="true"
        />

        <div className="relative flex flex-col gap-8 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0 space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="brand">
                <Sparkles className="h-3 w-3" />
                {isLearner ? "AI Companion" : "Teaching assistant"}
              </Badge>
              {isLearner && <LevelBadge level={user.level} />}
              {isLearner && user.level_locked && (
                <Badge tone="neutral">
                  <Lock className="h-3 w-3" />
                  Level pinned
                </Badge>
              )}
            </div>

            <h2 className="max-w-xl text-2xl font-black tracking-tight text-foreground sm:text-3xl">
              {isLearner ? (
                <>
                  Practice that adjusts to{" "}
                  <span className="text-brand-ink">your level</span>
                </>
              ) : (
                <>
                  Plan lessons with an agent that{" "}
                  <span className="text-brand-ink">drafts, then checks</span>
                </>
              )}
            </h2>

            <p className="max-w-xl text-xs leading-relaxed text-muted sm:text-sm">
              {isLearner
                ? "Ask for a lesson, a word-order game or a quiz. Every answer is graded on the server, recorded against the skill it tests, and used to adapt what comes next."
                : "Describe the class and the outcome. The agent writes the material, scores its own confidence and stores it as a reviewable module you can publish to students."}
            </p>

            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={onOpenCompanion}>
                <Play className="h-4 w-4 fill-current" />
                Open the Companion
              </Button>
              <Button variant="secondary" onClick={onEditProfile}>
                {isLearner ? "Change my level" : "Edit profile"}
              </Button>
            </div>
          </div>

          {isLearner && (
            <Ring value={accuracy} size={148} label={`Accuracy ${accuracy} percent`} className="self-center">
              <span className="text-3xl font-black tabular-nums text-foreground">{accuracy}%</span>
              <span className="mt-0.5 font-mono text-[10px] font-bold uppercase tracking-wider text-muted">
                Accuracy
              </span>
            </Ring>
          )}
        </div>
      </section>

      {/* Telemetry — learner stats only */}
      {isLearner && (
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {stats.map(({ label, value, icon: Icon }) => (
          <StatCard
            key={label}
            label={label}
            value={value}
            icon={<Icon className="h-4 w-4" aria-hidden="true" />}
          />
        ))}
      </div>
      )}

      {/* One-tap activities */}
      <section className="space-y-4">
        <SectionHeading
          eyebrow="One tap"
          title={isLearner ? "Start an activity" : "Teaching tasks"}
          description={
            isLearner
              ? "Each card sends a request straight to the Companion and starts the exercise."
              : "Each card briefs the agent and starts the task in the Companion."
          }
        />

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {activities.map(({ icon: Icon, tone, title, blurb, prompt }) => (
            <button
              key={title}
              type="button"
              onClick={() => onStartActivity(prompt)}
              className="group flex h-full flex-col gap-3 rounded-2xl border border-border bg-surface p-5 text-start transition hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-lg hover:shadow-brand/10 focus-visible:-translate-y-0.5"
            >
              <IconTile tone={tone}>
                <Icon className="h-5 w-5" aria-hidden="true" />
              </IconTile>
              <span className="text-sm font-bold text-foreground">{title}</span>
              <span className="text-[11px] leading-relaxed text-muted">{blurb}</span>
              <span className="mt-auto inline-flex items-center gap-1.5 pt-2 text-[11px] font-semibold text-brand-ink">
                <Play className="h-3 w-3 fill-current" aria-hidden="true" />
                Start now
              </span>
            </button>
          ))}
        </div>
      </section>

      {/* Assignments — learner-only (teachers manage classes from the Classroom tab) */}
      {isLearner && (
      <Card className="p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ClipboardList className="h-4 w-4 text-success" aria-hidden="true" />
            <h3 className="text-sm font-bold text-foreground">Your assignments</h3>
            {assignments.length > 0 && (
              <Badge tone="neutral">{assignments.length} from your classes</Badge>
            )}
          </div>
          {progress && (
            <Badge tone="brand">
              <Target className="h-3 w-3" />
              {progress.correct_attempts}/{progress.total_attempts} correct
            </Badge>
          )}
        </div>

        {assignments.length === 0 ? (
          <div className="flex flex-col items-start gap-3 rounded-2xl border border-dashed border-border bg-surface-2 p-5 sm:flex-row sm:items-center">
            <p className="flex-1 text-xs leading-relaxed text-muted">
              No assignments yet. Join a class with the code your teacher gave you and its modules
              appear here.
            </p>
            <form onSubmit={onJoinClass} className="flex w-full gap-2 sm:w-auto">
              <input
                value={joinCode}
                onChange={(e) => onJoinCodeChange(e.target.value.toUpperCase())}
                aria-label="Class code"
                placeholder="CLASS CODE"
                maxLength={12}
                className="w-40 rounded-xl border border-border bg-background px-3 py-2 font-mono text-xs tracking-widest text-foreground outline-none placeholder:text-muted focus:border-success"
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
            {assignments.map((assignment) => (
              <div
                key={assignment.id}
                className="flex flex-col justify-between gap-4 rounded-2xl border border-border bg-surface-2 p-4 sm:flex-row sm:items-center"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="brand">{assignment.class_name}</Badge>
                    <LevelBadge level={assignment.level} showCefr={false} />
                    {assignment.completed && (
                      <Badge tone="success">
                        <CheckCircle2 className="h-3 w-3" />
                        Completed
                      </Badge>
                    )}
                  </div>
                  <p className="mt-2 truncate text-sm font-bold text-foreground">
                    {assignment.module_title}
                  </p>
                  <p className="mt-0.5 text-[11px] text-muted">
                    {assignment.module_type} · {assignment.question_count} questions ·{" "}
                    {assignment.attempts > 0
                      ? `${assignment.accuracy}% accuracy across ${assignment.attempts} attempt${
                          assignment.attempts === 1 ? "" : "s"
                        }`
                      : "not started"}
                  </p>
                  {assignment.question_count > 0 && (
                    <ProgressBar
                      className="mt-3 max-w-sm"
                      value={assignment.question_count ? assignment.accuracy : 0}
                      tone={assignment.completed ? "success" : "brand"}
                      size="sm"
                      showValue={false}
                    />
                  )}
                </div>
                <Button
                  size="sm"
                  variant={assignment.attempts > 0 ? "secondary" : "primary"}
                  className="shrink-0"
                  onClick={() => onOpenPractice(assignment.module_id)}
                >
                  {assignment.attempts > 0 ? "Continue practice" : "Start practice"}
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
                className="flex-1 rounded-xl border border-border bg-background px-3 py-2 font-mono text-xs tracking-widest text-foreground outline-none placeholder:text-muted focus:border-success"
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
      )}
    </div>
  );
}

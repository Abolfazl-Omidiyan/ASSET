"use client";

/**
 * Progress & analytics: the accuracy gauge, per-skill mastery with its review
 * schedule, and the most recent attempts the agent has graded.
 */

import { useEffect, useState } from "react";
import {
  Activity,
  BarChart2,
  CheckCircle2,
  Flame,
  Target,
  XCircle,
  Zap,
} from "lucide-react";

import { api, type AttemptRecord, type Progress } from "@/lib/api";
import { Card } from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import EmptyState from "@/components/ui/EmptyState";
import ProgressBar, { type ProgressTone } from "@/components/ui/ProgressBar";
import Ring from "@/components/ui/Ring";
import SectionHeading from "@/components/ui/SectionHeading";
import Skeleton from "@/components/ui/Skeleton";

const SKILL_TONES: ProgressTone[] = ["brand", "accent", "success", "warning"];

function relativeTime(value?: string | null): string {
  if (!value) return "";
  // The API returns naive UTC timestamps; treat them as such.
  const stamp = new Date(value.endsWith("Z") ? value : `${value}Z`);
  if (Number.isNaN(stamp.getTime())) return "";
  const seconds = Math.round((Date.now() - stamp.getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  return stamp.toLocaleDateString();
}

export default function ProgressTab({
  progress,
  onPractice,
}: {
  progress: Progress | null;
  onPractice: () => void;
}) {
  const [attempts, setAttempts] = useState<AttemptRecord[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    void api.progress
      .attempts(12)
      .then((rows) => {
        if (!cancelled) setAttempts(rows);
      })
      .catch(() => {
        if (!cancelled) setAttempts([]);
      });
    return () => {
      cancelled = true;
    };
  }, [progress?.total_attempts]);

  const accuracy = progress?.accuracy ?? 0;
  const skills = progress?.skills ?? [];
  const hasData = Boolean(progress && progress.total_attempts > 0);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <SectionHeading
        eyebrow="Analytics"
        title="Progress &amp; mastery"
        description="Every number here comes from answers the server graded — no estimates, no self-reporting."
        actions={
          <Button size="sm" onClick={onPractice}>
            <Activity className="h-3.5 w-3.5" aria-hidden="true" />
            Practice now
          </Button>
        }
      />

      <div className="grid gap-4 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
        {/* Accuracy gauge */}
        <Card className="flex flex-col items-center gap-5 p-6">
          <Ring value={accuracy} size={156} label={`Accuracy ${accuracy} percent`}>
            <span className="text-4xl font-black tabular-nums text-foreground">{accuracy}%</span>
            <span className="mt-1 font-mono text-[10px] font-bold uppercase tracking-wider text-muted">
              Accuracy
            </span>
          </Ring>
          <p className="text-center text-[11px] leading-relaxed text-muted">
            {hasData
              ? `${progress?.correct_attempts ?? 0} of ${progress?.total_attempts ?? 0} graded answers were correct.`
              : "Answer a few questions with the Companion to start building your profile."}
          </p>
          <div className="grid w-full grid-cols-3 gap-2 border-t border-border pt-4 text-center">
            {[
              { label: "Streak", value: progress?.streak ?? 0, icon: Flame, tone: "text-warning" },
              { label: "XP", value: progress?.xp ?? 0, icon: Zap, tone: "text-brand-ink" },
              {
                label: "Attempts",
                value: progress?.total_attempts ?? 0,
                icon: Target,
                tone: "text-success",
              },
            ].map(({ label, value, icon: Icon, tone }) => (
              <div key={label}>
                <Icon className={`mx-auto h-4 w-4 ${tone}`} aria-hidden="true" />
                <p className="mt-1.5 text-lg font-extrabold tabular-nums text-foreground">{value}</p>
                <p className="font-mono text-[9px] font-bold uppercase tracking-wider text-muted">
                  {label}
                </p>
              </div>
            ))}
          </div>
        </Card>

        {/* Skill mastery */}
        <Card className="space-y-5 p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-foreground">Skill mastery</h3>
            <Badge tone="neutral">{skills.length} tracked</Badge>
          </div>

          {skills.length > 0 ? (
            <div className="space-y-4">
              {skills.map((item, index) => (
                <div key={item.skill}>
                  <ProgressBar
                    value={item.score}
                    tone={SKILL_TONES[index % SKILL_TONES.length]}
                    label={item.skill}
                    hint={`${item.correct}/${item.attempts} correct · reviewed on a spaced schedule`}
                  />
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              icon={<BarChart2 className="h-6 w-6" aria-hidden="true" />}
              title="No mastery data yet"
              description="Mastery is recorded per skill the moment you answer a question that tests it."
              action={
                <Button size="sm" variant="secondary" onClick={onPractice}>
                  Start a practice set
                </Button>
              }
            />
          )}
        </Card>
      </div>

      {/* Recent attempts */}
      <Card className="p-6">        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-foreground">Recent attempts</h3>
          <span className="font-mono text-[10px] uppercase tracking-wider text-muted">
            newest first
          </span>
        </div>

        {attempts === null ? (
          <div className="space-y-2">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-2/3" />
          </div>
        ) : attempts.length === 0 ? (
          <p className="text-xs text-muted">No graded attempts recorded yet.</p>
        ) : (
          <ul className="divide-y divide-border">
            {attempts.map((attempt) => (
              <li key={attempt.id} className="flex items-center gap-3 py-2.5">
                {attempt.is_correct ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-success" aria-hidden="true" />
                ) : (
                  <XCircle className="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
                )}
                <span className="min-w-0 flex-1 truncate text-xs text-foreground">
                  {attempt.given_answer || <span className="text-muted">—</span>}
                </span>
                {attempt.skill && <Badge tone="neutral">{attempt.skill}</Badge>}
                <span className="shrink-0 font-mono text-[10px] text-muted">
                  {relativeTime(attempt.created_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

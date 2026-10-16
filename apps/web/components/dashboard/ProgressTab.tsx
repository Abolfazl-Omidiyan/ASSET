"use client";

/** Progress tab: per-skill mastery bars and an overall performance summary. */

import { Sparkles } from "lucide-react";

import type { Progress } from "@/lib/api";
import { Card } from "@/components/ui/Card";
import Button from "@/components/ui/Button";

const SKILL_COLORS = ["bg-indigo-500", "bg-purple-500", "bg-emerald-500", "bg-amber-500"];

export default function ProgressTab({
  progress,
  onPractice,
}: {
  progress: Progress | null;
  onPractice: () => void;
}) {
  return (
    <div className="mx-auto max-w-6xl space-y-8">
      <div>
        <h2 className="text-xl font-bold text-foreground">Strengths &amp; Weaknesses Analysis</h2>
        <p className="text-xs text-muted">
          Real performance metrics recorded by the agent as you answer.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <Card className="space-y-5 p-6 shadow-sm dark:shadow-xl">
          <h3 className="text-sm font-bold text-foreground">Skill Mastery Breakdown</h3>
          {progress && progress.skills.length > 0 ? (
            progress.skills.map((item, idx) => (
              <div key={item.skill} className="space-y-1.5">
                <div className="flex justify-between text-xs font-semibold">
                  <span className="text-muted">{item.skill}</span>
                  <span className="font-mono text-indigo-600 dark:text-indigo-300">{item.score}%</span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-surface-2 p-0.5 ring-1 ring-border">
                  <div
                    style={{ width: `${item.score}%` }}
                    className={`h-full rounded-full ${SKILL_COLORS[idx % SKILL_COLORS.length]}`}
                  />
                </div>
              </div>
            ))
          ) : (
            <p className="text-xs text-muted">
              No data yet — complete a quiz with the AI Companion to build your mastery profile.
            </p>
          )}
        </Card>

        <Card className="flex flex-col justify-between p-6 shadow-sm dark:shadow-xl">
          <div>
            <div className="mb-3 flex items-center gap-2 text-rose-600 dark:text-rose-400">
              <Sparkles className="h-5 w-5" />
              <h3 className="text-sm font-bold text-foreground">Overall Performance</h3>
            </div>
            <p className="text-xs leading-relaxed text-muted">
              You have completed{" "}
              <strong className="text-foreground">{progress?.total_attempts ?? 0}</strong> attempts with
              an accuracy of <strong className="text-foreground">{progress?.accuracy ?? 0}%</strong> and
              a current streak of <strong className="text-foreground">{progress?.streak ?? 0}</strong>.
            </p>
          </div>
          <Button onClick={onPractice} className="mt-6 w-full">
            Practice with AI Companion
          </Button>
        </Card>
      </div>
    </div>
  );
}

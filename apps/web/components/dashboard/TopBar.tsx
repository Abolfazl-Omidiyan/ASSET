"use client";

/** Dashboard top bar: greeting, streak/XP/level telemetry, locale and theme. */

import { Award, Flame, Menu, Zap } from "lucide-react";

import type { AuthUser } from "@/lib/auth";
import type { Progress } from "@/lib/api";
import { useI18n } from "@/lib/i18n/provider";

export default function TopBar({
  user,
  progress,
  onOpenSidebar,
}: {
  user: AuthUser;
  progress: Progress | null;
  onOpenSidebar: () => void;
}) {
  const { t } = useI18n();

  return (
    <header className="z-40 flex shrink-0 flex-col items-center justify-between gap-4 border-b border-border bg-surface/70 px-6 py-3.5 backdrop-blur-xl sm:flex-row lg:px-8">
      <div className="flex w-full items-center gap-4 sm:w-auto">
        <button
          onClick={onOpenSidebar}
          aria-label={t("dash.openSidebar", "Open sidebar")}
          className="text-muted transition hover:text-foreground md:hidden"
        >
          <Menu className="h-6 w-6" aria-hidden="true" />
        </button>
        <div>
          <h1 className="text-sm font-bold text-foreground">
            {t("dash.welcome", "Welcome back, {name}! 🚀", { name: user.name })}
          </h1>
          <p className="text-[11px] text-muted">
            {t("dash.agentActive", "Autonomous Pedagogical Agent Active")}
          </p>
        </div>
      </div>

      <div className="flex w-full items-center justify-between gap-3 sm:w-auto sm:justify-end">
        <div className="flex items-center gap-3 rounded-2xl border border-border bg-surface-2 px-4 py-1.5 font-mono text-xs">
          <div className="flex items-center gap-1.5 text-amber-600 dark:text-amber-400">
            <Flame className="h-4 w-4 fill-amber-500 text-amber-500 dark:fill-amber-400 dark:text-amber-400" />
            <span className="font-bold">
              {progress?.streak ?? 0} Day{progress?.streak === 1 ? "" : "s"}
            </span>
          </div>
          <span className="text-muted">|</span>
          <div className="flex items-center gap-1.5 text-cyan-600 dark:text-cyan-400">
            <Zap className="h-4 w-4 fill-cyan-500 text-cyan-500 dark:fill-cyan-400 dark:text-cyan-400" />
            <span className="font-bold">{progress?.xp ?? 0} XP</span>
          </div>
          <span className="text-muted">|</span>
          <div className="flex items-center gap-1.5 text-rose-600 dark:text-rose-400">
            <Award className="h-4 w-4" />
            <span className="font-bold">{user.level}</span>
          </div>
        </div>
      </div>
    </header>
  );
}

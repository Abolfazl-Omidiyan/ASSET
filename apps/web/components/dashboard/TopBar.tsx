"use client";

/** Dashboard top bar: greeting, streak/XP/level telemetry, locale and theme. */

import { Flame, Menu, PanelLeftClose, PanelLeftOpen, Sparkles, Target, Zap } from "lucide-react";
import type { ReactNode } from "react";

import ThemeToggle from "@/components/ThemeToggle";
import Avatar from "@/components/ui/Avatar";
import LevelBadge from "@/components/ui/LevelBadge";
import type { AuthUser } from "@/lib/auth";
import type { Progress } from "@/lib/api";
import { useI18n } from "@/lib/i18n/provider";

const TELEMETRY_TONES = {
  warning: "border-warning-soft bg-warning-soft",
  brand: "border-brand-soft bg-brand-soft",
  success: "border-success-soft bg-success-soft",
} as const;

function Telemetry({
  icon,
  label,
  value,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: ReactNode;
  tone: keyof typeof TELEMETRY_TONES;
}) {
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-xl border px-2.5 py-1.5 ${TELEMETRY_TONES[tone]}`}
    >
      <span className="text-muted" aria-hidden="true">
        {icon}
      </span>
      <span className="leading-none">
        <span className="block font-mono text-[9px] font-bold uppercase tracking-wider text-muted">
          {label}
        </span>
        <span className="mt-0.5 block text-xs font-bold tabular-nums text-foreground">{value}</span>
      </span>
    </span>
  );
}

export default function TopBar({
  user,
  progress,
  onOpenSidebar,
  sidebarCollapsed = false,
  onToggleSidebar,
}: {
  user: AuthUser;
  progress: Progress | null;
  onOpenSidebar: () => void;
  /** Desktop rail state (icon changes accordingly). */
  sidebarCollapsed?: boolean;
  onToggleSidebar: () => void;
}) {
  const { t } = useI18n();
  const isLearner = user.role === "learner";
  const firstName = user.name?.split(" ")[0] ?? "";

  return (
    <header className="z-30 flex shrink-0 flex-wrap items-center gap-3 border-b border-border bg-glass px-4 py-3 backdrop-blur-xl sm:px-6 lg:px-8">
      <button
        type="button"
        onClick={onOpenSidebar}
        aria-label={t("dash.openSidebar", "Open sidebar")}
        className="flex h-9 w-9 items-center justify-center rounded-xl border border-border text-muted transition hover:bg-surface-2 hover:text-foreground md:hidden"
      >
        <Menu className="h-4 w-4" aria-hidden="true" />
      </button>

      <div className="min-w-0 flex-1">
        <p className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
          {isLearner ? t("dash.learnerSpace", "Learner space") : t("dash.teacherSpace", "Teaching space")}
        </p>
        <h1 className="truncate text-sm font-bold text-foreground">
          {firstName
            ? t("dash.welcome", "Welcome back", { name: firstName })
            : t("dash.welcomePlain", "Welcome back")}
        </h1>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {progress && (
          <>
            <Telemetry
              icon={<Flame className="h-3.5 w-3.5" />}
              label={t("dash.streak", "Streak")}
              value={progress.streak}
              tone="warning"
            />
            <Telemetry
              icon={<Zap className="h-3.5 w-3.5" />}
              label="XP"
              value={progress.xp}
              tone="brand"
            />
            <Telemetry
              icon={<Target className="h-3.5 w-3.5" />}
              label={t("dash.accuracy", "Accuracy")}
              value={`${progress.accuracy}%`}
              tone="success"
            />
          </>
        )}
        {isLearner ? (
          <span className="hidden items-center sm:inline-flex">
            <LevelBadge level={user.level} />
          </span>
        ) : (
          <span className="hidden items-center gap-2 rounded-xl border border-border bg-surface-2 px-2.5 py-1.5 text-[11px] font-semibold text-muted sm:inline-flex">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            {t("dash.teachingAssistant", "Teaching assistant")}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2 border-s border-border ps-3">
        <button
          type="button"
          onClick={onToggleSidebar}
          aria-label={
            sidebarCollapsed
              ? t("dash.openSidebar", "Open sidebar")
              : t("dash.closeSidebar", "Close sidebar")
          }
          title={
            sidebarCollapsed
              ? t("dash.openSidebar", "Open sidebar")
              : t("dash.closeSidebar", "Close sidebar")
          }
          className="hidden h-8 w-8 items-center justify-center rounded-lg border border-border text-muted transition hover:bg-surface-2 hover:text-foreground md:flex"
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <PanelLeftClose className="h-3.5 w-3.5" aria-hidden="true" />
          )}
        </button>
        <ThemeToggle />
        <Avatar name={user.name} size="sm" className="hidden sm:inline-flex" />
      </div>
    </header>
  );
}

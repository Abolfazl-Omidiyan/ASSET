/** Small status pill. */

import type { ReactNode } from "react";

const TONES = {
  neutral: "border-border bg-surface-2 text-muted",
  brand: "border-indigo-500/30 bg-indigo-500/10 text-indigo-600 dark:text-indigo-300",
  success: "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-300",
  warning: "border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-300",
  danger: "border-red-500/30 bg-red-500/10 text-red-600 dark:text-red-300",
} as const;

export type BadgeTone = keyof typeof TONES;

export default function Badge({
  tone = "neutral",
  children,
  className = "",
}: {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide ${TONES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

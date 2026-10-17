/** Small status pill. */

import type { ReactNode } from "react";

const TONES = {
  neutral: "border-border bg-surface-2 text-muted",
  brand: "border-brand-soft bg-brand-soft text-brand-ink",
  accent: "border-accent-soft bg-accent-soft text-accent-ink",
  success: "border-success-soft bg-success-soft text-success",
  warning: "border-warning-soft bg-warning-soft text-warning",
  danger: "border-danger-soft bg-danger-soft text-danger",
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

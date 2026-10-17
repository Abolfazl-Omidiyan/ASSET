/** Tinted, ringed icon container — the app's standard way to lead a card or row. */

import type { ReactNode } from "react";

const TONES = {
  brand: "border-brand-soft bg-brand-soft text-brand-ink",
  accent: "border-accent-soft bg-accent-soft text-accent-ink",
  success: "border-success-soft bg-success-soft text-success",
  warning: "border-warning-soft bg-warning-soft text-warning",
  danger: "border-danger-soft bg-danger-soft text-danger",
  neutral: "border-border bg-surface-2 text-muted",
} as const;

const SIZES = {
  sm: "h-8 w-8 rounded-lg text-[13px]",
  md: "h-10 w-10 rounded-xl",
  lg: "h-12 w-12 rounded-2xl",
} as const;

export type IconTileTone = keyof typeof TONES;

export default function IconTile({
  tone = "brand",
  size = "md",
  className = "",
  children,
}: {
  tone?: IconTileTone;
  size?: keyof typeof SIZES;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={`flex shrink-0 items-center justify-center border ${TONES[tone]} ${SIZES[size]} ${className}`}
    >
      {children}
    </span>
  );
}

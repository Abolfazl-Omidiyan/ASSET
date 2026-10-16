/** Inline message block for errors, confirmations and hints. */

import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import type { ReactNode } from "react";

const TONES = {
  error: "border-red-500/30 bg-red-500/10 text-red-600 dark:text-red-300",
  success: "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-300",
  info: "border-indigo-500/30 bg-indigo-500/10 text-indigo-600 dark:text-indigo-300",
} as const;

const ICONS = {
  error: AlertTriangle,
  success: CheckCircle2,
  info: Info,
} as const;

export type AlertTone = keyof typeof TONES;

export default function Alert({
  tone = "error",
  children,
  className = "",
}: {
  tone?: AlertTone;
  children: ReactNode;
  className?: string;
}) {
  const Icon = ICONS[tone];
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`flex items-start gap-2.5 rounded-xl border p-3 text-xs ${TONES[tone]} ${className}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <span className="leading-relaxed">{children}</span>
    </div>
  );
}

/** Inline message block for errors, confirmations and hints. */

import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import type { ReactNode } from "react";

const TONES = {
  error: "border-danger-soft bg-danger-soft text-danger",
  success: "border-success-soft bg-success-soft text-success",
  info: "border-brand-soft bg-brand-soft text-brand-ink",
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

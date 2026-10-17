/** Labelled progress meter — skill mastery, confidence scores, level progress. */

const TONES = {
  brand: "bg-gradient-to-r from-brand to-accent",
  accent: "bg-accent",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  neutral: "bg-muted",
} as const;

const SIZES = {
  sm: "h-1.5",
  md: "h-2.5",
  lg: "h-3.5",
} as const;

export type ProgressTone = keyof typeof TONES;

export default function ProgressBar({
  value,
  tone = "brand",
  size = "md",
  label,
  hint,
  showValue = true,
  className = "",
}: {
  /** 0–100. Values outside the range are clamped. */
  value: number;
  tone?: ProgressTone;
  size?: keyof typeof SIZES;
  label?: string;
  hint?: string;
  showValue?: boolean;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));

  return (
    <div className={className}>
      {(label || showValue) && (
        <div className="mb-1.5 flex items-baseline justify-between gap-3">
          {label && <span className="text-[11px] font-semibold text-foreground">{label}</span>}
          {showValue && (
            <span className="font-mono text-[10px] tabular-nums text-muted">
              {Math.round(clamped)}%
            </span>
          )}
        </div>
      )}
      <div
        role="progressbar"
        aria-valuenow={Math.round(clamped)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label}
        className={`w-full overflow-hidden rounded-full bg-surface-2 ring-1 ring-inset ring-border ${SIZES[size]}`}
      >
        <div
          className={`h-full rounded-full transition-[width] duration-700 ease-out ${TONES[tone]}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
      {hint && <p className="mt-1.5 text-[11px] text-muted">{hint}</p>}
    </div>
  );
}

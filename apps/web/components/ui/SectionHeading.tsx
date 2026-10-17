/** Section title block: optional mono eyebrow, heading, supporting copy and actions. */

import type { ReactNode } from "react";

export default function SectionHeading({
  eyebrow,
  title,
  description,
  actions,
  className = "",
}: {
  eyebrow?: string;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`flex flex-wrap items-end justify-between gap-4 ${className}`}>
      <div className="min-w-0">
        {eyebrow && (
          <p className="mb-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-brand-ink">
            {eyebrow}
          </p>
        )}
        <h2 className="text-xl font-extrabold tracking-tight text-foreground sm:text-2xl">{title}</h2>
        {description && (
          <p className="mt-1.5 max-w-2xl text-xs leading-relaxed text-muted">{description}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

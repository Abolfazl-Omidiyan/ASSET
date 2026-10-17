/** Proficiency pill: level name plus its CEFR band, coloured from `lib/levels`. */

import Badge from "./Badge";
import { levelMeta } from "@/lib/levels";

export default function LevelBadge({
  level,
  showCefr = true,
  className = "",
}: {
  level?: string | null;
  showCefr?: boolean;
  className?: string;
}) {
  const meta = levelMeta(level);

  return (
    <Badge tone={meta.tone} className={className}>
      {meta.value}
      {showCefr && (
        <span className="font-mono text-[10px] font-normal tracking-normal opacity-80">{meta.cefr}</span>
      )}
    </Badge>
  );
}

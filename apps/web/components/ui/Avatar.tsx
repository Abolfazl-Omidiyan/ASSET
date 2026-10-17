/** Initials avatar in the brand gradient. */

const SIZES = {
  sm: "h-9 w-9 rounded-xl text-xs",
  md: "h-11 w-11 rounded-2xl text-sm",
  lg: "h-14 w-14 rounded-2xl text-lg",
} as const;

/** "Ada Lovelace" → "AL"; falls back to two neutral letters. */
export function initialsOf(name?: string | null, fallback = "AS"): string {
  const letters = (name ?? "")
    .split(" ")
    .filter(Boolean)
    .map((part) => part[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);
  return letters || fallback;
}

export default function Avatar({
  name,
  fallback,
  size = "md",
  className = "",
}: {
  name?: string | null;
  fallback?: string;
  size?: keyof typeof SIZES;
  className?: string;
}) {
  return (
    <span
      aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center bg-gradient-to-br from-brand to-accent font-black text-white shadow-lg shadow-brand/25 ring-1 ring-white/20 ${SIZES[size]} ${className}`}
    >
      {initialsOf(name, fallback)}
    </span>
  );
}

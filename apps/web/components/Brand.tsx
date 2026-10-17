/** The ASSET AI identity: a custom mark + wordmark, shared across the app.
 *
 * The mark is a capital "A" drawn as a learning ramp: the apex node is the
 * model (it pulses — the pipeline is alive), the two legs are a lesson
 * taking shape, and the crossbar is three dots descending in opacity — the
 * memory trail your last three answers leave behind.
 */

import Link from "next/link";

export default function Brand({
  href = "/",
  showWordmark = true,
}: {
  href?: string;
  showWordmark?: boolean;
}) {
  return (
    <Link href={href} className="group inline-flex items-center gap-2.5" aria-label="ASSET AI home">
      <span className="relative flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-[0.7rem] bg-gradient-to-br from-brand to-accent shadow-lg shadow-brand/30 ring-1 ring-white/20 transition duration-300 group-hover:scale-105 group-hover:rotate-3">
        {/* specular sweep so the tile reads as glass, not a flat fill */}
        <span
          aria-hidden="true"
          className="absolute inset-x-0 -top-1/2 h-full bg-gradient-to-b from-white/25 to-transparent"
        />
        <svg viewBox="0 0 24 24" fill="none" className="relative h-5 w-5" aria-hidden="true">
          <path
            d="M5.2 19.5 12 4.5l6.8 15"
            stroke="white"
            strokeWidth="2.1"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          {/* apex node + its pulse */}
          <circle cx="12" cy="4.5" r="1.8" fill="white" />
          <circle
            cx="12"
            cy="4.5"
            r="1.8"
            fill="white"
            className="animate-ping [animation-duration:2.4s]"
            opacity="0.55"
          />
          {/* crossbar: the last three graded answers, strongest first */}
          <circle cx="9.2" cy="15.6" r="1.15" fill="white" />
          <circle cx="12" cy="15.6" r="1.15" fill="white" opacity="0.65" />
          <circle cx="14.8" cy="15.6" r="1.15" fill="white" opacity="0.35" />
        </svg>
      </span>
      {showWordmark && (
        <span className="text-sm font-extrabold tracking-wider text-foreground">
          ASSET{" "}
          <span className="rounded-md bg-gradient-to-r from-brand to-accent bg-clip-text font-black text-transparent">
            AI
          </span>
        </span>
      )}
    </Link>
  );
}

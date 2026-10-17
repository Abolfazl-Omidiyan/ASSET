/** The ASSET wordmark, shared by the app chrome. */

import Link from "next/link";

export default function Brand({ href = "/", showWordmark = true }: { href?: string; showWordmark?: boolean }) {
  return (
    <Link href={href} className="group inline-flex items-center gap-3">
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand to-accent font-black text-white shadow-lg shadow-brand/30 ring-1 ring-white/20 transition group-hover:scale-105">
        A
      </span>
      {showWordmark && (
        <span className="text-sm font-extrabold tracking-wider text-foreground">
          ASSET <span className="font-normal text-accent-ink">AI</span>
        </span>
      )}
    </Link>
  );
}

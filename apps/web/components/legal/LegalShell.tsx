/** Shared frame for the static legal pages (about, terms, privacy). */

import type { ReactNode } from "react";
import Link from "next/link";
import { ArrowLeft, Hash } from "lucide-react";
import LinkedInMark from "@/components/ui/LinkedInMark";

import Brand from "@/components/Brand";
import LocaleSwitcher from "@/components/LocaleSwitcher";
import ThemeToggle from "@/components/ThemeToggle";
import Badge from "@/components/ui/Badge";
import TableOfContents from "@/components/legal/TableOfContents";

export const LINKEDIN_URL = "https://www.linkedin.com/in/abolfazl-omidiyan/";

/** Same slug rule as the TOC's heading scan. Duplicated here because server
    components may not import plain functions from client modules. */
function slugify(heading: string): string {
  return heading
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, "")
    .trim()
    .replace(/\s+/g, "-");
}

export function LegalSection({ heading, children }: { heading: string; children: ReactNode }) {
  const id = slugify(heading);
  return (
    <section className="space-y-3 rounded-2xl border border-border bg-surface p-5 sm:p-6">
      <h2 data-toc id={id} className="scroll-mt-24 text-sm font-bold tracking-tight text-foreground sm:text-base">
        <a
          href={`#${id}`}
          aria-label={`Link to "${heading}"`}
          className="group flex items-center gap-1.5"
        >
          <Hash
            className="h-3.5 w-3.5 shrink-0 text-muted opacity-0 transition group-hover:opacity-100"
            aria-hidden="true"
          />
          <span className="transition group-hover:text-brand-ink">{heading}</span>
        </a>
      </h2>
      <div className="space-y-2.5 text-xs leading-relaxed text-muted sm:text-sm">{children}</div>
    </section>
  );
}

export default function LegalShell({
  eyebrow,
  title,
  intro,
  children,
  siblings,
}: {
  eyebrow: string;
  title: string;
  intro: string;
  children: ReactNode;
  /** Cross-links to the sibling legal pages. */
  siblings: [string, string][];
}) {
  return (
    <div className="relative min-h-screen bg-background text-foreground">
      {/* Ambient backdrop: masked grid + one slow aurora, like the landing hero. */}
      <span
        aria-hidden="true"
        className="absolute inset-x-0 top-0 h-72 bg-grid opacity-40 [mask-image:radial-gradient(34rem_18rem_at_50%_0%,black,transparent_80%)]"
      />
      <span
        aria-hidden="true"
        className="absolute -top-24 start-[16%] h-56 w-[30rem] animate-aurora rounded-full bg-gradient-to-r from-brand/20 via-accent/10 to-brand/20 blur-[90px]"
      />

      <div className="relative mx-auto flex min-h-screen w-full max-w-6xl flex-col px-5 py-8 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <Brand />
          <div className="flex items-center gap-2">
            <LocaleSwitcher />
            <ThemeToggle />
            <Link
              href="/"
              className="inline-flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-1.5 text-xs font-semibold text-foreground transition hover:bg-surface-2"
            >
              <ArrowLeft className="h-4 w-4" />
              Home
            </Link>
          </div>
        </header>

        <main id="main-content" className="flex-1 py-12">
          <div className="grid gap-10 lg:grid-cols-[minmax(0,14rem)_minmax(0,1fr)]">
            {/* Sticky sidebar: table of contents */}
            <aside className="lg:sticky lg:top-24 lg:self-start">
              <TableOfContents />
            </aside>

            <article className="min-w-0">
              <div className="relative overflow-hidden rounded-3xl border border-border bg-surface p-6 sm:p-8">
                <span
                  aria-hidden="true"
                  className="absolute inset-0 bg-dots opacity-30 [mask-image:radial-gradient(24rem_14rem_at_80%_0%,black,transparent)]"
                />
                <div className="relative">
                  <Badge tone="brand">{eyebrow}</Badge>
                  <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-foreground sm:text-4xl">
                    {title}
                  </h1>
                  <p className="mt-4 max-w-2xl text-sm leading-relaxed text-muted">{intro}</p>
                </div>
              </div>

              <div className="mt-6 grid gap-4 sm:grid-cols-2">{children}</div>

              {/* Cross-links: keep readers inside the policy triangle. */}
              <div className="mt-6 flex flex-wrap items-center gap-3 rounded-2xl border border-border bg-surface-2 p-4">
                <span className="text-[11px] font-bold uppercase tracking-wider text-muted">
                  Keep reading
                </span>
                {siblings.map(([label, href]) => (
                  <Link
                    key={href}
                    href={href}
                    className="rounded-xl border border-border bg-surface px-3 py-1.5 text-xs font-semibold text-foreground transition hover:bg-surface-2"
                  >
                    {label}
                  </Link>
                ))}
              </div>
            </article>
          </div>
        </main>

        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-border py-6 text-[11px] text-muted">
          <span>Â© 2026 ASSET AI.</span>
          <span className="flex items-center gap-4">
            <a href="/about" className="transition hover:text-foreground">
              About
            </a>
            <a href="/terms" className="transition hover:text-foreground">
              Terms
            </a>
            <a href="/privacy" className="transition hover:text-foreground">
              Privacy
            </a>
            <a
              href={LINKEDIN_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 transition hover:text-foreground"
            >
              <LinkedInMark className="h-3.5 w-3.5" />
              LinkedIn
            </a>
          </span>
        </footer>
      </div>
    </div>
  );
}

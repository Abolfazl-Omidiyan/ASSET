/** Shared frame for the static legal pages (terms, privacy, about). */

import type { ReactNode } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

import Brand from "@/components/Brand";
import LocaleSwitcher from "@/components/LocaleSwitcher";
import ThemeToggle from "@/components/ThemeToggle";
import Badge from "@/components/ui/Badge";

export function LegalSection({ heading, children }: { heading: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-bold tracking-tight text-foreground sm:text-base">{heading}</h2>
      <div className="space-y-2 text-xs leading-relaxed text-muted sm:text-sm">{children}</div>
    </section>
  );
}

export default function LegalShell({
  eyebrow,
  title,
  intro,
  children,
}: {
  eyebrow: string;
  title: string;
  intro: string;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="mx-auto flex min-h-screen w-full max-w-3xl flex-col px-5 py-8 sm:px-8">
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
          <Badge tone="brand">{eyebrow}</Badge>
          <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-foreground sm:text-4xl">
            {title}
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-muted">{intro}</p>
          <div className="mt-10 space-y-8">{children}</div>
        </main>

        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-border py-6 text-[11px] text-muted">
          <span>© 2026 ASSET AI Research &amp; Educational Systems.</span>
          <span className="flex items-center gap-4">
            <a href="/about" className="hover:text-foreground">
              About
            </a>
            <a href="/terms" className="hover:text-foreground">
              Terms
            </a>
            <a href="/privacy" className="hover:text-foreground">
              Privacy
            </a>
          </span>
        </footer>
      </div>
    </div>
  );
}

"use client";

/**
 * "On this page" rail for the legal pages. Scans the article's headings after
 * mount, tracks which one is in view, and deep-links to each section — the
 * server components stay static, no content duplication.
 */

import { useEffect, useState } from "react";
import { ListChecks } from "lucide-react";

export default function TableOfContents() {
  const [items, setItems] = useState<{ id: string; text: string }[]>([]);
  const [active, setActive] = useState("");

  useEffect(() => {
    let cancelled = false;
    let headings: HTMLHeadingElement[] = [];
    /** Last heading above the 30% line is the active one (classic doc TOC rule). */
    const update = () => {
      if (cancelled || headings.length === 0) return;
      const line = window.innerHeight * 0.3;
      let current = headings[0].id;
      for (const el of headings) {
        if (el.getBoundingClientRect().top <= line) current = el.id;
      }
      setActive(current);
    };

    // Scan one microtask after mount so the effect body itself never calls
    // setState synchronously (react-hooks/set-state-in-effect).
    void Promise.resolve().then(() => {
      if (cancelled) return;
      headings = Array.from(
        document.querySelectorAll<HTMLHeadingElement>("#main-content h2[data-toc]"),
      );
      setItems(
        headings.map((el) => ({
          id: el.id,
          text: el.textContent.replace(/^#\s*/, "").trim(),
        })),
      );
      if (headings.length > 0) {
        window.addEventListener("scroll", update, { passive: true });
        window.addEventListener("resize", update);
        update();
      }
    });

    return () => {
      cancelled = true;
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  if (items.length === 0) return null;

  return (
    <nav aria-label="On this page" className="hidden lg:block">
      <p className="mb-3 flex items-center gap-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
        <ListChecks className="h-3.5 w-3.5" aria-hidden="true" />
        On this page
      </p>
      <ul className="space-y-1 border-s border-border">
        {items.map((item) => (
          <li key={item.id}>
            <a
              href={`#${item.id}`}
              aria-current={active === item.id ? "true" : undefined}
              className={`-ms-px block border-s-2 py-1.5 pe-2 text-[11px] leading-snug transition ${
                active === item.id
                  ? "border-brand font-semibold text-foreground"
                  : "border-transparent text-muted hover:border-border hover:text-foreground"
              }`}
            >
              {item.text}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

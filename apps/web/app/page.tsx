'use client';

/**
 * Marketing landing page.
 *
 * It is intentionally dark in both themes, which is why the whole page is wrapped
 * in `.dark`: every colour still comes from the shared tokens, so the palette can
 * never drift away from the product.
 *
 * Motion is deliberately CSS-first (float / marquee / shimmer / aurora / packet
 * keyframes live in globals.css as `--animate-*` tokens) and the OS
 * "prefers-reduced-motion" global override neutralises everything. The only
 * JS-driven pieces are the scroll reveals, the count-ups and the self-playing
 * hero demo — each of which checks the reduced-motion media query itself and
 * falls back to a static final state.
 */

import Link from 'next/link';
import {
  ArrowRight,
  BadgeCheck,
  BarChart3,
  BookOpen,
  Brain,
  CheckCircle2,
  GraduationCap,
  Layers,
  ListChecks,
  Lock,
  Mic,
  ShieldCheck,
  Sparkles,
  Users,
  Wand2,
  Workflow,
  Zap,
} from 'lucide-react';
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';

import Brand from '@/components/Brand';
import LinkedInMark from '@/components/ui/LinkedInMark';
import Badge from '@/components/ui/Badge';
import IconTile from '@/components/ui/IconTile';
import ProgressBar from '@/components/ui/ProgressBar';
import Ring from '@/components/ui/Ring';

// ---------------------------------------------------------------------------
// Motion helpers
// ---------------------------------------------------------------------------

/** True once the OS asks for reduced motion (and live-updates on change). */
function usePrefersReducedMotion(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const query = window.matchMedia('(prefers-reduced-motion: reduce)');
      query.addEventListener('change', notify);
      return () => query.removeEventListener('change', notify);
    },
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    // Server snapshot: never assume reduced motion in static output.
    () => false,
  );
}

/** Fires once, when the element first scrolls into view. */
function useInView<T extends HTMLElement>(threshold = 0.15) {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (typeof IntersectionObserver === 'undefined') {
      // Ancient browsers: render everything immediately rather than never.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setInView(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          setInView(true);
          observer.disconnect();
        }
      },
      { threshold, rootMargin: '0px 0px -6% 0px' },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [threshold]);
  return { ref, inView };
}

/** Fades content up the first time it enters the viewport. */
function Reveal({
  children,
  delay = 0,
  className = '',
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
}) {
  const { ref, inView } = useInView<HTMLDivElement>();
  return (
    <div
      ref={ref}
      style={{ transitionDelay: `${delay}ms` }}
      className={`h-full transition-all duration-700 ease-out ${
        inView ? 'translate-y-0 opacity-100' : 'translate-y-8 opacity-0'
      } ${className}`}
    >
      {children}
    </div>
  );
}

/** Counts from 0 to `to` when scrolled into view. */
function CountUp({ to, duration = 1400 }: { to: number; duration?: number }) {
  const reduce = usePrefersReducedMotion();
  const { ref, inView } = useInView<HTMLSpanElement>();
  const [value, setValue] = useState(0);

  useEffect(() => {
    if (!inView) return;
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / duration);
      setValue(Math.round(to * (1 - Math.pow(1 - progress, 3))));
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [inView, to, duration]);
  // Reduced-motion users skip the animation entirely and get the final number.
  const shown = reduce ? to : value;

  return <span ref={ref}>{shown}</span>;
}

/** Thin gradient bar tracking how far the page has been scrolled. */
function ScrollProgress() {
  const [progress, setProgress] = useState(0);
  useEffect(() => {
    let frame = 0;
    const update = () => {
      const doc = document.documentElement;
      const max = doc.scrollHeight - window.innerHeight;
      setProgress(max > 0 ? Math.min(1, window.scrollY / max) : 0);
    };
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(update);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    update();
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(frame);
    };
  }, []);
  return (
    <div aria-hidden="true" className="fixed inset-x-0 top-0 z-50 h-0.5">
      <div
        className="h-full bg-gradient-to-r from-brand via-accent to-brand transition-[width] duration-150 ease-out"
        style={{ width: `${progress * 100}%` }}
      />
    </div>
  );
}

/**
 * Scroll-linked parallax: positions a decorative child slower (or faster) than
 * the page while its section is near the viewport. The wrapper carries the
 * placement classes and the transform; the child keeps its own animations.
 */
function ParallaxLayer({
  speed = 0.12,
  className = '',
  children,
}: {
  speed?: number;
  className?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let frame = 0;
    const update = () => {
      const rect = el.getBoundingClientRect();
      if (rect.bottom < -240 || rect.top > window.innerHeight + 240) return;
      const drift = rect.top + rect.height / 2 - window.innerHeight / 2;
      el.style.transform = `translate3d(0, ${Math.round(drift * speed)}px, 0)`;
    };
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      cancelAnimationFrame(frame);
    };
  }, [speed]);
  return (
    <div ref={ref} className={`will-change-transform ${className}`} aria-hidden="true">
      {children}
    </div>
  );
}

const RAIL_SECTIONS: [string, string][] = [
  ['top', 'Top'],
  ['pipeline', 'How it works'],
  ['capabilities', 'Capabilities'],
  ['for-teachers', 'For teachers'],
  ['for-students', 'For learners'],
];

/** Fixed dot rail (desktop only): highlights the section in view, jumps on click. */
function SectionRail() {
  const [active, setActive] = useState('top');
  useEffect(() => {
    const targets = RAIL_SECTIONS.map(([id]) =>
      id === 'top' ? document.body : document.getElementById(id),
    );
    if (targets.length === 0 || targets.every((el) => !el)) return;
    if (typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) setActive(entry.target.id || 'top');
        }
      },
      // A thin band around the viewport centre: nearest section wins.
      { rootMargin: '-42% 0px -52% 0px' },
    );
    targets.forEach((el) => el && observer.observe(el));
    return () => observer.disconnect();
  }, []);

  const jumpTo = (id: string) => {
    if (id === 'top') {
      window.scrollTo({ top: 0, behavior: 'smooth' });
      return;
    }
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <nav
      aria-label="Page sections"
      className="fixed end-5 top-1/2 z-40 hidden -translate-y-1/2 flex-col items-center gap-2.5 lg:flex"
    >
      {RAIL_SECTIONS.map(([id, label]) => (
        <button
          key={id}
          type="button"
          onClick={() => jumpTo(id)}
          aria-label={`Go to ${label}`}
          aria-current={active === id ? 'true' : undefined}
          className="group relative flex h-5 w-5 items-center justify-center"
        >
          <span
            className={`rounded-full transition-all duration-300 ${
              active === id
                ? 'h-3 w-3 bg-gradient-to-r from-brand to-accent shadow-[0_0_10px_1px] shadow-brand/50'
                : 'h-1.5 w-1.5 bg-border group-hover:bg-muted'
            }`}
          />
          <span className="pointer-events-none absolute end-6 whitespace-nowrap rounded-lg border border-border bg-glass px-2 py-1 text-[10px] font-semibold text-foreground opacity-0 backdrop-blur transition group-hover:opacity-100">
            {label}
          </span>
        </button>
      ))}
    </nav>
  );
}

/**
 * The page's living background: a fixed layer behind every section whose grid
 * drifts as you scroll (modulo the 46px pattern so it never shows an edge),
 * with glows that trail the reader and particles rising through the frame.
 * Sections dressed with the translucent `veil` token let it peek through.
 */
const RISING_DOTS = [
  { start: 8, delay: '0s', size: 'h-1 w-1', tone: 'bg-brand-ink/40' },
  { start: 24, delay: '-4s', size: 'h-1.5 w-1.5', tone: 'bg-accent-ink/30' },
  { start: 46, delay: '-9s', size: 'h-1 w-1', tone: 'bg-brand-ink/30' },
  { start: 63, delay: '-2s', size: 'h-1 w-1', tone: 'bg-accent-ink/40' },
  { start: 78, delay: '-11s', size: 'h-1.5 w-1.5', tone: 'bg-brand-ink/25' },
  { start: 91, delay: '-6s', size: 'h-1 w-1', tone: 'bg-accent-ink/30' },
];

function ScrollBackdrop() {
  const reduce = usePrefersReducedMotion();
  const baseRef = useRef<HTMLDivElement | null>(null);
  const gridRef = useRef<HTMLDivElement | null>(null);
  const glowA = useRef<HTMLDivElement | null>(null);
  const glowB = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (reduce) return;
    // The page's colour journey: base near-black → indigo → violet dusk.
    // (Landing is dark-locked, so these stops shadow the dark theme.)
    const STOPS: [number, number, number][] = [
      [3, 7, 18],
      [9, 12, 42],
      [19, 15, 49],
      [28, 13, 42],
    ];
    const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
    const paintBase = (progress: number) => {
      const clamped = Math.min(Math.max(progress, 0), 1) * (STOPS.length - 1);
      const i = Math.min(Math.floor(clamped), STOPS.length - 2);
      const t = clamped - i;
      const [r, g, b] = [0, 1, 2].map((ch) =>
        Math.round(lerp(STOPS[i][ch], STOPS[i + 1][ch], t)),
      );
      if (baseRef.current) baseRef.current.style.backgroundColor = `rgb(${r} ${g} ${b})`;
    };
    const update = () => {
      const y = window.scrollY;
      const max = Math.max(document.documentElement.scrollHeight - window.innerHeight, 1);
      paintBase(y / max);
      if (gridRef.current) {
        // Scrolling drags the grid with the page, slightly slower — the classic
        // "live surface" feel without ever exposing a seam.
        gridRef.current.style.transform = `translate3d(0, ${-(y * 0.12) % 46}px, 0)`;
      }
      if (glowA.current) {
        glowA.current.style.transform = `translate3d(0, ${y * 0.07}px, 0)`;
      }
      if (glowB.current) {
        glowB.current.style.transform = `translate3d(0, ${-y * 0.045}px, 0)`;
      }
    };
    window.addEventListener('scroll', update, { passive: true });
    update();
    return () => window.removeEventListener('scroll', update);
  }, [reduce]);

  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      {/* scroll-journeyed base tint */}
      <div
        ref={baseRef}
        className="absolute inset-0 transition-[background-color] duration-300 ease-out will-change-[background-color]"
        style={{ backgroundColor: 'rgb(3 7 18)' }}
      />
      <div ref={gridRef} className="absolute inset-x-0 -top-12 bottom-[-46px] bg-grid opacity-[0.14]" />
      <div ref={glowA} className="absolute start-[6%] top-[8%] h-96 w-[34rem] rounded-full bg-brand/10 blur-[140px]" />
      <div ref={glowB} className="absolute end-[-10%] top-[30%] h-96 w-[26rem] rounded-full bg-accent/10 blur-[140px]" />
      {!reduce &&
        RISING_DOTS.map((dot, index) => (
          <span
            key={index}
            className={`absolute bottom-[-4vh] ${dot.size} animate-rise-slow rounded-full ${dot.tone}`}
            style={{ insetInlineStart: `${dot.start}%`, animationDelay: dot.delay }}
          />
        ))}
    </div>
  );
}

/**
 * Floating capsule header. Transparent at the top of the page; as soon as the
 * reader scrolls it hardens into glass with a shadow (scroll-reactive chrome).
 */
const NAV_LINKS: [string, string][] = [
  ['How it works', '#pipeline'],
  ['Capabilities', '#capabilities'],
  ['For teachers', '#for-teachers'],
  ['For learners', '#for-students'],
];

function HeaderBar() {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const update = () => setScrolled(window.scrollY > 24);
    update();
    window.addEventListener('scroll', update, { passive: true });
    return () => window.removeEventListener('scroll', update);
  }, []);

  return (
    <header className="sticky top-0 z-40 px-4 pt-3 sm:px-6">
      <div
        className={`relative mx-auto flex h-14 w-full max-w-6xl items-center gap-3 rounded-2xl border px-4 transition-all duration-300 sm:px-5 ${
          scrolled || menuOpen
            ? 'border-border bg-glass shadow-xl shadow-black/25 backdrop-blur-xl'
            : 'border-transparent bg-transparent'
        }`}
      >
        <Brand />

        <nav aria-label="Sections" className="ms-6 hidden flex-1 items-center gap-1 md:flex">
          {NAV_LINKS.map(([label, href]) => (
            <a
              key={href}
              href={href}
              className="group relative rounded-xl px-3 py-2 text-xs font-semibold text-muted transition hover:bg-surface-2 hover:text-foreground"
            >
              {label}
              <span
                aria-hidden="true"
                className="absolute inset-x-3 -bottom-px h-px origin-left scale-x-0 bg-gradient-to-r from-brand to-accent transition-transform duration-300 group-hover:scale-x-100"
              />
            </a>
          ))}
        </nav>

        <div className="ms-auto flex items-center gap-2">
          <Link
            href="/login"
            className="hidden rounded-xl px-3 py-2 text-xs font-semibold text-muted transition hover:text-foreground sm:block"
          >
            Sign in
          </Link>
          <Link
            href="/signup"
            className="group hidden items-center gap-1.5 rounded-xl bg-gradient-to-r from-brand to-accent px-3.5 py-2 text-xs font-semibold text-white shadow-lg shadow-brand/25 transition hover:shadow-xl hover:shadow-brand/40 sm:inline-flex"
          >
            Get started
            <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
          </Link>
          <button
            type="button"
            aria-expanded={menuOpen}
            aria-label={menuOpen ? 'Close menu' : 'Open menu'}
            onClick={() => setMenuOpen((open) => !open)}
            className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-border bg-surface text-foreground transition hover:bg-surface-2 md:hidden"
          >
            {menuOpen ? '✕' : '☰'}
          </button>
        </div>

        {menuOpen && (
          <nav
            aria-label="Sections (mobile)"
            className="absolute inset-x-0 top-16 space-y-1 rounded-2xl border border-border bg-glass p-2 shadow-2xl shadow-black/40 backdrop-blur-xl md:hidden"
          >
            {NAV_LINKS.map(([label, href]) => (
              <a
                key={href}
                href={href}
                onClick={() => setMenuOpen(false)}
                className="block rounded-xl px-4 py-2.5 text-xs font-semibold text-foreground transition hover:bg-surface-2"
              >
                {label}
              </a>
            ))}
            <div className="my-1 border-t border-border" />
            <div className="flex gap-2 p-1">
              <Link
                href="/login"
                onClick={() => setMenuOpen(false)}
                className="flex-1 rounded-xl border border-border bg-surface px-3 py-2 text-center text-xs font-semibold text-foreground"
              >
                Sign in
              </Link>
              <Link
                href="/signup"
                onClick={() => setMenuOpen(false)}
                className="flex-1 rounded-xl bg-gradient-to-r from-brand to-accent px-3 py-2 text-center text-xs font-semibold text-white"
              >
                Get started
              </Link>
            </div>
          </nav>
        )}
      </div>
    </header>
  );
}

// ---------------------------------------------------------------------------
// Self-playing hero demo — a scripted tutoring session that loops forever.
// The server renders the "finished" conversation so the static output is a
// sensible fallback (no-JS, screenshots, reduced motion); the client then
// restarts the loop from the top.
// ---------------------------------------------------------------------------

const DEMO_WORDS = ['you', 'tell', 'could', 'me', 'the way'];

/** One line per stage: the trace of the agent currently acting. */
const TRACE = [
  'learner: typing a request…',
  'planner: mastery record read → target set to B1–B2',
  'generator: task written · verifier: answer-key check passed',
  'memory: attempt stored → review scheduled in 3 days',
];

/** The four agents, mirroring the real pipeline. */
const AGENTS = [
  { icon: Wand2, label: 'Plan' },
  { icon: Layers, label: 'Write' },
  { icon: ListChecks, label: 'Verify' },
  { icon: Brain, label: 'Remember' },
];

function LiveHero() {
  const reduce = usePrefersReducedMotion();
  // Stage 3 == the full conversation, so SSR/no-JS render a complete, believable
  // session; reduced-motion users are pinned to that same final state.
  const [stage, setStage] = useState(3);
  const [accuracy, setAccuracy] = useState(84);
  const shownStage = reduce ? 3 : stage;
  const shownAccuracy = reduce ? 84 : accuracy;
  // Which pipeline node is acting right now (-1 = none, the learner is typing).
  // Stage 2 spans Write + Verify, so both read as lit with Verify current.
  const activeAgent =
    shownStage === 0 ? -1 : shownStage === 1 ? 0 : Math.min(shownStage, 3);

  useEffect(() => {
    if (reduce) return;
    let cancelled = false;
    const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
    const easeAccuracy = async (from: number, to: number, ms: number) => {
      const start = performance.now();
      await new Promise<void>((resolve) => {
        const tick = (now: number) => {
          if (cancelled) return resolve();
          const progress = Math.min(1, (now - start) / ms);
          setAccuracy(Math.round(from + (to - from) * (1 - Math.pow(1 - progress, 3))));
          if (progress < 1) requestAnimationFrame(tick);
          else resolve();
        };
        requestAnimationFrame(tick);
      });
    };
    void (async () => {
      await wait(1700); // let the finished state register before restarting
      while (!cancelled) {
        setStage(0);
        setAccuracy(76);
        await wait(1100); // learner typing
        setStage(1);
        await wait(1500); // agent planning
        setStage(2);
        await wait(2400); // task appears
        setStage(3);
        await wait(320);
        await easeAccuracy(76, 84, 900); // graded + remembered
        await wait(4200);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reduce]);

  const status =
    shownStage === 0
      ? 'Listening…'
      : shownStage === 1
        ? 'Planning at B1–B2…'
        : shownStage === 2
          ? 'Task ready'
          : 'Graded · memory updated';

  return (
    <div className="relative">
      {/* Annotation panels bridging the frame edges — always fully visible */}
      <div
        aria-hidden="true"
        className="absolute -top-16 start-2 z-20 hidden w-48 -rotate-2 select-none rounded-2xl border border-white/10 bg-frost p-3 shadow-2xl shadow-black/40 backdrop-blur-md lg:block"
      >
        <p className="flex items-center gap-1.5 text-xs font-black text-foreground">
          <Flame /> Streak 5
        </p>
        <p className="mt-1 font-mono text-[9px] leading-relaxed text-muted">
          +10 XP per kept streak — every graded answer feeds the mastery record.
        </p>
      </div>
      <div
        aria-hidden="true"
        className="absolute -bottom-8 end-2 z-20 hidden rotate-[2deg] select-none rounded-2xl border border-white/10 bg-frost px-3.5 py-2.5 shadow-2xl shadow-black/40 backdrop-blur-md lg:block"
      >
        <p className="font-mono text-[9.5px] font-bold tracking-wider text-muted">
          plan → write → verify → remember
        </p>
        <p className="mt-0.5 font-mono text-[8.5px] text-brand-ink">verified result or nothing ships</p>
      </div>

      {/* Floating context chips bridging the side edges (above the frame) */}
      <span
        aria-hidden="true"
        className={`absolute -end-4 top-28 z-30 hidden animate-float-late items-center gap-1.5 rounded-xl border border-white/10 bg-frost px-2.5 py-1.5 text-[10px] font-bold text-foreground shadow-lg shadow-black/30 backdrop-blur-md transition-all duration-500 lg:flex ${
          shownStage === 3 ? 'scale-105 shadow-warning/20' : 'opacity-80'
        }`}
      >
        <Zap className="h-3 w-3 text-warning" aria-hidden="true" />+10 XP
      </span>
      <span
        aria-hidden="true"
        className="absolute -start-4 bottom-16 z-30 hidden animate-float-late items-center gap-1.5 rounded-xl border border-brand-soft bg-brand-soft px-2.5 py-1.5 text-[10px] font-bold text-brand-ink shadow-lg shadow-brand/20 lg:flex"
      >
        <GraduationCap className="h-3 w-3" aria-hidden="true" />B1–B2
      </span>

      <div className="relative z-10 rounded-3xl border border-white/10 bg-frost p-4 shadow-2xl shadow-black/40 backdrop-blur-xl">
        <div className="flex items-center gap-3 border-b border-border pb-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-brand-soft bg-brand-soft text-base">
            🤖
          </span>
          <div>
            <p className="text-xs font-bold text-foreground">Personalized Learning Guide</p>
            <p className="flex items-center gap-1.5 text-[10px] font-medium text-success">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" aria-hidden="true" />
              {status}
            </p>
          </div>
          <Ring value={shownAccuracy} size={56} stroke={5} label="Accuracy 84 percent" className="ms-auto">
            <span className="text-[11px] font-black tabular-nums text-foreground">{shownAccuracy}%</span>
          </Ring>
        </div>

        {/* Live agent trace — names the agent that is acting right now */}
        <p className="mt-3 truncate rounded-lg border border-border bg-surface-2 px-2.5 py-1.5 font-mono text-[9px] text-muted">
          <span className="font-bold text-brand-ink">›</span> {TRACE[shownStage]}
          <span className="animate-pulse text-brand-ink" aria-hidden="true">
            {' '}
            ▊
          </span>
        </p>

        <div className="space-y-3 pt-4" aria-live="polite">
          {/* Learner bubble */}
          {shownStage === 0 ? (
            <div className="flex max-w-[80%] items-center gap-1.5 rounded-2xl rounded-br-none bg-brand px-4 py-3" style={{ width: 'fit-content' }}>
              {[0, 1, 2].map((dot) => (
                <span
                  key={dot}
                  className="h-1.5 w-1.5 animate-bounce rounded-full bg-white/90"
                  style={{ animationDelay: `${dot * 150}ms` }}
                  aria-hidden="true"
                />
              ))}
            </div>
          ) : (
            <p className="max-w-[80%] rounded-2xl rounded-br-none bg-brand px-4 py-2.5 text-[11px] text-white">
              Give me a word-order challenge.
            </p>
          )}

          {/* Tutor task card */}
          {shownStage >= 2 && (
            <div className="max-w-[92%] rounded-2xl rounded-bl-none border border-border bg-surface-2 px-4 py-3 transition-all duration-500">
              <p className="text-[11px] text-foreground">
                Put the words in order to make a polite request:
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {DEMO_WORDS.map((word, index) => (
                  <span
                    key={word}
                    style={{ transitionDelay: `${shownStage === 2 ? index * 90 : 0}ms` }}
                    className={`rounded-lg border border-brand/40 bg-brand-soft px-2.5 py-1 text-[11px] font-medium text-brand-ink transition-all duration-300 ${
                      shownStage >= 2 ? 'translate-y-0 opacity-100' : 'translate-y-1.5 opacity-0'
                    }`}
                  >
                    {word}
                  </span>
                ))}
              </div>
              <div
                className={`mt-3 flex items-center gap-2 rounded-xl border border-success-soft bg-success-soft px-3 py-2 transition-all duration-500 ${
                  shownStage >= 3 ? 'scale-100 opacity-100' : 'scale-95 opacity-0'
                }`}
              >
                <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
                <span className="text-[11px] font-semibold text-success">
                  Correct — and that order reads naturally too.
                </span>
              </div>
            </div>
          )}

          {shownStage < 2 && (
            <div className="flex max-w-[30%] items-center gap-1.5 rounded-2xl rounded-bl-none border border-border bg-surface-2 px-4 py-3">
              {[0, 1, 2].map((dot) => (
                <span
                  key={dot}
                  className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted"
                  style={{ animationDelay: `${dot * 150}ms` }}
                  aria-hidden="true"
                />
              ))}
            </div>
          )}
        </div>

        <div className="mt-4 border-t border-border pt-3">
          {/* Which agent is acting right now — lights up as the loop runs */}
          <div className="flex items-center justify-between gap-1" role="img" aria-label="Agent pipeline progress">
            {AGENTS.map(({ icon: Icon, label }, index) => {
              const lit = index <= activeAgent;
              const current = index === activeAgent;
              return (
                <div key={label} className="flex flex-1 items-center gap-1">
                  <span
                    className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md transition-all duration-300 ${
                      lit ? 'bg-gradient-to-br from-brand to-accent' : 'bg-surface-2'
                    } ${current ? 'shadow-[0_0_10px_1px] shadow-brand/50' : ''}`}
                  >
                    <Icon className={`h-2.5 w-2.5 ${lit ? 'text-white' : 'text-muted'}`} aria-hidden="true" />
                  </span>
                  <span
                    className={`hidden font-mono text-[8.5px] font-bold uppercase tracking-wider transition-colors duration-300 xl:inline ${
                      current ? 'text-brand-ink' : lit ? 'text-foreground' : 'text-muted'
                    }`}
                  >
                    {label}
                  </span>
                  {index < AGENTS.length - 1 && (
                    <span
                      aria-hidden="true"
                      className={`h-px flex-1 transition-colors duration-500 ${
                        index < activeAgent ? 'bg-brand/60' : 'bg-border'
                      }`}
                    />
                  )}
                </div>
              );
            })}
          </div>
          <div className="mt-3">
            <ProgressBar
              value={shownStage >= 3 ? 76 : 58}
              tone="brand"
              size="sm"
              label="Sentence structure"
              hint={shownStage >= 3 ? 'Reviewed again in 3 days' : 'Mastering this skill…'}
            />
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Content
// ---------------------------------------------------------------------------

const PIPELINE = [
  {
    step: '01',
    icon: Wand2,
    title: 'Planner',
    detail: 'Reads the request, the learner’s level and what the mastery record says about them.',
  },
  {
    step: '02',
    icon: Layers,
    title: 'Generator',
    detail: 'Writes the lesson or question set in the format that fits the activity.',
  },
  {
    step: '03',
    icon: ListChecks,
    title: 'Verifier',
    detail: 'Scores the draft, checks the answer key and rejects what does not pass.',
  },
  {
    step: '04',
    icon: Brain,
    title: 'Memory',
    detail: 'Files the attempt against its skill and schedules the next review.',
  },
];

const GENERATED_KINDS = [
  'Word-order games',
  'Cloze drills',
  'Reading passages',
  'Vocabulary sets',
  'Grammar quizzes',
  'Polite requests',
  'Phrasal verbs',
  'Used to vs would',
  'Past-simple stories',
  'Voice practice',
  'Level checks',
  'Sentence transformations',
];

function Flame() {
  return <span aria-hidden="true">🔥</span>;
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

const FEATURES = [
  {
    icon: BookOpen,
    title: 'A real curriculum, not a chat toy',
    detail:
      'Lessons, reading passages, quizzes, word-order games and cloze exercises, all generated on demand and graded on the server.',
    wide: true,
    chips: ['Word order', 'Cloze', 'Reading', 'Quiz', 'Transformations'],
  },
  {
    icon: GraduationCap,
    title: 'Learner-controlled level',
    detail:
      'Pick A1–A2, B1–B2 or C1–C2 yourself, or hand adaptation back to ASSET. The tutor’s vocabulary and sentence length follow that choice.',
  },
  {
    icon: BarChart3,
    title: 'Evidence, not vibes',
    detail:
      'Every answer updates a per-skill mastery score with a spaced-review schedule, so progress is something you can point at.',
    bars: [
      { label: 'Sentence structure', value: 76, tone: 'brand' as const },
      { label: 'Past simple', value: 41, tone: 'accent' as const },
    ],
  },
  {
    icon: Mic,
    title: 'Speak it out loud',
    detail:
      'Voice input and spoken replies run on the browser’s speech engine — answer with your voice when typing is not the point.',
    mic: true,
  },
  {
    icon: ShieldCheck,
    title: 'Export and erasure built in',
    detail:
      'Download everything stored about you, or erase the account and its data, from the settings page.',
  },
];

const FOR_TEACHERS = [
  'Prompt-to-module studio with a confidence score on every draft',
  'Classes, join codes and analytics over real attempts',
  'Assign a published module and watch completion per learner',
  'A teaching-assistant mode that plans, adapts and gives feedback',
];

const FOR_LEARNERS = [
  'A tutor that knows your level and remembers what you got wrong',
  'Word-order, cloze, reading, vocabulary and transformation exercises',
  'An agent review of your failures, with a drill queued for your weakest skill',
  'Streaks, XP and mastery bars that follow real graded answers',
];

/** Card chrome shared by the audience panels — a gradient hairline border. */
function GradientCard({ children, id }: { children: ReactNode; id?: string }) {
  return (
    <div id={id} className="scroll-mt-24 rounded-3xl bg-gradient-to-b from-brand/40 via-border to-border p-px">
      <article className="flex h-full flex-col rounded-[calc(1.5rem-1px)] border border-transparent bg-frost p-6 backdrop-blur-md transition duration-500 hover:shadow-2xl hover:shadow-brand/10 sm:p-8">
        {children}
      </article>
    </div>
  );
}

export default function Home() {
  return (
    <div className="dark min-h-screen bg-background text-foreground">
      <ScrollProgress />
      <ScrollBackdrop />
      <SectionRail />

      {/* ---------------------------------------------------------------- nav */}
      <HeaderBar />

      {/* -------------------------------------------------------------- hero */}
      <section className="relative z-10 overflow-hidden">
        <div aria-hidden="true" className="absolute inset-0">
          <ParallaxLayer speed={0.16} className="absolute -top-52 start-[6%] h-[30rem] w-[42rem]">
            <span className="block h-full w-full animate-aurora rounded-full bg-gradient-to-r from-brand/25 via-accent/10 to-brand/25 blur-[110px]" />
          </ParallaxLayer>
          <ParallaxLayer speed={0.1} className="absolute -bottom-44 end-[-8%] h-80 w-96">
            <span className="block h-full w-full animate-float rounded-full bg-accent/15 blur-[120px]" />
          </ParallaxLayer>
        </div>

        <div className="relative mx-auto grid w-full max-w-6xl items-center gap-12 px-5 py-16 sm:px-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,30rem)] lg:py-24">
          <Reveal>
            <span className="inline-flex flex-wrap items-center gap-x-2.5 gap-y-2 rounded-full border border-white/10 bg-frost py-1.5 pe-4 shadow-lg shadow-black/20 backdrop-blur-md ps-2">
              {/* live dot */}
              <span className="flex items-center gap-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted ps-1">
                <span className="relative flex h-2 w-2" aria-hidden="true">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-70" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400" />
                </span>
                Autonomous pedagogical agents
              </span>
              <span aria-hidden="true" className="h-4 w-px bg-white/15" />
              {/* the four agents breathing in sequence */}
              <span className="flex items-center gap-1.5" aria-hidden="true">
                <span className="flex items-center gap-1">
                  {[0, 1, 2, 3].map((dot) => (
                    <span
                      key={dot}
                      className="h-1.5 w-1.5 animate-pulse rounded-full bg-gradient-to-r from-brand-ink to-accent-ink"
                      style={{ animationDelay: `${dot * 340}ms` }}
                    />
                  ))}
                </span>
                <span className="font-mono text-[9px] font-black uppercase tracking-wider text-brand-ink">
                  live loop
                </span>
              </span>
            </span>

            <h1 className="text-4xl font-black leading-[1.08] tracking-tight sm:text-5xl lg:text-6xl">
              <span className="block">The tutor that</span>
              <span className="relative mt-1 inline-block animate-shimmer bg-gradient-to-r from-brand-ink via-accent-ink to-brand-ink bg-[length:200%_auto] bg-clip-text text-transparent">
                learns you back.
                <svg
                  aria-hidden="true"
                  viewBox="0 0 220 12"
                  preserveAspectRatio="none"
                  className="pointer-events-none absolute -bottom-2.5 start-0 h-3 w-full"
                >
                  <path
                    d="M3 9 C 42 3, 84 4, 126 6 S 202 9, 217 4"
                    pathLength={100}
                    fill="none"
                    stroke="url(#hero-underline)"
                    strokeLinecap="round"
                    strokeDasharray={100}
                    className="animate-draw"
                  />
                  <defs>
                    <linearGradient id="hero-underline" x1="0" x2="1">
                      <stop offset="0%" stopColor="var(--color-brand)" />
                      <stop offset="100%" stopColor="var(--color-accent)" />
                    </linearGradient>
                  </defs>
                </svg>
              </span>
            </h1>

            <p className="mt-7 max-w-xl text-sm leading-relaxed text-muted sm:text-base">
              Not a chatbot with a syllabus. Four agents run the classroom for you — they plan the
              next activity from a real mastery record, write it, check their own work against the
              server-side answer key, and remember every answer you gave. You teach by reviewing;
              your students learn by doing.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                href="/signup"
                className="group inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-brand to-accent px-5 py-3 text-sm font-semibold text-white shadow-xl shadow-brand/25 transition hover:shadow-2xl hover:shadow-brand/40"
              >
                Create a free account
                <ArrowRight
                  className="h-4 w-4 transition-transform group-hover:translate-x-1"
                  aria-hidden="true"
                />
              </Link>
              <Link
                href="/login"
                className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-frost px-5 py-3 text-sm font-semibold text-foreground backdrop-blur-md transition hover:bg-surface-2"
              >
                I already have one
              </Link>
            </div>

            <dl className="mt-10 grid max-w-lg grid-cols-3 gap-4 border-t border-border pt-6">
              {[
                { label: 'Agents in the loop', node: <CountUp to={4} /> },
                { label: 'CEFR levels served', node: 'A1 – C2' },
                { label: 'Answer key', node: 'Server-side only' },
              ].map(({ label, node }) => (
                <div key={label}>
                  <dt className="font-mono text-[10px] font-bold uppercase tracking-wider text-muted">
                    {label}
                  </dt>
                  <dd className="mt-1 text-sm font-bold tabular-nums text-foreground">{node}</dd>
                </div>
              ))}
            </dl>
          </Reveal>

          <Reveal delay={150}>
            <LiveHero />
          </Reveal>
        </div>
      </section>

      {/* ------------------------------------------------------------ ticker */}
      <section
        aria-label="What the agent can generate"
        className="relative z-10 border-y border-border bg-veil py-5"
      >
        <div className="mx-auto mb-3 w-full max-w-6xl px-5 sm:px-8">
          <p className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
            Generated on demand, graded on the server
          </p>
        </div>
        <div className="relative overflow-hidden [mask-image:linear-gradient(to_right,transparent,black_10%,black_90%,transparent)]">
          <div className="flex w-max animate-marquee">
            {[0, 1].map((copy) => (
              <div key={copy} className="flex shrink-0 items-center gap-3 pe-3" aria-hidden={copy === 1}>
                {GENERATED_KINDS.map((kind) => (
                  <span
                    key={kind}
                    className="flex items-center gap-2 whitespace-nowrap rounded-full border border-white/10 bg-frost px-4 py-2 text-xs font-semibold text-muted"
                  >
                    <Sparkles className="h-3 w-3 text-brand-ink" aria-hidden="true" />
                    {kind}
                  </span>
                ))}
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------- pipeline */}
      <section id="pipeline" className="relative z-10 overflow-hidden border-b border-border">
        <ParallaxLayer speed={0.14} className="absolute -start-40 top-1/3 h-96 w-96">
          <span className="block h-full w-full rounded-full bg-brand/10 blur-[130px]" />
        </ParallaxLayer>
        <div className="relative mx-auto w-full max-w-6xl px-5 py-16 sm:px-8">
          <Reveal>
            <p className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-brand-ink">
              The loop
            </p>
            <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-3xl">
              Four agents, one request
            </h2>
            <p className="mt-3 max-w-2xl text-sm leading-relaxed text-muted">
              Nothing here is generated and shown in the same breath. A request travels the pipeline
              below, and only a verified result reaches a learner.
            </p>
          </Reveal>

          <div className="relative mt-12">
            {/* Connector line + travelling packet (desktop only) */}
            <div aria-hidden="true" className="pointer-events-none absolute inset-x-10 top-11 hidden lg:block">
              <div className="relative h-px w-full bg-gradient-to-r from-brand/5 via-brand/40 to-accent/35">
                <span className="absolute -top-[3px] h-1.5 w-1.5 animate-packet rounded-full bg-accent shadow-[0_0_10px_2px] shadow-accent/40" />
              </div>
            </div>

            <ol className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {PIPELINE.map(({ step, icon: Icon, title, detail }, index) => (
                <li key={step} className="h-full">
                  <Reveal delay={index * 120}>
                    <div className="group relative h-full overflow-hidden rounded-2xl border border-white/10 bg-frost p-5 backdrop-blur-md transition duration-300 hover:border-brand/50 hover:shadow-xl hover:shadow-brand/10">
                      <span
                        aria-hidden="true"
                        className="pointer-events-none absolute -end-1 -top-3 select-none text-6xl font-black text-border transition duration-300 group-hover:text-brand-soft"
                      >
                        {step}
                      </span>
                      <IconTile tone="brand" className="relative transition duration-300 group-hover:scale-110">
                        <Icon className="h-5 w-5" aria-hidden="true" />
                      </IconTile>
                      <h3 className="relative mt-3 text-sm font-bold text-foreground">{title}</h3>
                      <p className="relative mt-1.5 text-[11px] leading-relaxed text-muted">{detail}</p>
                    </div>
                  </Reveal>
                </li>
              ))}
            </ol>
          </div>

          <Reveal delay={200}>
            <p className="mt-8 flex items-start gap-2 rounded-2xl border border-border bg-surface-2 p-4 text-[11px] leading-relaxed text-muted">
              <Lock className="mt-0.5 h-4 w-4 shrink-0 text-brand-ink" aria-hidden="true" />
              The agents never rewrite their own source code. Everything they learn is stored as memory
              and proposed practice — improvements to the platform itself arrive as reviewed changes.
            </p>
          </Reveal>
        </div>
      </section>

      {/* ------------------------------------------------------ capabilities */}
      <section id="capabilities" className="relative z-10 mx-auto w-full max-w-6xl px-5 py-16 sm:px-8">
        <Reveal>
          <p className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-brand-ink">
            Capabilities
          </p>
          <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-3xl">
            Built like a product, not a demo
          </h2>
        </Reveal>

        <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, detail, ...extra }) => (
            <article
              key={title}
              className={`group relative flex flex-col gap-3 overflow-hidden rounded-2xl border border-white/10 bg-frost p-5 backdrop-blur-md transition duration-300 hover:border-brand/40 hover:shadow-xl hover:shadow-brand/10 ${
                extra.wide ? 'lg:col-span-2' : ''
              }`}
            >
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-500 group-hover:opacity-100 bg-[radial-gradient(14rem_8rem_at_80%_0%,var(--color-brand-soft),transparent_70%)]"
              />
              <IconTile tone="accent" className="relative transition duration-300 group-hover:scale-110">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </IconTile>
              <h3 className="relative text-sm font-bold text-foreground">{title}</h3>
              <p className="relative text-[11px] leading-relaxed text-muted">{detail}</p>

              {extra.chips && (
                <div className="relative mt-1 flex flex-wrap gap-1.5">
                  {extra.chips.map((chip) => (
                    <span
                      key={chip}
                      className="rounded-lg border border-border bg-surface-2 px-2.5 py-1 font-mono text-[10px] font-semibold text-muted"
                    >
                      {chip}
                    </span>
                  ))}
                </div>
              )}

              {extra.bars && (
                <div className="relative mt-1 space-y-2">
                  {extra.bars.map((bar) => (
                    <ProgressBar key={bar.label} value={bar.value} tone={bar.tone} size="sm" label={bar.label} />
                  ))}
                </div>
              )}

              {extra.mic && (
                <div className="relative mt-1 flex items-center gap-3">
                  <span className="relative flex h-9 w-9 items-center justify-center rounded-full border border-success-soft bg-success-soft">
                    <span
                      aria-hidden="true"
                      className="absolute inset-0 animate-breathe rounded-full border border-success/40"
                    />
                    <Mic className="h-4 w-4 text-success" aria-hidden="true" />
                  </span>
                  <span className="rounded-xl border border-border bg-surface-2 px-3 py-1.5 text-[10px] font-mono text-muted">
                    Listening for your answer…
                  </span>
                </div>
              )}
            </article>
          ))}
        </div>
      </section>

      {/* -------------------------------------------------------- audiences */}
      <section className="relative z-10 border-y border-border bg-veil">
        <div className="mx-auto grid w-full max-w-6xl gap-6 px-5 py-16 sm:px-8 lg:grid-cols-2">
          <GradientCard id="for-teachers">
            <IconTile tone="success" size="lg">
              <Users className="h-6 w-6" aria-hidden="true" />
            </IconTile>
            <h2 className="mt-4 text-xl font-extrabold tracking-tight">For teachers</h2>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              Spend your preparation time on judgement, not on typing worksheets.
            </p>
            <ul className="mt-6 space-y-3">
              {FOR_TEACHERS.map((item) => (
                <li key={item} className="flex items-start gap-2.5 text-[11px] leading-relaxed text-muted">
                  <BadgeCheck className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
            <Link
              href="/signup"
              className="group mt-6 inline-flex items-center gap-2 text-xs font-semibold text-brand-ink"
            >
              Create a teaching account
              <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-1" aria-hidden="true" />
            </Link>
          </GradientCard>

          <GradientCard id="for-students">
            <IconTile tone="brand" size="lg">
              <GraduationCap className="h-6 w-6" aria-hidden="true" />
            </IconTile>
            <h2 className="mt-4 text-xl font-extrabold tracking-tight">For learners</h2>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              A tutor that keeps track of what you actually know, at the level you told it you are.
            </p>
            <ul className="mt-6 space-y-3">
              {FOR_LEARNERS.map((item) => (
                <li key={item} className="flex items-start gap-2.5 text-[11px] leading-relaxed text-muted">
                  <BadgeCheck className="mt-0.5 h-4 w-4 shrink-0 text-brand-ink" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
            <Link href="/signup" className="group mt-6 inline-flex items-center gap-2 text-xs font-semibold text-brand-ink">
              Start practising
              <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-1" aria-hidden="true" />
            </Link>
          </GradientCard>
        </div>
      </section>

      {/* -------------------------------------------------------------- CTA */}
      <section className="relative z-10 mx-auto w-full max-w-6xl px-5 py-16 sm:px-8">
        <div className="relative overflow-hidden rounded-3xl border border-white/10 bg-frost p-8 shadow-2xl shadow-black/30 backdrop-blur-xl sm:p-12">
          <ParallaxLayer speed={0.18} className="absolute -top-28 start-1/4 h-72 w-[34rem]">
            <span className="block h-full w-full animate-aurora rounded-full bg-gradient-to-r from-brand/25 via-accent/15 to-brand/25 blur-[100px]" />
          </ParallaxLayer>
          <span
            aria-hidden="true"
            className="absolute inset-0 bg-dots opacity-40 [mask-image:radial-gradient(32rem_22rem_at_50%_0%,black,transparent)]"
          />
          <div className="relative flex flex-col items-start gap-6 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <Badge tone="brand">
                <Workflow className="h-3 w-3" aria-hidden="true" />
                Ready in a minute
              </Badge>
              <h2 className="mt-4 max-w-xl text-2xl font-extrabold tracking-tight sm:text-3xl">
                Bring your class, or bring yourself. ASSET meets you at your level.
              </h2>
            </div>
            <div className="flex flex-wrap gap-3">
              <Link
                href="/signup"
                className="group inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-brand to-accent px-5 py-3 text-sm font-semibold text-white shadow-xl shadow-brand/25 transition hover:shadow-2xl hover:shadow-brand/40"
              >
                Get started free
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" aria-hidden="true" />
              </Link>
              <Link
                href="/login"
                className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-frost px-5 py-3 text-sm font-semibold text-foreground backdrop-blur-md transition hover:bg-surface-2"
              >
                Sign in
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* ----------------------------------------------------------- footer */}
      <footer className="relative z-10 overflow-hidden border-t border-border bg-veil">
        {/* glow hairline replacing a flat border */}
        <span
          aria-hidden="true"
          className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-brand/0 via-brand/60 to-accent/40"
        />
        {/* the ghost wordmark */}
        <p
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-[0.34em] left-1/2 -translate-x-1/2 select-none whitespace-nowrap text-[15vw] font-black leading-[0.78] tracking-tight text-[#94a3b8]/[0.07]"
        >
          ASSET&nbsp;AI
        </p>
        <div className="relative mx-auto grid w-full max-w-6xl gap-10 px-5 pb-8 pt-12 sm:px-8 lg:grid-cols-[minmax(0,18rem)_1fr]">
          <div className="max-w-sm">
            <Brand />
            <p className="mt-4 text-[11px] leading-relaxed text-muted">
              An autonomous pedagogical agent for English acquisition — planning, generating and
              verifying practice for every learner in the room.
            </p>
            <div className="mt-5 inline-flex items-center gap-2 rounded-xl border border-white/10 bg-frost px-3 py-2 text-[10px] font-semibold text-muted">
              <span className="relative flex h-1.5 w-1.5">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-70" />
                <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-400" />
              </span>
              All agents live &amp; server-graded
            </div>
          </div>

          <nav
            aria-label="Footer"
            className="grid grid-cols-2 gap-x-10 gap-y-3 text-[11px] sm:grid-cols-4"
          >
            {[
              ['Product', [['Capabilities', '#capabilities'], ['Pipeline', '#pipeline']]],
              [
                'Audience',
                [
                  ['For teachers', '#for-teachers'],
                  ['For learners', '#for-students'],
                ],
              ],
              [
                'Company',
                [
                  ['About', '/about'],
                  ['Terms', '/terms'],
                  ['Privacy', '/privacy'],
                ],
              ],
              [
                'Connect',
                [['LinkedIn', 'https://www.linkedin.com/in/abolfazl-omidiyan/']],
              ],
            ].map(([heading, links]) => (
              <div key={heading as string}>
                <p className="mb-3 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
                  {heading as string}
                </p>
                <ul className="space-y-2">
                  {(links as string[][]).map(([label, href]) => (
                    <li key={href}>
                      {href.startsWith("http") ? (
                        <a
                          href={href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 text-muted transition hover:text-foreground"
                        >
                          <LinkedInMark className="h-3 w-3" />
                          {label}
                        </a>
                      ) : (
                        <Link href={href} className="text-muted transition hover:text-foreground">
                          {label}
                        </Link>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </div>
        <div className="relative mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-3 px-5 pb-10 pt-6 text-[10px] text-muted sm:px-8">
          <p>
            © {new Date().getFullYear()} ASSET AI · Made with care by Abolfazl Omidiyan
          </p>
          <a
            href="https://www.linkedin.com/in/abolfazl-omidiyan/"
            target="_blank"
            rel="noopener noreferrer"
            className="group inline-flex items-center gap-2 rounded-xl border border-white/10 bg-frost px-4 py-2 text-xs font-semibold text-foreground backdrop-blur-md transition hover:border-brand/50 hover:shadow-lg hover:shadow-brand/10"
          >
            <LinkedInMark className="h-4 w-4 text-brand-ink" />
            Contact me on LinkedIn
            <ArrowRight
              className="h-3 w-3 text-muted transition-transform group-hover:translate-x-0.5"
              aria-hidden="true"
            />
          </a>
        </div>
      </footer>
    </div>
  );
}

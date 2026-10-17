'use client';

/**
 * Marketing landing page.
 *
 * It is intentionally dark in both themes, which is why the whole page is wrapped
 * in `.dark`: every colour still comes from the shared tokens, so the palette can
 * never drift away from the product.
 */

import Link from 'next/link';
import {
  ArrowRight,
  BadgeCheck,
  BarChart3,
  BookOpen,
  Brain,
  Globe,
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
} from 'lucide-react';

import Brand from '@/components/Brand';
import Badge from '@/components/ui/Badge';
import IconTile from '@/components/ui/IconTile';
import ProgressBar from '@/components/ui/ProgressBar';
import Ring from '@/components/ui/Ring';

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

const FEATURES = [
  {
    icon: BookOpen,
    title: 'A real curriculum, not a chat toy',
    detail:
      'Lessons, reading passages, quizzes, word-order games and cloze exercises, all generated on demand and graded on the server.',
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
  },
  {
    icon: Mic,
    title: 'Speak it out loud',
    detail:
      'Voice input and spoken replies run on the browser’s speech engine — answer with your voice when typing is not the point.',
  },
  {
    icon: Globe,
    title: 'English and Persian',
    detail:
      'Both languages are first-class, and Persian flips the entire interface to right-to-left.',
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
  'Spaced review that brings a weak skill back at the right moment',
  'Streaks, XP and mastery bars that follow real graded answers',
];

export default function Home() {
  return (
    <div className="dark min-h-screen bg-background text-foreground">
      {/* ---------------------------------------------------------------- nav */}
      <header className="sticky top-0 z-40 border-b border-border bg-glass backdrop-blur-xl">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-4 px-5 py-3 sm:px-8">
          <Brand />
          <nav aria-label="Sections" className="hidden flex-1 items-center gap-1 ps-6 md:flex">
            {[
              ['How it works', '#pipeline'],
              ['Capabilities', '#capabilities'],
              ['For teachers', '#for-teachers'],
              ['For learners', '#for-students'],
            ].map(([label, href]) => (
              <a
                key={href}
                href={href}
                className="rounded-xl px-3 py-2 text-xs font-semibold text-muted transition hover:bg-surface-2 hover:text-foreground"
              >
                {label}
              </a>
            ))}
          </nav>
          <div className="ms-auto flex items-center gap-2">
            <Link
              href="/login"
              className="rounded-xl px-3 py-2 text-xs font-semibold text-muted transition hover:text-foreground"
            >
              Sign in
            </Link>
            <Link
              href="/signup"
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-brand to-accent px-3.5 py-2 text-xs font-semibold text-white shadow-lg shadow-brand/25 transition hover:brightness-110"
            >
              Get started
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </header>

      {/* -------------------------------------------------------------- hero */}
      <section className="relative overflow-hidden">
        <span className="absolute inset-0 bg-grid opacity-60" aria-hidden="true" />
        <span className="absolute -top-40 start-1/4 h-96 w-96 rounded-full bg-brand/25 blur-[140px]" aria-hidden="true" />
        <span className="absolute -bottom-32 end-0 h-80 w-80 rounded-full bg-accent/20 blur-[130px]" aria-hidden="true" />

        <div className="relative mx-auto grid w-full max-w-6xl items-center gap-12 px-5 py-16 sm:px-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,30rem)] lg:py-24">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
              <Sparkles className="h-3 w-3 text-brand-ink" aria-hidden="true" />
              Autonomous pedagogical agents
            </span>

            <h1 className="mt-6 text-4xl font-black leading-[1.08] tracking-tight sm:text-5xl lg:text-6xl">
              English practice that
              <span className="bg-gradient-to-r from-brand-ink to-accent-ink bg-clip-text text-transparent">
                {' '}
                adapts to the learner
              </span>
              , and to the teacher.
            </h1>

            <p className="mt-6 max-w-xl text-sm leading-relaxed text-muted sm:text-base">
              ASSET pairs an autonomous tutor with a complete classroom toolkit. It plans the next
              activity from a real mastery record, generates the material, verifies its own work and
              hands the finished module to the teacher for approval.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                href="/signup"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-brand to-accent px-5 py-3 text-sm font-semibold text-white shadow-xl shadow-brand/25 transition hover:brightness-110"
              >
                Create a free account
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <Link
                href="/login"
                className="inline-flex items-center gap-2 rounded-xl border border-border bg-surface px-5 py-3 text-sm font-semibold text-foreground transition hover:bg-surface-2"
              >
                I already have one
              </Link>
            </div>

            <dl className="mt-10 grid max-w-lg grid-cols-3 gap-4 border-t border-border pt-6">
              {[
                ['Answer key', 'server-side only'],
                ['Levels', 'A1 – C2'],
                ['Languages', 'EN + فارسی'],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="font-mono text-[10px] font-bold uppercase tracking-wider text-muted">
                    {label}
                  </dt>
                  <dd className="mt-1 text-sm font-bold text-foreground">{value}</dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Product preview */}
          <div className="relative">
            <div className="rounded-3xl border border-border bg-surface p-4 shadow-2xl shadow-black/40">
              <div className="flex items-center gap-3 border-b border-border pb-3">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-brand-soft bg-brand-soft text-base">
                  🤖
                </span>
                <div>
                  <p className="text-xs font-bold text-foreground">Personalized Learning Guide</p>
                  <p className="flex items-center gap-1.5 text-[10px] font-medium text-success">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" aria-hidden="true" />
                    Active · adapting to B1–B2
                  </p>
                </div>
                <Ring value={82} size={56} stroke={5} label="Accuracy 82 percent" className="ms-auto">
                  <span className="text-[11px] font-black text-foreground">82%</span>
                </Ring>
              </div>

              <div className="space-y-3 pt-4">
                <div className="ms-auto max-w-[80%] rounded-2xl rounded-br-none bg-brand px-4 py-2.5 text-[11px] text-white">
                  Give me a word-order challenge.
                </div>

                <div className="max-w-[92%] rounded-2xl rounded-bl-none border border-border bg-surface-2 px-4 py-3">
                  <p className="text-[11px] text-foreground">
                    Put the words in order to make a polite request:
                  </p>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {['you', 'tell', 'could', 'me', 'the way'].map((word) => (
                      <span
                        key={word}
                        className="rounded-lg border border-brand/40 bg-brand-soft px-2.5 py-1 text-[11px] font-medium text-brand-ink"
                      >
                        {word}
                      </span>
                    ))}
                  </div>
                  <div className="mt-3 flex items-center gap-2 rounded-xl border border-success-soft bg-success-soft px-3 py-2">
                    <BadgeCheck className="h-4 w-4 text-success" aria-hidden="true" />
                    <span className="text-[11px] font-semibold text-success">
                      Correct — and that order reads naturally too.
                    </span>
                  </div>
                </div>
              </div>

              <div className="mt-4 border-t border-border pt-3">
                <ProgressBar
                  value={72}
                  tone="brand"
                  size="sm"
                  label="Sentence structure"
                  hint="Reviewed again in 3 days"
                />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------- pipeline */}
      <section id="pipeline" className="border-y border-border bg-surface-2">
        <div className="mx-auto w-full max-w-6xl px-5 py-16 sm:px-8">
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

          <ol className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {PIPELINE.map(({ step, icon: Icon, title, detail }) => (
              <li key={step} className="relative rounded-2xl border border-border bg-surface p-5">
                <span className="font-mono text-[10px] font-bold tracking-[0.2em] text-muted">
                  {step}
                </span>
                <IconTile tone="brand" className="mt-3">
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </IconTile>
                <h3 className="mt-3 text-sm font-bold text-foreground">{title}</h3>
                <p className="mt-1.5 text-[11px] leading-relaxed text-muted">{detail}</p>
              </li>
            ))}
          </ol>

          <p className="mt-6 flex items-start gap-2 rounded-2xl border border-border bg-surface-2 p-4 text-[11px] leading-relaxed text-muted">
            <Lock className="mt-0.5 h-4 w-4 shrink-0 text-brand-ink" aria-hidden="true" />
            The agents never rewrite their own source code. Everything they learn is stored as memory
            and proposed practice — improvements to the platform itself arrive as reviewed changes.
          </p>
        </div>
      </section>

      {/* ------------------------------------------------------ capabilities */}
      <section id="capabilities" className="mx-auto w-full max-w-6xl px-5 py-16 sm:px-8">
        <p className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-brand-ink">
          Capabilities
        </p>
        <h2 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-3xl">
          Built like a product, not a demo
        </h2>

        <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, detail }) => (
            <article
              key={title}
              className="flex flex-col gap-3 rounded-2xl border border-border bg-surface p-5 transition hover:border-brand/40 hover:shadow-lg hover:shadow-brand/5"
            >
              <IconTile tone="accent">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </IconTile>
              <h3 className="text-sm font-bold text-foreground">{title}</h3>
              <p className="text-[11px] leading-relaxed text-muted">{detail}</p>
            </article>
          ))}
        </div>
      </section>

      {/* -------------------------------------------------------- audiences */}
      <section className="border-y border-border bg-surface-2">
        <div className="mx-auto grid w-full max-w-6xl gap-6 px-5 py-16 sm:px-8 lg:grid-cols-2">
          <article id="for-teachers" className="scroll-mt-24 rounded-3xl border border-border bg-surface p-6 sm:p-8">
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
              className="mt-6 inline-flex items-center gap-2 text-xs font-semibold text-brand-ink"
            >
              Create a teaching account
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </article>

          <article id="for-students" className="scroll-mt-24 rounded-3xl border border-border bg-surface p-6 sm:p-8">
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
            <Link href="/signup" className="mt-6 inline-flex items-center gap-2 text-xs font-semibold text-brand-ink">
              Start practising
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </article>
        </div>
      </section>

      {/* -------------------------------------------------------------- CTA */}
      <section className="mx-auto w-full max-w-6xl px-5 py-16 sm:px-8">
        <div className="relative overflow-hidden rounded-3xl border border-border bg-surface p-8 sm:p-12">
          <span className="absolute inset-0 bg-dots opacity-50" aria-hidden="true" />
          <span className="absolute -end-20 -top-24 h-72 w-72 rounded-full bg-brand/25 blur-[120px]" aria-hidden="true" />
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
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-brand to-accent px-5 py-3 text-sm font-semibold text-white shadow-xl shadow-brand/25 transition hover:brightness-110"
              >
                Get started free
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <Link
                href="/login"
                className="inline-flex items-center gap-2 rounded-xl border border-border bg-surface-2 px-5 py-3 text-sm font-semibold text-foreground transition hover:bg-surface"
              >
                Sign in
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* ----------------------------------------------------------- footer */}
      <footer className="border-t border-border">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-5 py-10 sm:px-8 lg:flex-row lg:justify-between">
          <div className="max-w-sm">
            <Brand />
            <p className="mt-4 text-[11px] leading-relaxed text-muted">
              An autonomous pedagogical agent for English acquisition — planning, generating and
              verifying practice for every learner in the room.
            </p>
          </div>

          <nav aria-label="Footer" className="grid grid-cols-2 gap-x-10 gap-y-3 text-[11px] sm:grid-cols-3">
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
            ].map(([heading, links]) => (
              <div key={heading as string}>
                <p className="mb-3 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
                  {heading as string}
                </p>
                <ul className="space-y-2">
                  {(links as string[][]).map(([label, href]) => (
                    <li key={href}>
                      <Link href={href} className="text-muted transition hover:text-foreground">
                        {label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </div>
        <div className="mx-auto w-full max-w-6xl px-5 pb-10 sm:px-8">
          <p className="border-t border-border pt-5 text-[10px] text-muted">
            © {new Date().getFullYear()} ASSET AI. Built with a FastAPI agent service and a Next.js
            front end.
          </p>
        </div>
      </footer>
    </div>
  );
}

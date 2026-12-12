'use client';

/**
 * Blocking, full-screen skeleton shown while Agent Studio is generating an
 * artifact. The layout mirrors ArtifactRenderer's supported shapes so the
 * teacher sees the structure of the draft before any content exists.
 *
 * The native <dialog> is used deliberately: showModal() moves focus into the
 * overlay and makes the rest of the document inert, so the page behind cannot
 * be clicked or tabbed into while generation is running.
 */

import { memo, useLayoutEffect, useRef, type CSSProperties } from 'react';
import { Sparkles } from 'lucide-react';

import Badge from '@/components/ui/Badge';
import ProgressBar from '@/components/ui/ProgressBar';

type GenerationOverlayProps = {
  moduleType: string;
  stageText: string;
  progress: number;
};

const TYPE_LABEL: Record<string, string> = {
  quiz: 'Quiz',
  exam: 'Exam',
  flashcard: 'Flashcards',
  game: 'Game',
  mini_app: 'Mini-app',
  listening: 'Listening',
  video: 'Video',
  reading: 'Reading',
  lesson: 'Lesson',
};

const CARD =
  'rounded-2xl border border-white/50 bg-white/40 p-4 shadow-sm ring-1 ring-white/20 dark:border-white/10 dark:bg-white/5 dark:ring-white/5 sm:p-5';

const CHART_BARS = [34, 58, 46, 78, 52, 70, 40, 64];
const WAVE_BARS = [10, 18, 28, 16, 34, 22, 12, 26, 20, 30, 14, 24, 18, 32, 12, 22, 28, 16, 26, 20, 30, 14, 24, 18];

function Bone({ className = '', style }: { className?: string; style?: CSSProperties }) {
  return (
    <div
      aria-hidden="true"
      className={`skeleton-shimmer ${className}`}
      style={style}
    />
  );
}

function Line({ className = '' }: { className?: string }) {
  return <Bone className={`h-3 rounded-lg ${className}`} />;
}

function HeaderSkeleton() {
  return (
    <div className={CARD}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <Bone className="h-10 w-10 rounded-xl" />
          <div className="space-y-2">
            <Bone className="h-6 w-48 max-w-full rounded-lg sm:w-72" />
            <Line className="w-40 sm:w-56" />
          </div>
        </div>
        <div className="flex gap-2">
          <Bone className="h-6 w-16 rounded-full" />
          <Bone className="h-6 w-20 rounded-full" />
        </div>
      </div>
      <div className="mt-6 space-y-2">
        <div className="flex justify-between">
          <Line className="w-28" />
          <Line className="w-10" />
        </div>
        <Bone className="h-2.5 w-full rounded-full" />
      </div>
      <div className="mt-5 space-y-2">
        <Line className="w-full" />
        <Line className="w-11/12" />
        <Line className="w-2/3" />
      </div>
    </div>
  );
}

function FooterSkeleton() {
  return (
    <div className={`${CARD} flex flex-wrap items-center gap-3`}>
      <Bone className="h-10 w-32 rounded-xl" />
      <div className="min-w-24 flex-1 space-y-2">
        <Line className="w-full max-w-64" />
        <Line className="w-1/2 max-w-40" />
      </div>
    </div>
  );
}

function QuestionCardSkeleton({ options = 4 }: { options?: number }) {
  return (
    <div className={CARD}>
      <div className="flex items-center gap-2">
        <Bone className="h-5 w-8 rounded-md" />
        <Line className="w-2/3" />
      </div>
      <div className={`mt-4 grid gap-2 ${options > 2 ? 'sm:grid-cols-2' : ''}`}>
        {Array.from({ length: options }).map((_, index) => (
          <Bone key={index} className="h-9 w-full rounded-xl" />
        ))}
      </div>
      <div className="mt-4 flex gap-2">
        <Bone className="h-3 w-20 rounded-lg" />
        <Bone className="h-3 w-14 rounded-lg" />
      </div>
    </div>
  );
}

function QuizSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      {Array.from({ length: 3 }).map((_, index) => (
        <QuestionCardSkeleton key={index} />
      ))}
      <FooterSkeleton />
    </div>
  );
}

function ExamSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      {Array.from({ length: 2 }).map((_, section) => (
        <div key={section} className={CARD}>
          <div className="flex items-center gap-2">
            <Bone className="h-5 w-8 rounded-md" />
            <Bone className="h-4 w-40 rounded-lg" />
          </div>
          <div className="mt-4 space-y-3">
            {Array.from({ length: 3 }).map((_, question) => (
              <div
                key={question}
                className="rounded-xl border border-white/40 bg-white/20 p-3 dark:border-white/10 dark:bg-white/5"
              >
                <Line className="w-3/4" />
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {Array.from({ length: 4 }).map((_, option) => (
                    <Bone key={option} className="h-8 w-full rounded-lg" />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
      <FooterSkeleton />
    </div>
  );
}

function FlashcardSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      <div className="grid gap-3 sm:grid-cols-2">
        {Array.from({ length: 6 }).map((_, index) => (
          <div key={index} className={CARD}>
            <Bone className="h-3 w-10 rounded-lg" />
            <Bone className="mt-3 h-5 w-3/4 rounded-lg" />
            <Bone className="mt-3 h-px w-full rounded-none" />
            <Line className="mt-3 w-full" />
            <Line className="mt-2 w-5/6" />
          </div>
        ))}
      </div>
      <FooterSkeleton />
    </div>
  );
}

function GameSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      <div className={CARD}>
        <div className="flex items-center justify-between gap-3">
          <Line className="w-24" />
          <Bone className="h-5 w-16 rounded-full" />
        </div>
        <div className="mt-4 space-y-2">
          <Line className="w-full" />
          <Line className="w-4/5" />
        </div>
        <Bone className="mt-4 h-10 w-full rounded-xl" />
        <div className="mt-3 flex gap-2">
          <Bone className="h-9 w-24 rounded-xl" />
          <Bone className="h-9 w-9 rounded-xl" />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {Array.from({ length: 4 }).map((_, index) => (
          <Bone key={index} className="h-16 w-full rounded-2xl" />
        ))}
      </div>
      <FooterSkeleton />
    </div>
  );
}

function MiniAppSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      <div className={CARD}>
        <Line className="w-28" />
        <div className="mt-3 space-y-2">
          <Line className="w-full" />
          <Line className="w-11/12" />
        </div>
        <div className="mt-5 flex h-32 items-end gap-2 rounded-xl border border-white/40 bg-white/20 p-4 dark:border-white/10 dark:bg-white/5">
          {CHART_BARS.map((height, index) => (
            <Bone
              key={index}
              className="w-full rounded-t-md"
              style={{ height: `${height}%` }}
            />
          ))}
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {Array.from({ length: 2 }).map((_, column) => (
          <div key={column} className={CARD}>
            <Line className="w-24" />
            <div className="mt-3 space-y-2">
              {Array.from({ length: 5 }).map((_, index) => (
                <Line key={index} className={index === 4 ? 'w-2/3' : 'w-full'} />
              ))}
            </div>
          </div>
        ))}
      </div>
      <FooterSkeleton />
    </div>
  );
}

function ListeningSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      <div className={`${CARD} flex items-center gap-4 overflow-hidden`}>
        <Bone className="h-12 w-12 shrink-0 rounded-full" />
        <div className="flex flex-1 items-center gap-0.5 sm:gap-1.5">
          {WAVE_BARS.map((height, index) => (
            <Bone
              key={index}
              className="w-0.5 rounded-full sm:w-1"
              style={{ height: `${height}px` }}
            />
          ))}
        </div>
        <Bone className="h-4 w-10 shrink-0 rounded-lg" />
      </div>
      {Array.from({ length: 3 }).map((_, index) => (
        <QuestionCardSkeleton key={index} />
      ))}
      <FooterSkeleton />
    </div>
  );
}

function VideoSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      <div className="relative aspect-video overflow-hidden rounded-2xl border border-white/50 bg-white/30 ring-1 ring-white/20 dark:border-white/10 dark:bg-white/5 dark:ring-white/5">
        <div className="absolute inset-0 flex items-center justify-center">
          <Bone className="h-14 w-14 rounded-full" />
        </div>
        <div className="absolute inset-x-0 bottom-0 p-3">
          <Bone className="h-2.5 w-full rounded-full" />
        </div>
      </div>
      {Array.from({ length: 3 }).map((_, index) => (
        <QuestionCardSkeleton key={index} />
      ))}
      <FooterSkeleton />
    </div>
  );
}

function ReadingSkeleton() {
  return (
    <div className="space-y-4">
      <HeaderSkeleton />
      <div className={CARD}>
        {Array.from({ length: 3 }).map((_, section) => (
          <div key={section} className={section === 0 ? '' : 'mt-6'}>
            <Bone className="h-4 w-40 rounded-lg" />
            <div className="mt-3 space-y-2">
              {Array.from({ length: 4 }).map((_, line) => (
                <Line key={line} className={line === 3 ? 'w-2/3' : 'w-full'} />
              ))}
            </div>
          </div>
        ))}
      </div>
      {Array.from({ length: 2 }).map((_, index) => (
        <QuestionCardSkeleton key={index} />
      ))}
      <FooterSkeleton />
    </div>
  );
}

/**
 * Static skeleton tree. Memoised so the 2-second stage/progress updates in the
 * overlay do not re-render the entire placeholder layout.
 */
const ArtifactSkeleton = memo(function ArtifactSkeleton({ moduleType }: { moduleType: string }) {
  switch (moduleType) {
    case 'quiz':
      return <QuizSkeleton />;
    case 'exam':
      return <ExamSkeleton />;
    case 'flashcard':
      return <FlashcardSkeleton />;
    case 'game':
      return <GameSkeleton />;
    case 'mini_app':
      return <MiniAppSkeleton />;
    case 'listening':
      return <ListeningSkeleton />;
    case 'video':
      return <VideoSkeleton />;
    case 'reading':
    case 'lesson':
      return <ReadingSkeleton />;
    default:
      return <ReadingSkeleton />;
  }
});

export function GenerationOverlay({ moduleType, stageText, progress }: GenerationOverlayProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  // showModal() puts the dialog in the top layer, traps focus inside it, and
  // makes every other element inert. Guarded for StrictMode's double effect.
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (!dialog.open && typeof dialog.showModal === 'function') {
      dialog.showModal();
      dialog.focus();
    }
    return () => {
      if (dialog.open) dialog.close();
    };
  }, []);

  // A modal dialog blocks interaction but does not lock background scrolling.
  // Reserve the scrollbar's width while locked so the page behind the glass
  // does not shift sideways when the scrollbar disappears.
  useLayoutEffect(() => {
    const body = document.body;
    const previousOverflow = body.style.overflow;
    const previousPaddingRight = body.style.paddingRight;
    const scrollbarWidth = window.innerWidth - document.documentElement.clientWidth;

    body.style.overflow = 'hidden';
    if (scrollbarWidth > 0) {
      const currentPaddingRight =
        Number.parseFloat(window.getComputedStyle(body).paddingRight) || 0;
      body.style.paddingRight = `${currentPaddingRight + scrollbarWidth}px`;
    }

    return () => {
      body.style.overflow = previousOverflow;
      body.style.paddingRight = previousPaddingRight;
    };
  }, []);

  const format = TYPE_LABEL[moduleType] ?? 'Activity';

  return (
    <dialog
      ref={dialogRef}
      tabIndex={-1}
      aria-labelledby="generation-overlay-title"
      aria-describedby="generation-overlay-stage"
      aria-modal="true"
      aria-busy="true"
      onCancel={(event) => event.preventDefault()}
      className="generation-overlay m-0 max-h-none w-full max-w-none overflow-hidden border-0 bg-transparent p-0 text-foreground"
    >
      <div className="relative flex min-h-full flex-col overflow-hidden bg-frost bg-gradient-to-br from-sky-400/10 via-indigo-500/10 to-fuchsia-500/10 shadow-[inset_0_1px_0_rgba(255,255,255,0.25)] backdrop-blur-xl">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(99,102,241,0.16),transparent_62%)]"
        />

        <div className="relative mx-auto flex min-h-0 w-full max-w-6xl flex-1 flex-col px-4 py-5 sm:px-8 sm:py-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-indigo-500/25 bg-indigo-500/10 text-indigo-600 dark:text-indigo-300">
                <Sparkles className="h-5 w-5" aria-hidden="true" />
              </span>
              <div>
                <h2 id="generation-overlay-title" className="text-sm font-extrabold text-foreground sm:text-base">
                  Building your activity
                </h2>
                <p
                  id="generation-overlay-stage"
                  role="status"
                  aria-live="polite"
                  className="mt-0.5 text-[11px] text-muted"
                >
                  {stageText || 'Drafting the body, then writing and checking the questions…'}
                </p>
              </div>
            </div>
            <Badge tone="brand">{format}</Badge>
          </div>

          <div className="mt-4">
            <ProgressBar
              value={progress}
              tone="brand"
              label="Pipeline"
              hint="Planner → Generator → Verifier"
            />
          </div>

          <div aria-hidden="true" className="mt-6 min-h-0 flex-1 overflow-y-auto overscroll-contain pb-6">
            <ArtifactSkeleton moduleType={moduleType} />
          </div>

          <p className="pb-1 text-center text-[10px] text-muted">
            Keep this tab open while the agent drafts your activity.
          </p>
        </div>
      </div>
    </dialog>
  );
}

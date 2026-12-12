"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

import type { GameAccessibility, GameMedia } from "./types";

export function GameShell({
  title,
  instructions,
  level,
  current,
  total,
  completed,
  score,
  feedback,
  error,
  checking,
  done,
  onRestart,
  children,
  footer,
  media,
  accessibility,
}: {
  title: string;
  instructions?: string;
  level?: string | null;
  current: number;
  total: number;
  completed: number;
  score: number;
  feedback: string;
  error: string;
  checking: boolean;
  done: boolean;
  onRestart: () => void;
  children: ReactNode;
  footer?: ReactNode;
  media?: GameMedia;
  accessibility?: GameAccessibility;
}) {
  const [failedImage, setFailedImage] = useState<string | null>(null);
  const [failedAudio, setFailedAudio] = useState<string | null>(null);
  const imageFailed = Boolean(media?.image_url && media.image_url === failedImage);
  const audioFailed = Boolean(media?.audio_url && media.audio_url === failedAudio);
  const feedbackRef = useRef<HTMLDivElement>(null);
  const roundRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (feedback) feedbackRef.current?.focus();
  }, [feedback]);

  useEffect(() => {
    if (current > 1) roundRef.current?.focus();
  }, [current]);

  if (done) {
    return (
      <div
        className="space-y-2 rounded-xl border border-border bg-surface-2 p-4 text-center"
        role="status"
        aria-live="polite"
      >
        <div className="text-sm font-bold">Finished! Score {score}/{total}</div>
        <button
          type="button"
          onClick={onRestart}
          className="rounded-lg border border-border px-3 py-1 text-xs"
        >
          Restart
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div>
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs font-bold">{title}</div>
          {level && <div className="text-[10px] text-muted">{level}</div>}
        </div>
        {instructions && <div className="mt-1 text-xs text-muted">{instructions}</div>}
        {accessibility?.instructions && (
          <div className="mt-1 text-[10px] text-muted">{accessibility.instructions}</div>
        )}
        {accessibility?.keyboard_hint && (
          <div className="mt-1 text-[10px] text-muted">{accessibility.keyboard_hint}</div>
        )}
      </div>

      {media?.audio_url && (
        <div className="space-y-1">
          {!media.audio_transcript ? (
            <div className="text-xs text-red-500" role="alert">
              Audio unavailable: missing transcript.
            </div>
          ) : (
            <>
              {audioFailed ? (
                <div className="text-xs text-muted" role="status">
                  Audio unavailable. Read the transcript below.
                </div>
              ) : (
                <audio
                  controls
                  preload="metadata"
                  src={media.audio_url}
                  onError={() => setFailedAudio(media.audio_url ?? null)}
                  aria-label="Game audio"
                  className="w-full"
                >
                  Your browser does not support audio playback.
                </audio>
              )}
              <details className="rounded-lg border border-border bg-surface-2 p-2 text-xs">
                <summary className="cursor-pointer font-semibold">
                  Audio transcript
                </summary>
                <p className="mt-1 whitespace-pre-wrap text-muted">
                  {media.audio_transcript}
                </p>
              </details>
            </>
          )}
        </div>
      )}
      {media?.image_url &&
        (!media.image_alt ? (
          <div className="text-xs text-red-500" role="alert">
            Image unavailable: missing description.
          </div>
        ) : imageFailed ? (
          <div
            role="img"
            aria-label={media.image_alt}
            className="rounded-xl border border-border bg-surface-2 p-4 text-xs text-muted"
          >
            Image unavailable.
          </div>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={media.image_url}
            alt={media.image_alt}
            onError={() => setFailedImage(media.image_url ?? null)}
            className="max-h-72 w-full rounded-xl border border-border object-contain"
          />
        ))}

      <div
        className="h-1.5 overflow-hidden rounded-full bg-surface-2"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={completed}
        aria-valuetext={`${completed} of ${total} rounds completed`}
        aria-label="Game progress"
      >
        <div
          className="h-full rounded-full bg-brand transition-all motion-reduce:transition-none"
          style={{ width: `${total ? (completed / total) * 100 : 0}%` }}
        />
      </div>

      <div
        ref={roundRef}
        tabIndex={-1}
        aria-label={`Round ${current} of ${total}`}
        className="rounded-xl border border-border bg-surface-2 p-4 focus:outline-none"
      >
        {children}
        {checking && (
          <div className="mt-2 text-xs text-muted" role="status">
            Checking…
          </div>
        )}
        {feedback && (
          <div
            ref={feedbackRef}
            tabIndex={-1}
            className="mt-2 text-xs focus:outline-none"
            role="status"
            aria-live="polite"
          >
            {feedback}
          </div>
        )}
        {error && (
          <div className="mt-2 text-xs text-red-500" role="alert">
            {error}
          </div>
        )}
        {footer}
      </div>

      <div className="text-xs text-muted">
        Round {current}/{total} · Score {score}
      </div>
    </div>
  );
}

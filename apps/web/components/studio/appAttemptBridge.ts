"use client";

/**
 * Trusted-parent bridge for built-app graded submission (T2-B3/T2-C/M3).
 *
 * The sandboxed iframe may only *request* submission via postMessage. This
 * parent hook validates the source window, the opaque origin, and a bounded
 * payload schema, mints the scoped attempt capability itself (generated code
 * never sees it), submits answers with the signed-in learner's own session,
 * and relays only the server-graded result back. Used by the Studio preview
 * panel and by the public learner page — one bridge, no duplicated grading
 * logic.
 *
 * The iframe is sandboxed with `allow-scripts` only (no
 * `allow-same-origin`), so its messages must have origin "null". Anything with
 * a real origin (a navigated iframe, an extension page, another window) is
 * rejected before touching any API.
 */
import { useEffect, type RefObject } from "react";

import type { GameAnswer } from "@/components/games/types";
import { api, ApiError } from "@/lib/api";
import { isAuthenticated } from "@/lib/auth";

/** Serialized value of an opaque (sandboxed) document origin. */
export const PREVIEW_MESSAGE_ORIGIN = "null";
/** Hard cap on a single submission message before schema validation. */
export const MAX_BRIDGE_MESSAGE_BYTES = 64 * 1024;
export const MAX_BRIDGE_ANSWERS = 100;
const MAX_IDEMPOTENCY_KEY_LENGTH = 128;
const MIN_IDEMPOTENCY_KEY_LENGTH = 8;
const MAX_ANSWER_TEXT_LENGTH = 1000;

export interface ValidatedAttemptMessage {
  idempotency_key: string;
  answers: Array<{ round_index: number; answer: GameAnswer }>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function serializedByteLength(value: unknown): number | null {
  try {
    const serialized = JSON.stringify(value);
    if (typeof serialized !== "string") return null;
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(serialized).length;
    }
    return serialized.length;
  } catch {
    return null;
  }
}

function isValidAnswer(value: unknown): value is GameAnswer {
  if (typeof value === "string") {
    return value.length >= 1 && value.length <= MAX_ANSWER_TEXT_LENGTH;
  }
  if (Array.isArray(value)) {
    return (
      value.length <= MAX_BRIDGE_ANSWERS &&
      value.every(
        (item) =>
          typeof item === "string" &&
          item.length >= 1 &&
          item.length <= MAX_ANSWER_TEXT_LENGTH,
      )
    );
  }
  if (isRecord(value)) {
    const entries = Object.entries(value);
    return (
      entries.length <= MAX_BRIDGE_ANSWERS &&
      entries.every(([, item]) => typeof item === "string" && item.length <= MAX_ANSWER_TEXT_LENGTH)
    );
  }
  return false;
}

/**
 * Validate a message that already matched the expected source window and
 * opaque origin. Extra top-level fields (e.g. spoofed project/share IDs) are
 * ignored; only the sanitized fields below are ever forwarded to the API.
 */
export function parseAttemptMessage(data: unknown): ValidatedAttemptMessage | null {
  if (!isRecord(data) || data.type !== "asset-app-submit") return null;
  const bytes = serializedByteLength(data);
  if (bytes === null || bytes > MAX_BRIDGE_MESSAGE_BYTES) return null;

  const key = data.idempotency_key;
  if (
    typeof key !== "string" ||
    key.length < MIN_IDEMPOTENCY_KEY_LENGTH ||
    key.length > MAX_IDEMPOTENCY_KEY_LENGTH ||
    /[\u0000-\u001f\u007f]/.test(key)
  ) {
    return null;
  }

  const answers = data.answers;
  if (!Array.isArray(answers) || answers.length === 0 || answers.length > MAX_BRIDGE_ANSWERS) {
    return null;
  }

  const sanitized: Array<{ round_index: number; answer: GameAnswer }> = [];
  for (const entry of answers) {
    if (!isRecord(entry)) return null;
    const keys = Object.keys(entry);
    if (keys.length !== 2 || !keys.includes("round_index") || !keys.includes("answer")) {
      return null;
    }
    const roundIndex = entry.round_index;
    if (
      typeof roundIndex !== "number" ||
      !Number.isInteger(roundIndex) ||
      roundIndex < 0 ||
      roundIndex > 10000
    ) {
      return null;
    }
    if (!isValidAnswer(entry.answer)) return null;
    sanitized.push({ round_index: roundIndex, answer: entry.answer });
  }

  return { idempotency_key: key, answers: sanitized };
}

export function useAppAttemptBridge(opts: {
  iframeRef: RefObject<HTMLIFrameElement | null>;
  enabled: boolean;
  projectId: number | null;
  shareToken: string | null;
  published: boolean;
}) {
  const { iframeRef, enabled, projectId, shareToken, published } = opts;

  useEffect(() => {
    if (!enabled) return;
    const handler = async (event: MessageEvent) => {
      const frame = iframeRef.current;
      const sourceWindow = frame?.contentWindow;
      if (!sourceWindow || event.source !== sourceWindow) return;
      if (event.origin !== PREVIEW_MESSAGE_ORIGIN) return;
      const data = event.data;
      if (!isRecord(data) || data.type !== "asset-app-submit") return;

      const reply = (payload: Record<string, unknown>) => {
        if (iframeRef.current?.contentWindow !== sourceWindow) return;
        // The sandboxed document has an opaque origin ("null"), which cannot
        // be named as a postMessage targetOrigin. Source + origin were already
        // verified above, and messages with real origins never reach here.
        sourceWindow.postMessage({ type: "asset-app-result", ...payload }, "*");
      };

      const parsed = parseAttemptMessage(data);
      if (!parsed) {
        reply({ ok: false, error: "invalid_payload" });
        return;
      }
      const { idempotency_key: key, answers } = parsed;
      if (!isAuthenticated()) {
        reply({ ok: false, error: "unauthenticated" });
        return;
      }
      if (!published || !shareToken || !projectId) {
        reply({ ok: false, error: "not_published" });
        return;
      }
      try {
        let capability = (await api.studio.attemptToken(projectId)).attempt_token;
        try {
          const result = await api.studio.submitGradedAttempt(shareToken, capability, {
            idempotency_key: key,
            answers,
          });
          reply({ ok: true, result });
        } catch (err) {
          if (err instanceof ApiError && err.status === 403) {
            capability = (await api.studio.attemptToken(projectId)).attempt_token;
            const result = await api.studio.submitGradedAttempt(shareToken, capability, {
              idempotency_key: key,
              answers,
            });
            reply({ ok: true, result });
          } else {
            throw err;
          }
        }
      } catch {
        reply({ ok: false, error: "submission_failed" });
      }
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [enabled, iframeRef, projectId, shareToken, published]);
}

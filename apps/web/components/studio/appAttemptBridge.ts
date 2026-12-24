"use client";

/**
 * Trusted-parent bridge for built-app graded submission (T2-B3/T2-C).
 *
 * The sandboxed iframe may only *request* submission via postMessage. This
 * parent hook validates the source window + payload shape, mints the scoped
 * attempt capability itself (generated code never sees it), submits answers
 * with the signed-in learner's own session, and relays only the
 * server-graded result back. Used by the Studio preview panel and by the
 * public learner page — one bridge, no duplicated grading logic.
 */
import { useEffect, type RefObject } from "react";

import { api, ApiError } from "@/lib/api";
import { isAuthenticated } from "@/lib/auth";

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
      if (!frame?.contentWindow || event.source !== frame.contentWindow) return;
      const data = event.data as {
        type?: unknown;
        answers?: unknown;
        idempotency_key?: unknown;
      } | null;
      if (!data || data.type !== "asset-app-submit") return;
      const reply = (payload: Record<string, unknown>) =>
        frame.contentWindow?.postMessage({ type: "asset-app-result", ...payload }, "*");
      const answers = data.answers;
      const key = typeof data.idempotency_key === "string" ? data.idempotency_key : "";
      if (!Array.isArray(answers) || answers.length === 0 || answers.length > 100 || key.length < 8) {
        reply({ ok: false, error: "invalid_payload" });
        return;
      }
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
            answers: answers as Array<{ round_index: number; answer: unknown }>,
          });
          reply({ ok: true, result });
        } catch (err) {
          if (err instanceof ApiError && err.status === 403) {
            capability = (await api.studio.attemptToken(projectId)).attempt_token;
            const result = await api.studio.submitGradedAttempt(shareToken, capability, {
              idempotency_key: key,
              answers: answers as Array<{ round_index: number; answer: unknown }>,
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

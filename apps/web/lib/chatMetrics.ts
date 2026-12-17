/**
 * Browser-visible chat latency metrics (AI Companion).
 *
 * Records five monotonic marks per request, keyed by a request id that is also
 * sent as `X-Request-ID` so frontend timings correlate with the backend
 * `chat_turn` timing log:
 *
 *   request_started → first_sse_event → first_assistant_content
 *   → first_visible_token → response_completed
 *
 * Marks are idempotent (reconnects cannot duplicate them), keyed per request
 * (a superseded request can never write into another one's sample), and hold
 * no message content or personal data. Samples live in a bounded in-memory
 * ring buffer; nothing is sent to a server.
 */

export type ChatMetricEvent =
  | "request_started"
  | "first_sse_event"
  | "first_assistant_content"
  | "first_visible_token"
  | "response_completed";

export type ChatMetricSample = {
  requestId: string;
  marks: Partial<Record<ChatMetricEvent, number>>;
};

const MAX_SAMPLES = 50;
const samples: ChatMetricSample[] = [];
let activeRequestId: string | null = null;

function now(): number {
  return typeof performance !== "undefined" ? performance.now() : Date.now();
}

function newRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function beginChatRequest(): string {
  const requestId = newRequestId();
  samples.push({ requestId, marks: { request_started: now() } });
  if (samples.length > MAX_SAMPLES) samples.shift();
  activeRequestId = requestId;
  return requestId;
}

/** Record one event. The first mark wins; later calls are ignored. */
export function markChatEvent(requestId: string, event: ChatMetricEvent): void {
  const sample = samples.find((row) => row.requestId === requestId);
  if (!sample || sample.marks[event] !== undefined) return;
  sample.marks[event] = now();
}

export function activeChatRequestId(): string | null {
  return activeRequestId;
}

export function percentile(values: number[], pct: number): number {
  if (values.length === 0) return Number.NaN;
  const ordered = [...values].sort((a, b) => a - b);
  const index = Math.min(
    ordered.length - 1,
    Math.max(0, Math.round((pct / 100) * (ordered.length - 1))),
  );
  return ordered[index];
}

/**
 * Durations in milliseconds from `request_started` for every event that has
 * at least one sample, with p50/p95 when samples exist.
 */
export function chatMetricsSummary(): {
  samples: number;
  p50: Partial<Record<ChatMetricEvent, number>>;
  p95: Partial<Record<ChatMetricEvent, number>>;
} {
  const events: ChatMetricEvent[] = [
    "first_sse_event",
    "first_assistant_content",
    "first_visible_token",
    "response_completed",
  ];
  const p50: Partial<Record<ChatMetricEvent, number>> = {};
  const p95: Partial<Record<ChatMetricEvent, number>> = {};
  for (const event of events) {
    const durations = samples
      .filter((row) => row.marks.request_started !== undefined && row.marks[event] !== undefined)
      .map((row) => (row.marks[event] as number) - (row.marks.request_started as number));
    if (durations.length > 0) {
      p50[event] = percentile(durations, 50);
      p95[event] = percentile(durations, 95);
    }
  }
  return { samples: samples.length, p50, p95 };
}

/** Test hook: clear the ring buffer. */
export function resetChatMetrics(): void {
  samples.length = 0;
  activeRequestId = null;
}

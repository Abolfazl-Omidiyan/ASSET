import { beforeEach, describe, expect, it } from "vitest";

import {
  beginChatRequest,
  chatMetricsSummary,
  markChatEvent,
  percentile,
  resetChatMetrics,
} from "../chatMetrics";

describe("chatMetrics", () => {
  beforeEach(() => resetChatMetrics());

  it("records marks relative to request start and computes p50/p95", () => {
    for (let i = 0; i < 3; i += 1) {
      const id = beginChatRequest();
      markChatEvent(id, "first_sse_event");
      markChatEvent(id, "first_assistant_content");
      markChatEvent(id, "response_completed");
    }
    const summary = chatMetricsSummary();
    expect(summary.samples).toBe(3);
    expect(summary.p50.first_sse_event).toBeGreaterThanOrEqual(0);
    expect(summary.p95.response_completed).toBeGreaterThanOrEqual(
      summary.p50.first_sse_event as number,
    );
    expect(summary.p50.first_visible_token).toBeUndefined();
  });

  it("keeps the first mark and ignores duplicates (reconnect-safe)", () => {
    const id = beginChatRequest();
    markChatEvent(id, "first_sse_event");
    const first = chatMetricsSummary().p50.first_sse_event;
    markChatEvent(id, "first_sse_event");
    markChatEvent(id, "first_sse_event");
    expect(chatMetricsSummary().p50.first_sse_event).toBe(first);
  });

  it("never lets an unknown or superseded request id update a sample", () => {
    const id = beginChatRequest();
    markChatEvent("not-a-real-request", "first_sse_event");
    const summary = chatMetricsSummary();
    expect(summary.samples).toBe(1);
    expect(summary.p50.first_sse_event).toBeUndefined();
    markChatEvent(id, "first_sse_event");
    expect(chatMetricsSummary().p50.first_sse_event).toBeDefined();
  });

  it("bounds the ring buffer", () => {
    for (let i = 0; i < 80; i += 1) beginChatRequest();
    expect(chatMetricsSummary().samples).toBe(50);
  });

  it("percentile handles empty and small samples", () => {
    expect(Number.isNaN(percentile([], 50))).toBe(true);
    expect(percentile([10], 95)).toBe(10);
    const values = [1, 2, 3, 4];
    expect(percentile(values, 50)).toBeLessThanOrEqual(percentile(values, 95));
  });
});

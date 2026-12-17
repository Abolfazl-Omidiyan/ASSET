import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api";

function sseResponse(frames: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const frame of frames) controller.enqueue(encoder.encode(frame));
      controller.close();
    },
  });
  return new Response(body, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

describe("streamRequest", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("ignores SSE comment heartbeats and still delivers real events", async () => {
    // The backend interleaves ': ping' comment frames while a durable Studio
    // job's worker is silent. They carry no data and must neither terminate
    // the stream nor surface as errors; each frame still resets the client
    // watchdog's last-bytes timestamp because it arrives as a stream read.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        sseResponse([
          ": ping\n\n",
          ": ping\n\n",
          'event: status\ndata: {"text":"working"}\n\n',
          "event: done\ndata: {}\n\n",
        ]),
      ),
    );
    const onStatus = vi.fn();
    const onDone = vi.fn();
    const onError = vi.fn();

    await api.studio.streamJob("sj_stream_test", { onStatus, onDone, onError });

    expect(onStatus).toHaveBeenCalledWith("working", expect.anything());
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(onError).not.toHaveBeenCalled();
  });

  it("treats a stream cut off before a terminator as an error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(sseResponse([": ping\n\n"])),
    );
    const onDone = vi.fn();
    const onError = vi.fn();

    await api.studio.streamJob("sj_cut", { onDone, onError });

    expect(onDone).not.toHaveBeenCalled();
    expect(onError).toHaveBeenCalledTimes(1);
  });
});

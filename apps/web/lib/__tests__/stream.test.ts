import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api";

function sseResponse(frames: string[], headers: Record<string, string> = {}): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const frame of frames) controller.enqueue(encoder.encode(frame));
      controller.close();
    },
  });
  return new Response(body, {
    status: 200,
    headers: { "Content-Type": "text/event-stream", ...headers },
  });
}

function jsonResponse(data: unknown): Response {
  return new Response(JSON.stringify(data), {
    status: 200,
    headers: { "Content-Type": "application/json" },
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

  it("resumes the same durable job instead of reporting a cut-off reply", async () => {
    // A proxy or deadline ends the project stream after the first events. The
    // browser must resume that job (replaying only what it missed) rather than
    // tell the user the reply was cut off — and must not POST the project
    // stream again, which would create a duplicate job for the same message.
    const jobId = "sj_resume_1";
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        sseResponse(
          [
            'id: sj_resume_1:1\nevent: status\ndata: {"text":"working","job_id":"' + jobId + '"}\n\n',
            'id: sj_resume_1:2\nevent: delta\ndata: {"text":"half a reply"}\n\n',
            'id: sj_resume_1:2\nevent: stream_reconnect\ndata: {"job_id":"' + jobId + '","after":2}\n\n',
          ],
          { "X-Studio-Job-ID": jobId },
        ),
      )
      .mockResolvedValueOnce(
        sseResponse([
          'event: delta\ndata: {"text":" and the rest"}\n\n',
          "event: done\ndata: {}\n\n",
        ]),
      );
    vi.stubGlobal("fetch", fetchMock);

    const onStatus = vi.fn();
    const onDelta = vi.fn();
    const onDone = vi.fn();
    const onError = vi.fn();

    await api.studio.streamMessage(
      7,
      "hello",
      { onStatus, onDelta, onDone, onError },
      "idem-12345678",
    );

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [resumeUrl, resumeInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(String(resumeUrl)).toContain(`/studio/jobs/${jobId}/stream`);
    expect(String(resumeUrl)).not.toContain("/projects/7/stream");
    const resumeHeaders = (resumeInit.headers ?? {}) as Record<string, string>;
    expect(resumeHeaders["Last-Event-ID"]).toBeTruthy();
    expect(onDelta).toHaveBeenCalledTimes(2);
    expect(onDelta.mock.calls.map((call) => call[0])).toEqual([
      "half a reply",
      " and the rest",
    ]);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(onError).not.toHaveBeenCalled();
  });

  it("reports the job's durable failure instead of a generic cut-off", async () => {
    // When the connection itself is gone, the client still has the job id: it
    // replays the missed events and then surfaces the job's own error, so a
    // provider failure is never hidden behind "stream cut off".
    const jobId = "sj_fail_1";
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        sseResponse(
          ['event: status\ndata: {"text":"working","job_id":"' + jobId + '"}\n\n'],
          { "X-Studio-Job-ID": jobId },
        ),
      )
      .mockRejectedValueOnce(new TypeError("network down"))
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(
        jsonResponse({
          id: jobId,
          status: "failed",
          error_code: "provider_capacity",
          error_message:
            "The AI provider is at capacity right now. Please retry in a moment.",
        }),
      );
    vi.stubGlobal("fetch", fetchMock);

    const onStatus = vi.fn();
    const onDone = vi.fn();
    const onError = vi.fn();

    await api.studio.streamMessage(
      8,
      "hello",
      { onStatus, onDone, onError },
      "idem-87654321",
    );

    expect(onError).toHaveBeenCalledTimes(1);
    expect(onError).toHaveBeenCalledWith(
      "The AI provider is at capacity right now. Please retry in a moment.",
      "provider_capacity",
    );
    expect(onDone).not.toHaveBeenCalled();
  });

  it("replays only events after Last-Event-ID so nothing is duplicated", async () => {
    const jobId = "sj_replay_1";
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        sseResponse(
          [
            'id: sj_replay_1:1\nevent: status\ndata: {"text":"working","job_id":"' + jobId + '"}\n\n',
            'id: sj_replay_1:2\nevent: delta\ndata: {"text":"one"}\n\n',
          ],
          { "X-Studio-Job-ID": jobId },
        ),
      )
      .mockImplementationOnce((_url: string, init?: RequestInit) => {
        const headers = (init?.headers ?? {}) as Record<string, string>;
        // The server replays strictly after the last event the client saw.
        expect(headers["Last-Event-ID"]).toBe(`${jobId}:2`);
        return Promise.resolve(
          sseResponse([
            'event: delta\ndata: {"text":"two"}\n\n',
            "event: done\ndata: {}\n\n",
          ]),
        );
      });
    vi.stubGlobal("fetch", fetchMock);

    const onDelta = vi.fn();
    const onDone = vi.fn();
    const onError = vi.fn();

    await api.studio.streamMessage(
      9,
      "hello",
      { onDelta, onDone, onError },
      "idem-replay01",
    );

    expect(onDelta).toHaveBeenCalledTimes(2);
    expect(onDelta.mock.calls.map((call) => call[0])).toEqual(["one", "two"]);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(onError).not.toHaveBeenCalled();
  });
});

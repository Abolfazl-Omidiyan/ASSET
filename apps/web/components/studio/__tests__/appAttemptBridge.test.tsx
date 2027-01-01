import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import { clearSession, setSession } from "@/lib/auth";
import {
  useAppAttemptBridge,
  type ValidatedAttemptMessage,
} from "../appAttemptBridge";

const VALID_MESSAGE: ValidatedAttemptMessage & { type: string } = {
  type: "asset-app-submit",
  idempotency_key: "attempt-key-123",
  answers: [{ round_index: 0, answer: { word: "def" } }],
};

function BridgeHarness({
  projectId = 9,
  shareToken = "share-token",
  published = true,
}: {
  projectId?: number | null;
  shareToken?: string | null;
  published?: boolean;
}) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  useAppAttemptBridge({
    iframeRef,
    enabled: true,
    projectId,
    shareToken,
    published,
  });
  return <iframe ref={iframeRef} title="bridge-frame" src="about:blank" />;
}

function fireMessage(data: unknown, origin: string, source: Window | null) {
  const event = new MessageEvent("message", { data, origin });
  Object.defineProperty(event, "source", { value: source });
  act(() => {
    window.dispatchEvent(event);
  });
}

function frameWindow(): Window {
  const frame = screen.getByTitle("bridge-frame") as HTMLIFrameElement;
  const win = frame.contentWindow;
  expect(win).toBeTruthy();
  return win as Window;
}

describe("trusted parent app-attempt bridge (M3)", () => {
  let postSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    setSession(
      { access_token: "access", token_type: "bearer", expires_in: 900 },
      { id: 5, name: "Learner", email: "l@example.com", role: "learner" } as never,
    );
  });

  afterEach(() => {
    cleanup();
    clearSession();
    vi.restoreAllMocks();
  });

  function renderBridge(opts?: {
    projectId?: number | null;
    shareToken?: string | null;
    published?: boolean;
  }) {
    render(<BridgeHarness {...opts} />);
    postSpy = vi
      .spyOn(frameWindow(), "postMessage")
      .mockImplementation(() => undefined);
    return frameWindow();
  }

  it("rejects unexpected origin, source window, and message types", async () => {
    const source = renderBridge();
    const attemptToken = vi.spyOn(api.studio, "attemptToken");
    const submit = vi.spyOn(api.studio, "submitGradedAttempt");

    fireMessage(VALID_MESSAGE, "https://evil.example", source);
    fireMessage(VALID_MESSAGE, "http://localhost:3000", source);
    fireMessage(VALID_MESSAGE, "null", window);
    fireMessage({ ...VALID_MESSAGE, type: "asset-app-result" }, "null", source);
    fireMessage("asset-app-submit", "null", source);

    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(attemptToken).not.toHaveBeenCalled();
    expect(submit).not.toHaveBeenCalled();
    expect(postSpy).not.toHaveBeenCalled();
  });

  it("rejects malformed and oversized payloads without calling the API", async () => {
    const source = renderBridge();
    const attemptToken = vi.spyOn(api.studio, "attemptToken");
    const submit = vi.spyOn(api.studio, "submitGradedAttempt");

    const invalidMessages: unknown[] = [
      { ...VALID_MESSAGE, answers: [] },
      { ...VALID_MESSAGE, answers: "not-an-array" },
      { ...VALID_MESSAGE, idempotency_key: "short" },
      { ...VALID_MESSAGE, idempotency_key: "x".repeat(129) },
      {
        ...VALID_MESSAGE,
        answers: [{ round_index: 0, answer: { word: "def" }, project_id: 1 }],
      },
      { ...VALID_MESSAGE, answers: [{ round_index: -1, answer: "x" }] },
      { ...VALID_MESSAGE, answers: [{ round_index: 0, answer: 7 }] },
      { ...VALID_MESSAGE, answers: Array.from({ length: 101 }, () => VALID_MESSAGE.answers[0]) },
      { ...VALID_MESSAGE, answers: [{ round_index: 0, answer: "x".repeat(1001) }] },
      { ...VALID_MESSAGE, padding: "x".repeat(65 * 1024) },
    ];

    for (const message of invalidMessages) {
      postSpy.mockClear();
      fireMessage(message, "null", source);
      await waitFor(() => expect(postSpy).toHaveBeenCalledTimes(1));
      expect(postSpy).toHaveBeenCalledWith(
        { type: "asset-app-result", ok: false, error: "invalid_payload" },
        "*",
      );
    }
    expect(attemptToken).not.toHaveBeenCalled();
    expect(submit).not.toHaveBeenCalled();
  });

  it("forwards sanitized answers with parent-owned scope and never leaks capability", async () => {
    const source = renderBridge({ projectId: 9, shareToken: "share-token", published: true });
    const attemptToken = vi.spyOn(api.studio, "attemptToken").mockResolvedValue({
      attempt_token: "cap-secret",
      project_id: 9,
      version_id: 4,
      expires_at: 9999999999,
    });
    const result = {
      rounds: [{ round_index: 0, correct: true, points_awarded: 1 }],
      server_score: 1,
      server_max_score: 1,
    };
    const submit = vi
      .spyOn(api.studio, "submitGradedAttempt")
      .mockResolvedValue(result);

    fireMessage(
      {
        ...VALID_MESSAGE,
        project_id: 999,
        share_token: "attacker-share",
        another: "ignored",
      },
      "null",
      source,
    );

    await waitFor(() => expect(postSpy).toHaveBeenCalledTimes(1));
    expect(attemptToken).toHaveBeenCalledWith(9);
    expect(submit).toHaveBeenCalledWith("share-token", "cap-secret", {
      idempotency_key: "attempt-key-123",
      answers: [{ round_index: 0, answer: { word: "def" } }],
    });
    expect(postSpy).toHaveBeenCalledWith(
      { type: "asset-app-result", ok: true, result },
      "*",
    );
    expect(JSON.stringify(postSpy.mock.calls)).not.toContain("cap-secret");
  });

  it("fails closed when unauthenticated or not published", async () => {
    const source = renderBridge({ projectId: 9, shareToken: "share-token", published: true });
    const attemptToken = vi.spyOn(api.studio, "attemptToken");
    clearSession();
    fireMessage(VALID_MESSAGE, "null", source);
    await waitFor(() =>
      expect(postSpy).toHaveBeenCalledWith(
        { type: "asset-app-result", ok: false, error: "unauthenticated" },
        "*",
      ),
    );

    cleanup();
    setSession(
      { access_token: "access", token_type: "bearer", expires_in: 900 },
      { id: 5, name: "Learner", email: "l@example.com", role: "learner" } as never,
    );
    render(<BridgeHarness projectId={9} shareToken="share-token" published={false} />);
    const unpublishedSource = frameWindow();
    postSpy = vi
      .spyOn(unpublishedSource, "postMessage")
      .mockImplementation(() => undefined);
    fireMessage(VALID_MESSAGE, "null", unpublishedSource);
    await waitFor(() =>
      expect(postSpy).toHaveBeenCalledWith(
        { type: "asset-app-result", ok: false, error: "not_published" },
        "*",
      ),
    );
    expect(attemptToken).not.toHaveBeenCalled();
  });
});

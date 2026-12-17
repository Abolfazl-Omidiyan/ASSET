import { expect, test, type Page } from "@playwright/test";

/**
 * AI Companion dashboard chat: persistence, isolation and race guards.
 *
 * Every API call is mocked so the browser behaviour is deterministic and
 * independent of the AI provider. Studio-session isolation is enforced by the
 * backend (covered in apps/api/tests/test_chat_session_isolation.py); here we
 * verify the browser never lists, opens, streams into, or deletes another
 * conversation's state.
 */

const USER = {
  id: 1,
  name: "Ada Learner",
  email: "ada@example.com",
  role: "learner",
  level: "Intermediate",
  level_locked: false,
  goals: null,
  interests: null,
};

type Harness = {
  streamCalls: number;
  deleted: string[];
  releaseStream?: () => void;
  streamGate?: Promise<void>;
};

async function mockDashboard(
  page: Page,
  options: {
    sessions: { session_id: string; title: string }[];
    histories: Record<string, unknown[]>;
    historyDelayMs?: Record<string, number>;
    holdStream?: boolean;
  },
): Promise<Harness> {
  const harness: Harness = { streamCalls: 0, deleted: [] };
  if (options.holdStream) {
    harness.streamGate = new Promise<void>((resolve) => {
      harness.releaseStream = resolve;
    });
  }

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

    if (path === "/api/v1/auth/me" && method === "GET") return json(USER);
    if (path === "/api/v1/chat/sessions" && method === "GET") return json(options.sessions);
    if (path === "/api/v1/chat/stream" && method === "POST") {
      harness.streamCalls += 1;
      if (harness.streamGate) await harness.streamGate;
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body:
          'event: status\ndata: {"text":"Working"}\n\n' +
          'event: delta\ndata: {"text":"Hello "}\n\n' +
          'event: delta\ndata: {"text":"there"}\n\n' +
          "event: done\ndata: {}\n\n",
      });
    }
    const messages = path.match(/^\/api\/v1\/chat\/sessions\/([^/]+)\/messages$/);
    if (messages && method === "GET") {
      const id = decodeURIComponent(messages[1]);
      const delay = options.historyDelayMs?.[id] ?? 0;
      if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
      return json(options.histories[id] ?? []);
    }
    const session = path.match(/^\/api\/v1\/chat\/sessions\/([^/]+)$/);
    if (session && method === "DELETE") {
      harness.deleted.push(decodeURIComponent(session[1]));
      return route.fulfill({ status: 204, body: "" });
    }
    if (path === "/api/v1/progress/me") {
      return json({ id: 1, level: "Intermediate", xp: 0, streak: 0, skills: [], attempts: [] });
    }
    if (path === "/api/v1/assignments/mine") return json([]);
    if (path === "/api/v1/content") return json([]);
    if (method === "GET") return json([]);
    return json({});
  });

  // The Next.js proxy gates /dashboard on this cookie, so it must be present
  // before the first navigation (an init script would run too late).
  await page.context().addCookies([
    { name: "asset_auth", value: "1", url: "http://127.0.0.1:3001" },
  ]);
  await page.addInitScript((user) => {
    localStorage.setItem(
      "asset_tokens",
      JSON.stringify({ access_token: "e2e-token", refresh_token: "e2e-refresh" }),
    );
    localStorage.setItem("asset_user", JSON.stringify(user));
  }, USER);
  return harness;
}

async function openCompanion(page: Page) {
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "AI Companion" }).first().click();
  await expect(page.getByLabel("Message the AI companion")).toBeVisible();
}

async function openHistory(page: Page) {
  await page.getByRole("button", { name: /Past Sessions/ }).click();
}

test.describe("AI Companion chat persistence and isolation", () => {
  test("restores the active conversation after a refresh and preserves it across tab switches", async ({ page }) => {
    await mockDashboard(page, {
      sessions: [
        { session_id: "s_a", title: "Conversation A" },
        { session_id: "s_b", title: "Conversation B" },
      ],
      histories: {
        s_a: [{ id: 1, sender: "user", text: "A-stored-message", kind: "text" }],
        s_b: [{ id: 2, sender: "user", text: "B-stored-message", kind: "text" }],
      },
    });
    await openCompanion(page);
    await openHistory(page);
    await page.getByText("Conversation A").click();
    await expect(page.getByText("A-stored-message")).toBeVisible();

    // Tab switch must not reset the conversation.
    await page.getByRole("button", { name: "Learning Hub" }).first().click();
    await page.getByRole("button", { name: "AI Companion" }).first().click();
    await expect(page.getByText("A-stored-message")).toBeVisible();

    // Refresh: the stored session id is restored, not an arbitrary one.
    await page.reload();
    await page.getByRole("button", { name: "AI Companion" }).first().click();
    await expect(page.getByText("A-stored-message")).toBeVisible();
    await expect(page.getByText("B-stored-message")).not.toBeVisible();
  });

  test("a delayed history response cannot overwrite a newer conversation", async ({ page }) => {
    await mockDashboard(page, {
      sessions: [
        { session_id: "s_slow", title: "Slow conversation" },
        { session_id: "s_fast", title: "Fast conversation" },
      ],
      histories: {
        s_slow: [{ id: 1, sender: "user", text: "SLOW-message", kind: "text" }],
        s_fast: [{ id: 2, sender: "user", text: "FAST-message", kind: "text" }],
      },
      historyDelayMs: { s_slow: 900 },
    });
    await openCompanion(page);
    await openHistory(page);
    await page.getByText("Slow conversation").click();
    // The drawer closes on selection; reopen it while the slow fetch is in flight.
    await openHistory(page);
    await page.getByText("Fast conversation").click();
    await expect(page.getByText("FAST-message")).toBeVisible();
    await page.waitForTimeout(1200); // the slow response lands after the switch
    await expect(page.getByText("FAST-message")).toBeVisible();
    await expect(page.getByText("SLOW-message")).not.toBeVisible();
  });

  test("stream events arriving after a conversation switch do not leak into the new one", async ({ page }) => {
    const harness = await mockDashboard(page, {
      sessions: [
        { session_id: "s_stream", title: "Streaming conversation" },
        { session_id: "s_other", title: "Other conversation" },
      ],
      histories: {
        s_stream: [],
        s_other: [{ id: 3, sender: "user", text: "OTHER-message", kind: "text" }],
      },
      holdStream: true,
    });
    await openCompanion(page);
    await openHistory(page);
    await page.getByText("Streaming conversation").click();
    await page.getByLabel("Message the AI companion").fill("Tell me something");
    await page.getByLabel("Send message").click();

    // Switch away while the provider "thinks", then let the stream land.
    await openHistory(page);
    await page.getByText("Other conversation").click();
    harness.releaseStream?.();
    await expect(page.getByText("OTHER-message")).toBeVisible();
    await expect(page.getByText("Hello there")).not.toBeVisible();
    expect(harness.streamCalls).toBe(1);
  });

  test("duplicate submissions are ignored while a turn is in flight", async ({ page }) => {
    const harness = await mockDashboard(page, {
      sessions: [{ session_id: "s_dup", title: "Duplicate conversation" }],
      histories: { s_dup: [] },
      holdStream: true,
    });
    await openCompanion(page);
    await page.getByLabel("Message the AI companion").fill("Only once please");
    await page.getByLabel("Send message").click();
    await page.getByLabel("Send message").click({ force: true });
    await page.getByLabel("Send message").click({ force: true });
    expect(harness.streamCalls).toBe(1);
    harness.releaseStream?.();
  });

  test("deleting a Companion conversation never touches other sessions", async ({ page }) => {
    const harness = await mockDashboard(page, {
      sessions: [
        { session_id: "s_del", title: "Delete me" },
        { session_id: "s_keep", title: "Keep me" },
      ],
      histories: { s_del: [], s_keep: [] },
    });
    page.on("dialog", (dialog) => void dialog.accept());
    await openCompanion(page);
    await openHistory(page);
    await page
      .getByRole("button", { name: "Delete conversation" })
      .first()
      .click({ force: true });
    await expect.poll(() => harness.deleted.length).toBe(1);
    expect(harness.deleted).toEqual(["s_del"]);
  });

  test("mobile layout keeps the chat usable", async ({ page }) => {
    await mockDashboard(page, {
      sessions: [{ session_id: "s_m", title: "Mobile conversation" }],
      histories: { s_m: [{ id: 1, sender: "user", text: "MOBILE-message", kind: "text" }] },
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/dashboard");
    await page.getByRole("button", { name: "Open sidebar" }).click();
    await page.getByRole("button", { name: "AI Companion" }).first().click();
    await expect(page.getByLabel("Message the AI companion")).toBeVisible();
    await expect(page.getByText("MOBILE-message")).toBeVisible();
  });
});

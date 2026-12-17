import { expect, test, type Page, type Route } from "@playwright/test";

type Version = {
  id: number;
  version_number: number;
  description: string | null;
  created_at: string;
  is_current: boolean;
  is_published: boolean;
  origin: string;
  job_id?: string | null;
  job_status?: string | null;
};

type MockState = {
  project: Record<string, unknown> | null;
  module: Record<string, unknown> | null;
  messages: Array<Record<string, unknown>>;
  versions: Version[];
  activeJob: Record<string, unknown> | null;
  nextMessage: number;
  nextVersion: number;
  projectStreamCalls: number;
  jobStreamCalls: number;
  failNextStream: boolean;
};

let state: MockState;

function resetState() {
  state = {
    project: null,
    module: null,
    messages: [],
    versions: [],
    activeJob: null,
    nextMessage: 100,
    nextVersion: 200,
    projectStreamCalls: 0,
    jobStreamCalls: 0,
    failNextStream: false,
  };
}

function artifact(title: string) {
  return {
    type: "game",
    schema_version: 2,
    game_type: "vocab.word_matching",
    category: "vocabulary",
    skill: "Vocabulary",
    title,
    instructions: "Match each word.",
    rounds: [
      {
        mechanic: "matching",
        prompt: "Match the words",
        interaction: {
          left_items: [
            { id: "l1", text: "Left one" },
            { id: "l2", text: "Left two" },
          ],
          right_items: [
            { id: "r1", text: "Right one" },
            { id: "r2", text: "Right two" },
          ],
        },
        evaluation: {
          correct_matches: { l1: "r1", l2: "r2" },
          points: 2,
        },
      },
    ],
  };
}

function sse(jobId: string, events: Array<[string, Record<string, unknown>]>) {
  return events
    .map(([name, data], index) => {
      const eventId = `${jobId}:${index + 1}`;
      return `id: ${eventId}\nevent: ${name}\ndata: ${JSON.stringify({
        project_id: 10,
        job_id: jobId,
        event_id: eventId,
        ...data,
      })}\n\n`;
    })
    .join("");
}

async function json(route: Route, status: number, body: unknown) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

async function installMocks(page: Page) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();

    if (path === "/api/v1/studio/projects" && method === "GET") {
      return json(route, 200, state.project ? [state.project] : []);
    }
    if (path === "/api/v1/studio/projects" && method === "POST") {
      const body = JSON.parse(request.postData() ?? "{}");
      state.project = {
        id: 10,
        owner_id: 1,
        content_module_id: null,
        chat_session_id: "studio_e2e",
        title: body.title,
        status: "draft",
        created_at: "2026-12-13T00:00:00",
        updated_at: "2026-12-13T00:00:00",
      };
      return json(route, 201, state.project);
    }

    if (path === "/api/v1/studio/projects/10" && method === "GET") {
      if (!state.project) return json(route, 404, { detail: "Project not found" });
      return json(route, 200, state.project);
    }

    if (path === "/api/v1/studio/projects/10" && method === "PATCH") {
      if (!state.project) return json(route, 404, { detail: "Project not found" });
      const body = JSON.parse(request.postData() ?? "{}");
      state.project = { ...state.project, ...body };
      return json(route, 200, state.project);
    }

    if (path === "/api/v1/studio/projects/10/messages" && method === "GET") {
      return json(route, 200, state.messages);
    }

    if (path === "/api/v1/studio/projects/10/jobs/active" && method === "GET") {
      return json(route, 200, state.activeJob);
    }

    if (path === "/api/v1/studio/projects/10/versions" && method === "GET") {
      return json(route, 200, state.versions);
    }

    if (path.match(/^\/api\/v1\/studio\/projects\/10\/versions\/\d+$/) && method === "GET") {
      const id = Number(path.split("/").pop());
      const version = state.versions.find((row) => row.id === id);
      if (!version) return json(route, 404, { detail: "Version not found" });
      return json(route, 200, {
        ...version,
        module_id: 50,
        module_type: "game",
        artifact:
          version.version_number === 1
            ? artifact("Original artifact")
            : state.module?.artifact,
      });
    }

    if (path.match(/^\/api\/v1\/studio\/projects\/10\/versions\/\d+\/restore$/) && method === "POST") {
      const id = Number(path.split("/")[7]);
      const selected = state.versions.find((row) => row.id === id);
      if (!selected) return json(route, 404, { detail: "Version not found" });
      const versionId = state.nextVersion++;
      const restored: Version = {
        id: versionId,
        version_number: state.versions.length + 1,
        description: `Restored from v${selected.version_number}`,
        created_at: "2026-12-13T00:05:00",
        is_current: true,
        is_published: false,
        origin: "restore",
      };
      state.versions = state.versions.map((row) => ({ ...row, is_current: false }));
      state.versions.unshift(restored);
      if (state.module) {
        state.module.current_version_id = versionId;
        state.module.artifact =
          selected.version_number === 1
            ? artifact("Original artifact")
            : state.module.artifact;
      }
      return json(route, 200, {
        module_id: 50,
        previous_version_id: id,
        new_version_id: versionId,
        new_version_number: restored.version_number,
        artifact: state.module?.artifact,
      });
    }

    if (path === "/api/v1/content/50" && method === "GET") {
      if (!state.module) return json(route, 404, { detail: "Module not found" });
      return json(route, 200, state.module);
    }

    if (path === "/api/v1/content/50/publish" && method === "POST") {
      if (!state.module) return json(route, 404, { detail: "Module not found" });
      state.module = {
        ...state.module,
        status: "published",
        published_version_id: state.module.current_version_id,
      };
      return json(route, 200, state.module);
    }

    if (path === "/api/v1/content/50/share" && method === "GET") {
      return json(route, 200, {
        share_token: "e2e_share_token",
        published_version_id: state.module?.current_version_id ?? null,
      });
    }

    if (path === "/api/v1/studio/projects/10/stream" && method === "POST") {
      state.projectStreamCalls += 1;
      if (state.failNextStream) {
        state.failNextStream = false;
        return route.fulfill({
          status: 200,
          contentType: "text/event-stream",
          body: sse("job_failed", [
            ["error", { detail: "Generation failed safely", code: "job_failed" }],
            ["done", {}],
          ]),
        });
      }
      const text = JSON.parse(request.postData() ?? "{}").text as string;
      const userId = state.nextMessage++;
      const assistantId = state.nextMessage++;
      if (!state.module) {
        const versionId = state.nextVersion++;
        state.module = {
          id: 50,
          title: "Generated game",
          module_type: "game",
          level: "Intermediate",
          confidence: 0.9,
          status: "pending",
          created_by: 1,
          current_version_id: versionId,
          published_version_id: null,
          questions: [],
          artifact: artifact("Generated game"),
        };
        state.project = { ...state.project, content_module_id: 50 };
        state.versions = [
          {
            id: versionId,
            version_number: 1,
            description: "Initial generation",
            created_at: "2026-12-13T00:01:00",
            is_current: true,
            is_published: false,
            origin: "initial_generation",
          },
        ];
        state.messages = [
          { id: userId, sender: "user", text },
          { id: assistantId, sender: "ai", text: "Generated a game artifact." },
        ];
        return route.fulfill({
          status: 200,
          contentType: "text/event-stream",
          body: sse("job_1", [
            ["status", { user_message_id: userId, stage: "accepted", text: "Request accepted." }],
            ["status", { stage: "generating", text: "Generating the first artifact…" }],
            ["plan", { title: "Game plan", module_type: "game", level: "Intermediate" }],
            ["artifact", { message_id: assistantId, module_id: 50, artifact_kind: "game" }],
            ["version", { message_id: assistantId, module_id: 50, version_id: versionId, version_number: 1 }],
            ["preview_ready", { module_id: 50, version_id: versionId }],
            ["delta", { message_id: assistantId, text: "Generated a game artifact." }],
            ["done", { message_id: assistantId }],
          ]),
        });
      }

      const versionId = state.nextVersion++;
      state.module = {
        ...state.module,
        current_version_id: versionId,
        artifact: artifact("Revised game"),
      };
      state.versions = [
        {
          id: versionId,
          version_number: state.versions.length + 1,
          description: "Revision",
          created_at: "2026-12-13T00:02:00",
          is_current: true,
          is_published: false,
          origin: "revision",
        },
        ...state.versions.map((row) => ({ ...row, is_current: false })),
      ];
      state.messages = [
        ...state.messages,
        { id: userId, sender: "user", text },
        { id: assistantId, sender: "ai", text: "Revised the artifact." },
      ];
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: sse("job_2", [
          ["status", { user_message_id: userId, stage: "accepted", text: "Request accepted." }],
          ["status", { stage: "generating", text: "Revising the current artifact…" }],
          ["artifact", { message_id: assistantId, module_id: 50, artifact_kind: "game" }],
          ["version", { message_id: assistantId, module_id: 50, version_id: versionId, version_number: 2 }],
          ["preview_ready", { module_id: 50, version_id: versionId }],
          ["delta", { message_id: assistantId, text: "Revised the artifact." }],
          ["done", { message_id: assistantId }],
        ]),
      });
    }

    if (path === "/api/v1/studio/projects/10/stream" && method === "POST") {
      return json(route, 409, { detail: "Active job" });
    }

    if (path === "/api/v1/studio/jobs/sj_active/stream" && method === "POST") {
      state.jobStreamCalls += 1;
      state.activeJob = null;
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: sse("sj_active", [
          ["status", { stage: "running", text: "Reconnected to active job." }],
          ["done", {}],
        ]),
      });
    }

    if (path === "/api/v1/studio/projects/99" && method === "GET") {
      return json(route, 404, { detail: "Project not found" });
    }
    if (path === "/api/v1/studio/projects/99/messages" && method === "GET") {
      return json(route, 404, { detail: "Project not found" });
    }
    if (path === "/api/v1/studio/projects/99/jobs/active" && method === "GET") {
      return json(route, 404, { detail: "Project not found" });
    }

    return json(route, 404, { detail: `Unhandled mock route: ${method} ${path}` });
  });
}

async function authenticate(page: Page) {
  await page.context().addCookies([
    { name: "asset_auth", value: "1", url: "http://127.0.0.1:3001" },
  ]);
  await page.addInitScript(() => {
    localStorage.setItem(
      "asset_tokens",
      JSON.stringify({
        access_token: "e2e-token",
        token_type: "bearer",
        expires_in: 3600,
      }),
    );
    localStorage.setItem(
      "asset_user",
      JSON.stringify({
        id: 1,
        name: "Teacher",
        email: "teacher@test.io",
        role: "teacher",
        level: "Intermediate",
      }),
    );
  });
}

test.beforeEach(async ({ page }) => {
  resetState();
  await authenticate(page);
  await installMocks(page);
});

test.describe("AI Studio browser workspace", () => {
  test("project, generation, revision, history and restore", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/ai-studio");
    await expect(page.getByRole("heading", { name: "AI Studio" })).toBeVisible();

    await page.getByLabel("New project").fill("E2E Vocabulary App");
    await page.getByRole("button", { name: "Create project" }).click();
    await expect(page).toHaveURL(/\/ai-studio\/10$/);
    await expect(page.getByRole("heading", { name: "E2E Vocabulary App" })).toBeVisible();

    const composer = page.getByRole("textbox", { name: "Message" });
    await composer.fill("Make a matching game");
    await composer.press("Enter");
    await expect(page.getByText("Generated a game artifact.")).toBeVisible();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();

    await page.getByRole("combobox", { name: "Match for Left one" }).selectOption("r1");
    await page.getByRole("combobox", { name: "Match for Left two" }).selectOption("r2");
    await page.getByRole("button", { name: "Submit matches" }).click();
    await expect(page.getByText("Correct! +2")).toBeVisible();

    await composer.fill("Rename the game title");
    await composer.press("Enter");
    await expect(page.getByText("Revised the artifact.")).toBeVisible();
    await expect(page.getByText("Version history (2)")).toBeVisible();

    await page.getByText("Version history (2)").click();
    await page.getByRole("button", { name: /Initial generation/ }).click();
    await expect(page.getByText(/Viewing historical v1/)).toBeVisible();
    await page.getByRole("button", { name: "Return to current" }).click();
    await expect(page.getByText(/Viewing historical v1/)).toBeHidden();

    page.once("dialog", (dialog) => dialog.accept());
    await page.getByRole("button", { name: /Initial generation/ }).click();
    await page.getByRole("button", { name: "Restore v1" }).click();
    await expect(page.getByText("Version history (3)")).toBeVisible();
    await expect(page.getByText(/Version restored/)).toBeVisible();

    await composer.fill("Add another round after restore");
    await composer.press("Enter");
    await expect(page.getByText("Version history (4)")).toBeVisible();
  });

  test("refresh reconnects to an active job without a duplicate submission", async ({ page }) => {
    state.project = {
      id: 10,
      owner_id: 1,
      content_module_id: null,
      chat_session_id: "studio_e2e",
      title: "Reconnect project",
      status: "active",
      created_at: "2026-12-13T00:00:00",
      updated_at: "2026-12-13T00:00:00",
    };
    state.messages = [{ id: 90, sender: "user", text: "Already accepted" }];
    state.activeJob = {
      id: "sj_active",
      project_id: 10,
      owner_id: 1,
      user_message_id: 90,
      job_type: "initial_generation",
      status: "running",
      idempotency_key: "key",
      base_module_id: null,
      base_version_id: null,
      result_module_id: null,
      result_version_id: null,
      error_code: null,
      error_message: null,
      attempt_count: 1,
      created_at: "2026-12-13T00:00:00",
      updated_at: "2026-12-13T00:00:00",
      started_at: "2026-12-13T00:00:00",
      completed_at: null,
    };
    await page.goto("/ai-studio/10");
    await expect(page.getByText("Already accepted")).toBeVisible();
    await expect.poll(() => state.jobStreamCalls).toBe(1);
    expect(state.projectStreamCalls).toBe(0);
    await expect(page.getByText("Already accepted")).toHaveCount(1);
  });

  test("failed generation restores the draft", async ({ page }) => {
    await page.goto("/ai-studio");
    await page.getByLabel("New project").fill("Failure project");
    await page.getByRole("button", { name: "Create project" }).click();
    await expect(page).toHaveURL(/\/ai-studio\/10$/);

    state.failNextStream = true;

    const composer = page.getByRole("textbox", { name: "Message" });
    await composer.fill("Keep this draft");
    await composer.press("Enter");
    await expect(
      page.getByRole("alert").filter({ hasText: "Generation failed safely" }),
    ).toBeVisible();
    await expect(composer).toHaveValue("Keep this draft");
  });

  test("mobile panel switching and unauthorized project state", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    state.project = {
      id: 10,
      owner_id: 1,
      content_module_id: null,
      chat_session_id: "studio_e2e",
      title: "Mobile project",
      status: "active",
      created_at: "2026-12-13T00:00:00",
      updated_at: "2026-12-13T00:00:00",
    };
    await page.goto("/ai-studio/10");
    await page.getByRole("button", { name: "Preview" }).click();
    await expect(page.getByRole("button", { name: "Preview" })).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByLabel("Artifact preview")).toBeVisible();
    await page.getByRole("button", { name: "Chat" }).click();
    await expect(page.getByLabel("Project conversation")).toBeVisible();

    await page.screenshot({ path: "test-results/studio-workspace-mobile.png", fullPage: true });

    await page.goto("/ai-studio/99");
    await expect(page.getByText("Project not found or unavailable.")).toBeVisible();
  });

  test("toolbar: rename, structure view and publish", async ({ page }) => {
    state.project = {
      id: 10,
      owner_id: 1,
      content_module_id: 50,
      chat_session_id: "studio_e2e",
      title: "Toolbar project",
      status: "active",
      created_at: "2026-12-13T00:00:00",
      updated_at: "2026-12-13T00:00:00",
    };
    state.module = {
      id: 50,
      title: "Toolbar artifact",
      module_type: "game",
      level: "Intermediate",
      confidence: 0.9,
      status: "pending",
      created_by: 1,
      current_version_id: 300,
      published_version_id: null,
      questions: [],
      artifact: artifact("Toolbar artifact"),
    };
    state.versions = [
      {
        id: 300,
        version_number: 1,
        description: "Initial generation",
        created_at: "2026-12-13T00:00:00",
        is_current: true,
        is_published: false,
        origin: "initial_generation",
      },
    ];

    await page.goto("/ai-studio/10");

    // Rename through the workspace toolbar.
    await page.getByRole("button", { name: "Rename project" }).click();
    await page.getByLabel("Project title").fill("Renamed in toolbar");
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("heading", { name: "Renamed in toolbar" })).toBeVisible();

    // Structure view inspects the saved artifact; Rendered goes back.
    await page.getByRole("button", { name: "Structure" }).click();
    await expect(page.getByLabel("Artifact structure")).toContainText('"game_type"');
    await page.getByRole("button", { name: "Rendered" }).click();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();

    // Publish shows the share token returned by the API.
    await page.getByRole("button", { name: "Publish" }).click();
    await expect(page.getByText(/Share link/)).toContainText("e2e_share_token");

    await page.screenshot({ path: "test-results/studio-workspace-desktop.png", fullPage: true });
  });
});

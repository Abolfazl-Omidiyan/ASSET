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

type ProjectRecord = {
  project: Record<string, unknown> | null;
  module: Record<string, unknown> | null;
  messages: Array<Record<string, unknown>>;
  versions: Version[];
  activeJob: Record<string, unknown> | null;
  failNextStream: boolean;
  streamDelayMs: number;
};

type MockState = {
  records: Map<number, ProjectRecord>;
  nextProjectId: number;
  nextMessage: number;
  nextVersion: number;
  streamSeq: number;
  projectStreamCalls: number;
  jobStreamCalls: number;
};

let state: MockState;

function blankRecord(): ProjectRecord {
  return {
    project: null,
    module: null,
    messages: [],
    versions: [],
    activeJob: null,
    failNextStream: false,
    streamDelayMs: 0,
  };
}

function recordFor(id: number): ProjectRecord {
  let rec = state.records.get(id);
  if (!rec) {
    rec = blankRecord();
    state.records.set(id, rec);
  }
  return rec;
}

function resetState() {
  state = {
    records: new Map(),
    nextProjectId: 10,
    nextMessage: 100,
    nextVersion: 200,
    streamSeq: 0,
    projectStreamCalls: 0,
    jobStreamCalls: 0,
  };
}

function moduleIdFor(projectId: number) {
  return 40 + projectId;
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

function sse(
  jobId: string,
  projectId: number,
  events: Array<[string, Record<string, unknown>]>,
) {
  return events
    .map(([name, data], index) => {
      const eventId = `${jobId}:${index + 1}`;
      return `id: ${eventId}\nevent: ${name}\ndata: ${JSON.stringify({
        project_id: projectId,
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

function findRecordByModule(moduleId: number): ProjectRecord | undefined {
  for (const rec of state.records.values()) {
    if (rec.module && rec.module.id === moduleId) return rec;
  }
  return undefined;
}

async function installMocks(page: Page) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();

    if (path === "/api/v1/studio/projects" && method === "GET") {
      const projects = [...state.records.values()]
        .map((rec) => rec.project)
        .filter(Boolean)
        .sort((a, b) => Number(b!.id) - Number(a!.id));
      return json(route, 200, projects);
    }
    if (path === "/api/v1/studio/projects" && method === "POST") {
      const body = JSON.parse(request.postData() ?? "{}");
      const id = state.nextProjectId++;
      const rec = recordFor(id);
      rec.project = {
        id,
        owner_id: 1,
        content_module_id: null,
        chat_session_id: `studio_e2e_${id}`,
        title: body.title,
        status: "draft",
        created_at: "2026-12-13T00:00:00",
        updated_at: "2026-12-13T00:00:00",
      };
      return json(route, 201, rec.project);
    }

    const projectMatch = path.match(
      /^\/api\/v1\/studio\/projects\/(\d+)(\/.*)?$/,
    );
    if (projectMatch) {
      const projectId = Number(projectMatch[1]);
      const suffix = projectMatch[2] ?? "";
      const rec = recordFor(projectId);
      const notFound = () => json(route, 404, { detail: "Project not found" });

      if (suffix === "" && method === "GET") {
        if (!rec.project) return notFound();
        return json(route, 200, rec.project);
      }
      if (suffix === "" && method === "PATCH") {
        if (!rec.project) return notFound();
        const body = JSON.parse(request.postData() ?? "{}");
        rec.project = { ...rec.project, ...body };
        return json(route, 200, rec.project);
      }
      if (suffix === "/messages" && method === "GET") {
        if (!rec.project) return notFound();
        return json(route, 200, rec.messages);
      }
      if (suffix === "/jobs/active" && method === "GET") {
        if (!rec.project) return notFound();
        return json(route, 200, rec.activeJob);
      }
      if (suffix === "/versions" && method === "GET") {
        if (!rec.project) return notFound();
        return json(route, 200, rec.versions);
      }
      const versionMatch = suffix.match(/^\/versions\/(\d+)$/);
      if (versionMatch && method === "GET") {
        const id = Number(versionMatch[1]);
        const version = rec.versions.find((row) => row.id === id);
        if (!version) return json(route, 404, { detail: "Version not found" });
        return json(route, 200, {
          ...version,
          module_id: moduleIdFor(projectId),
          module_type: "game",
          artifact:
            version.version_number === 1
              ? artifact("Original artifact")
              : rec.module?.artifact,
        });
      }
      const restoreMatch = suffix.match(/^\/versions\/(\d+)\/restore$/);
      if (restoreMatch && method === "POST") {
        const id = Number(restoreMatch[1]);
        const selected = rec.versions.find((row) => row.id === id);
        if (!selected) return json(route, 404, { detail: "Version not found" });
        const versionId = state.nextVersion++;
        const restored: Version = {
          id: versionId,
          version_number: rec.versions.length + 1,
          description: `Restored from v${selected.version_number}`,
          created_at: "2026-12-13T00:05:00",
          is_current: true,
          is_published: false,
          origin: "restore",
        };
        rec.versions = rec.versions.map((row) => ({ ...row, is_current: false }));
        rec.versions.unshift(restored);
        if (rec.module) {
          rec.module.current_version_id = versionId;
          rec.module.artifact =
            selected.version_number === 1
              ? artifact("Original artifact")
              : rec.module.artifact;
        }
        return json(route, 200, {
          module_id: moduleIdFor(projectId),
          previous_version_id: id,
          new_version_id: versionId,
          new_version_number: restored.version_number,
          artifact: rec.module?.artifact,
        });
      }

      if (suffix === "/stream" && method === "POST") {
        state.projectStreamCalls += 1;
        const jobId = `job_p${projectId}_${++state.streamSeq}`;
        if (rec.failNextStream) {
          rec.failNextStream = false;
          return route.fulfill({
            status: 200,
            contentType: "text/event-stream",
            body: sse(jobId, projectId, [
              ["error", { detail: "Generation failed safely", code: "job_failed" }],
              ["done", {}],
            ]),
          });
        }
        const text = JSON.parse(request.postData() ?? "{}").text as string;
        const userId = state.nextMessage++;
        const assistantId = state.nextMessage++;
        const moduleId = moduleIdFor(projectId);
        let body: string;
        if (!rec.module) {
          const versionId = state.nextVersion++;
          rec.module = {
            id: moduleId,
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
          rec.project = { ...rec.project, content_module_id: moduleId };
          rec.versions = [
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
          rec.messages = [
            ...rec.messages,
            { id: userId, sender: "user", text },
            { id: assistantId, sender: "ai", text: "Generated a game artifact." },
          ];
          body = sse(jobId, projectId, [
            ["status", { user_message_id: userId, stage: "accepted", text: "Request accepted." }],
            ["status", { stage: "generating", text: "Generating the first artifact…" }],
            ["plan", { title: "Game plan", module_type: "game", level: "Intermediate" }],
            ["artifact", { message_id: assistantId, module_id: moduleId, artifact_kind: "game" }],
            ["version", { message_id: assistantId, module_id: moduleId, version_id: versionId, version_number: 1 }],
            ["preview_ready", { module_id: moduleId, version_id: versionId }],
            ["delta", { message_id: assistantId, text: "Generated a game artifact." }],
            ["done", { message_id: assistantId }],
          ]);
        } else {
          const versionId = state.nextVersion++;
          rec.module = {
            ...rec.module,
            current_version_id: versionId,
            artifact: artifact("Revised game"),
          };
          rec.versions = [
            {
              id: versionId,
              version_number: rec.versions.length + 1,
              description: "Revision",
              created_at: "2026-12-13T00:02:00",
              is_current: true,
              is_published: false,
              origin: "revision",
            },
            ...rec.versions.map((row) => ({ ...row, is_current: false })),
          ];
          rec.messages = [
            ...rec.messages,
            { id: userId, sender: "user", text },
            { id: assistantId, sender: "ai", text: "Revised the artifact." },
          ];
          body = sse(jobId, projectId, [
            ["status", { user_message_id: userId, stage: "accepted", text: "Request accepted." }],
            ["status", { stage: "generating", text: "Revising the current artifact…" }],
            ["artifact", { message_id: assistantId, module_id: moduleId, artifact_kind: "game" }],
            ["version", { message_id: assistantId, module_id: moduleId, version_id: versionId, version_number: rec.versions.length }],
            ["preview_ready", { module_id: moduleId, version_id: versionId }],
            ["delta", { message_id: assistantId, text: "Revised the artifact." }],
            ["done", { message_id: assistantId }],
          ]);
        }
        if (rec.streamDelayMs) {
          await new Promise((resolve) => setTimeout(resolve, rec.streamDelayMs));
        }
        return route.fulfill({ status: 200, contentType: "text/event-stream", body });
      }
    }

    const contentMatch = path.match(/^\/api\/v1\/content\/(\d+)(\/.*)?$/);
    if (contentMatch) {
      const moduleId = Number(contentMatch[1]);
      const suffix = contentMatch[2] ?? "";
      const rec = findRecordByModule(moduleId);
      if (suffix === "" && method === "GET") {
        if (!rec?.module) return json(route, 404, { detail: "Module not found" });
        return json(route, 200, rec.module);
      }
      if (suffix === "/publish" && method === "POST") {
        if (!rec?.module) return json(route, 404, { detail: "Module not found" });
        rec.module = {
          ...rec.module,
          status: "published",
          published_version_id: rec.module.current_version_id,
        };
        return json(route, 200, rec.module);
      }
      if (suffix === "/share" && method === "GET") {
        return json(route, 200, {
          share_token: "e2e_share_token",
          published_version_id: rec?.module?.current_version_id ?? null,
        });
      }
    }

    if (path === "/api/v1/studio/jobs/sj_active/stream" && method === "POST") {
      state.jobStreamCalls += 1;
      const rec = recordFor(10);
      rec.activeJob = null;
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: sse("sj_active", 10, [
          ["status", { stage: "running", text: "Reconnected to active job." }],
          ["done", {}],
        ]),
      });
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
    // Home right panel is the honest empty environment — no fake app.
    await expect(
      page.getByLabel("Artifact preview").getByText(/No application yet/),
    ).toBeVisible();

    await page.getByRole("button", { name: "New Project" }).click();
    await expect(page).toHaveURL(/\/ai-studio\/10$/);
    await expect(page.getByRole("heading", { name: "Untitled project" })).toBeVisible();
    await expect(
      page.getByLabel("Artifact preview").getByText(/No application yet/),
    ).toBeVisible();

    const composer = page.getByRole("textbox", { name: "Message" });
    await composer.fill("Make a matching game for B1 travel words");
    await composer.press("Enter");
    // Title derived from the first request (no name form was shown).
    await expect(
      page.getByRole("heading", { name: "Make a matching game for B1 travel words" }),
    ).toBeVisible();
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

    // Refresh persistence: conversation + preview survive a reload.
    await page.reload();
    await expect(
      page.getByRole("heading", { name: "Make a matching game for B1 travel words" }),
    ).toBeVisible();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();

    await composer.fill("Add another round after restore");
    await composer.press("Enter");
    await expect(page.getByText("Version history (4)")).toBeVisible();
  });

  test("prompt-first home submission creates a titled project and starts generation", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/ai-studio");
    await expect(page.getByRole("heading", { name: "AI Studio" })).toBeVisible();

    const homeComposer = page.getByRole("textbox", { name: "Message" });
    await homeComposer.fill("Create a quiz about food");
    await homeComposer.press("Enter");

    await expect(page).toHaveURL(/\/ai-studio\/10$/);
    await expect(
      page.getByRole("heading", { name: "Create a quiz about food" }),
    ).toBeVisible();
    await expect(page.getByText("Generated a game artifact.")).toBeVisible();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();
    expect(state.projectStreamCalls).toBe(1);
  });

  test("building state shows genuine progress and no fake percentage", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/ai-studio");
    await page.getByRole("button", { name: "New Project" }).click();
    await expect(page).toHaveURL(/\/ai-studio\/10$/);

    recordFor(10).streamDelayMs = 2500;
    const composer = page.getByRole("textbox", { name: "Message" });
    await composer.fill("Make a matching game");
    await composer.press("Enter");

    await expect(
      page.getByLabel("Artifact preview").getByText("Building your application…"),
    ).toBeVisible();
    await expect(page.getByText("Request received")).toBeVisible();
    const preview = page.getByLabel("Artifact preview");
    await expect(preview).not.toContainText("%");

    await expect(page.getByText("Generated a game artifact.")).toBeVisible();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();
  });

  test("failed generation shows failure state, preserves conversation and draft", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/ai-studio");
    await page.getByRole("button", { name: "New Project" }).click();
    await expect(page).toHaveURL(/\/ai-studio\/10$/);

    recordFor(10).failNextStream = true;
    const composer = page.getByRole("textbox", { name: "Message" });
    await composer.fill("Keep this draft");
    await composer.press("Enter");

    await expect(
      page
        .getByLabel("Project conversation")
        .getByRole("alert")
        .filter({ hasText: "Generation failed safely" }),
    ).toBeVisible();
    // Honest failure panel — never a fake successful preview.
    await expect(page.getByText(/could not be created/)).toBeVisible();
    await expect(
      page.getByLabel("Artifact preview").getByText(/No application yet/),
    ).toHaveCount(0);
    await expect(composer).toHaveValue("Keep this draft");

    // Recovery: the user can simply ask again in the same conversation.
    await composer.fill("Try again with a simple quiz");
    await composer.press("Enter");
    await expect(page.getByText("Generated a game artifact.")).toBeVisible();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();
  });

  test("switching projects isolates conversations and previews", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/ai-studio");
    await page.getByRole("button", { name: "New Project" }).click();
    await expect(page).toHaveURL(/\/ai-studio\/10$/);

    const composer = page.getByRole("textbox", { name: "Message" });
    await composer.fill("Make a matching game");
    await composer.press("Enter");
    await expect(page.getByText("Generated a game artifact.")).toBeVisible();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "New Project" }).click();
    await expect(page).toHaveURL(/\/ai-studio\/11$/);
    await expect(page.getByRole("heading", { name: "Untitled project" })).toBeVisible();
    await expect(
      page.getByLabel("Artifact preview").getByText(/No application yet/),
    ).toBeVisible();
    await expect(page.getByLabel("Your message")).toHaveCount(0);
    await expect(page.getByText("Left one", { exact: true })).toHaveCount(0);

    // Back to the first project via history: its own state is restored.
    await page.getByRole("button", { name: /Make a matching game/ }).click();
    await expect(page).toHaveURL(/\/ai-studio\/10$/);
    await expect(page.getByRole("heading", { name: "Make a matching game" })).toBeVisible();
    await expect(
      page
        .getByLabel("Project conversation")
        .getByRole("article", { name: "Your message" })
        .getByText("Make a matching game", { exact: true }),
    ).toBeVisible();
    await expect(page.getByText("Left one", { exact: true })).toBeVisible();
  });

  test("refresh reconnects to an active job without a duplicate submission", async ({ page }) => {
    const rec = recordFor(10);
    rec.project = {
      id: 10,
      owner_id: 1,
      content_module_id: null,
      chat_session_id: "studio_e2e",
      title: "Reconnect project",
      status: "active",
      created_at: "2026-12-13T00:00:00",
      updated_at: "2026-12-13T00:00:00",
    };
    rec.messages = [{ id: 90, sender: "user", text: "Already accepted" }];
    rec.activeJob = {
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

  test("mobile panel switching and unauthorized project state", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const rec = recordFor(10);
    rec.project = {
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
    const rec = recordFor(10);
    rec.project = {
      id: 10,
      owner_id: 1,
      content_module_id: 50,
      chat_session_id: "studio_e2e",
      title: "Toolbar project",
      status: "active",
      created_at: "2026-12-13T00:00:00",
      updated_at: "2026-12-13T00:00:00",
    };
    rec.module = {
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
    rec.versions = [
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

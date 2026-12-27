/**
 * Typed API client.
 *
 * All calls go through same-origin `/api/v1/*` and are proxied to FastAPI by
 * the rewrite in next.config.ts. The Authorization header is attached
 * automatically from the stored session.
 */

import { clearSession, getTokens, getUser, setSession, type AuthUser, type TokenPair } from "./auth";
import { beginChatRequest, markChatEvent } from "./chatMetrics";

export interface AssessmentQuestionResult {
  question_id: string;
  given: string | null;
  correct: boolean;
}

/** Backend-calculated result for a submitted assessment attempt. */
export interface AssessmentResult {
  score: number;
  correct: number;
  total: number;
  results: AssessmentQuestionResult[];
}

export interface AssessmentAttemptResponse {
  attempt_id: number;
  status: string;
  score: number | null;
  result: AssessmentResult | null;
}

export interface AssessmentStartResponse {
  attempt_id: number;
  status: string;
  published_version_id: number;
}

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(status: number, message: string, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  headers?: Record<string, string>;
  /** Internal: this call is already a refresh retry — never recurse. */
  _isRetry?: boolean;
}

/**
 * Silent-session refresh (single-flight).
 *
 * When a call comes back 401, the access token may just have expired. The
 * httpOnly `asset_refresh` cookie is still in the jar, so one POST to
 * /auth/refresh slides the session forward and the original call is retried
 * once. Concurrent 401s share a single in-flight refresh instead of stampeding
 * the endpoint. If the refresh itself fails, the session is really dead:
 * clear + redirect (the pre-existing behaviour).
 */
let refreshInFlight: Promise<boolean> | null = null;

/** Human-readable text for any error payload — validation errors arrive as
 * object/array `detail`, and `String()` would print the useless
 * "[object Object]" the teacher saw in figure 9's toast. */
function describeError(detail: unknown, status: number): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === "string") return item;
        const loc = Array.isArray((item as { loc?: unknown }).loc)
          ? (item as { loc: unknown[] }).loc.slice(1).join(".")
          : "";
        const msg = (item as { msg?: unknown }).msg;
        return [loc, typeof msg === "string" ? msg : ""].filter(Boolean).join(": ");
      })
      .filter(Boolean);
    if (parts.length) return `${parts.join(" · ")} (HTTP ${status})`;
  }
  if (typeof detail === "object" && detail !== null) {
    try {
      return JSON.stringify(detail);
    } catch {
      /* circular or non-serializable */
    }
  }
  return `Request failed (${status})`;
}

async function refreshExpiredSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const res = await fetch("/api/v1/auth/refresh", {
          method: "POST",
          cache: "no-store",
        });
        if (!res.ok) return false;
        const pair = (await res.json()) as TokenPair;
        const tokens = getTokens();
        if (!tokens) return false; // logged out elsewhere — do not resurrect
        setSession({ ...tokens, ...pair }, getUser());
        return true;
      } catch {
        return false;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true, headers: extraHeaders, _isRetry = false } = options;
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(extraHeaders ?? {}) };

  if (auth) {
    const tokens = getTokens();
    if (tokens?.access_token) {
      headers.Authorization = `Bearer ${tokens.access_token}`;
    }
  }

  const res = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });

  // Access token expired but the refresh cookie is alive → refresh + retry once.
  if (res.status === 401 && auth && !_isRetry) {
    const refreshed = await refreshExpiredSession();
    if (refreshed) {
      return request<T>(path, { ...options, _isRetry: true });
    }
    clearSession();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
  }

  const contentType = res.headers.get("content-type") ?? "";
  let payload: unknown = null;
  if (res.status !== 204) {
    const raw = await res.text();
    if (raw) {
      payload = contentType.includes("application/json") ? JSON.parse(raw) : raw;
    }
  }

  if (!res.ok) {
    const hasDetail =
      typeof payload === "object" && payload !== null && "detail" in payload;
    const detail = hasDetail
      ? describeError((payload as { detail: unknown }).detail, res.status)
      : `Request failed (${res.status})`;
    const code =
      typeof payload === "object" && payload !== null && "code" in payload
        ? String((payload as { code: unknown }).code)
        : undefined;
    throw new ApiError(res.status, detail, code);
  }

  return payload as T;
}

// --- Domain types (mirrors the FastAPI schemas) -------------------------------

/** A question safe to show a learner — no answer key. */
export interface PublicQuestion {
  id: number;
  question: string;
  options: string[];
  skill?: string | null;
  position: number;
  source: string; // "practice" | "module"
}

export interface PublicQuiz {
  title: string;
  description: string;
  /** "mcq" (multiple choice) or "word_order" (drag-and-drop sentence builder). */
  kind?: string;
  questions: PublicQuestion[];
}

export interface GradeResult {
  question_id: number;
  source: string;
  is_correct: boolean;
  correct_answer: string;
  /** True when a word-order answer was accepted as a valid alternative order. */
  accepted_alternative?: boolean;
  explanation?: string | null;
  skill?: string | null;
  mastery?: Mastery | null;
  level: string;
  level_changed: boolean;
  xp_awarded: number;
}

export interface ChatMessage {
  id?: number | null;
  sender: string;
  text: string;
  created_at?: string | null;
  /** Coarse display hint: "text" | "quiz" | "game" | "image" | "lesson_plan" (agent bubbles). */
  kind?: string | null;
  /** The interactive card rebuilt from practice history, when applicable. */
  quiz?: PublicQuiz | null;
  /** The lesson-plan document, when this bubble introduced a plan. */
  plan?: LessonPlanInfo | null;
  /** Durable attachments (images) associated with this message. */
  attachments?: ChatAttachment[] | null;
}

/** An image the learner attaches to a chat turn (data URL). */
export interface ChatAttachment {
  name: string;
  mime: string;
  data: string;
}

/** The listening agent's start payload: one track + its graded questions. */
export interface ListeningStartResult {
  track: {
    id: string;
    title: string;
    author: string;
    mp3_url: string;
    seconds: number;
    level: number;
    topics: string[];
    source: string;
  };
  quiz: PublicQuiz;
  pick_reason: string;
}

export interface SessionSummary {
  session_id: string;
  title: string;
}

export interface ModuleQuestion {
  id: number;
  position: number;
  question: string;
  options: string[];
  answer: string | null;
  explanation?: string | null;
  skill?: string | null;
}

export interface PublicActivityResponse {
  title: string;
  module_type: string;
  level: string;
  body?: string | null;
  summary?: string | null;
  artifact?: Record<string, unknown> | null;
  published_version_id: number;
}

/** Legacy text, choice ID(s), or structured ordering/matching response. */
export type GameSubmissionAnswer = string | string[] | Record<string, string>;

/** Server-authoritative result for one public game round. No answer key. */
export interface GameRoundEvaluation {
  round_index: number;
  is_correct: boolean;
  points_awarded: number;
  total_rounds: number;
}

export interface ContentModule {
  id: number;
  title: string;
  module_type: string;
  level: string;
  topic?: string | null;
  body?: string | null;
  summary?: string | null;
  confidence: number;
  status: string;
  created_by: number;
  created_at?: string | null;
  verification?: Record<string, unknown> | null;
  questions: ModuleQuestion[];
  artifact?: Record<string, unknown> | null;
  current_version_id?: number | null;
  published_version_id?: number | null;
  share_token?: string | null;
}

/** Persistent AI Studio project linked to one content module and chat session. */
export interface StudioProject {
  id: number;
  owner_id: number;
  content_module_id: number | null;
  kind?: string;
  chat_session_id: string;
  title: string;
  status: string;
  /** Accumulated requirement state (owner-scoped, read-only). */
  requirements?: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface StudioVersion {
  id: number;
  version_number: number;
  description: string | null;
  created_at: string;
  is_current: boolean;
  is_published: boolean;
  origin: string;
  job_id?: string | null;
  job_status?: string | null;
}

export interface StudioVersionDetail extends StudioVersion {
  module_id: number;
  module_type: string;
  artifact: Record<string, unknown> | null;
}

export interface StudioAppVersion {
  id: number;
  project_id: number;
  version_number: number;
  template_version: string;
  artifact_key: string | null;
  build_status: string;
  description: string | null;
  is_current: boolean;
  created_at: string;
}

export interface StudioAppPublication {
  published: boolean;
  share_token: string | null;
  published_version_id: number | null;
  published_version_number: number | null;
  current_version_id: number | null;
  current_version_number: number | null;
  is_current_published: boolean;
  url?: string;
}

export interface StudioCatalogueGame {
  id: string;
  name: string;
  category: string;
  skill: string;
  mechanic: string;
  renderer: string;
  evaluation: string;
  learner_input: string;
  implementation_status: string;
}

export interface StudioAppPublicInfo {
  project_id: number;
  title: string;
  published_version_id: number;
  published_version_number: number;
}

export interface StudioAppSourceFileInfo {
  path: string;
  size_bytes: number | null;
  editable: boolean;
}

export interface StudioAppSourceFile {
  path: string;
  content: string;
  editable: boolean;
}

export interface StudioAppSourceEditResult {
  ok: boolean;
  job_id: string;
  version_id: number | null;
  version_number?: number | null;
  error_code: string | null;
  deduplicated?: boolean;
}

export interface StudioAppPreviewUrl {
  url: string;
  expires_at: number;
  version_id: number;
  version_number: number;
}

export interface StudioVersionRestore {
  module_id: number;
  previous_version_id: number;
  new_version_id: number;
  new_version_number: number;
  artifact: Record<string, unknown> | null;
}

export interface StudioJob {
  id: string;
  project_id: number;
  owner_id: number;
  user_message_id: number;
  job_type: string;
  status: string;
  idempotency_key: string;
  base_module_id: number | null;
  base_version_id: number | null;
  result_module_id: number | null;
  result_version_id: number | null;
  error_code: string | null;
  error_message: string | null;
  attempt_count: number;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface StudioJobEvent {
  seq: number;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
  /** True when retention purged events after the client's cursor: the
   * returned range is incomplete and must not be treated as delivered. */
  cursor_gap?: boolean;
}

export interface StudioProjectInput {
  title: string;
  kind?: "artifact" | "app";
  content_module_id?: number | null;
  chat_session_id?: string | null;
  status?: string;
}

export interface Mastery {
  skill: string;
  score: number;
  attempts: number;
  correct: number;
}

// --- 8C self-improvement console ------------------------------------------------

export interface PromptVersionInfo {
  id: number | null;
  key: string;
  version: number;
  template: string;
  notes?: string | null;
  active: boolean;
}

export interface PolicyVersionInfo {
  id: number;
  version: number;
  params: { difficulty_bias?: Record<string, number> } & Record<string, unknown>;
  note?: string | null;
  active: boolean;
}

export interface EvalCheck {
  check: string;
  passed: boolean;
  detail?: string;
}

export interface EvalRunInfo {
  id: number;
  case_id: number;
  case_name: string;
  passed: boolean;
  score: number;
  judge_score?: number | null;
  checks: EvalCheck[];
  created_at?: string | null;
}

export interface EvalCaseStat {
  case_id: number;
  case_name: string;
  runs: number;
  passed: number;
  last_score?: number | null;
}

export interface EvalSummary {
  total_runs: number;
  passed: number;
  avg_score?: number | null;
  cases: EvalCaseStat[];
  recent: EvalRunInfo[];
}

export interface FeedbackSummary {
  window_days: number;
  total: number;
  by_kind: Record<string, number>;
  by_skill: Record<string, Record<string, number>>;
  recent: Array<{
    id: number;
    kind: string;
    skill?: string | null;
    context?: Record<string, unknown> | null;
    created_at?: string | null;
  }>;
}

export interface ImprovementProposal {
  id: number;
  kind: string;
  status: "proposed" | "applied_automatically" | "applied" | "rejected";
  rationale: string;
  evidence?: Record<string, unknown> | null;
  payload?: { skill?: string; key?: string } & Record<string, unknown> | null;
  applied_prompt_version_id?: number | null;
  applied_policy_version_id?: number | null;
  decided_at?: string | null;
  created_at?: string | null;
}

export interface ImprovementsSnapshot {
  prompts: PromptVersionInfo[];
  policy: PolicyVersionInfo[];
  evals: EvalSummary;
  feedback: FeedbackSummary;
  proposals: ImprovementProposal[];
}

export interface ReflectResult {
  created: number;
  applied_automatically: number;
  policy_version_id?: number | null;
  proposals: Array<{ id: number; kind: string; status: string; rationale: string }>;
}

export interface EvalRunResult {
  runs: number;
  passed: number;
  avg_score?: number | null;
  run_ids?: number[];
}

/** Handle for a full eval suite started in the background (HTTP 202). */
export interface EvalBatchStart {
  batch_id: number;
  status: "running" | "done" | "error";
  cases_total: number;
  cases_done: number;
  results: EvalRunResult | null;
  error: string | null;
}

/** Either the legacy synchronous result or a background batch handle. */
export type EvalRunReply = EvalRunResult | EvalBatchStart;

export function isEvalBatchStart(reply: EvalRunReply): reply is EvalBatchStart {
  return "batch_id" in reply;
}

export interface Progress {
  total_attempts: number;
  correct_attempts: number;
  accuracy: number;
  streak: number;
  xp: number;
  skills: Mastery[];
}

/** One graded answer as returned by `GET /progress/attempts`. */
export interface AttemptRecord {
  id: number;
  skill?: string | null;
  given_answer?: string | null;
  is_correct: boolean;
  created_at?: string | null;
}

/** A weak skill singled out by the agent's review (`GET /progress/analysis`). */
export interface FocusSkill {
  skill: string;
  score: number;
  correct: number;
  attempts: number;
  tip: string;
  practice_prompt: string;
}

/** Recent wrong answer inside the agent's review. */
export interface MissRecord {
  id: number;
  skill?: string | null;
  given_answer?: string | null;
  created_at?: string | null;
}

/** The agent's performance review: failure summary + level-appropriate advice. */
export interface ProgressAnalysis {
  has_data: boolean;
  accuracy: number;
  total_attempts: number;
  correct_attempts: number;
  summary: string;
  focus_skills: FocusSkill[];
  recent_misses: MissRecord[];
  next_best_prompt?: string | null;
}

export interface Classroom {
  id: number;
  name: string;
  description?: string | null;
  join_code: string;
  teacher_id: number;
  created_at?: string | null;
  learner_count: number;
  assignment_count: number;
}

export interface Assignment {
  id: number;
  class_id: number;
  class_name: string;
  module_id: number;
  module_title: string;
  module_type: string;
  level: string;
  due_at?: string | null;
  status: string;
  created_at?: string | null;
  question_count: number;
  learner_count: number;
  completion_rate: number;
}

export interface StudentAssignment {
  id: number;
  class_id: number;
  class_name: string;
  module_id: number;
  module_title: string;
  module_type: string;
  level: string;
  due_at?: string | null;
  status: string;
  question_count: number;
  attempts: number;
  correct: number;
  accuracy: number;
  completed: boolean;
}

export interface RosterEntry {
  learner_id: number;
  name: string;
  email: string;
  level: string;
  attempts: number;
  correct: number;
  accuracy: number;
}

export interface SkillStat {
  skill: string;
  learners: number;
  avg_score: number;
  attempts: number;
}

export interface ItemDifficulty {
  question_id: number;
  module_id: number;
  module_title: string;
  question: string;
  skill?: string | null;
  attempts: number;
  correct: number;
  accuracy: number;
}

export interface AtRiskStudent {
  learner_id: number;
  name: string;
  attempts: number;
  accuracy: number;
  weakest_skill?: string | null;
}

export interface ClassAnalytics {
  class_id: number;
  name: string;
  learner_count: number;
  assignment_count: number;
  total_attempts: number;
  avg_accuracy: number;
  completion_rate: number;
  skills: SkillStat[];
  hardest_items: ItemDifficulty[];
  at_risk: AtRiskStudent[];
  roster: RosterEntry[];
}

export interface AuditLogEntry {
  id: number;
  actor_id?: number | null;
  action: string;
  target_type?: string | null;
  target_id?: string | null;
  detail?: string | null;
  created_at?: string | null;
}

export interface AdminStats {
  total_users: number;
  users_by_role: Record<string, number>;
  total_modules: number;
  modules_by_status: Record<string, number>;
  published_modules: number;
  total_attempts: number;
  total_classes: number;
  agent_runs_today: number;
  tokens_today: number;
}

export interface AdminUserList {
  total: number;
  items: AuthUser[];
}

export interface UsageRow {
  day: string;
  runs: number;
  prompt_tokens: number;
  completion_tokens: number;
}

export interface UserUsageRow {
  user_id: number;
  name: string;
  email: string;
  role: string;
  level: string;
  runs: number;
  prompt_tokens: number;
  completion_tokens: number;
  tokens_total: number;
  chat_messages: number;
  attempts: number;
  last_activity: string | null;
}

export interface AgentRunEntry {
  id: number;
  flow: string;
  step: string;
  agent: string;
  status: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  module_id: number | null;
  detail: string | null;
  created_at: string;
}

export interface ConversationMessage {
  id: number;
  session_id: string;
  sender: string;
  kind: string | null;
  text: string;
  quiz_group: string | null;
  created_at: string;
}

export interface StreamHandlers {
  /** Correlates browser timings with the backend `chat_turn` log. */
  onRequestId?: (requestId: string) => void;
  onStatus?: (text: string, data?: Record<string, unknown>) => void;
  onDelta?: (text: string, data?: Record<string, unknown>) => void;
  onQuiz?: (quiz: PublicQuiz) => void;
  onPlan?: (plan: LessonPlanInfo) => void;
  onClarification?: (data: Record<string, unknown>) => void;
  onArtifact?: (data: Record<string, unknown>) => void;
  onVersion?: (data: Record<string, unknown>) => void;
  onPreviewReady?: (data: Record<string, unknown>) => void;
  onEvent?: (event: string, data: Record<string, unknown>) => void;
  onEventId?: (eventId: string) => void;
  onDone?: (text: string) => void;
  onError?: (
    message: string,
    code?: string,
    data?: Record<string, unknown>,
  ) => void;
}

/** One stage of a teacher lesson plan (chat plan card). */
export interface PlanStageInfo {
  name: string;
  interaction?: string;
  minutes?: number | null;
  teacher_action?: string;
  learner_activity?: string;
  instructions?: string[];
}

export interface PlanProblemInfo {
  problem: string;
  fallback: string;
}

/** The teacher lesson-plan document (API `LessonPlan`). */
export interface LessonPlanInfo {
  title: string;
  description?: string;
  text_response?: string;
  kind: "lesson_plan";
  level?: string;
  duration_minutes?: number | null;
  objectives?: string[];
  materials?: string[];
  stages?: PlanStageInfo[];
  board_plan?: string[];
  assessment?: string[];
  anticipated_problems?: PlanProblemInfo[];
  extension?: string[];
}

const API = "/api/v1";

/** Options for one SSE request, including resume coordinates for Studio jobs. */
interface StreamOptions {
  lastEventId?: string;
  totalMs?: number;
  /**
   * Durable Studio job this stream belongs to. When the stream ends without a
   * terminal event the client resumes *that* job (replaying only the events it
   * missed) instead of reporting a cut-off reply or starting a duplicate job.
   */
  reconnect?: { jobId?: string; projectId?: number };
}

/** How many times one send may resume its durable job before giving up. */
const STREAM_RESUME_ATTEMPTS = 4;

/**
 * POST an SSE request and dispatch parsed events. EventSource can't POST or set
 * an Authorization header, so we read the response body stream ourselves.
 *
 * Liveness rules (figure 10: "keeps thinking; no response"):
 * - The server pings SSE comments every few seconds while the model thinks, so
 *   any real silence here means the connection is dead: abort and surface it.
 * - A stream that ends WITHOUT a done/error event (proxy cut, hiccup) is never
 *   treated as a silent success. For durable Studio jobs it resumes the same
 *   job from Last-Event-ID (no duplicates, no new job) and only then reports
 *   that job's durable outcome; a plain chat stream still surfaces the cut-off.
 */
async function streamRequest(
  path: string,
  body: unknown,
  handlers: StreamHandlers,
  options: StreamOptions = {},
): Promise<void> {
  const tokens = getTokens();
  const authHeader: Record<string, string> = tokens?.access_token
    ? { Authorization: `Bearer ${tokens.access_token}` }
    : {};
  const controller = new AbortController();
  const requestId = beginChatRequest();
  handlers.onRequestId?.(requestId);
  const SILENCE_MS = 35_000; // server pings ~every 8s; anything longer means death
  // Durable Studio jobs pass Infinity: the server terminates the stream at
  // job completion (and pings while waiting), so an arbitrary client-side
  // total cap only aborts legitimate long generations.
  const TOTAL_MS = options.totalMs ?? 8 * 60 * 1000;
  const state = {
    startedAt: Date.now(),
    lastBytesAt: Date.now(),
    terminated: false,
    sawTerminator: false,
    jobId: options.reconnect?.jobId ?? "",
    projectId: options.reconnect?.projectId,
    lastEventId: options.lastEventId ?? "",
    resumes: 0,
  };

  const finish = (message: string, code?: string): void => {
    if (state.terminated) return;
    state.terminated = true;
    controller.abort();
    handlers.onError?.(message, code);
  };

  const watchdog = setInterval(() => {
    if (
      Date.now() - state.lastBytesAt > SILENCE_MS ||
      Date.now() - state.startedAt > TOTAL_MS
    ) {
      finish("The AI was taking unusually long and the reply was stopped — please try again.");
    }
  }, 4_000);

  /**
   * Dispatch one event frame; shared by the live stream and recovery.
   * Returns false when the frame belonged to a purged-gap replay and was
   * deliberately not delivered (caller must reconcile durable state).
   */
  const dispatch = (
    eventName: string,
    data: Record<string, unknown>,
    eventId: string,
  ): boolean => {
    if (data.cursor_gap === true) return false;
    if (typeof data.job_id === "string" && data.job_id) state.jobId = data.job_id;
    if (eventId) state.lastEventId = eventId;
    // A parsed event frame: comment heartbeats never reach this point.
    markChatEvent(requestId, "first_sse_event");
    if (eventName === "status") handlers.onStatus?.(String(data.text ?? ""), data);
    else if (eventName === "delta") {
      // Only real assistant text counts, never a status or heartbeat.
      if (String(data.text ?? "").trim()) {
        markChatEvent(requestId, "first_assistant_content");
      }
      handlers.onDelta?.(String(data.text ?? ""), data);
    }
    else if (eventName === "quiz") handlers.onQuiz?.(data as unknown as PublicQuiz);
    else if (eventName === "plan") handlers.onPlan?.(data as unknown as LessonPlanInfo);
    else if (eventName === "clarification") handlers.onClarification?.(data);
    else if (eventName === "artifact") handlers.onArtifact?.(data);
    else if (eventName === "version") handlers.onVersion?.(data);
    else if (eventName === "preview_ready") handlers.onPreviewReady?.(data);
    else if (eventName === "done") {
      state.sawTerminator = true;
      handlers.onDone?.(String(data.text ?? ""));
    } else if (eventName === "error") {
      state.sawTerminator = true;
      handlers.onError?.(
        String(data.detail ?? "Agent error"),
        data.code as string | undefined,
        data,
      );
    }
    handlers.onEvent?.(eventName, data);
    if (eventId) handlers.onEventId?.(eventId);
    return true;
  };

  /** Job id to resume: from events/headers, else the project's active job. */
  const resolveJobId = async (): Promise<string> => {
    if (state.jobId) return state.jobId;
    if (state.projectId == null) return "";
    try {
      const res = await fetch(
        `${API}/studio/projects/${state.projectId}/jobs/active`,
        { headers: { Accept: "application/json", ...authHeader }, signal: controller.signal },
      );
      if (res.ok) {
        const job = (await res.json()) as StudioJob | null;
        if (job?.id) {
          state.jobId = job.id;
          return job.id;
        }
      }
    } catch {
      /* the connection is already gone; the caller reports it */
    }
    return "";
  };

  /**
   * Last-resort recovery: replay the events this stream never received (they
   * are seq-ordered in the database, so nothing is duplicated), then report the
   * job's own durable terminal state instead of a generic "stream cut off".
   * Returns true once a terminal event has been dispatched.
   */
  const recoverFromJob = async (jobId: string): Promise<boolean> => {
    const after = Number(state.lastEventId.split(":").pop() ?? "0") || 0;
    let hadGap: boolean | undefined;
    try {
      const res = await fetch(
        `${API}/studio/jobs/${encodeURIComponent(jobId)}/events?after=${after}`,
        { headers: { Accept: "application/json", ...authHeader }, signal: controller.signal },
      );
      if (res.ok) {
        const events = (await res.json()) as StudioJobEvent[];
        const list = Array.isArray(events) ? events : [];
        // Expired cursor: retention purged events after our cursor. The
        // returned range is incomplete by definition — do NOT dispatch it
        // as if delivered; reconcile from durable job/project state below.
        hadGap = list.some((event) => event.cursor_gap === true);
        if (!hadGap) {
          for (const event of list) {
            dispatch(event.event_type, event.payload ?? {}, `${jobId}:${event.seq}`);
            if (state.sawTerminator) return true;
          }
        } else {
          // Advance the cursor past the purged range so later resumes
          // continue from the newest surviving event, not the stale one.
          const last = list[list.length - 1];
          if (last) state.lastEventId = `${jobId}:${last.seq}`;
        }
      }
    } catch {
      /* fall through to the durable status below */
    }
    try {
      const res = await fetch(`${API}/studio/jobs/${encodeURIComponent(jobId)}`, {
        headers: { Accept: "application/json", ...authHeader },
        signal: controller.signal,
      });
      if (!res.ok) return false;
      const job = (await res.json()) as StudioJob;
      if (job.status === "succeeded" || job.status === "awaiting_clarification") {
        handlers.onDone?.("");
        return true;
      }
      if (job.status === "failed") {
        // The real, durable failure — never a generic cut-off message.
        handlers.onError?.(
          job.error_message || "Generation failed. Please retry.",
          job.error_code ?? undefined,
        );
        return true;
      }
      return false; // queued/running: still no terminal state to report
    } catch {
      return false;
    }
  };

  let nextPath = path;
  let nextBody = body;
  let nextLastEventId = options.lastEventId;

  try {
    for (;;) {
      const res = await fetch(nextPath, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream",
          // Same id the backend uses in its chat_turn timing log.
          "X-Request-ID": requestId,
          ...(nextLastEventId ? { "Last-Event-ID": nextLastEventId } : {}),
          ...authHeader,
        },
        body: nextBody == null ? undefined : JSON.stringify(nextBody),
        signal: controller.signal,
      });
      // The server names the durable job before the first event, so a stream
      // that dies immediately can still be resumed instead of duplicated.
      const headerJobId = res.headers.get("x-studio-job-id");
      if (headerJobId) state.jobId = headerJobId;

      if (!res.ok || !res.body) {
        let detail = `Request failed (${res.status})`;
        try {
          const payload = await res.json();
          if (payload?.detail !== undefined) detail = describeError(payload.detail, res.status);
        } catch {
          /* not JSON */
        }
        if (res.status === 401) {
          state.terminated = true;
          clearInterval(watchdog);
          clearSession();
          if (typeof window !== "undefined") window.location.href = "/login";
          return;
        }
        state.terminated = true;
        clearInterval(watchdog);
        handlers.onError?.(detail);
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        state.lastBytesAt = Date.now();
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? "";
        for (const frame of frames) {
          let eventName = "message";
          let eventId = "";
          let dataLine = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            else if (line.startsWith("id:")) eventId = line.slice(3).trim();
            else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
          }
          if (!dataLine) continue;
          let data: Record<string, unknown> = {};
          try {
            data = JSON.parse(dataLine) as Record<string, unknown>;
          } catch {
            continue;
          }
          // A purged-gap replay frame is never delivered as complete:
          // abort this stream and reconcile from durable job state.
          if (!dispatch(eventName, data, eventId)) {
            const recovered = state.jobId
              ? await recoverFromJob(state.jobId).catch(() => false)
              : false;
            if (recovered) {
              state.terminated = true;
              return;
            }
            finish(
              "Some earlier updates expired before they could be loaded. Refresh the page to load the latest state.",
            );
            return;
          }
          if (state.sawTerminator) return;
        }
      }

      if (state.sawTerminator) return;

      // The stream ended without a terminal event: resume the durable job.
      state.resumes += 1;
      const jobId = await resolveJobId();
      if (jobId && state.resumes <= STREAM_RESUME_ATTEMPTS) {
        // Last-Event-ID replays only what is missing — no duplicates, and no
        // second job is created for the same message.
        nextPath = `${API}/studio/jobs/${encodeURIComponent(jobId)}/stream`;
        nextBody = null;
        nextLastEventId = state.lastEventId || undefined;
        state.lastBytesAt = Date.now();
        continue;
      }
      if (jobId) {
        const recovered = await recoverFromJob(jobId);
        if (recovered) {
          state.terminated = true;
          return;
        }
      }
      finish(
        state.jobId
          ? "The connection dropped before the reply finished. Refresh the page to load it, or send the message again."
          : "The reply stream was cut off before it finished — please try again.",
      );
      return;
    }
  } catch (err) {
    if (!state.terminated) {
      // A resume attempt that could not connect still owns a durable job:
      // replay its events before reporting anything.
      if (state.resumes > 0 && state.jobId) {
        const recovered = await recoverFromJob(state.jobId).catch(() => false);
        if (recovered) {
          state.terminated = true;
          return;
        }
      }
      finish(`Connection error: ${(err as Error)?.message ?? String(err)}`);
    }
  } finally {
    clearInterval(watchdog);
    markChatEvent(requestId, "response_completed");
  }
}

export const api = {
  // --- auth ---
  signup(input: {
    name: string;
    email: string;
    password: string;
    role: string;
    /** Learner-only; teachers omit it and the server keeps its default. */
    level?: string;
  }): Promise<AuthUser> {
    return request<AuthUser>(`${API}/auth/signup`, { method: "POST", body: input, auth: false });
  },

  async login(email: string, password: string): Promise<{ tokens: TokenPair; user: AuthUser }> {
    const res = await request<{ message: string; tokens: TokenPair; user: AuthUser }>(
      `${API}/auth/login`,
      { method: "POST", body: { email, password }, auth: false },
    );
    return { tokens: res.tokens, user: res.user };
  },

  me(): Promise<AuthUser> {
    return request<AuthUser>(`${API}/auth/me`);
  },

  /** Ask the server to clear the httpOnly refresh cookie (fire-and-forget). */
  async logout(): Promise<void> {
    // Best-effort: even if the network hiccups, the local session is cleared.
    try {
      await request<{ message: string }>(`${API}/auth/logout`, { method: "POST", auth: false });
    } catch {
      /* ignore */
    }
  },

  updateMe(
    input: Partial<Pick<AuthUser, "name" | "level" | "level_locked" | "goals" | "interests">>,
  ): Promise<AuthUser> {
    return request<AuthUser>(`${API}/users/me`, { method: "PATCH", body: input });
  },

  /** Download everything ASSET stores about the current user (JSON). */
  exportMyData(): Promise<Record<string, unknown>> {
    return request<Record<string, unknown>>(`${API}/users/me/export`);
  },

  /** Irreversibly erase the current user's account and personal data. */
  deleteMyAccount(): Promise<{ message: string; erased: Record<string, number> }> {
    return request<{ message: string; erased: Record<string, number> }>(
      `${API}/users/me`,
      { method: "DELETE" },
    );
  },

  // --- chat ---
  chat: {
    sessions(): Promise<SessionSummary[]> {
      return request<SessionSummary[]>(`${API}/chat/sessions`);
    },
    messages(sessionId: string): Promise<ChatMessage[]> {
      return request<ChatMessage[]>(`${API}/chat/sessions/${encodeURIComponent(sessionId)}/messages`);
    },
    deleteSession(sessionId: string): Promise<void> {
      return request<void>(`${API}/chat/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
    },
    stream(
      text: string,
      sessionId: string,
      handlers: StreamHandlers,
      attachment?: ChatAttachment | null,
    ): Promise<void> {
      return streamRequest(
        `${API}/chat/stream`,
        { text, session_id: sessionId, attachment: attachment ?? null },
        handlers,
        // The backend bounds the turn itself and pings every few seconds; a
        // fixed client-side total cap only aborts valid long-running work.
        { totalMs: Number.POSITIVE_INFINITY },
      );
    },
  },

  // --- quiz (server-side grading) ---
  quiz: {
    answerPractice(questionId: number, selected: string): Promise<GradeResult> {
      return request<GradeResult>(`${API}/quiz/practice/${questionId}/answer`, {
        method: "POST",
        body: { selected },
      });
    },
    answerModule(questionId: number, selected: string, publishedVersionId: number): Promise<GradeResult> {
      return request<GradeResult>(`${API}/quiz/modules/${questionId}/answer`, {
        method: "POST",
        body: { selected, published_version_id: publishedVersionId },
      });
    },
  },

  // --- listening (the listening agent's pick) ---
  listening: {
    start(): Promise<ListeningStartResult> {
      return request<ListeningStartResult>(`${API}/listening/start`, { method: "POST" });
    },
  },

  // --- feedback (8D signal capture) ---
  feedback: {
    send(input: {
      kind: "thumb_up" | "thumb_down" | "explain_again";
      skill?: string | null;
      context?: Record<string, unknown> | null;
    }): Promise<{ id: number; kind: string }> {
      return request<{ id: number; kind: string }>(`${API}/feedback`, {
        method: "POST",
        body: input,
      });
    },
  },

  // --- improvements (8C self-improvement console: prompts/policy/evals) ---
  improvements: {
    snapshot(): Promise<ImprovementsSnapshot> {
      return request<ImprovementsSnapshot>(`${API}/agents/improvements/snapshot`);
    },
    reflect(): Promise<ReflectResult> {
      return request<ReflectResult>(`${API}/agents/improvements/reflect`, { method: "POST" });
    },
    decide(input: {
      proposal_id: number;
      decision: "apply" | "reject";
      template?: string;
      notes?: string;
    }): Promise<{ id: number; status: string }> {
      return request<{ id: number; status: string }>(`${API}/agents/improvements/decide`, {
        method: "POST",
        body: input,
      });
    },
    activatePrompt(key: string, version: number): Promise<{ id: number | null; key: string; version: number; active: boolean }> {
      return request<{ id: number | null; key: string; version: number; active: boolean }>(
        `${API}/agents/prompts/activate`,
        { method: "POST", body: { key, version } },
      );
    },
    runEvals(input: { limit?: number; judge?: boolean } = {}): Promise<EvalRunReply> {
      return request<EvalRunReply>(`${API}/agents/evals/run`, { method: "POST", body: input });
    },
    evalBatch(batchId: number): Promise<EvalBatchStart> {
      return request<EvalBatchStart>(`${API}/agents/evals/run/${batchId}`);
    },
  },

  // --- proficiency test (learner) ---
  proficiencyTest: {
    generate(): Promise<{ questions: Array<{ id: number; level: string; question: string; options: string[]; answer: string; explanation: string }> }> {
      return request<{ questions: Array<{ id: number; level: string; question: string; options: string[]; answer: string; explanation: string }> }>(
        `${API}/users/proficiency-test/generate`,
        { method: "POST" },
      );
    },
    score(answers: Array<{ level: string; correct: boolean }>): Promise<{ level: string; message: string }> {
      return request<{ level: string; message: string }>(
        `${API}/users/proficiency-test/score`,
        { method: "POST", body: { answers } },
      );
    },
  },

  // --- persistent AI Studio projects ---
  studio: {
    projects(): Promise<StudioProject[]> {
      return request<StudioProject[]>(`${API}/studio/projects`);
    },
    project(projectId: number): Promise<StudioProject> {
      return request<StudioProject>(`${API}/studio/projects/${projectId}`);
    },
    createProject(input: StudioProjectInput): Promise<StudioProject> {
      return request<StudioProject>(`${API}/studio/projects`, {
        method: "POST",
        body: input,
      });
    },
    updateProject(projectId: number, input: Partial<StudioProjectInput>): Promise<StudioProject> {
      return request<StudioProject>(`${API}/studio/projects/${projectId}`, {
        method: "PATCH",
        body: input,
      });
    },
    messages(projectId: number): Promise<ChatMessage[]> {
      return request<ChatMessage[]>(`${API}/studio/projects/${projectId}/messages`);
    },
    versions(projectId: number): Promise<StudioVersion[]> {
      return request<StudioVersion[]>(`${API}/studio/projects/${projectId}/versions`);
    },
    version(projectId: number, versionId: number): Promise<StudioVersionDetail> {
      return request<StudioVersionDetail>(
        `${API}/studio/projects/${projectId}/versions/${versionId}`,
      );
    },
    restoreVersion(projectId: number, versionId: number): Promise<StudioVersionRestore> {
      return request<StudioVersionRestore>(
        `${API}/studio/projects/${projectId}/versions/${versionId}/restore`,
        { method: "POST" },
      );
    },
    appVersions(projectId: number): Promise<StudioAppVersion[]> {
      return request<StudioAppVersion[]>(`${API}/studio/projects/${projectId}/app/versions`);
    },
    appPublication(projectId: number): Promise<StudioAppPublication> {
      return request<StudioAppPublication>(`${API}/studio/projects/${projectId}/app/publication`);
    },
    publishApp(projectId: number, versionId?: number | null): Promise<StudioAppPublication> {
      const qs = versionId != null ? `?version_id=${versionId}` : "";
      return request<StudioAppPublication>(`${API}/studio/projects/${projectId}/app/publish${qs}`, {
        method: "POST",
      });
    },
    unpublishApp(projectId: number): Promise<StudioAppPublication> {
      return request<StudioAppPublication>(`${API}/studio/projects/${projectId}/app/unpublish`, {
        method: "POST",
      });
    },
    gamesCatalogue(): Promise<{ games: StudioCatalogueGame[] }> {
      return request<{ games: StudioCatalogueGame[] }>(`${API}/studio/games/catalogue`);
    },
    publicAppInfo(shareToken: string): Promise<StudioAppPublicInfo> {
      return request<StudioAppPublicInfo>(
        `${API}/studio/public/apps/${encodeURIComponent(shareToken)}/info`,
        { auth: false },
      );
    },
    attemptToken(projectId: number): Promise<{ attempt_token: string; project_id: number; version_id: number; expires_at: number }> {
      return request(`${API}/studio/projects/${projectId}/app/attempt-token`, { method: "POST" });
    },
    submitGradedAttempt(
      shareToken: string,
      capability: string,
      payload: { idempotency_key: string; answers: Array<{ round_index: number; answer: unknown }> },
    ): Promise<Record<string, unknown>> {
      return request(`${API}/studio/public/apps/${encodeURIComponent(shareToken)}/attempts/graded`, {
        method: "POST",
        body: payload,
        headers: { "X-Attempt-Token": capability },
      });
    },
    appSourceFiles(
      projectId: number,
      versionId: number,
    ): Promise<{ version_id: number; version_number: number; files: StudioAppSourceFileInfo[] }> {
      return request(`${API}/studio/projects/${projectId}/app/versions/${versionId}/source-files`);
    },
    appSourceFile(
      projectId: number,
      versionId: number,
      path: string,
    ): Promise<StudioAppSourceFile> {
      return request(`${API}/studio/projects/${projectId}/app/versions/${versionId}/source-files/${path}`);
    },
    saveAppSourceEdit(
      projectId: number,
      versionId: number,
      payload: { idempotency_key: string; edits: Record<string, string> },
    ): Promise<StudioAppSourceEditResult> {
      return request(`${API}/studio/projects/${projectId}/app/versions/${versionId}/source-edits`, {
        method: "POST",
        body: payload,
      });
    },
    appPreviewUrl(projectId: number, versionId: number): Promise<StudioAppPreviewUrl> {
      return request<StudioAppPreviewUrl>(
        `${API}/studio/projects/${projectId}/app/versions/${versionId}/preview-url`,
        { method: "POST" },
      );
    },
    activeJob(projectId: number): Promise<StudioJob | null> {
      return request<StudioJob | null>(`${API}/studio/projects/${projectId}/jobs/active`);
    },
    job(jobId: string): Promise<StudioJob> {
      return request<StudioJob>(`${API}/studio/jobs/${encodeURIComponent(jobId)}`);
    },
    jobEvents(jobId: string, after = 0): Promise<StudioJobEvent[]> {
      return request<StudioJobEvent[]>(
        `${API}/studio/jobs/${encodeURIComponent(jobId)}/events?after=${after}`,
      );
    },
    streamMessage(
      projectId: number,
      text: string,
      handlers: StreamHandlers,
      idempotencyKey?: string,
    ): Promise<void> {
      return streamRequest(
        `${API}/studio/projects/${projectId}/stream`,
        { text, idempotency_key: idempotencyKey ?? null },
        handlers,
        {
          totalMs: Number.POSITIVE_INFINITY,
          reconnect: { projectId },
        },
      );
    },
    streamJob(
      jobId: string,
      handlers: StreamHandlers,
      lastEventId?: string,
    ): Promise<void> {
      return streamRequest(
        `${API}/studio/jobs/${encodeURIComponent(jobId)}/stream`,
        {},
        handlers,
        {
          lastEventId,
          totalMs: Number.POSITIVE_INFINITY,
          reconnect: { jobId },
        },
      );
    },
  },

  // --- content ---
  content: {
    list(params: { mine?: boolean; status?: string } = {}): Promise<ContentModule[]> {
      const query = new URLSearchParams();
      if (params.mine) query.set("mine", "true");
      if (params.status) query.set("status_filter", params.status);
      const qs = query.toString();
      return request<ContentModule[]>(`${API}/content${qs ? `?${qs}` : ""}`);
    },
    publicActivity(token: string): Promise<PublicActivityResponse> {
      return request<PublicActivityResponse>(`${API}/content/public/activities/${encodeURIComponent(token)}`, { auth: false });
    },
   evaluateGameRound(token: string, roundIndex: number, answer: GameSubmissionAnswer, publishedVersionId: number): Promise<GameRoundEvaluation> {
      return request<GameRoundEvaluation>(
        `${API}/content/public/activities/${encodeURIComponent(token)}/game/rounds/${roundIndex}/submit`,
        { method: "POST", body: { answer, published_version_id: publishedVersionId }, auth: false },
      );
    },
   startAssessment(token: string, publishedVersionId: number): Promise<AssessmentStartResponse> {
      return request<AssessmentStartResponse>(`${API}/content/public/activities/${encodeURIComponent(token)}/attempts`, {
        method: "POST",
        body: { published_version_id: publishedVersionId },
      });
    },
   submitAssessment(attemptId: number, answers: { question_id: string; answer: string }[]): Promise<AssessmentAttemptResponse> {
      return request<AssessmentAttemptResponse>(`${API}/content/assessment-attempts/${attemptId}/submit`, { method: "POST", body: { answers } });
    },
    get(moduleId: number): Promise<ContentModule> {
      return request<ContentModule>(`${API}/content/${moduleId}`);
    },
    publish(moduleId: number): Promise<ContentModule> {
      return request<ContentModule>(`${API}/content/${moduleId}/publish`, { method: "POST" });
    },
   getShare(moduleId: number): Promise<{ share_token: string; published_version_id: number | null }> {
      return request<{ share_token: string; published_version_id: number | null }>(`${API}/content/${moduleId}/share`);
    },
   setStatus(moduleId: number, status: string): Promise<ContentModule> {
      return request<ContentModule>(`${API}/content/${moduleId}/status`, {
        method: "POST",
        body: { status },
      });
    },
  },

  // --- progress ---
  progress: {
    me(): Promise<Progress> {
      return request<Progress>(`${API}/progress/me`);
    },
    attempts(limit = 20): Promise<AttemptRecord[]> {
      return request<AttemptRecord[]>(`${API}/progress/attempts?limit=${limit}`);
    },
    analysis(): Promise<ProgressAnalysis> {
      return request<ProgressAnalysis>(`${API}/progress/analysis`);
    },
  },

  // --- classroom ---
  classroom: {
    create(input: { name: string; description?: string }): Promise<Classroom> {
      return request<Classroom>(`${API}/classes`, { method: "POST", body: input });
    },
    list(): Promise<Classroom[]> {
      return request<Classroom[]>(`${API}/classes`);
    },
    assignments(classId: number): Promise<Assignment[]> {
      return request<Assignment[]>(`${API}/classes/${classId}/assignments`);
    },
    assign(classId: number, input: { module_id: number; due_at?: string | null }): Promise<Assignment> {
      return request<Assignment>(`${API}/classes/${classId}/assignments`, {
        method: "POST",
        body: input,
      });
    },
    analytics(classId: number): Promise<ClassAnalytics> {
      return request<ClassAnalytics>(`${API}/classes/${classId}/analytics`);
    },
    join(joinCode: string): Promise<Classroom> {
      return request<Classroom>(`${API}/classes/join`, {
        method: "POST",
        body: { join_code: joinCode },
      });
    },
    myAssignments(): Promise<StudentAssignment[]> {
      return request<StudentAssignment[]>(`${API}/assignments/mine`);
    },
  },

  // --- admin (admin role only) ---
  admin: {
    stats(): Promise<AdminStats> {
      return request<AdminStats>(`${API}/admin/stats`);
    },
    users(params: { role?: string; limit?: number; offset?: number } = {}): Promise<AdminUserList> {
      const query = new URLSearchParams();
      if (params.role) query.set("role", params.role);
      if (params.limit) query.set("limit", String(params.limit));
      if (params.offset) query.set("offset", String(params.offset));
      const qs = query.toString();
      return request<AdminUserList>(`${API}/admin/users${qs ? `?${qs}` : ""}`);
    },
    updateUser(userId: number, input: { role?: string; level?: string }): Promise<AuthUser> {
      return request<AuthUser>(`${API}/admin/users/${userId}`, { method: "PATCH", body: input });
    },
    modules(status?: string): Promise<ContentModule[]> {
      const qs = status ? `?status=${encodeURIComponent(status)}` : "";
      return request<ContentModule[]>(`${API}/admin/modules${qs}`);
    },
    setModuleStatus(moduleId: number, status: string): Promise<ContentModule> {
      return request<ContentModule>(`${API}/admin/modules/${moduleId}/status`, {
        method: "PATCH",
        body: { status },
      });
    },
    usage(days = 14): Promise<UsageRow[]> {
      return request<UsageRow[]>(`${API}/admin/usage?days=${days}`);
    },
    usageByUsers(days = 14): Promise<UserUsageRow[]> {
      return request<UserUsageRow[]>(`${API}/admin/usage/users?days=${days}`);
    },
    userRuns(userId: number, limit = 50): Promise<AgentRunEntry[]> {
      return request<AgentRunEntry[]>(`${API}/admin/users/${userId}/runs?limit=${limit}`);
    },
    userConversations(userId: number): Promise<ConversationMessage[]> {
      return request<ConversationMessage[]>(`${API}/admin/users/${userId}/conversations`);
    },
    async researchExport(anonymize = false): Promise<unknown> {
      return request<unknown>(`${API}/admin/research/export?anonymize=${anonymize}`);
    },
    auditLogs(limit = 100): Promise<AuditLogEntry[]> {
      return request<AuditLogEntry[]>(`${API}/admin/audit-logs?limit=${limit}`);
    },
  },
};

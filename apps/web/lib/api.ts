/**
 * Typed API client.
 *
 * All calls go through same-origin `/api/v1/*` and are proxied to FastAPI by
 * the rewrite in next.config.ts. The Authorization header is attached
 * automatically from the stored session.
 */

import { clearSession, getTokens, type AuthUser, type TokenPair } from "./auth";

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
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true } = options;
  const headers: Record<string, string> = { "Content-Type": "application/json" };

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

  if (res.status === 401 && auth) {
    clearSession();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
  }

  const contentType = res.headers.get("content-type") ?? "";
  const payload = contentType.includes("application/json") ? await res.json() : await res.text();

  if (!res.ok) {
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? String((payload as { detail: unknown }).detail)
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

export interface Question {
  id?: number | string;
  question: string;
  options: string[];
  answer: string;
  explanation?: string;
}

export interface AgentPayload {
  title: string;
  description: string;
  text_response: string;
  questions: Question[];
}

export interface TutorReply {
  sender: string;
  text: string;
  quiz: AgentPayload | null;
  meta?: Record<string, unknown> | null;
}

export interface ChatMessage {
  sender: string;
  text: string;
  created_at?: string | null;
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
  answer: string;
  explanation?: string | null;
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
  questions: ModuleQuestion[];
}

export interface Mastery {
  skill: string;
  score: number;
  attempts: number;
  correct: number;
}

export interface Progress {
  total_attempts: number;
  correct_attempts: number;
  accuracy: number;
  streak: number;
  xp: number;
  skills: Mastery[];
}

const API = "/api/v1";

export const api = {
  // --- auth ---
  signup(input: {
    name: string;
    email: string;
    password: string;
    role: string;
    level: string;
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

  updateMe(input: Partial<Pick<AuthUser, "name" | "level" | "goals" | "interests">>): Promise<AuthUser> {
    return request<AuthUser>(`${API}/users/me`, { method: "PATCH", body: input });
  },

  // --- chat ---
  chat: {
    sessions(): Promise<SessionSummary[]> {
      return request<SessionSummary[]>(`${API}/chat/sessions`);
    },
    messages(sessionId: string): Promise<ChatMessage[]> {
      return request<ChatMessage[]>(`${API}/chat/sessions/${encodeURIComponent(sessionId)}/messages`);
    },
    send(text: string, sessionId: string): Promise<TutorReply> {
      return request<TutorReply>(`${API}/chat/messages`, {
        method: "POST",
        body: { text, session_id: sessionId },
      });
    },
  },

  // --- content (teacher) ---
  content: {
    generate(input: { prompt: string; module_type: string; level: string }): Promise<ContentModule> {
      return request<ContentModule>(`${API}/content/generate`, { method: "POST", body: input });
    },
    list(params: { mine?: boolean; status?: string } = {}): Promise<ContentModule[]> {
      const query = new URLSearchParams();
      if (params.mine) query.set("mine", "true");
      if (params.status) query.set("status_filter", params.status);
      const qs = query.toString();
      return request<ContentModule[]>(`${API}/content${qs ? `?${qs}` : ""}`);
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
    record(input: {
      skill?: string;
      is_correct: boolean;
      given_answer?: string;
      session_id?: string;
      module_id?: number;
      module_question_id?: number;
    }): Promise<unknown> {
      return request(`${API}/progress/attempts`, { method: "POST", body: input });
    },
  },
};

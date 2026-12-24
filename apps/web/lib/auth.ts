/**
 * Session storage helpers.
 *
 * Only the short-lived access token lives in localStorage. The refresh token
 * is an httpOnly, SameSite=Lax cookie set by the API (see /auth/login and
 * /auth/refresh), so scripts and extensions cannot replay it. A non-httpOnly
 * marker cookie (`asset_auth`) is used purely for optimistic route gating.
 */

export type Role = "learner" | "teacher" | "admin";

export interface AuthUser {
  id: number;
  name: string;
  email: string;
  role: Role | string;
  level: string;
  /** True when the learner pinned their own level; the adaptive engine leaves it alone. */
  level_locked?: boolean;
  goals?: string | null;
  interests?: string | null;
}

export interface TokenPair {
  access_token: string;
  /** No longer issued in bodies — retained for old persisted sessions. */
  refresh_token?: string;
  token_type: string;
  expires_in: number;
}

const TOKENS_KEY = "asset_tokens";
const USER_KEY = "asset_user";
const AUTH_COOKIE = "asset_auth";

function isBrowser(): boolean {
  return typeof window !== "undefined";
}

/**
 * Build the marker-cookie string. `Secure` mirrors the API's refresh-cookie
 * posture: set exactly when the page itself is served over HTTPS (the web
 * tier cannot read backend settings; protocol is the consistent signal),
 * for both issuance and deletion so browsers reliably drop the cookie.
 */
export function buildAuthMarkerCookie(present: boolean, secure: boolean): string {
  const attrs = `path=/; samesite=lax${secure ? "; secure" : ""}`;
  return present
    ? `${AUTH_COOKIE}=1; ${attrs}; max-age=${14 * 24 * 60 * 60}`
    : `${AUTH_COOKIE}=; ${attrs}; max-age=0`;
}

/** Non-httpOnly marker cookie used only for optimistic route gating in proxy.ts. */
function setAuthCookie(present: boolean): void {
  if (!isBrowser()) return;
  document.cookie = buildAuthMarkerCookie(present, window.location.protocol === "https:");
}

export function getTokens(): TokenPair | null {
  if (!isBrowser()) return null;
  const raw = window.localStorage.getItem(TOKENS_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as TokenPair;
  } catch {
    return null;
  }
}

export function setSession(tokens: TokenPair, user: AuthUser | null): void {
  if (!isBrowser()) return;
  window.localStorage.setItem(TOKENS_KEY, JSON.stringify(tokens));
  // `user: null` preserves the stored profile — used by the silent refresh path.
  if (user) {
    window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  }
  setAuthCookie(true);
}

export function getUser(): AuthUser | null {
  if (!isBrowser()) return null;
  const raw = window.localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function setUser(user: AuthUser): void {
  if (!isBrowser()) return;
  window.localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession(): void {
  if (!isBrowser()) return;
  window.localStorage.removeItem(TOKENS_KEY);
  window.localStorage.removeItem(USER_KEY);
  setAuthCookie(false);
}

export function isAuthenticated(): boolean {
  return Boolean(getTokens()?.access_token);
}

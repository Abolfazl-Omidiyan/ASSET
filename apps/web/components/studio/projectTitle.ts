/**
 * Project-title derivation for the prompt-first Studio flow.
 *
 * A project created from the chat starts with {@link DEFAULT_PROJECT_TITLE};
 * the first user request replaces it with a concise title derived from that
 * request (the user can still rename afterwards). Titles the user chose
 * explicitly are never overwritten — callers only derive when the current
 * title is the default placeholder.
 */

export const DEFAULT_PROJECT_TITLE = "Untitled project";

const MAX_TITLE_LENGTH = 48;

/** Derive a concise project title from the first application request. */
export function deriveProjectTitle(text: string): string {
  const firstLine = text
    .split("\n")
    .map((line) => line.trim())
    .find((line) => line.length > 0);
  if (!firstLine) return DEFAULT_PROJECT_TITLE;
  const collapsed = firstLine.replace(/\s+/g, " ").trim();
  if (collapsed.length <= MAX_TITLE_LENGTH) return collapsed;
  const cut = collapsed.slice(0, MAX_TITLE_LENGTH);
  const lastSpace = cut.lastIndexOf(" ");
  return `${(lastSpace > 12 ? cut.slice(0, lastSpace) : cut).trim()}…`;
}

export function isDefaultProjectTitle(title: string | null | undefined): boolean {
  return !title || title.trim() === DEFAULT_PROJECT_TITLE;
}

/**
 * One-shot hand-off for the prompt-first home screen: the home composer
 * creates the project, stashes the first request here, and navigates; the
 * workspace loader consumes (and clears) it exactly once on mount.
 */
export function stashPendingPrompt(projectId: number, text: string): void {
  try {
    window.sessionStorage.setItem(
      `studio:pendingPrompt:${projectId}`,
      text,
    );
  } catch {
    // sessionStorage unavailable (private mode, quota) — the prompt is lost;
    // the user simply types it again in the opened workspace.
  }
}

export function consumePendingPrompt(projectId: number): string | null {
  try {
    const key = `studio:pendingPrompt:${projectId}`;
    const text = window.sessionStorage.getItem(key);
    if (text) window.sessionStorage.removeItem(key);
    return text;
  } catch {
    return null;
  }
}

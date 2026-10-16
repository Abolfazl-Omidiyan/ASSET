/** Theme catalogue + cookie name. Mirrors the i18n config style. */

export const THEME_COOKIE = "asset_theme";

export const themes = ["light", "dark"] as const;
export type Theme = (typeof themes)[number];

/** The app ships dark by default; light is opt-in via the toggle. */
export const defaultTheme: Theme = "dark";

export function isTheme(value: unknown): value is Theme {
  return value === "light" || value === "dark";
}

export const themeLabels: Record<Theme, string> = {
  light: "Light",
  dark: "Dark",
};

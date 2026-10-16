/**
 * i18n configuration — locale list, cookie name and text direction.
 *
 * The app ships with English (default) and Persian catalogs. Adding a locale is
 * a three-step change: add it to `locales`, add labels in `localeLabels`, and add
 * a catalog in `messages.ts`. Missing keys always fall back to the English
 * string passed at the call site, so partial translations are safe.
 */

export const locales = ["en", "fa"] as const;

export type Locale = (typeof locales)[number];

export const defaultLocale: Locale = "en";

/** Cookie that persists the chosen locale (read client-side, no dynamic rendering). */
export const LOCALE_COOKIE = "asset_locale";

export const localeLabels: Record<Locale, string> = {
  en: "English",
  fa: "فارسی",
};

export function isLocale(value: unknown): value is Locale {
  return typeof value === "string" && (locales as readonly string[]).includes(value);
}

/** Locales that render right-to-left. */
const RTL_LOCALES: readonly string[] = ["fa"];

/** Text direction for a locale. */
export function localeDir(locale: Locale): "ltr" | "rtl" {
  return RTL_LOCALES.includes(locale) ? "rtl" : "ltr";
}

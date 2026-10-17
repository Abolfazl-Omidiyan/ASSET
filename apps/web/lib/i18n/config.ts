/**
 * i18n configuration — English-only.
 *
 * Persian (and the RTL layout logic that came with it) was removed from the
 * product surface for efficiency and simplicity: one locale, one code path.
 * The provider keeps its provider/consumer shape, so re-introducing a locale
 * later is a three-step change: list it here, label it, add its catalog.
 */

export const locales = ["en"] as const;

export type Locale = (typeof locales)[number];

export const defaultLocale: Locale = "en";

export const localeLabels: Record<Locale, string> = {
  en: "English",
};

export function isLocale(value: unknown): value is Locale {
  return typeof value === "string" && (locales as readonly string[]).includes(value);
}

/** Text direction for the app — always LTR while English is the only locale. */
export function localeDir(): "ltr" {
  return "ltr";
}

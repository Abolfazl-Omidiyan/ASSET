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

/** Text direction for the app — always LTR while English is the only locale. */
export function localeDir(): "ltr" {
  return "ltr";
}

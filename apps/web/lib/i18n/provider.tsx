"use client";

/**
 * Client-side i18n provider — English-only surface.
 *
 * The app ships a single locale for efficiency and simplicity: `t()` resolves
 * from the English catalog (with the call-site fallback as the safety net), so
 * components keep their generic `t(key, fallback)` calls while the app carries
 * no language switcher, cookie reads or RTL bookkeeping.
 */

import { createContext, useContext, useEffect, useMemo } from "react";

import { localeDir, type Locale } from "./config";
import { messages } from "./messages";

export type Translate = (
  key: string,
  fallback?: string,
  vars?: Record<string, string | number>,
) => string;

interface I18nContextValue {
  locale: Locale;
  t: Translate;
}

const I18nContext = createContext<I18nContextValue | null>(null);

const CATALOG = messages.en as Record<string, string | undefined>;

function interpolate(template: string, vars?: Record<string, string | number>): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (_, token: string) =>
    token in vars ? String(vars[token]) : `{${token}}`,
  );
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const t = useMemo<Translate>(
    () => (key, fallback, vars) => interpolate(CATALOG[key] ?? fallback ?? key, vars),
    [],
  );

  // Keep the <html> lang/dir attributes correct for a11y (English, LTR).
  useEffect(() => {
    document.documentElement.lang = "en";
    document.documentElement.dir = localeDir();
  }, []);

  const value = useMemo<I18nContextValue>(() => ({ locale: "en", t }), [t]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used within an I18nProvider");
  return ctx;
}

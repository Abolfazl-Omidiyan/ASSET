"use client";

/**
 * Client-side i18n provider.
 *
 * The locale is read from a cookie through an external store (`useSyncExternalStore`),
 * not at server render time, so pages stay statically prerendered — no `cookies()`
 * call that would opt the whole app into dynamic rendering. The server snapshot is
 * always the default locale, so SSR and the initial hydration render agree; React
 * then re-renders with the stored locale after hydration without a mismatch.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
} from "react";

import {
  LOCALE_COOKIE,
  defaultLocale,
  isLocale,
  localeDir,
  type Locale,
} from "./config";
import { messages } from "./messages";

export type Translate = (
  key: string,
  fallback?: string,
  vars?: Record<string, string | number>,
) => string;

interface I18nContextValue {
  locale: Locale;
  t: Translate;
  setLocale: (locale: Locale) => void;
}

const I18nContext = createContext<I18nContextValue | null>(null);

function readCookie(name: string): string | undefined {
  if (typeof document === "undefined") return undefined;
  return document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`))
    ?.split("=")[1];
}

/** Minimal external store so components re-render when the locale changes. */
const localeStore = {
  listeners: new Set<() => void>(),
  subscribe(listener: () => void): () => void {
    localeStore.listeners.add(listener);
    return () => {
      localeStore.listeners.delete(listener);
    };
  },
  getSnapshot(): Locale {
    const stored = readCookie(LOCALE_COOKIE);
    return isLocale(stored) ? stored : defaultLocale;
  },
  getServerSnapshot(): Locale {
    return defaultLocale;
  },
  set(next: Locale): void {
    document.cookie = `${LOCALE_COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
    localeStore.listeners.forEach((listener) => listener());
  },
};

function interpolate(template: string, vars?: Record<string, string | number>): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (_, token: string) =>
    token in vars ? String(vars[token]) : `{${token}}`,
  );
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const locale = useSyncExternalStore(
    localeStore.subscribe,
    localeStore.getSnapshot,
    localeStore.getServerSnapshot,
  );

  // Keep the <html> lang/dir attributes in sync for a11y and correct rendering.
  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = localeDir(locale);
  }, [locale]);

  const setLocale = useCallback((next: Locale) => localeStore.set(next), []);

  const t = useCallback<Translate>(
    (key, fallback, vars) => {
      const active = (messages[locale] as Record<string, string | undefined>)[key];
      const english = (messages[defaultLocale] as Record<string, string | undefined>)[key];
      const base = active ?? english ?? fallback ?? key;
      return interpolate(base, vars);
    },
    [locale],
  );

  const value = useMemo<I18nContextValue>(
    () => ({ locale, t, setLocale }),
    [locale, t, setLocale],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used within an I18nProvider");
  return ctx;
}

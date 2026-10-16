"use client";

/**
 * Client-side theme provider.
 *
 * The choice lives in a cookie and is read through an external store (like the
 * i18n provider), so pages stay statically prerendered. `THEME_INIT_SCRIPT` runs
 * before paint to apply the stored theme, avoiding a flash; this provider keeps
 * the class in sync on later toggles.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
} from "react";

import { THEME_COOKIE, defaultTheme, isTheme, type Theme } from "./config";

interface ThemeContextValue {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function readCookie(name: string): string | undefined {
  if (typeof document === "undefined") return undefined;
  return document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`))
    ?.split("=")[1];
}

const themeStore = {
  listeners: new Set<() => void>(),
  subscribe(listener: () => void): () => void {
    themeStore.listeners.add(listener);
    return () => {
      themeStore.listeners.delete(listener);
    };
  },
  getSnapshot(): Theme {
    const stored = readCookie(THEME_COOKIE);
    return isTheme(stored) ? stored : defaultTheme;
  },
  getServerSnapshot(): Theme {
    return defaultTheme;
  },
  set(next: Theme): void {
    document.cookie = `${THEME_COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
    themeStore.listeners.forEach((listener) => listener());
  },
};

/**
 * Applies the cookie theme to <html> before React hydrates. Inlined in the
 * document head by the root layout, so the first paint already has the right
 * colours (no flash, no hydration mismatch thanks to suppressHydrationWarning).
 */
export const THEME_INIT_SCRIPT = `(function(){try{var m=document.cookie.match(/(?:^|; )${THEME_COOKIE}=(light|dark)/);var t=m?m[1]:'${defaultTheme}';var r=document.documentElement;r.classList.toggle('dark',t==='dark');r.style.colorScheme=t;}catch(e){document.documentElement.classList.add('dark');}})();`;

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const theme = useSyncExternalStore(
    themeStore.subscribe,
    themeStore.getSnapshot,
    themeStore.getServerSnapshot,
  );

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    root.style.colorScheme = theme;
  }, [theme]);

  const setTheme = useCallback((next: Theme) => themeStore.set(next), []);
  const toggleTheme = useCallback(
    () => themeStore.set(themeStore.getSnapshot() === "dark" ? "light" : "dark"),
    [],
  );

  const value = useMemo<ThemeContextValue>(
    () => ({ theme, setTheme, toggleTheme }),
    [theme, setTheme, toggleTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used within a ThemeProvider");
  return ctx;
}

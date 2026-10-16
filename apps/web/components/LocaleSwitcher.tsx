"use client";

import { Globe } from "lucide-react";

import { locales, localeLabels, type Locale } from "@/lib/i18n/config";
import { useI18n } from "@/lib/i18n/provider";

/**
 * Accessible locale picker. Persists the choice in a cookie (no page reload) and
 * re-renders translated text immediately.
 */
export default function LocaleSwitcher({ className = "" }: { className?: string }) {
  const { locale, setLocale, t } = useI18n();

  return (
    <label className={`inline-flex items-center gap-1.5 text-[11px] text-slate-400 ${className}`}>
      <Globe className="w-3.5 h-3.5" aria-hidden="true" />
      <span className="sr-only">{t("common.language", "Language")}</span>
      <select
        value={locale}
        onChange={(event) => setLocale(event.target.value as Locale)}
        aria-label={t("common.language", "Language")}
        className="bg-slate-900/80 border border-white/10 rounded-lg px-2 py-1 text-[11px] text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
      >
        {locales.map((value) => (
          <option key={value} value={value}>
            {localeLabels[value]}
          </option>
        ))}
      </select>
    </label>
  );
}

"use client";

/**
 * Shared chrome for the login / signup pages: an ambient-gradient background, a
 * brand story panel (desktop) and a centred card slot for the form. Keeps the
 * two auth screens visually identical and on-brand with the landing page.
 */

import { motion } from "framer-motion";
import { BarChart3, GraduationCap, Sparkles, Workflow } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import LocaleSwitcher from "@/components/LocaleSwitcher";
import { useI18n } from "@/lib/i18n/provider";

const FEATURES = [
  { icon: GraduationCap, key: "auth.feature1", fallback: "A tutor that remembers every learner's progress" },
  { icon: Workflow, key: "auth.feature2", fallback: "Lessons, quizzes and games generated on demand" },
  { icon: BarChart3, key: "auth.feature3", fallback: "Real-time mastery analytics for every classroom" },
] as const;

export default function AuthShell({ children }: { children: ReactNode }) {
  const { t } = useI18n();

  return (
    <div className="relative flex min-h-screen flex-col overflow-hidden bg-[#030712] text-slate-100 selection:bg-rose-500 selection:text-white">
      {/* Ambient brand glow */}
      <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute -top-32 -start-24 h-96 w-96 rounded-full bg-indigo-600/20 blur-[140px]" />
        <div className="absolute -bottom-24 -end-16 h-[26rem] w-[26rem] rounded-full bg-rose-600/15 blur-[150px]" />
        <div className="absolute start-1/3 top-1/3 h-72 w-72 rounded-full bg-violet-600/10 blur-[130px]" />
      </div>

      <header className="relative z-10 flex items-center justify-between px-6 py-6 lg:px-10">
        <Brand />
        <LocaleSwitcher />
      </header>

      <main
        id="main-content"
        className="relative z-10 mx-auto grid w-full max-w-6xl flex-1 grid-cols-1 items-center gap-12 px-6 pb-14 lg:grid-cols-2 lg:gap-16 lg:px-10"
      >
        {/* Brand story — desktop only */}
        <section className="hidden lg:block">
          <motion.h1
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: "easeOut" }}
            className="max-w-lg text-4xl font-extrabold leading-[1.12] tracking-tight xl:text-5xl"
          >
            <span className="bg-gradient-to-br from-white via-slate-100 to-slate-400 bg-clip-text text-transparent">
              {t("auth.headline", "English mastery, guided by an AI that adapts to you.")}
            </span>
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, delay: 0.1, ease: "easeOut" }}
            className="mt-5 max-w-md text-sm leading-relaxed text-slate-400"
          >
            {t(
              "auth.subhead",
              "ASSET pairs an autonomous tutor with a complete classroom toolkit, so learners practise what they actually need next.",
            )}
          </motion.p>

          <ul className="mt-10 space-y-4">
            {FEATURES.map(({ icon: Icon, key, fallback }, index) => (
              <motion.li
                key={key}
                initial={{ opacity: 0, x: -14 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.45, delay: 0.2 + index * 0.1, ease: "easeOut" }}
                className="flex items-center gap-4"
              >
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04] text-indigo-300 shadow-lg shadow-indigo-950/40">
                  <Icon className="h-5 w-5" />
                </span>
                <span className="text-sm text-slate-300">{t(key, fallback)}</span>
              </motion.li>
            ))}
          </ul>
        </section>

        {/* Form card slot */}
        <section className="mx-auto w-full max-w-md">
          <motion.div
            initial={{ opacity: 0, y: 22 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: "easeOut" }}
            className="rounded-3xl border border-white/10 bg-slate-900/60 p-7 shadow-2xl shadow-black/40 backdrop-blur-xl sm:p-8"
          >
            {children}
          </motion.div>
        </section>
      </main>
    </div>
  );
}

export function Brand({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="group inline-flex items-center gap-3">
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-rose-500 font-black text-white shadow-lg shadow-indigo-500/25 ring-1 ring-white/20">
        A
      </span>
      <span className="text-sm font-extrabold tracking-wider text-white">
        ASSET <span className="font-normal text-rose-400">AI</span>
      </span>
    </Link>
  );
}

export function AuthHeading({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="mb-6 text-center">
      <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-2xl border border-indigo-500/30 bg-indigo-500/10 text-indigo-300 lg:hidden">
        <Sparkles className="h-5 w-5" />
      </div>
      <h1 className="text-2xl font-extrabold tracking-tight text-white sm:text-3xl">{title}</h1>
      <p className="mt-2 text-xs text-slate-400">{subtitle}</p>
    </div>
  );
}

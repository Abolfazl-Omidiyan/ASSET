"use client";

/** Dashboard sidebar: brand, primary navigation, role shortcuts and the user card. */

import { LogOut, ShieldCheck, Users, X } from "lucide-react";

import Brand from "@/components/Brand";
import LocaleSwitcher from "@/components/LocaleSwitcher";
import ThemeToggle from "@/components/ThemeToggle";
import type { AuthUser } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import type { DashboardTab, NavItem } from "./types";

export default function Sidebar({
  open,
  user,
  avatar,
  navItems,
  activeTab,
  onSelect,
  onClose,
  onNavigate,
  onLogout,
}: {
  open: boolean;
  user: AuthUser;
  avatar: string;
  navItems: NavItem[];
  activeTab: DashboardTab;
  onSelect: (tab: DashboardTab) => void;
  onClose: () => void;
  onNavigate: (path: string) => void;
  onLogout: () => void;
}) {
  const { t } = useI18n();
  const isTeacher = user.role === "teacher" || user.role === "admin";

  return (
    <aside
      className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col justify-between border-r border-border bg-surface transition-transform duration-300 md:static md:translate-x-0 ${
        open ? "translate-x-0" : "-translate-x-full"
      }`}
    >
      <div className="p-6">
        <div className="mb-8 flex items-center justify-between">
          <Brand />
          <button
            onClick={onClose}
            aria-label={t("dash.closeSidebar", "Close sidebar")}
            className="text-muted transition hover:text-foreground md:hidden"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <nav className="space-y-1.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelect(item.id)}
                aria-current={isActive ? "page" : undefined}
                className={`flex w-full items-center gap-3 rounded-xl px-4 py-3 text-xs font-semibold transition ${
                  isActive
                    ? "bg-gradient-to-r from-indigo-600 to-purple-600 text-white shadow-lg shadow-indigo-600/25 ring-1 ring-indigo-400/30"
                    : "text-muted hover:bg-surface-2 hover:text-foreground"
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span>{t(item.labelKey, item.label)}</span>
              </button>
            );
          })}
        </nav>

        {isTeacher && (
          <button
            onClick={() => onNavigate("/classroom")}
            className="mt-4 flex w-full items-center gap-3 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-4 py-3 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-500/20 dark:text-emerald-300"
          >
            <Users className="h-4 w-4" aria-hidden="true" />
            <span>{t("dash.classroom", "Classroom Control")}</span>
          </button>
        )}

        {user.role === "admin" && (
          <button
            onClick={() => onNavigate("/admin")}
            className="mt-2 flex w-full items-center gap-3 rounded-xl border border-amber-500/25 bg-amber-500/10 px-4 py-3 text-xs font-semibold text-amber-700 transition hover:bg-amber-500/20 dark:text-amber-200"
          >
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            <span>Admin Console</span>
          </button>
        )}
      </div>

      <div className="m-4 rounded-2xl border border-border bg-surface-2 p-4">
        <div className="mb-2 flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-indigo-600 text-xs font-bold text-white ring-2 ring-indigo-400/40">
            {avatar}
          </div>
          <div className="overflow-hidden">
            <p className="font-mono text-[10px] uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              {t("dash.loggedInAs", "Logged in as")}
            </p>
            <p className="truncate text-xs font-bold text-foreground">{user.name}</p>
          </div>
        </div>
        <div className="flex items-center justify-between border-t border-border pt-2 font-mono text-[10px] text-muted">
          <span className="capitalize">{user.role}</span>
          <span className="font-bold text-emerald-600 dark:text-emerald-400">{user.level}</span>
        </div>
        <button
          onClick={onLogout}
          className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-border bg-surface px-3 py-2 text-[11px] font-semibold text-muted transition hover:border-rose-500/40 hover:bg-rose-500/10 hover:text-rose-600 dark:hover:text-rose-300"
        >
          <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
          {t("dash.logout", "Log out")}
        </button>

        <div className="mt-3 flex items-center justify-between gap-2 border-t border-border pt-3">
          <LocaleSwitcher />
          <ThemeToggle />
        </div>
      </div>
    </aside>
  );
}

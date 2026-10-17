"use client";

/**
 * Dashboard sidebar: brand, primary navigation, role shortcuts and the user card.
 *
 * On `md` and up it is a static column; below that it slides over the content as
 * a drawer with a dimming backdrop.
 */

import { BookMarked, LogOut, ScrollText, ShieldCheck, Users, X } from "lucide-react";

import Brand from "@/components/Brand";
import LocaleSwitcher from "@/components/LocaleSwitcher";
import ThemeToggle from "@/components/ThemeToggle";
import Avatar from "@/components/ui/Avatar";
import Badge from "@/components/ui/Badge";
import LevelBadge from "@/components/ui/LevelBadge";
import type { AuthUser } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import type { DashboardTab, NavItem } from "./types";

export default function Sidebar({
  open,
  user,
  navItems,
  activeTab,
  onSelect,
  onClose,
  onNavigate,
  onLogout,
}: {
  open: boolean;
  user: AuthUser;
  navItems: NavItem[];
  activeTab: DashboardTab;
  onSelect: (tab: DashboardTab) => void;
  onClose: () => void;
  onNavigate: (path: string) => void;
  onLogout: () => void;
}) {
  const { t } = useI18n();
  const isTeacher = user.role === "teacher" || user.role === "admin";
  const isAdmin = user.role === "admin";
  const isLearner = user.role === "learner";

  const shortcuts = [
    ...(isTeacher
      ? [
          { label: t("nav.studio", "Agent Studio"), href: "/teacher-studio", icon: BookMarked },
          { label: t("nav.classroom", "Classroom"), href: "/classroom", icon: Users },
        ]
      : []),
    ...(isAdmin ? [{ label: t("nav.admin", "Admin console"), href: "/admin", icon: ShieldCheck }] : []),
    { label: t("nav.legal", "Policies"), href: "/about", icon: ScrollText },
  ];

  return (
    <>
      {open && (
        <button
          type="button"
          aria-label={t("dash.closeSidebar", "Close sidebar")}
          onClick={onClose}
          className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm md:hidden"
        />
      )}

      <aside
        aria-label={t("nav.primary", "Primary")}
        className={`fixed inset-y-0 start-0 z-50 flex w-72 flex-col border-e border-border bg-surface transition-transform duration-300 md:static md:z-auto md:translate-x-0 ${
          open ? "translate-x-0 shadow-2xl" : "-translate-x-full rtl:translate-x-full md:shadow-none"
        }`}
      >
        <div className="flex items-center justify-between gap-2 border-b border-border px-5 py-4">
          <Brand />
          <button
            type="button"
            onClick={onClose}
            aria-label={t("dash.closeSidebar", "Close sidebar")}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-muted transition hover:bg-surface-2 hover:text-foreground md:hidden"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <nav className="min-h-0 flex-1 space-y-1 overflow-y-auto px-3 py-4">
          <p className="px-3 pb-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
            {t("nav.workspace", "Workspace")}
          </p>
          {navItems.map((item) => {
            const active = item.id === activeTab;
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelect(item.id)}
                aria-current={active ? "page" : undefined}
                className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-start text-xs font-semibold transition ${
                  active
                    ? "bg-brand-soft text-brand-ink"
                    : "text-muted hover:bg-surface-2 hover:text-foreground"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate">{t(item.labelKey, item.label)}</span>
                {active && (
                  <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                )}
              </button>
            );
          })}
        </nav>

        {shortcuts.length > 0 && (
          <div className="space-y-1 border-t border-border px-3 py-4">
            <p className="px-3 pb-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
              {isTeacher ? t("nav.teaching", "Teaching") : t("nav.account", "Account")}
            </p>
            {shortcuts.map(({ label, href, icon: Icon }) => (
              <button
                key={href}
                type="button"
                onClick={() => onNavigate(href)}
                className="group flex w-full items-center gap-3 rounded-xl px-3 py-2 text-start text-xs font-semibold text-muted transition hover:bg-surface-2 hover:text-foreground"
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{label}</span>
              </button>
            ))}
          </div>
        )}

        <div className="border-t border-border p-3">
          <div className="flex items-center gap-3 rounded-2xl border border-border bg-surface-2 p-3">
            <Avatar name={user.name} size="sm" />
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-bold text-foreground">{user.name}</p>
              <p className="truncate text-[10px] text-muted">{user.email || "—"}</p>
            </div>
            {isLearner ? (
              <LevelBadge level={user.level} showCefr={false} />
            ) : (
              <Badge tone="success">{isAdmin ? "Admin" : "Teacher"}</Badge>
            )}
          </div>

          <div className="mt-3 flex items-center justify-between gap-2">
            <LocaleSwitcher />
            <span className="flex items-center gap-1.5">
              <ThemeToggle />
              <button
                type="button"
                onClick={onLogout}
                aria-label={t("auth.logout", "Log out")}
                title={t("auth.logout", "Log out")}
                className="flex h-8 w-8 items-center justify-center rounded-lg border border-border text-muted transition hover:bg-surface-2 hover:text-foreground"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </span>
          </div>
        </div>
      </aside>
    </>
  );
}

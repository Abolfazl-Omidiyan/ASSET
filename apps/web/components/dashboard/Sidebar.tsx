"use client";

/**
 * Dashboard sidebar: brand, primary navigation, role shortcuts and the user card.
 *
 * On `md` and up it is a static column that the user can collapse to an icon
 * rail (default is open; the choice is remembered per device). Below `md` it
 * slides over the content as a drawer with a dimming backdrop. Collapse is a
 * desktop-only concern: the drawer is always full-width.
 */

import {
  BookMarked,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";

import Brand from "@/components/Brand";
import ThemeToggle from "@/components/ThemeToggle";
import Avatar from "@/components/ui/Avatar";
import Badge from "@/components/ui/Badge";
import LevelBadge from "@/components/ui/LevelBadge";
import type { AuthUser } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import type { DashboardTab, NavItem } from "./types";

export default function Sidebar({
  open,
  collapsed = false,
  user,
  navItems,
  activeTab,
  onSelect,
  onClose,
  onToggleCollapse,
  onNavigate,
  onLogout,
}: {
  open: boolean;
  /** Desktop-only: true renders a narrow icon rail. The mobile drawer ignores it. */
  collapsed?: boolean;
  user: AuthUser;
  navItems: NavItem[];
  activeTab: DashboardTab;
  onSelect: (tab: DashboardTab) => void;
  onClose: () => void;
  /** Flips the desktop rail state (persisted per device in dashboard/page.tsx). */
  onToggleCollapse: () => void;
  onNavigate: (path: string) => void;
  onLogout: () => void;
}) {  const { t } = useI18n();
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
        className={`fixed inset-y-0 start-0 z-50 flex flex-col border-e border-border bg-surface transition-all duration-300 md:static md:z-auto md:translate-x-0 ${
          open ? "translate-x-0 w-72 shadow-2xl" : "-translate-x-full md:shadow-none"
        } ${collapsed ? "md:w-20" : "md:w-72"}`}
      >
        <div
          className={`flex items-center gap-2 border-b border-border py-4 ${
            collapsed ? "justify-center px-2 md:justify-center" : "justify-between px-5"
          }`}
        >
          <Brand showWordmark={!collapsed} />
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
          <p
            className={`px-3 pb-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted ${
              collapsed ? "md:hidden" : ""
            }`}
          >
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
                title={collapsed ? t(item.labelKey, item.label) : undefined}
                aria-current={active ? "page" : undefined}
                className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-start text-xs font-semibold transition ${
                  collapsed ? "md:justify-center md:px-0" : ""
                } ${
                  active
                    ? "bg-brand-soft text-brand-ink"
                    : "text-muted hover:bg-surface-2 hover:text-foreground"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className={`min-w-0 flex-1 truncate ${collapsed ? "md:hidden" : ""}`}>
                  {t(item.labelKey, item.label)}
                </span>
                {active && (
                  <span
                    aria-hidden="true"
                    className={`h-1.5 w-1.5 shrink-0 rounded-full bg-accent ${collapsed ? "md:hidden" : ""}`}
                  />
                )}
              </button>
            );
          })}
        </nav>

        {shortcuts.length > 0 && (
          <div className="space-y-1 border-t border-border px-3 py-4">
            <p
              className={`px-3 pb-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted ${
                collapsed ? "md:hidden" : ""
              }`}
            >
              {isTeacher ? t("nav.teaching", "Teaching") : t("nav.account", "Account")}
            </p>
            {shortcuts.map(({ label, href, icon: Icon }) => (
              <button
                key={href}
                type="button"
                onClick={() => onNavigate(href)}
                title={collapsed ? label : undefined}
                className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2 text-start text-xs font-semibold text-muted transition hover:bg-surface-2 hover:text-foreground ${
                  collapsed ? "md:justify-center md:px-0" : ""
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className={`truncate ${collapsed ? "md:hidden" : ""}`}>{label}</span>
              </button>
            ))}
          </div>
        )}

        <div className="border-t border-border p-3">
          <div
            className={`flex items-center gap-3 rounded-2xl border border-border bg-surface-2 p-3 ${
              collapsed ? "md:flex-col md:px-2" : ""
            }`}
          >
            <Avatar name={user.name} size="sm" />
            <div className={`min-w-0 flex-1 ${collapsed ? "md:hidden" : ""}`}>
              <p className="truncate text-xs font-bold text-foreground">{user.name}</p>
              <p className="truncate text-[10px] text-muted">{user.email || "—"}</p>
            </div>
            <span className={collapsed ? "md:hidden" : ""}>
              {isLearner ? (
                <LevelBadge level={user.level} showCefr={false} />
              ) : (
                <Badge tone="success">{isAdmin ? "Admin" : "Teacher"}</Badge>
              )}
            </span>
          </div>

          <div
            className={`mt-3 items-center gap-2 ${
              collapsed ? "md:flex md:flex-col" : "flex justify-between"
            }`}
          >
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
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label={
                collapsed
                  ? t("dash.openSidebar", "Open sidebar")
                  : t("dash.closeSidebar", "Close sidebar")
              }
              title={
                collapsed
                  ? t("dash.openSidebar", "Open sidebar")
                  : t("dash.closeSidebar", "Close sidebar")
              }
              className="hidden h-8 w-8 items-center justify-center rounded-lg border border-border text-muted transition hover:bg-surface-2 hover:text-foreground md:flex"
            >
              {collapsed ? (
                <PanelLeftOpen className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <PanelLeftClose className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}

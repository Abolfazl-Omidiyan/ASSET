"use client";

/**
 * The shared chrome for every signed-in page that is not the dashboard: classes,
 * admin and the agent studio. It renders the brand, the role-appropriate primary
 * navigation, theme controls and the account chip, so those pages only
 * have to describe their own content.
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { LogOut, Menu, X } from "lucide-react";

import Brand from "@/components/Brand";
import ThemeToggle from "@/components/ThemeToggle";
import Avatar from "@/components/ui/Avatar";
import { clearSession, getUser, type AuthUser } from "@/lib/auth";
import { api } from "@/lib/api";

export type ShellNavKey = "hub" | "studio" | "classroom" | "improvements" | "admin";

const NAV_ITEMS: ReadonlyArray<{
  key: ShellNavKey;
  href: string;
  label: string;
  roles: readonly string[];
}> = [
  { key: "hub", href: "/dashboard", label: "Hub", roles: ["learner", "teacher", "admin"] },
  { key: "studio", href: "/teacher-studio", label: "Studio", roles: ["teacher", "admin"] },
  { key: "classroom", href: "/classroom", label: "Classroom", roles: ["teacher", "admin"] },
  { key: "improvements", href: "/improvements", label: "Improvements", roles: ["teacher", "admin"] },
  { key: "admin", href: "/admin", label: "Admin", roles: ["admin"] },
];

const WIDTHS = {
  md: "max-w-3xl",
  lg: "max-w-5xl",
  xl: "max-w-6xl",
} as const;

export default function AppShell({
  active,
  width = "xl",
  children,
}: {
  active: ShellNavKey;
  width?: keyof typeof WIDTHS;
  children: React.ReactNode;
}) {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  // localStorage is client-only, so the account chip fills in after mount.
  useEffect(() => {
    /* eslint-disable-next-line react-hooks/set-state-in-effect */
    setUser(getUser());
  }, []);

  const role = String(user?.role ?? "learner");
  const roleLabel = role === "admin" ? "Administrator" : role === "teacher" ? "Teacher" : "Learner";
  const items = NAV_ITEMS.filter((item) => item.roles.includes(role));

  const logout = () => {
    void api.logout(); // also clears the httpOnly refresh cookie server-side
    clearSession();
    window.location.href = "/login";
  };

  const navPill = (item: (typeof NAV_ITEMS)[number], onPick?: () => void) => {
    const isActive = item.key === active;
    return (
      <Link
        key={item.key}
        href={item.href}
        onClick={onPick}
        aria-current={isActive ? "page" : undefined}
        className={`rounded-xl px-3 py-2 text-xs font-semibold transition ${
          isActive
            ? "bg-brand/10 text-brand-ink ring-1 ring-brand/25"
            : "text-muted hover:bg-surface-2 hover:text-foreground"
        }`}
      >
        {item.label}
      </Link>
    );
  };

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="sticky top-0 z-40 border-b border-border bg-glass backdrop-blur-xl">
        <div className={`mx-auto flex w-full items-center gap-3 px-5 py-3 sm:px-8 ${WIDTHS[width]}`}>
          <Brand />

          <nav aria-label="Primary" className="hidden flex-1 items-center gap-1 ps-4 md:flex">
            {items.map((item) => navPill(item))}
          </nav>

          <div className="ms-auto flex items-center gap-2">
            <ThemeToggle />
            {user && (
              <div className="hidden items-center gap-2.5 rounded-2xl border border-border bg-surface-2 py-1 pe-3.5 ps-1 lg:flex">
                <Avatar name={user.name} size="sm" />
                <div className="leading-tight">
                  <p className="max-w-[9rem] truncate text-[11px] font-bold text-foreground">
                    {user.name}
                  </p>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                    {roleLabel}
                  </p>
                </div>
              </div>
            )}
            <button
              type="button"
              onClick={logout}
              aria-label="Log out"
              title="Log out"
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-border text-muted transition hover:bg-surface-2 hover:text-foreground"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => setMenuOpen((open) => !open)}
              aria-expanded={menuOpen}
              aria-label={menuOpen ? "Close navigation" : "Open navigation"}
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-border text-muted transition hover:bg-surface-2 hover:text-foreground md:hidden"
            >
              {menuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {menuOpen && (
          <nav
            aria-label="Primary (compact)"
            className="flex flex-wrap gap-1.5 border-t border-border px-5 py-3 md:hidden"
          >
            {items.map((item) => navPill(item, () => setMenuOpen(false)))}
          </nav>
        )}
      </header>

      <main id="main-content" className={`w-full flex-1 px-5 py-8 sm:px-8 ${WIDTHS[width]}`}>
        {children}
      </main>

      <footer className={`mx-auto w-full px-5 pb-8 pt-4 sm:px-8 ${WIDTHS[width]}`}>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border pt-5 text-[11px] text-muted">
          <span>© {new Date().getFullYear()} ASSET AI — autonomous pedagogical agents</span>
          <span className="ms-auto flex flex-wrap items-center gap-4">
            <Link href="/about" className="transition hover:text-foreground">
              About
            </Link>
            <Link href="/terms" className="transition hover:text-foreground">
              Terms
            </Link>
            <Link href="/privacy" className="transition hover:text-foreground">
              Privacy
            </Link>
          </span>
        </div>
      </footer>
    </div>
  );
}

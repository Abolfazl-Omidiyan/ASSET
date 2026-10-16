/** Button — the single call-to-action primitive. Theme-aware via design tokens. */

import type { ButtonHTMLAttributes } from "react";

import Spinner from "./Spinner";

const VARIANTS = {
  primary:
    "bg-gradient-to-r from-indigo-600 to-rose-600 text-white shadow-lg shadow-indigo-600/25 hover:from-indigo-500 hover:to-rose-500",
  secondary: "border border-border bg-surface text-foreground hover:bg-surface-2",
  ghost: "text-muted hover:bg-surface-2 hover:text-foreground",
  success:
    "bg-emerald-600 text-white shadow-lg shadow-emerald-600/20 hover:bg-emerald-500",
  danger: "bg-red-600 text-white shadow-lg shadow-red-600/20 hover:bg-red-500",
} as const;

const SIZES = {
  sm: "px-3 py-1.5 text-xs",
  md: "px-4 py-2.5 text-sm",
  lg: "w-full px-5 py-3.5 text-sm",
} as const;

export type ButtonVariant = keyof typeof VARIANTS;
export type ButtonSize = keyof typeof SIZES;

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}

export default function Button({
  variant = "primary",
  size = "md",
  loading = false,
  disabled,
  className = "",
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${VARIANTS[variant]} ${SIZES[size]} ${className}`}
    >
      {loading && <Spinner className="h-4 w-4" />}
      {children}
    </button>
  );
}

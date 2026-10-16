"use client";

/** Labelled text input with an optional leading icon and a password reveal toggle. */

import { Eye, EyeOff } from "lucide-react";
import { useId, useState, type InputHTMLAttributes, type ReactNode } from "react";

interface TextFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "className"> {
  label: string;
  icon?: ReactNode;
  hint?: string;
}

export default function TextField({ label, icon, hint, type = "text", id, ...rest }: TextFieldProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const [revealed, setRevealed] = useState(false);
  const isPassword = type === "password";

  return (
    <div>
      <label
        htmlFor={inputId}
        className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-400"
      >
        {label}
      </label>
      <div className="group relative">
        {icon && (
          <span className="pointer-events-none absolute inset-y-0 start-0 flex items-center ps-3.5 text-slate-500 transition group-focus-within:text-indigo-400">
            {icon}
          </span>
        )}
        <input
          id={inputId}
          type={isPassword && revealed ? "text" : type}
          {...rest}
          className={`w-full rounded-xl border border-white/10 bg-slate-950/60 py-3 text-sm text-white outline-none transition placeholder:text-slate-500 focus:border-indigo-500 focus:bg-slate-950 focus:ring-4 focus:ring-indigo-500/10 ${
            icon ? "ps-11" : "ps-4"
          } ${isPassword ? "pe-11" : "pe-4"}`}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setRevealed((value) => !value)}
            aria-label={revealed ? "Hide password" : "Show password"}
            className="absolute inset-y-0 end-0 flex items-center px-3 text-slate-500 transition hover:text-slate-300"
          >
            {revealed ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </button>
        )}
      </div>
      {hint && <p className="mt-1.5 text-[11px] text-slate-500">{hint}</p>}
    </div>
  );
}

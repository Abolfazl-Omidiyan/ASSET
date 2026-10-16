"use client";

/** Labelled native select, styled to match {@link TextField}. */

import { ChevronDown } from "lucide-react";
import { useId, type ReactNode, type SelectHTMLAttributes } from "react";

interface SelectFieldProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "className"> {
  label: string;
  icon?: ReactNode;
  hint?: string;
  children: ReactNode;
}

export default function SelectField({
  label,
  icon,
  hint,
  children,
  id,
  ...rest
}: SelectFieldProps) {
  const autoId = useId();
  const selectId = id ?? autoId;

  return (
    <div>
      <label
        htmlFor={selectId}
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
        <select
          id={selectId}
          {...rest}
          className={`w-full appearance-none rounded-xl border border-white/10 bg-slate-950/60 py-3 text-sm text-white outline-none transition focus:border-indigo-500 focus:bg-slate-950 focus:ring-4 focus:ring-indigo-500/10 ${
            icon ? "ps-11" : "ps-4"
          } pe-10`}
        >
          {children}
        </select>
        <ChevronDown className="pointer-events-none absolute inset-y-0 end-3.5 my-auto h-4 w-4 text-slate-500" />
      </div>
      {hint && <p className="mt-1.5 text-[11px] text-slate-500">{hint}</p>}
    </div>
  );
}

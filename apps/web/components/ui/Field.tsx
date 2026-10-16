"use client";

/** Form primitives — labelled text input, textarea and select, theme-aware. */

import { ChevronDown, Eye, EyeOff } from "lucide-react";
import {
  useId,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";

const LABEL = "mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-muted";
const CONTROL =
  "w-full rounded-xl border border-border bg-background text-sm text-foreground outline-none transition placeholder:text-muted/70 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10";

function FieldShell({
  id,
  label,
  icon,
  hint,
  children,
}: {
  id: string;
  label: string;
  icon?: ReactNode;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div>
      <label htmlFor={id} className={LABEL}>
        {label}
      </label>
      <div className="group relative">
        {icon && (
          <span className="pointer-events-none absolute inset-y-0 start-0 flex items-center ps-3.5 text-muted transition group-focus-within:text-indigo-500">
            {icon}
          </span>
        )}
        {children}
      </div>
      {hint && <p className="mt-1.5 text-[11px] text-muted">{hint}</p>}
    </div>
  );
}

interface TextFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "className"> {
  label: string;
  icon?: ReactNode;
  hint?: string;
}

export function TextField({ label, icon, hint, type = "text", id, ...rest }: TextFieldProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const [revealed, setRevealed] = useState(false);
  const isPassword = type === "password";

  return (
    <FieldShell id={inputId} label={label} icon={icon} hint={hint}>
      <input
        id={inputId}
        type={isPassword && revealed ? "text" : type}
        {...rest}
        className={`${CONTROL} py-3 ${icon ? "ps-11" : "ps-4"} ${isPassword ? "pe-11" : "pe-4"}`}
      />
      {isPassword && (
        <button
          type="button"
          onClick={() => setRevealed((value) => !value)}
          aria-label={revealed ? "Hide password" : "Show password"}
          className="absolute inset-y-0 end-0 flex items-center px-3 text-muted transition hover:text-foreground"
        >
          {revealed ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      )}
    </FieldShell>
  );
}

interface TextAreaFieldProps extends Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "className"> {
  label: string;
  hint?: string;
}

export function TextAreaField({ label, hint, id, ...rest }: TextAreaFieldProps) {
  const autoId = useId();
  const areaId = id ?? autoId;

  return (
    <FieldShell id={areaId} label={label} hint={hint}>
      <textarea id={areaId} {...rest} className={`${CONTROL} p-4 leading-relaxed`} />
    </FieldShell>
  );
}

interface SelectFieldProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "className"> {
  label: string;
  icon?: ReactNode;
  hint?: string;
  children: ReactNode;
}

export function SelectField({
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
    <FieldShell id={selectId} label={label} icon={icon} hint={hint}>
      <select
        id={selectId}
        {...rest}
        className={`${CONTROL} appearance-none py-3 ${icon ? "ps-11" : "ps-4"} pe-10`}
      >
        {children}
      </select>
      <ChevronDown className="pointer-events-none absolute inset-y-0 end-3.5 my-auto h-4 w-4 text-muted" />
    </FieldShell>
  );
}

"use client";

/** Segmented role chooser: two card-style radios with an animated selected state. */

import { motion } from "framer-motion";
import { GraduationCap, Users, type LucideIcon } from "lucide-react";

export interface RoleOption {
  value: string;
  label: string;
  description: string;
}

const ICONS: Record<string, LucideIcon> = {
  learner: GraduationCap,
  teacher: Users,
};

interface RolePickerProps {
  label: string;
  value: string;
  options: RoleOption[];
  onChange: (value: string) => void;
}

export default function RolePicker({ label, value, options, onChange }: RolePickerProps) {
  return (
    <div>
      <span className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-muted">
        {label}
      </span>
      <div role="radiogroup" aria-label={label} className="grid grid-cols-2 gap-3">
        {options.map((option) => {
          const selected = option.value === value;
          const Icon = ICONS[option.value] ?? Users;
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => onChange(option.value)}
              className={`relative overflow-hidden rounded-2xl border p-3.5 text-start transition ${
                selected
                  ? "border-indigo-500/60 bg-indigo-500/[0.08] shadow-lg shadow-indigo-900/5 dark:shadow-indigo-950/30"
                  : "border-border bg-surface-2/60 hover:border-indigo-500/30 hover:bg-surface-2"
              }`}
            >
              {selected && (
                <motion.span
                  layoutId="role-selected"
                  className="pointer-events-none absolute inset-0 -z-10 bg-gradient-to-br from-indigo-500/15 to-rose-500/10"
                  transition={{ type: "spring", stiffness: 400, damping: 32 }}
                />
              )}
              <Icon className={`h-5 w-5 ${selected ? "text-indigo-600 dark:text-indigo-300" : "text-muted"}`} />
              <span className="mt-2 block text-sm font-semibold text-foreground">{option.label}</span>
              <span className="mt-0.5 block text-[11px] leading-snug text-muted">
                {option.description}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

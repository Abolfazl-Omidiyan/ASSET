"use client";

/**
 * Profile tab: identity, learner-controlled proficiency level, goals and interests.
 *
 * The level is the learner's own call. Choosing one here is what the AI Companion
 * reads before every reply, so the copy spells out what changes in the tutor's
 * voice at each level. Adaptation can be handed back to ASSET with the switch.
 */

import { GraduationCap, Sparkles } from "lucide-react";

import { LEVELS, type LevelMeta } from "@/lib/levels";
import Avatar from "@/components/ui/Avatar";
import { Card } from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";
import { TextAreaField, TextField } from "@/components/ui/Field";
import SectionHeading from "@/components/ui/SectionHeading";
import type { AuthUser } from "@/lib/auth";

const SELECTED_TONES: Record<LevelMeta["tone"], string> = {
  success: "border-success bg-success-soft ring-4 ring-success-soft",
  brand: "border-brand bg-brand-soft ring-4 ring-brand-soft",
  accent: "border-accent bg-accent-soft ring-4 ring-accent-soft",
};

const CHIP_TONES: Record<LevelMeta["tone"], string> = {
  success: "bg-success text-white",
  brand: "bg-brand text-white",
  accent: "bg-accent text-white",
};

function LevelCard({
  option,
  selected,
  onSelect,
}: {
  option: LevelMeta;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      className={`group flex w-full cursor-pointer flex-col gap-1.5 rounded-2xl border p-4 text-start transition ${
        selected
          ? SELECTED_TONES[option.tone]
          : "border-border bg-surface-2 hover:-translate-y-0.5 hover:border-brand/40 hover:bg-surface"
      }`}
    >
      <div className="flex w-full items-center justify-between gap-2">
        <span className="text-sm font-bold text-foreground">{option.value}</span>
        <span
          className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold tracking-wide ${
            selected ? CHIP_TONES[option.tone] : "bg-background text-muted ring-1 ring-border"
          }`}
        >
          {option.cefr}
        </span>
      </div>
      <span className="text-[11px] leading-relaxed text-muted">{option.tagline}</span>
    </button>
  );
}

function Switch({
  id,
  checked,
  onChange,
  label,
  hint,
}: {
  id: string;
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  hint: string;
}) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-2xl border border-border bg-surface-2 p-4">
      <div>
        <label htmlFor={id} className="cursor-pointer text-xs font-bold text-foreground">
          {label}
        </label>
        <p className="mt-1 text-[11px] leading-relaxed text-muted">{hint}</p>
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 h-6 w-11 shrink-0 rounded-full transition ${
          checked ? "bg-brand" : "bg-border"
        }`}
      >
        <span
          className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${
            checked ? "start-[1.375rem]" : "start-0.5"
          }`}
        />
      </button>
    </div>
  );
}

export default function ProfileTab({
  user,
  editLevel,
  autoLevel,
  editGoals,
  editInterests,
  savingProfile,
  profileMsg,
  profileError,
  onLevelChange,
  onAutoLevelChange,
  onGoalsChange,
  onInterestsChange,
  onSave,
}: {
  user: AuthUser;
  editLevel: string;
  autoLevel: boolean;
  editGoals: string;
  editInterests: string;
  savingProfile: boolean;
  profileMsg: string;
  profileError: string;
  onLevelChange: (value: string) => void;
  onAutoLevelChange: (value: boolean) => void;
  onGoalsChange: (value: string) => void;
  onInterestsChange: (value: string) => void;
  onSave: (e: React.FormEvent) => void;
}) {
  const isLearner = String(user?.role ?? "").toLowerCase() === "learner";
  const chosen = LEVELS.find((level) => level.value === editLevel) ?? LEVELS[0];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <SectionHeading
        eyebrow="Profile"
        title={isLearner ? "Your learning profile" : "Your account"}
        description={
          isLearner
            ? "What the Companion knows about you before it writes a single word."
            : "How the agent addresses you when it drafts materials."
        }
      />

      {/* Identity */}
      <Card className="flex flex-col gap-5 p-6 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <Avatar name={user.name} size="lg" />
          <div className="min-w-0">
            <h3 className="truncate text-lg font-bold text-foreground">{user.name}</h3>
            <p className="truncate text-xs text-muted">{user.email || "—"}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={isLearner ? "brand" : "success"}>
            {isLearner ? "Learner" : user.role === "admin" ? "Administrator" : "Teacher"}
          </Badge>
          {isLearner && (
            <Badge tone={chosen.tone}>
              {chosen.value} · {chosen.cefr}
            </Badge>
          )}
        </div>
      </Card>

      <form onSubmit={onSave} className="space-y-6">
        {isLearner ? (
          <Card className="space-y-5 p-6">
            <div className="flex items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-brand-soft bg-brand-soft text-brand-ink">
                <GraduationCap className="h-5 w-5" aria-hidden="true" />
              </span>
              <div>
                <h3 className="text-sm font-bold text-foreground">Proficiency level</h3>
                <p className="mt-1 text-xs leading-relaxed text-muted">
                  This is the level the AI Companion speaks to you at — vocabulary, sentence length
                  and how much it explains all follow from it. Pick where you are now; you can
                  change it any time.
                </p>
              </div>
            </div>

            <div role="radiogroup" aria-label="Proficiency level" className="grid gap-3 sm:grid-cols-3">
              {LEVELS.map((option) => (
                <LevelCard
                  key={option.value}
                  option={option}
                  selected={option.value === chosen.value}
                  onSelect={() => onLevelChange(option.value)}
                />
              ))}
            </div>

            <p className="text-[11px] text-muted">
              Not sure of your level?{' '}
              <a href="/proficiency-test" className="font-semibold text-brand-ink underline">
                Take a proficiency test
              </a>
            </p>

            <div className="rounded-2xl border border-brand-soft bg-brand-soft p-4">
              <div className="flex items-center gap-2">
                <Sparkles className="h-3.5 w-3.5 text-brand-ink" aria-hidden="true" />
                <p className="text-[11px] font-bold uppercase tracking-wider text-brand-ink">
                  How the Companion will reply
                </p>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-foreground">{chosen.detail}</p>
            </div>

            <Switch
              id="profile-auto-level"
              checked={autoLevel}
              onChange={onAutoLevelChange}
              label="Let ASSET adjust my level automatically"
              hint="While on, ASSET raises or lowers your level as your accuracy changes over several attempts. Turn it off to hold the level you picked."
            />
          </Card>
        ) : (
          <Card className="flex items-start gap-3 p-6">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-success-soft bg-success-soft text-success">
              <GraduationCap className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h3 className="text-sm font-bold text-foreground">Teaching account</h3>
              <p className="mt-1 text-xs leading-relaxed text-muted">
                Proficiency levels belong to learners, so there is none on this account. Your AI
                Companion runs in teaching-assistant mode — lesson planning, materials, rubrics and
                feedback on student work.
              </p>
            </div>
          </Card>
        )}

        <Card className="space-y-4 p-6">
          <div>
            <h3 className="text-sm font-bold text-foreground">
              {isLearner ? "Goals and interests" : "Working context"}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              {isLearner
                ? "The Companion uses these as background, never as a script — it still follows whatever topic you bring up."
                : "Used as background when the agent drafts materials for you."}
            </p>
          </div>

          <TextAreaField
            id="profile-goals"
            label={isLearner ? "Personal learning goals" : "Teaching goals"}
            rows={3}
            placeholder={
              isLearner
                ? "e.g. Present confidently in client meetings by spring"
                : "e.g. Build a B2 unit on negotiation for my Tuesday class"
            }
            value={editGoals}
            onChange={(e) => onGoalsChange(e.target.value)}
          />
          <TextField
            id="profile-interests"
            label="Interests"
            placeholder="e.g. architecture, football, startup finance"
            value={editInterests}
            onChange={(e) => onInterestsChange(e.target.value)}
          />

          {profileError && <Alert tone="error">{profileError}</Alert>}
          {profileMsg && <Alert tone="success">{profileMsg}</Alert>}

          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" size="lg" className="sm:w-auto" loading={savingProfile}>
              {savingProfile ? "Saving…" : "Save profile"}
            </Button>
            <p className="text-[11px] text-muted">
              {isLearner
                ? "Saved to your learner profile and applied to the next reply."
                : "Saved to your account."}
            </p>
          </div>
        </Card>
      </form>
    </div>
  );
}

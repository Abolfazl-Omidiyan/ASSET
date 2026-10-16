"use client";

/** Learner profile tab: identity, (read-only) level, goals and interests. */

import { Card } from "@/components/ui/Card";
import Button from "@/components/ui/Button";
import { TextAreaField, TextField } from "@/components/ui/Field";
import type { AuthUser } from "@/lib/auth";

export default function ProfileTab({
  user,
  avatar,
  editGoals,
  editInterests,
  savingProfile,
  onGoalsChange,
  onInterestsChange,
  onSave,
}: {
  user: AuthUser;
  avatar: string;
  editGoals: string;
  editInterests: string;
  savingProfile: boolean;
  onGoalsChange: (value: string) => void;
  onInterestsChange: (value: string) => void;
  onSave: (e: React.FormEvent) => void;
}) {
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <Card className="p-8 shadow-sm dark:shadow-2xl">
        <div className="mb-6 flex items-center gap-4">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-600 text-xl font-black text-white shadow-lg">
            {avatar}
          </div>
          <div>
            <h2 className="text-lg font-bold text-foreground">{user.name}</h2>
            <p className="font-mono text-xs text-indigo-600 dark:text-indigo-400">
              Logged-in Profile • Role: <span className="uppercase">{user.role}</span>
            </p>
          </div>
        </div>

        <form onSubmit={onSave} className="space-y-4">
          <TextField
            id="profile-level"
            label="Current Proficiency Level"
            value={user.level}
            disabled
            readOnly
            hint="Assigned automatically from your performance — it can change as you practise."
          />
          <TextAreaField
            id="profile-goals"
            label="Personal Learning Goals"
            rows={3}
            value={editGoals}
            onChange={(e) => onGoalsChange(e.target.value)}
          />
          <TextField
            id="profile-interests"
            label="Personal Interests"
            value={editInterests}
            onChange={(e) => onInterestsChange(e.target.value)}
          />
          <Button type="submit" size="lg" loading={savingProfile}>
            {savingProfile ? "Saving..." : "Save Profile & Goals"}
          </Button>
        </form>
      </Card>
    </div>
  );
}

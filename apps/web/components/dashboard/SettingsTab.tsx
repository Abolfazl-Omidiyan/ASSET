"use client";

/** Settings: workspace appearance, agent telemetry and the data-rights controls. */

import { Download, Palette, ShieldCheck, Trash2, TriangleAlert, UserCog } from "lucide-react";

import type { AuthUser } from "@/lib/auth";
import LocaleSwitcher from "@/components/LocaleSwitcher";
import ThemeToggle from "@/components/ThemeToggle";
import { TextField } from "@/components/ui/Field";
import { Card } from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";
import IconTile from "@/components/ui/IconTile";
import LevelBadge from "@/components/ui/LevelBadge";
import SectionHeading from "@/components/ui/SectionHeading";

export default function SettingsTab({
  user,
  editName,
  onNameChange,
  onSaveAccount,
  accountBusy,
  accountMsg,
  accountError,
  dataBusy,
  dataMsg,
  dataError,
  confirmDelete,
  onExport,
  onDelete,
  onCancelDelete,
  onRequestDelete,
}: {
  user: AuthUser;
  editName: string;
  onNameChange: (value: string) => void;
  onSaveAccount: () => void;
  accountBusy: boolean;
  accountMsg: string;
  accountError: string;
  dataBusy: boolean;
  dataMsg: string;
  dataError: string;
  confirmDelete: boolean;
  onExport: () => void;
  onDelete: () => void;
  onCancelDelete: () => void;
  onRequestDelete: () => void;
}) {
  const isLearner = user.role === "learner";
  const nameDirty = editName.trim() !== "" && editName.trim() !== user.name;

  const facts = [
    { label: "Autonomous agent pipeline", value: "Enabled", tone: "success" as const },
    { label: "Verifier confidence threshold", value: "90%", tone: "brand" as const },
    { label: "Signed in as", value: user.email || user.name, tone: "neutral" as const },
  ];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <SectionHeading
        eyebrow="Account"
        title="Settings"
        description="Appearance, agent telemetry and the data rights that apply to your account."
      />

      <Card className="space-y-5 p-6">
        <div className="flex items-start gap-3">
          <IconTile tone="accent">
            <UserCog className="h-5 w-5" aria-hidden="true" />
          </IconTile>
          <div>
            <h3 className="text-sm font-bold text-foreground">Account details</h3>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              Your display name appears on the dashboards and in classroom rosters.
              Levels and goals are managed in the Learner Profile tab.
            </p>
          </div>
        </div>

        {accountError && <Alert tone="error">{accountError}</Alert>}
        {accountMsg && <Alert tone="success">{accountMsg}</Alert>}

        <form
          className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto]"
          onSubmit={(event) => {
            event.preventDefault();
            onSaveAccount();
          }}
        >
          <TextField
            label="Display name"
            value={editName}
            maxLength={100}
            onChange={(event) => onNameChange(event.target.value)}
            placeholder="Your name"
          />
          <div className="flex items-end pb-0.5 sm:pb-6">
            <Button type="submit" disabled={accountBusy || !nameDirty} loading={accountBusy}>
              Save name
            </Button>
          </div>
        </form>

        <div className="rounded-2xl border border-border bg-surface-2 px-4 py-3">
          <p className="text-[11px] font-semibold text-muted">Sign-in email</p>
          <p className="mt-1 break-all text-sm text-foreground">{user.email || "—"}</p>
          <p className="mt-1 text-[11px] text-muted">
            Email changes are handled by support for security reasons.
          </p>
        </div>
      </Card>

      <Card className="space-y-5 p-6">
        <div className="flex items-start gap-3">
          <IconTile tone="brand">
            <Palette className="h-5 w-5" aria-hidden="true" />
          </IconTile>
          <div>
            <h3 className="text-sm font-bold text-foreground">Appearance</h3>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              The theme is stored on this device, so it follows you without affecting anyone else.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface-2 p-4">
          <div>
            <p className="text-xs font-bold text-foreground">Interface theme</p>
            <p className="mt-0.5 text-[11px] text-muted">Switch between the light and dark palette.</p>
          </div>
          <ThemeToggle />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface-2 p-4">
          <div>
            <p className="text-xs font-bold text-foreground">Interface language</p>
            <p className="mt-0.5 text-[11px] text-muted">
              English and Persian are both first-class; Persian switches the layout to RTL.
            </p>
          </div>
          <LocaleSwitcher />
        </div>
      </Card>

      <Card className="space-y-5 p-6">
        <div className="flex items-start gap-3">
          <IconTile tone="success">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </IconTile>
          <div>
            <h3 className="text-sm font-bold text-foreground">Platform</h3>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              Live configuration of the agent pipeline for this workspace.
            </p>
          </div>
        </div>

        <dl className="space-y-2">
          {facts.map((fact) => (
            <div
              key={fact.label}
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface-2 px-4 py-2.5"
            >
              <dt className="text-[11px] font-semibold text-muted">{fact.label}</dt>
              <dd>
                <Badge tone={fact.tone}>{fact.value}</Badge>
              </dd>
            </div>
          ))}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface-2 px-4 py-2.5">
            <dt className="text-[11px] font-semibold text-muted">Proficiency level</dt>
            <dd>
              {isLearner ? (
                <LevelBadge level={user.level} />
              ) : (
                <Badge tone="neutral">Not applicable to teaching accounts</Badge>
              )}
            </dd>
          </div>
        </dl>
      </Card>

      <Card className="space-y-5 p-6">
        <div className="flex items-start gap-3">
          <IconTile tone="danger">
            <TriangleAlert className="h-5 w-5" aria-hidden="true" />
          </IconTile>
          <div>
            <h3 className="text-sm font-bold text-foreground">Data &amp; privacy</h3>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              Download everything we store about you, or permanently erase the account. Erasure is
              irreversible and removes your attempts, mastery records and agent memory.
            </p>
          </div>
        </div>

        {dataError && <Alert tone="error">{dataError}</Alert>}
        {dataMsg && <Alert tone="success">{dataMsg}</Alert>}

        <div className="flex flex-wrap items-center gap-3 border-t border-border pt-5">
          <Button size="sm" variant="secondary" onClick={onExport} loading={dataBusy}>
            <Download aria-hidden="true" className="h-3.5 w-3.5" />
            Download my data
          </Button>

          {!confirmDelete ? (
            <Button variant="danger" size="sm" onClick={onRequestDelete} disabled={dataBusy}>
              <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
              Delete my account
            </Button>
          ) : (
            <span className="flex flex-wrap items-center gap-3 rounded-xl border border-danger-soft bg-danger-soft px-3 py-2">
              <span className="text-xs font-semibold text-danger">Delete permanently?</span>
              <Button variant="danger" size="sm" onClick={onDelete} loading={dataBusy}>
                Yes, erase everything
              </Button>
              <Button variant="secondary" size="sm" onClick={onCancelDelete} disabled={dataBusy}>
                Cancel
              </Button>
            </span>
          )}
        </div>
      </Card>
    </div>
  );
}

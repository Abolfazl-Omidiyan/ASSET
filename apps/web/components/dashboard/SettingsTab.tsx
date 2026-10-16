"use client";

/** Settings tab: platform telemetry plus the data-export / account-erasure controls. */

import { Download, Trash2 } from "lucide-react";

import type { AuthUser } from "@/lib/auth";
import { Card } from "@/components/ui/Card";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";

export default function SettingsTab({
  user,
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
  dataBusy: boolean;
  dataMsg: string;
  dataError: string;
  confirmDelete: boolean;
  onExport: () => void;
  onDelete: () => void;
  onCancelDelete: () => void;
  onRequestDelete: () => void;
}) {
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <Card className="p-8 shadow-sm dark:shadow-2xl">
        <h2 className="mb-2 text-lg font-bold text-foreground">Platform Settings</h2>
        <p className="mb-6 text-xs text-muted">
          Configure interface appearance and agent response telemetry.
        </p>
        <div className="space-y-4 text-xs text-muted">
          <p>
            • Autonomous Agent Pipeline:{" "}
            <span className="font-bold text-emerald-600 dark:text-emerald-400">Enabled</span>
          </p>
          <p>
            • Quality Review Threshold:{" "}
            <span className="font-bold text-indigo-600 dark:text-indigo-400">
              90% Confidence Score
            </span>
          </p>
          <p>
            • Session:{" "}
            <span className="font-bold text-emerald-600 dark:text-emerald-400">
              Authenticated as {user.email || user.name}
            </span>
          </p>
        </div>
      </Card>

      <Card className="p-8 shadow-sm dark:shadow-2xl">
        <h2 className="mb-2 text-lg font-bold text-foreground">Data &amp; privacy</h2>
        <p className="mb-6 text-xs text-muted">
          Download a copy of everything we store about you, or permanently erase your account and
          personal data. Erasure is irreversible.
        </p>

        {dataError && (
          <Alert tone="error" className="mb-4">
            {dataError}
          </Alert>
        )}
        {dataMsg && (
          <Alert tone="success" className="mb-4">
            {dataMsg}
          </Alert>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" onClick={onExport} loading={dataBusy}>
            <Download aria-hidden="true" className="h-3.5 w-3.5" />
            Download my data
          </Button>

          {!confirmDelete ? (
            <Button variant="danger" size="sm" onClick={onRequestDelete} disabled={dataBusy}>
              <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
              Delete my account
            </Button>
          ) : (
            <span className="flex flex-wrap items-center gap-3">
              <span className="text-xs text-muted">Delete permanently?</span>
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

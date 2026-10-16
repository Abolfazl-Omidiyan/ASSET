"use client";

/** Content Library tab: review generated modules and their pipeline status. */

import { BookOpen, CheckCircle2, ShieldCheck } from "lucide-react";

import type { ContentModule } from "@/lib/api";
import { Card } from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import EmptyState from "@/components/ui/EmptyState";

export default function LibraryTab({
  items,
  role,
  onAction,
  onOpenStudio,
}: {
  items: ContentModule[];
  role: string;
  onAction: (id: number, newStatus: string) => void;
  onOpenStudio: () => void;
}) {
  const isTeacher = role === "teacher";

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div>
        <h2 className="text-xl font-bold text-foreground">Content Library &amp; Quality Assurance</h2>
        <p className="text-xs text-muted">
          Review AI-generated curriculum items, confidence ratings and pipeline statuses.
        </p>
      </div>

      {items.length === 0 ? (
        <EmptyState
          icon={<BookOpen className="h-6 w-6" />}
          title="No modules yet."
          description={
            isTeacher
              ? "Generate your first module in the Teacher Studio."
              : "Published lessons will appear here once a teacher approves them."
          }
          action={
            isTeacher ? (
              <Button size="sm" onClick={onOpenStudio}>
                Open Teacher Studio
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="space-y-4">
          {items.map((item) => {
            const confidencePct = Math.round(item.confidence * 100);
            const published = item.status === "published";
            return (
              <Card
                key={item.id}
                className="flex flex-col items-start justify-between gap-4 p-6 shadow-sm md:flex-row md:items-center dark:shadow-xl"
              >
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="brand">{item.module_type}</Badge>
                    <Badge tone="success">
                      <ShieldCheck className="h-3 w-3" /> AI Confidence: {confidencePct}%
                    </Badge>
                  </div>
                  <h4 className="text-base font-bold text-foreground">{item.title}</h4>
                  <p className="text-xs text-muted">
                    Pipeline Status:{" "}
                    <span
                      className={
                        published
                          ? "font-semibold text-emerald-600 dark:text-emerald-400"
                          : "font-semibold text-amber-600 dark:text-amber-400"
                      }
                    >
                      {published ? "Published" : "Pending Teacher Review"}
                    </span>
                  </p>
                </div>

                {isTeacher ? (
                  <div className="flex items-center gap-2">
                    {!published ? (
                      <Button
                        variant="success"
                        size="sm"
                        onClick={() => onAction(item.id, "Approved")}
                      >
                        Approve Module
                      </Button>
                    ) : (
                      <Button
                        variant="secondary"
                        size="sm"
                        className="border-amber-500/40 bg-amber-500/10 text-amber-700 hover:bg-amber-500/20 dark:text-amber-300"
                        onClick={() => onAction(item.id, "Pending Teacher Review")}
                      >
                        Revoke Approval
                      </Button>
                    )}
                  </div>
                ) : (
                  <Badge tone="success" className="px-3 py-1.5 text-xs normal-case">
                    <CheckCircle2 className="h-4 w-4" /> Teacher Verified
                  </Badge>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

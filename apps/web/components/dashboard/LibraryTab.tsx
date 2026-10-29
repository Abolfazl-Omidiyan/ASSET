"use client";

/**
 * Content library: everything the agent has produced, with its confidence score
 * and review status. Teachers can publish or pull a module back to review.
 */

import { useMemo, useState } from "react";
import {
  BookOpen,
  ClipboardList,
  FileText,
  Headphones,
  Layers,
  Play,
  Search,
  ShieldCheck,
  Sparkles,
  Wand2,
  type LucideIcon,
} from "lucide-react";

import type { ContentModule } from "@/lib/api";
import { Card } from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import EmptyState from "@/components/ui/EmptyState";
import IconTile from "@/components/ui/IconTile";
import LevelBadge from "@/components/ui/LevelBadge";
import ProgressBar from "@/components/ui/ProgressBar";
import SectionHeading from "@/components/ui/SectionHeading";
import Segmented from "@/components/ui/Segmented";

import ListeningLab from "./ListeningLab";

type Filter = "all" | "draft" | "pending" | "published";

const TYPE_ICONS: Record<string, LucideIcon> = {
  quiz: ClipboardList,
  game: Sparkles,
  lesson: BookOpen,
  reading: FileText,
  listening: Headphones,
  flashcard: Layers,
  mini_app: Sparkles,
  video: Play,
};

const STATUS_TONES = {
  published: "success",
  pending: "warning",
  draft: "neutral",
} as const;

export default function LibraryTab({
  items,
  role,
  onAction,
  onOpen,
  onOpenStudio,
}: {
  items: ContentModule[];
  role: string;
  onAction: (id: number, newStatus: string) => void;
  onOpen?: (moduleId: number) => void;
  onOpenStudio: () => void;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const isTeacher = role === "teacher" || role === "admin";

  const counts = useMemo(
    () => ({
      all: items.length,
      draft: items.filter((item) => item.status === "draft").length,
      pending: items.filter((item) => item.status === "pending").length,
      published: items.filter((item) => item.status === "published").length,
    }),
    [items],
  );

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return items.filter((item) => {
      if (filter !== "all" && item.status !== filter) return false;
      if (!needle) return true;
      return `${item.title} ${item.topic ?? ""} ${item.module_type}`
        .toLowerCase()
        .includes(needle);
    });
  }, [items, filter, query]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {/* The listening agent's own surface: pick → play → graded with reasons */}
      {role === "learner" && <ListeningLab />}

      <SectionHeading
        eyebrow="Agent output"
        title="Content library"
        description="Every module the agent has generated, with the confidence it self-reported and where it sits in the review pipeline."
        actions={
          isTeacher && (
            <Button size="sm" onClick={onOpenStudio}>
              <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
              Generate a module
            </Button>
          )
        }
      />

      {items.length > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <Segmented<Filter>
            ariaLabel="Filter modules by review status"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: "All", count: counts.all },
              { value: "draft", label: "Draft", count: counts.draft },
              { value: "pending", label: "In review", count: counts.pending },
              { value: "published", label: "Published", count: counts.published },
            ]}
          />
          <label className="relative min-w-[12rem] flex-1">
            <Search
              className="pointer-events-none absolute start-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <span className="sr-only">Search modules</span>
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search by title or topic…"
              className="w-full rounded-xl border border-border bg-surface py-2 pe-3 ps-9 text-xs text-foreground outline-none transition placeholder:text-muted focus:border-brand"
            />
          </label>
        </div>
      )}

      {items.length === 0 ? (
        <EmptyState
          icon={<BookOpen className="h-6 w-6" aria-hidden="true" />}
          title="The library is empty"
          description={
            isTeacher
              ? "Generate your first module in the Agent Studio — it lands here for review before students ever see it."
              : "Modules your teacher assigns will appear here once they are published."
          }
          action={
            isTeacher ? (
              <Button size="sm" onClick={onOpenStudio}>
                <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
                Open the Agent Studio
              </Button>
            ) : undefined
          }
        />
      ) : visible.length === 0 ? (
        <Card className="p-8 text-center text-xs text-muted">
          Nothing matches this filter yet.
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {visible.map((item) => {
            const Icon = TYPE_ICONS[item.module_type] ?? BookOpen;
            const confidence = Math.round((item.confidence ?? 0) * 100);
            const status = (item.status in STATUS_TONES ? item.status : "draft") as keyof typeof STATUS_TONES;

            return (
              <Card
                key={item.id}
                className="flex flex-col gap-4 p-5 transition hover:border-brand/40 hover:shadow-lg hover:shadow-brand/5 cursor-pointer"
                onClick={() => onOpen?.(item.id)}
              >
                <div className="flex items-start gap-3">
                  <IconTile tone={status === "published" ? "success" : "brand"}>
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </IconTile>
                  <div className="min-w-0 flex-1">
                    <h3 className="truncate text-sm font-bold text-foreground">{item.title}</h3>
                    <p className="mt-0.5 truncate text-[11px] text-muted">
                      {item.module_type}
                      {item.topic ? ` · ${item.topic}` : ""} · {item.questions.length} questions
                    </p>
                  </div>
                  <Badge tone={STATUS_TONES[status]}>{item.status}</Badge>
                </div>

                {item.summary && (
                  <p className="line-clamp-2 text-[11px] leading-relaxed text-muted">{item.summary}</p>
                )}

                <div className="flex flex-wrap items-center gap-2">
                  <LevelBadge level={item.level} />
                  <Badge tone="neutral">
                    <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                    Confidence {confidence}%
                  </Badge>
                </div>

                <ProgressBar
                  value={confidence}
                  tone={confidence >= 90 ? "success" : confidence >= 70 ? "brand" : "warning"}
                  size="sm"
                  label="Verifier confidence"
                />

                {isTeacher && (
                  <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-border pt-4">
                    {item.status === "published" ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => onAction(item.id, "Review")}
                      >
                        Pull back to review
                      </Button>
                    ) : (
                      <Button variant="success" size="sm" onClick={() => onAction(item.id, "Approved")}>
                        Approve &amp; publish
                      </Button>
                    )}
                    <span className="text-[11px] text-muted">
                      {item.status === "published" ? "Visible to students" : "Hidden from students"}
                    </span>
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

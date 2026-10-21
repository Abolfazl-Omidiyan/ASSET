"use client";

/** Teacher lesson-plan card: the structured classroom document the agent
 * produces when a teacher asks for a lesson plan. Rendered inside the chat
 * bubble that introduced it and rebuilt from history on reload.
 *
 * Sections appear whole or not at all — never half-hidden.
 */

import {
  AlertTriangle,
  BookOpen,
  Clock,
  GraduationCap,
  Layers,
  ListChecks,
  Presentation,
  Target,
} from "lucide-react";

import type { LessonPlanInfo, PlanStageInfo } from "@/lib/api";

function Section({
  icon: Icon,
  label,
  children,
}: {
  icon: typeof Target;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-muted">
        <Icon className="h-3 w-3" aria-hidden="true" />
        <span>{label}</span>
      </div>
      <div className="mt-1.5">{children}</div>
    </div>
  );
}

function Bullets({ items, ordered = false }: { items: string[]; ordered?: boolean }) {
  const ListTag = ordered ? "ol" : "ul";
  return (
    <ListTag
      className={`ms-4 space-y-1 text-xs text-foreground ${
        ordered ? "list-decimal" : "list-disc"
      }`}
    >
      {items.map((item, i) => (
        <li key={i} className="leading-relaxed">
          {item}
        </li>
      ))}
    </ListTag>
  );
}

function StageBlock({ stage, index }: { stage: PlanStageInfo; index: number }) {
  return (
    <li className="rounded-xl border border-border bg-surface-2 p-3">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-xs font-bold text-brand-ink">
          {index + 1}. {stage.name}
        </span>
        {typeof stage.minutes === "number" && (
          <span className="inline-flex items-center gap-0.5 rounded-md bg-brand-soft px-1.5 py-0.5 text-[9px] font-semibold text-brand-ink">
            <Clock className="h-2.5 w-2.5" aria-hidden="true" />
            {stage.minutes} min
          </span>
        )}
        {stage.interaction && (
          <span className="rounded-md border border-border px-1.5 py-0.5 text-[9px] font-semibold text-muted">
            {stage.interaction}
          </span>
        )}
      </div>
      {stage.teacher_action && (
        <p className="mt-1.5 text-xs leading-relaxed text-foreground">
          <span className="font-semibold">Teacher:</span> {stage.teacher_action}
        </p>
      )}
      {stage.learner_activity && (
        <p className="mt-1 text-xs leading-relaxed text-muted">
          <span className="font-semibold">Students:</span> {stage.learner_activity}
        </p>
      )}
      {stage.instructions && stage.instructions.length > 0 && (
        <ul className="ms-4 mt-1.5 list-disc space-y-1">
          {stage.instructions.map((instruction, i) => (
            <li key={i} className="text-[11px] italic leading-relaxed text-muted">
              {instruction}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export default function LessonPlanCard({ plan }: { plan: LessonPlanInfo }) {
  const stages = plan.stages ?? [];
  return (
    <div className="mt-4 space-y-4 border-t border-border pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1.5 text-xs font-bold text-brand-ink">
          <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{plan.title || "Lesson Plan"}</span>
        </span>
        {plan.level && (
          <span className="inline-flex items-center gap-0.5 rounded-md bg-brand-soft px-1.5 py-0.5 text-[9px] font-semibold text-brand-ink">
            <GraduationCap className="h-2.5 w-2.5" aria-hidden="true" />
            {plan.level}
          </span>
        )}
        {typeof plan.duration_minutes === "number" && (
          <span className="inline-flex items-center gap-0.5 rounded-md border border-border px-1.5 py-0.5 text-[9px] font-semibold text-muted">
            <Clock className="h-2.5 w-2.5" aria-hidden="true" />
            {plan.duration_minutes} min
          </span>
        )}
      </div>

      {plan.description && (
        <p className="text-xs leading-relaxed text-muted">{plan.description}</p>
      )}

      {plan.objectives && plan.objectives.length > 0 && (
        <Section icon={Target} label="Objectives">
          <Bullets items={plan.objectives} />
        </Section>
      )}

      {stages.length > 0 && (
        <Section icon={Layers} label="Lesson stages">
          <ol className="space-y-2">
            {stages.map((stage, i) => (
              <StageBlock key={`${stage.name}-${i}`} stage={stage} index={i} />
            ))}
          </ol>
        </Section>
      )}

      {plan.materials && plan.materials.length > 0 && (
        <Section icon={Presentation} label="Materials">
          <Bullets items={plan.materials} />
        </Section>
      )}

      {plan.board_plan && plan.board_plan.length > 0 && (
        <Section icon={Presentation} label="Board plan">
          <Bullets items={plan.board_plan} />
        </Section>
      )}

      {plan.assessment && plan.assessment.length > 0 && (
        <Section icon={ListChecks} label="Assessment">
          <Bullets items={plan.assessment} />
        </Section>
      )}

      {plan.anticipated_problems && plan.anticipated_problems.length > 0 && (
        <Section icon={AlertTriangle} label="Anticipated problems">
          <ul className="space-y-1.5">
            {plan.anticipated_problems.map((item, i) => (
              <li key={i} className="text-xs leading-relaxed">
                <span className="font-semibold text-foreground">{item.problem}</span>
                {item.fallback && (
                  <span className="text-muted"> — {item.fallback}</span>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {plan.extension && plan.extension.length > 0 && (
        <Section icon={Clock} label="If time remains">
          <Bullets items={plan.extension} />
        </Section>
      )}
    </div>
  );
}

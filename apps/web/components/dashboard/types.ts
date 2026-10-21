/** Shared types for the dashboard surface. */

import type { LucideIcon } from "lucide-react";

import type { LessonPlanInfo, PublicQuiz } from "@/lib/api";

export type DashboardTab = "hub" | "library" | "companion" | "progress" | "profile" | "settings";

export interface NavItem {
  id: DashboardTab;
  labelKey: string;
  label: string;
  icon: LucideIcon;
}

/** Per-question UI state, shared by chat quizzes and the practice overlay. */
export interface QuestionState {
  selected: string;
  /** True while the server is grading; the verdict is not yet known. */
  pending?: boolean;
  evaluated: boolean;
  correct: boolean;
  resolvedAnswer: string;
  /** Set when the answer was accepted as a valid alternative order. */
  acceptedAlternative?: boolean;
  explanation?: string | null;
}

/** The minimal shape both `PublicQuestion` and `ModuleQuestion` satisfy. */
export interface McqQuestion {
  id: number;
  question: string;
  options: string[];
}

/** A rendered chat bubble; a quiz is attached to the AI bubble that introduced it. */
export interface ChatMessageItem {
  id: string;
  sender: string;
  text: string;
  quiz?: PublicQuiz;
  plan?: LessonPlanInfo;
  /** Coarse display hint: "quiz" | "game" | "image" | "lesson_plan" — drives the bubble chrome. */
  kind?: string | null;
  /** Image the user attached (data URL) — rendered as a thumbnail. */
  attachment?: { name: string; url: string };
}

/** Question state keyed by quiz key (chat) or question id (practice overlay). */
export type QuestionStateMap = Record<string, QuestionState>;

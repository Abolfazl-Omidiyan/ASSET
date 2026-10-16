/** Shared types for the dashboard surface. */

import type { LucideIcon } from "lucide-react";

import type { PublicQuiz } from "@/lib/api";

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
  evaluated: boolean;
  correct: boolean;
  resolvedAnswer: string;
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
}

/** Question state keyed by quiz key (chat) or question id (practice overlay). */
export type QuestionStateMap = Record<string, QuestionState>;

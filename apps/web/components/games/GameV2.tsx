"use client";

import { useState } from "react";

import { GameShell } from "./GameShell";
import { GAME_RENDERERS } from "./renderers";
import type {
  GameAnswer,
  GameArtifactV2,
  GameEvaluator,
  GameRenderMode,
  GameRoundV2,
} from "./types";

function normalize(value: string): string {
  return value.trim().toLowerCase();
}

function equalArrays(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((item, index) => item === b[index]);
}

function evaluateLocally(
  round: GameRoundV2,
  answer: GameAnswer,
): { is_correct: boolean; points_awarded: number } {
  if (round.mechanic === "choice") {
    const chosen = Array.isArray(answer) ? answer : [String(answer)];
    const correct =
      chosen.length === round.evaluation.correct_option_ids.length &&
      chosen.every((id) => round.evaluation.correct_option_ids.includes(id));
    return {
      is_correct: correct,
      points_awarded: correct ? (round.evaluation.points ?? 1) : 0,
    };
  }
  if (round.mechanic === "text_entry") {
    if (typeof answer !== "string") return { is_correct: false, points_awarded: 0 };
    const accepted = round.evaluation.accepted_answers.map(normalize);
    const correct = accepted.includes(normalize(answer));
    return {
      is_correct: correct,
      points_awarded: correct ? (round.evaluation.points ?? 1) : 0,
    };
  }
  if (round.mechanic === "ordering") {
    const correct = Array.isArray(answer) && equalArrays(answer, round.evaluation.correct_order);
    return {
      is_correct: correct,
      points_awarded: correct ? (round.evaluation.points ?? 1) : 0,
    };
  }
  if (!answer || Array.isArray(answer) || typeof answer === "string") {
    return { is_correct: false, points_awarded: 0 };
  }
  const keys = Object.keys(round.evaluation.correct_matches);
  const correct =
    keys.length === Object.keys(answer).length &&
    keys.every((key) => answer[key] === round.evaluation.correct_matches[key]);
  return {
    is_correct: correct,
    points_awarded: correct ? (round.evaluation.points ?? 1) : 0,
  };
}

/** Human-readable correct answer for the round, shown after a mistake. */
function correctAnswerText(round: GameRoundV2): string {
  if (round.mechanic === "choice") {
    return round.interaction.options
      .filter((option) => round.evaluation.correct_option_ids.includes(option.id))
      .map((option) => option.text)
      .join(", ");
  }
  if (round.mechanic === "text_entry") {
    return round.evaluation.accepted_answers[0] ?? "";
  }
  if (round.mechanic === "ordering") {
    const byId = new Map(round.interaction.items.map((item) => [item.id, item.text]));
    return round.evaluation.correct_order.map((id) => byId.get(id) ?? id).join(" → ");
  }
  const left = new Map(round.interaction.left_items.map((item) => [item.id, item.text]));
  const right = new Map(round.interaction.right_items.map((item) => [item.id, item.text]));
  return Object.entries(round.evaluation.correct_matches)
    .map(([leftId, rightId]) => `${left.get(leftId) ?? leftId} → ${right.get(rightId) ?? rightId}`)
    .join("; ");
}

export function GameV2({
  artifact,
  evaluator,
  mode,
}: {
  artifact: GameArtifactV2;
  evaluator?: GameEvaluator;
  mode: GameRenderMode;
}) {
  const [index, setIndex] = useState(0);
  const [score, setScore] = useState(0);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const [answered, setAnswered] = useState(false);
  const [done, setDone] = useState(false);

  const round = artifact.rounds[index];
  const Renderer = GAME_RENDERERS[round.mechanic];

  const submit = async (answer: GameAnswer) => {
    if (checking || answered) return;
    setChecking(true);
    setError("");
    try {
      if (!evaluator && mode !== "owner_preview") {
        setError("Game evaluation is unavailable.");
        return;
      }
      const result = evaluator
        ? await evaluator(index, answer)
        : { ...evaluateLocally(round, answer), round_index: index };
      if (
        result.round_index !== index ||
        typeof result.is_correct !== "boolean" ||
        typeof result.points_awarded !== "number"
      ) {
        setError("Received an invalid response. Please try again.");
        return;
      }
      if (result.is_correct) {
        setScore((prev) => prev + Math.max(0, result.points_awarded));
        setFeedback(
          result.points_awarded > 0
            ? `Correct! +${result.points_awarded}`
            : "Correct!",
        );
      } else {
        const reveal = correctAnswerText(round);
        setFeedback(reveal ? `Not quite. Correct answer: ${reveal}` : "Not quite.");
      }
      setAnswered(true);
    } catch (err) {
      const status = (err as { status?: number } | null)?.status;
      setError(
        status === 409
          ? "This game was updated. Reload the page to continue with the new version."
          : "Could not check that answer. Please try again.",
      );
    } finally {
      setChecking(false);
    }
  };

  const next = () => {
    setFeedback("");
    setError("");
    setAnswered(false);
    if (index + 1 < artifact.rounds.length) setIndex(index + 1);
    else setDone(true);
  };

  const restart = () => {
    setIndex(0);
    setScore(0);
    setFeedback("");
    setError("");
    setAnswered(false);
    setDone(false);
  };

  return (
    <GameShell
      title={artifact.title}
      instructions={artifact.instructions}
      level={artifact.level}
      current={index + 1}
      total={artifact.rounds.length}
      completed={answered ? index + 1 : index}
      score={score}
      feedback={feedback}
      error={error}
      checking={checking}
      done={done}
      onRestart={restart}
      media={artifact.media}
      accessibility={artifact.accessibility}
      footer={
        answered ? (
          <button
            type="button"
            onClick={next}
            className="mt-3 rounded-lg border border-border px-3 py-1 text-xs"
          >
            {index + 1 < artifact.rounds.length ? "Next round" : "Finish"}
          </button>
        ) : null
      }
    >
      <Renderer
        key={`${artifact.game_type}-${index}`}
        round={round}
        disabled={checking || answered}
        onSubmit={(answer) => void submit(answer)}
      />
    </GameShell>
  );
}

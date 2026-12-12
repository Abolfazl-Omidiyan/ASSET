"use client";

import { useMemo, useState, type ReactNode } from "react";

import { shuffleWith } from "@/lib/gameRandom";

import type {
  ChoiceRound,
  GameAnswer,
  GameMechanic,
  GameRoundV2,
  MatchingRound,
  OrderingRound,
  TextEntryRound,
} from "./types";

export interface RoundRendererProps {
  round: GameRoundV2;
  disabled: boolean;
  onSubmit: (answer: GameAnswer) => void;
}

function Hint({ text }: { text?: string }) {
  return text ? <div className="mt-1 text-[10px] text-muted">Hint: {text}</div> : null;
}

function ChoiceRenderer({ round, disabled, onSubmit }: RoundRendererProps) {
  const [selected, setSelected] = useState<string[]>([]);
  if (round.mechanic !== "choice") return null;
  const typed = round as ChoiceRound;

  const toggle = (id: string) => {
    if (disabled) return;
    if (!typed.interaction.multi_select) {
      onSubmit(id);
      return;
    }
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  return (
    <div className="space-y-2">
      <div className="text-sm">{typed.prompt}</div>
      <Hint text={typed.hint} />
      <div className="grid gap-2 sm:grid-cols-2">
        {typed.interaction.options.map((option) => {
          const active = selected.includes(option.id);
          return (
            <button
              key={option.id}
              type="button"
              disabled={disabled}
              aria-pressed={active}
              onClick={() => toggle(option.id)}
              className={`rounded-lg border px-3 py-2 text-start text-[11px] transition disabled:opacity-50 ${
                active
                  ? "border-brand bg-brand-soft text-brand-ink"
                  : "border-border bg-surface text-muted hover:border-brand/40 hover:bg-brand-soft hover:text-foreground"
              }`}
            >
              {option.text}
            </button>
          );
        })}
      </div>
      {typed.interaction.multi_select && (
        <button
          type="button"
          disabled={disabled || selected.length === 0}
          onClick={() => onSubmit(selected)}
          className="rounded-lg border border-border px-3 py-1 text-xs disabled:opacity-50"
        >
          Submit selection
        </button>
      )}
    </div>
  );
}

function TextEntryRenderer({ round, disabled, onSubmit }: RoundRendererProps) {
  const [value, setValue] = useState("");
  if (round.mechanic !== "text_entry") return null;
  const typed = round as TextEntryRound;
  const submit = () => {
    const answer = value.trim();
    if (!disabled && answer) onSubmit(answer);
  };

  return (
    <div className="space-y-2">
      <div className="text-sm">{typed.prompt}</div>
      <Hint text={typed.hint} />
      <input
        value={value}
        disabled={disabled}
        maxLength={typed.interaction.max_length ?? 500}
        placeholder={typed.interaction.placeholder}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter") submit();
        }}
        className="w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs disabled:opacity-50"
        aria-label={typed.prompt}
      />
      <button
        type="button"
        disabled={disabled || !value.trim()}
        onClick={submit}
        className="rounded-lg border border-border px-3 py-1 text-xs disabled:opacity-50"
      >
        Submit
      </button>
    </div>
  );
}

function OrderingRenderer({ round, disabled, onSubmit }: RoundRendererProps) {
  const [order, setOrder] = useState<string[]>([]);
  if (round.mechanic !== "ordering") return null;
  const typed = round as OrderingRound;
  const pool = typed.interaction.items.filter((item) => !order.includes(item.id));
  const byId = new Map(typed.interaction.items.map((item) => [item.id, item]));

  return (
    <div className="space-y-2">
      <div className="text-sm">{typed.prompt}</div>
      <Hint text={typed.hint} />
      <div className="min-h-10 rounded-lg border border-dashed border-border bg-surface p-2">
        <div className="flex flex-wrap gap-1.5">
          {order.map((id, index) => (
            <button
              key={id}
              type="button"
              disabled={disabled}
              onClick={() => setOrder((prev) => prev.filter((item) => item !== id))}
              className="rounded-lg border border-brand/40 bg-brand-soft px-2.5 py-1 text-[11px] text-brand-ink disabled:opacity-50"
              aria-label={`Remove ${byId.get(id)?.text ?? id} from position ${index + 1}`}
            >
              {byId.get(id)?.text ?? id}
            </button>
          ))}
          {order.length === 0 && (
            <span className="text-[10px] text-muted">Choose items in order.</span>
          )}
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {pool.map((item) => (
          <button
            key={item.id}
            type="button"
            disabled={disabled}
            onClick={() => setOrder((prev) => [...prev, item.id])}
            className="rounded-lg border border-border bg-surface px-2.5 py-1 text-[11px] text-foreground disabled:opacity-50"
          >
            {item.text}
          </button>
        ))}
      </div>
      <button
        type="button"
        disabled={disabled || order.length !== typed.interaction.items.length}
        onClick={() => onSubmit(order)}
        className="rounded-lg border border-border px-3 py-1 text-xs disabled:opacity-50"
      >
        Submit order
      </button>
    </div>
  );
}

function MatchingRoundView({
  round,
  disabled,
  onSubmit,
}: {
  round: MatchingRound;
  disabled: boolean;
  onSubmit: (answer: GameAnswer) => void;
}) {
  const [matches, setMatches] = useState<Record<string, string>>({});
  const leftItems = useMemo(
    () => shuffleWith(round.interaction.left_items),
    [round.interaction.left_items],
  );
  const rightItems = useMemo(
    () => shuffleWith(round.interaction.right_items),
    [round.interaction.right_items],
  );
  const complete = round.interaction.left_items.every((item) => matches[item.id]);

  return (
    <div className="space-y-2">
      <div className="text-sm">{round.prompt}</div>
      <Hint text={round.hint} />
      <div className="space-y-2">
        {leftItems.map((left) => (
          <label key={left.id} className="grid grid-cols-[1fr_1fr] items-center gap-2 text-xs">
            <span className="rounded-lg border border-border bg-surface px-2 py-1.5">
              {left.text}
            </span>
            <select
              value={matches[left.id] ?? ""}
              disabled={disabled}
              onChange={(event) =>
                setMatches((prev) => ({ ...prev, [left.id]: event.target.value }))
              }
              className="rounded-lg border border-border bg-surface px-2 py-1.5 text-xs disabled:opacity-50"
              aria-label={`Match for ${left.text}`}
            >
              <option value="">Choose a match…</option>
              {rightItems.map((right) => (
                <option key={right.id} value={right.id}>
                  {right.text}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <button
        type="button"
        disabled={disabled || !complete}
        onClick={() => onSubmit(matches)}
        className="rounded-lg border border-border px-3 py-1 text-xs disabled:opacity-50"
      >
        Submit matches
      </button>
    </div>
  );
}

function MatchingRenderer({ round, disabled, onSubmit }: RoundRendererProps) {
  if (round.mechanic !== "matching") return null;
  return (
    <MatchingRoundView
      round={round as MatchingRound}
      disabled={disabled}
      onSubmit={onSubmit}
    />
  );
}

export const GAME_RENDERERS: Record<
  GameMechanic,
  (props: RoundRendererProps) => ReactNode
> = {
  choice: (props) => <ChoiceRenderer {...props} />,
  text_entry: (props) => <TextEntryRenderer {...props} />,
  ordering: (props) => <OrderingRenderer {...props} />,
  matching: (props) => <MatchingRenderer {...props} />,
};

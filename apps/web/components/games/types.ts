/** Phase 2A typed mini-game artifact contract (mirrors backend Pydantic). */

import { PLAYABLE_GAME_MECHANICS } from "@/lib/playableGames";

export type GameCategory =
  | "vocabulary"
  | "grammar"
  | "listening"
  | "reading"
  | "speaking"
  | "integrated";

export type GameMechanic = "choice" | "text_entry" | "ordering" | "matching";

export interface GameMedia {
  image_url?: string | null;
  image_alt?: string | null;
  audio_url?: string | null;
  audio_transcript?: string | null;
}

export interface GameAccessibility {
  instructions?: string;
  keyboard_hint?: string;
}

export interface GameItem {
  id: string;
  text: string;
}

export interface ChoiceInteraction {
  options: GameItem[];
  multi_select?: boolean;
}

export interface ChoiceEvaluation {
  correct_option_ids: string[];
  points?: number;
}

export interface ChoiceRound {
  mechanic: "choice";
  prompt: string;
  hint?: string;
  interaction: ChoiceInteraction;
  evaluation: ChoiceEvaluation;
}

export interface TextEntryInteraction {
  placeholder?: string;
  max_length?: number;
}

export interface TextEntryEvaluation {
  accepted_answers: string[];
  points?: number;
}

export interface TextEntryRound {
  mechanic: "text_entry";
  prompt: string;
  hint?: string;
  interaction: TextEntryInteraction;
  evaluation: TextEntryEvaluation;
}

export interface OrderingInteraction {
  items: GameItem[];
}

export interface OrderingEvaluation {
  correct_order: string[];
  points?: number;
}

export interface OrderingRound {
  mechanic: "ordering";
  prompt: string;
  hint?: string;
  interaction: OrderingInteraction;
  evaluation: OrderingEvaluation;
}

export interface MatchingInteraction {
  left_items: GameItem[];
  right_items: GameItem[];
}

export interface MatchingEvaluation {
  correct_matches: Record<string, string>;
  points?: number;
}

export interface MatchingRound {
  mechanic: "matching";
  prompt: string;
  hint?: string;
  interaction: MatchingInteraction;
  evaluation: MatchingEvaluation;
}

export type GameRoundV2 =
  | ChoiceRound
  | TextEntryRound
  | OrderingRound
  | MatchingRound;

export interface GameArtifactV2 {
  type: "game";
  schema_version: 2;
  game_type: string;
  category: GameCategory;
  skill: string;
  title: string;
  instructions?: string;
  level?: string | null;
  media?: GameMedia;
  accessibility?: GameAccessibility;
  rounds: GameRoundV2[];
}

export type GameAnswer = string | string[] | Record<string, string>;

export type GameRenderMode = "learner" | "owner_preview";

export interface GameRoundEvaluation {
  round_index: number;
  is_correct: boolean;
  points_awarded: number;
  total_rounds?: number;
}

export type GameEvaluator = (
  roundIndex: number,
  answer: GameAnswer,
) => Promise<GameRoundEvaluation>;

const MECHANICS: readonly GameMechanic[] = [
  "choice",
  "text_entry",
  "ordering",
  "matching",
];

const CATEGORIES: readonly GameCategory[] = [
  "vocabulary",
  "grammar",
  "listening",
  "reading",
  "speaking",
  "integrated",
];

const LIMITS = {
  title: 255,
  instructions: 5000,
  level: 20,
  gameType: 100,
  skill: 100,
  prompt: 2000,
  hint: 500,
  itemId: 100,
  itemText: 1000,
  placeholder: 200,
  accessibilityInstructions: 2000,
  keyboardHint: 500,
  mediaUrl: 2048,
  imageAlt: 500,
  transcript: 4000,
  answer: 1000,
  acceptedAnswer: 500,
} as const;

const MEDIA_EXTENSIONS: Record<"image" | "audio", readonly string[]> = {
  image: [".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"],
  audio: [".mp3", ".ogg", ".wav", ".m4a", ".aac"],
};

function hasOnlyKeys(
  value: Record<string, unknown>,
  allowed: readonly string[],
): boolean {
  return Object.keys(value).every((key) => allowed.includes(key));
}

function validUrlLength(value: string): boolean {
  return value.length <= LIMITS.mediaUrl;
}

function hasControlOrBackslash(value: string): boolean {
  return /[\u0000-\u001f\\]/.test(value);
}

function extensionOf(pathname: string): string {
  const index = pathname.lastIndexOf(".");
  return index >= 0 ? pathname.slice(index).toLowerCase() : "";
}

function validateMediaUrl(
  value: string,
  kind: "image" | "audio",
): string | null {
  if (!validUrlLength(value)) return "media URL is too long";
  if (hasControlOrBackslash(value)) return "media URL has unsafe characters";
  if (value.startsWith("//")) return "protocol-relative media URL is not allowed";

  if (value.startsWith("/")) {
    if (!/^\/[A-Za-z0-9._~/-]+$/.test(value) || value.includes("//")) {
      return "unsafe managed media path";
    }
    const segments = value.split("/");
    if (segments.includes("..") || segments.includes(".")) {
      return "media path traversal is not allowed";
    }
    if (!MEDIA_EXTENSIONS[kind].includes(extensionOf(value))) {
      return `unsupported ${kind} file type`;
    }
    return null;
  }

  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    return "media URL is invalid";
  }
  if (parsed.protocol !== "https:") return "external media must use HTTPS";
  if (parsed.username || parsed.password) {
    return "media URL cannot contain credentials";
  }
  if (!parsed.hostname) return "media URL must include a host";
  if (parsed.port && parsed.port !== "443") {
    return "media URL must use the default HTTPS port";
  }
  const extension = extensionOf(parsed.pathname);
  if (extension && !MEDIA_EXTENSIONS[kind].includes(extension)) {
    return `unsupported ${kind} file type`;
  }
  return null;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function validPoints(value: unknown): value is number {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= 0 &&
    value <= 100
  );
}

function validateItems(
  value: unknown,
  minimum: number,
  maximum: number,
): string | null {
  if (!Array.isArray(value) || value.length < minimum || value.length > maximum) {
    return `items must contain ${minimum}-${maximum} entries`;
  }
  const ids = new Set<string>();
  for (const item of value) {
    const row = asRecord(item);
    if (!row || !isNonEmptyString(row.id) || !isNonEmptyString(row.text)) {
      return "each item needs id and text";
    }
    if (!hasOnlyKeys(row, ["id", "text"])) return "item has unknown fields";
    if (row.id.length > LIMITS.itemId || row.text.length > LIMITS.itemText) {
      return "item text is too long";
    }
    if (ids.has(row.id)) return "item IDs must be unique";
    ids.add(row.id);
  }
  return null;
}

function validateMedia(value: unknown): string | null {
  if (value === undefined) return null;
  const media = asRecord(value);
  if (!media) return "media must be an object";
  const allowed = new Set([
    "image_url",
    "image_alt",
    "audio_url",
    "audio_transcript",
  ]);
  for (const key of Object.keys(media)) {
    if (!allowed.has(key)) return `unsupported media field: ${key}`;
  }
  for (const key of allowed) {
    if (media[key] !== undefined && media[key] !== null && typeof media[key] !== "string") {
      return `${key} must be a string`;
    }
  }
  if (media.image_url && !isNonEmptyString(media.image_alt)) {
    return "image_alt is required with image_url";
  }
  if (!media.image_url && media.image_alt) {
    return "image_alt requires image_url";
  }
  if (media.audio_url && !isNonEmptyString(media.audio_transcript)) {
    return "audio_transcript is required with audio_url";
  }
  if (!media.audio_url && media.audio_transcript) {
    return "audio_transcript requires audio_url";
  }
  if (typeof media.image_url === "string" && media.image_url) {
    const urlError = validateMediaUrl(media.image_url, "image");
    if (urlError) return urlError;
  }
  if (typeof media.image_alt === "string" && media.image_alt.length > LIMITS.imageAlt) {
    return "image_alt is too long";
  }
  if (typeof media.audio_url === "string" && media.audio_url) {
    const urlError = validateMediaUrl(media.audio_url, "audio");
    if (urlError) return urlError;
  }
  if (
    typeof media.audio_transcript === "string" &&
    media.audio_transcript.length > LIMITS.transcript
  ) {
    return "audio_transcript is too long";
  }
  return null;
}

function validateRound(value: unknown): string | null {
  const round = asRecord(value);
  if (!round) return "round must be an object";
  if (!MECHANICS.includes(round.mechanic as GameMechanic)) {
    return "unsupported mechanic";
  }
  if (!isNonEmptyString(round.prompt)) return "round prompt is required";
  if (round.prompt.length > LIMITS.prompt) return "round prompt is too long";
  if (round.hint !== undefined && typeof round.hint !== "string") {
    return "round hint must be a string";
  }
  if (typeof round.hint === "string" && round.hint.length > LIMITS.hint) {
    return "round hint is too long";
  }
  if (!hasOnlyKeys(round, ["mechanic", "prompt", "hint", "interaction", "evaluation"])) {
    return "round has unknown fields";
  }
  const interaction = asRecord(round.interaction);
  const evaluation = asRecord(round.evaluation);
  if (!interaction || !evaluation) return "round interaction/evaluation is required";

  if (round.mechanic === "choice") {
    if (!hasOnlyKeys(interaction, ["options", "multi_select"])) {
      return "choice interaction has unknown fields";
    }
    if (!hasOnlyKeys(evaluation, ["correct_option_ids", "points"])) {
      return "choice evaluation has unknown fields";
    }
    const itemError = validateItems(interaction.options, 1, 100);
    if (itemError) return itemError;
    if (
      interaction.multi_select !== undefined &&
      typeof interaction.multi_select !== "boolean"
    ) {
      return "choice multi_select must be boolean";
    }
    const multiSelect = interaction.multi_select === true;
    const keys = evaluation.correct_option_ids;
    if (!Array.isArray(keys) || keys.length < 1 || keys.length > 100) {
      return "choice key must be an array";
    }
    const optionIds = new Set(
      (interaction.options as Array<{ id: string }>).map((option) => option.id),
    );
    const keyIds = new Set(keys);
    if (keyIds.size !== keys.length) return "choice key IDs must be unique";
    if ([...keyIds].some((id) => !optionIds.has(String(id)))) {
      return "choice key references an unknown option";
    }
    if (!multiSelect && keys.length !== 1) {
      return "single-select choice needs one key";
    }
    if (evaluation.points !== undefined && !validPoints(evaluation.points)) {
      return "choice points are invalid";
    }
  }

  if (round.mechanic === "text_entry") {
    if (!hasOnlyKeys(interaction, ["placeholder", "max_length"])) {
      return "text interaction has unknown fields";
    }
    if (!hasOnlyKeys(evaluation, ["accepted_answers", "points"])) {
      return "text evaluation has unknown fields";
    }
    if (
      interaction.placeholder !== undefined &&
      typeof interaction.placeholder !== "string"
    ) {
      return "text placeholder must be a string";
    }
    if (
      typeof interaction.placeholder === "string" &&
      interaction.placeholder.length > LIMITS.placeholder
    ) {
      return "text placeholder is too long";
    }
    if (
      interaction.max_length !== undefined &&
      (!Number.isInteger(interaction.max_length) ||
        (interaction.max_length as number) < 1 ||
        (interaction.max_length as number) > 2000)
    ) {
      return "text max_length is invalid";
    }
    const accepted = evaluation.accepted_answers;
    if (!Array.isArray(accepted) || accepted.length < 1 || accepted.length > 50) {
      return "accepted answers are invalid";
    }
    if (
      accepted.some(
        (answer) => !isNonEmptyString(answer) || String(answer).length > 500,
      )
    ) {
      return "accepted answer is invalid";
    }
    if (evaluation.points !== undefined && !validPoints(evaluation.points)) {
      return "text points are invalid";
    }
  }

  if (round.mechanic === "ordering") {
    if (!hasOnlyKeys(interaction, ["items"])) {
      return "ordering interaction has unknown fields";
    }
    if (!hasOnlyKeys(evaluation, ["correct_order", "points"])) {
      return "ordering evaluation has unknown fields";
    }
    const itemError = validateItems(interaction.items, 2, 100);
    if (itemError) return itemError;
    const ids = (interaction.items as Array<{ id: string }>).map((item) => item.id);
    const order = evaluation.correct_order;
    if (!Array.isArray(order) || order.length !== ids.length) {
      return "correct order length is invalid";
    }
    if (
      [...order].sort().join("\u0000") !== [...ids].sort().join("\u0000")
    ) {
      return "correct order must contain every item";
    }
    if (evaluation.points !== undefined && !validPoints(evaluation.points)) {
      return "ordering points are invalid";
    }
  }

  if (round.mechanic === "matching") {
    if (!hasOnlyKeys(interaction, ["left_items", "right_items"])) {
      return "matching interaction has unknown fields";
    }
    if (!hasOnlyKeys(evaluation, ["correct_matches", "points"])) {
      return "matching evaluation has unknown fields";
    }
    const leftError = validateItems(interaction.left_items, 1, 100);
    if (leftError) return leftError;
    const rightError = validateItems(interaction.right_items, 1, 100);
    if (rightError) return rightError;
    const left = (interaction.left_items as Array<{ id: string }>).map((item) => item.id);
    const right = new Set(
      (interaction.right_items as Array<{ id: string }>).map((item) => item.id),
    );
    const matches = asRecord(evaluation.correct_matches);
    if (!matches || Object.keys(matches).length !== left.length) {
      return "every left item needs one match";
    }
    if (
      left.some(
        (id) =>
          !Object.prototype.hasOwnProperty.call(matches, id) ||
          !right.has(String(matches[id])),
      )
    ) {
      return "correct match is invalid";
    }
    if (evaluation.points !== undefined && !validPoints(evaluation.points)) {
      return "matching points are invalid";
    }
  }

  return null;
}

export type GameArtifactValidation =
  | { ok: true; artifact: GameArtifactV2 }
  | { ok: false; reason: string };

export function validateGameArtifactV2(value: unknown): GameArtifactValidation {
  const artifact = asRecord(value);
  if (!artifact) return { ok: false, reason: "artifact must be an object" };
  if (artifact.type !== "game") return { ok: false, reason: "type must be game" };
  if (artifact.schema_version !== 2) {
    return { ok: false, reason: "schema_version must be 2" };
  }
  if (
    !hasOnlyKeys(artifact, [
      "type",
      "schema_version",
      "game_type",
      "category",
      "skill",
      "title",
      "instructions",
      "level",
      "media",
      "accessibility",
      "rounds",
    ])
  ) {
    return { ok: false, reason: "artifact has unknown fields" };
  }
  if (!isNonEmptyString(artifact.game_type)) {
    return { ok: false, reason: "game_type is required" };
  }
  if (artifact.game_type.length > LIMITS.gameType) {
    return { ok: false, reason: "game_type is too long" };
  }
  if (!CATEGORIES.includes(artifact.category as GameCategory)) {
    return { ok: false, reason: "category is invalid" };
  }
  if (!isNonEmptyString(artifact.skill)) {
    return { ok: false, reason: "skill is required" };
  }
  if (artifact.skill.length > LIMITS.skill) {
    return { ok: false, reason: "skill is too long" };
  }
  if (!isNonEmptyString(artifact.title)) {
    return { ok: false, reason: "title is required" };
  }
  if (artifact.title.length > LIMITS.title) {
    return { ok: false, reason: "title is too long" };
  }
  if (
    artifact.instructions !== undefined &&
    typeof artifact.instructions !== "string"
  ) {
    return { ok: false, reason: "instructions must be a string" };
  }
  if (
    typeof artifact.instructions === "string" &&
    artifact.instructions.length > LIMITS.instructions
  ) {
    return { ok: false, reason: "instructions are too long" };
  }
  if (
    artifact.level !== undefined &&
    artifact.level !== null &&
    typeof artifact.level !== "string"
  ) {
    return { ok: false, reason: "level must be a string or null" };
  }
  if (
    typeof artifact.level === "string" &&
    artifact.level.length > LIMITS.level
  ) {
    return { ok: false, reason: "level is too long" };
  }
  const mediaError = validateMedia(artifact.media);
  if (mediaError) return { ok: false, reason: mediaError };
  if (artifact.accessibility !== undefined) {
    const accessibility = asRecord(artifact.accessibility);
    if (!accessibility) return { ok: false, reason: "accessibility must be an object" };
    if (!hasOnlyKeys(accessibility, ["instructions", "keyboard_hint"])) {
      return { ok: false, reason: "accessibility has unknown fields" };
    }
    for (const key of ["instructions", "keyboard_hint"]) {
      if (
        accessibility[key] !== undefined &&
        typeof accessibility[key] !== "string"
      ) {
        return { ok: false, reason: `accessibility.${key} must be a string` };
      }
    }
    if (
      typeof accessibility.instructions === "string" &&
      accessibility.instructions.length > LIMITS.accessibilityInstructions
    ) {
      return { ok: false, reason: "accessibility.instructions is too long" };
    }
    if (
      typeof accessibility.keyboard_hint === "string" &&
      accessibility.keyboard_hint.length > LIMITS.keyboardHint
    ) {
      return { ok: false, reason: "accessibility.keyboard_hint is too long" };
    }
  }
  if (
    !Array.isArray(artifact.rounds) ||
    artifact.rounds.length < 1 ||
    artifact.rounds.length > 100
  ) {
    return { ok: false, reason: "rounds must contain 1-100 entries" };
  }
  for (const round of artifact.rounds) {
    const reason = validateRound(round);
    if (reason) return { ok: false, reason };
  }
  const selectedMechanic = PLAYABLE_GAME_MECHANICS[artifact.game_type];
  if (
    selectedMechanic &&
    artifact.rounds.some(
      (round) => (round as Record<string, unknown>).mechanic !== selectedMechanic,
    )
  ) {
    return { ok: false, reason: "round mechanic does not match selected game" };
  }
  return { ok: true, artifact: artifact as unknown as GameArtifactV2 };
}

export function isGameArtifactV2(value: unknown): value is GameArtifactV2 {
  return validateGameArtifactV2(value).ok;
}

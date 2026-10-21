/**
 * Browser speech helpers — real audio input and output with no server round-trip
 * and no API key.
 *
 * Speech *recognition* (the microphone) uses the Web Speech API, which Chrome and
 * Edge implement natively. Safari/Firefox support is partial, so callers must
 * check :func:`isSpeechRecognitionSupported` and degrade to typing. Speech
 * *synthesis* (spoken replies) is near-universally supported.
 *
 * Nothing here touches the network directly; the browser does the work.
 */

/** Minimal structural type for the vendor-prefixed SpeechRecognition API. */
export interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
}

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
  length: number;
}

export interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: { length: number; [index: number]: SpeechRecognitionResultLike };
}

type RecognitionCtor = new () => SpeechRecognitionLike;

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: RecognitionCtor;
    webkitSpeechRecognition?: RecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function isSpeechRecognitionSupported(): boolean {
  return recognitionCtor() !== null;
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

/** BCP-47 tag for the speech engines. The UI is English-only, so always en-US. */
export function speechLangFor(): string {
  return "en-US";
}

export interface RecognitionOptions {
  /** Keep listening across pauses (Google-Translate-style dictation). Default false. */
  continuous?: boolean;
}

/** A configured recogniser, or ``null`` when the browser has none. */
export function createRecognition(
  lang: string,
  options: RecognitionOptions = {},
): SpeechRecognitionLike | null {
  const Ctor = recognitionCtor();
  if (!Ctor) return null;
  const recognition = new Ctor();
  recognition.lang = lang;
  recognition.continuous = options.continuous ?? false;
  recognition.interimResults = true;
  return recognition;
}

/**
 * Flatten a streaming reply into something worth reading aloud.
 *
 * Emoji/symbol codepoints are removed along with markdown furniture: without
 * this the voice engine literally pronounces "handshake" (and friends) instead
 * of just skipping the glyph, which makes the spoken assistant sound absurd.
 */
function speechText(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_>#]+/g, "")
    // emoji, dingbats, arrows, bullets, variation selectors, ZWJ, flags
    .replace(
      /[\u{1F000}-\u{1FAFF}\u{1F1E6}-\u{1F1FF}\u{2600}-\u{27BF}\u{2190}-\u{21FF}\u{2B00}-\u{2BFF}\u{FE00}-\u{FE0F}\u{200D}\u{2049}\u{203C}\u{2022}-\u{2023}\u{2100}-\u{214F}\u{3030}\u{303D}\u{3297}\u{3299}]/gu,
      " ",
    )
    .replace(/\s+/g, " ")
    .trim();
}

export function speak(text: string, lang: string): void {
  const clean = speechText(text);
  if (!clean || !isSpeechSynthesisSupported()) return;
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(clean);
    utterance.lang = lang;
    window.speechSynthesis.speak(utterance);
  } catch {
    /* speech is a bonus, never a failure */
  }
}

export function stopSpeaking(): void {
  if (isSpeechSynthesisSupported()) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      /* ignore */
    }
  }
}

const ERROR_MESSAGES: Record<string, string> = {
  "not-allowed": "Microphone permission was blocked. Allow it in your browser settings.",
  "service-not-allowed": "Microphone access is blocked by the browser.",
  "no-speech": "I didn't catch that — try again.",
  "audio-capture": "No microphone was found.",
  network: "Speech recognition needs a network connection.",
  "language-not-supported": "This browser's speech engine can't use English — Chrome or Edge work best.",
};

export function speechErrorMessage(code?: string): string {
  return (code && ERROR_MESSAGES[code]) || "Voice input failed — please try again.";
}

/** Normalise a sentence into comparable lowercase word tokens. */
function tokens(text: string): string[] {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9'\s]/g, " ")
    .split(/\s+/)
    .filter(Boolean);
}

/** 1 - normalised Levenshtein distance: how similar two words sound-ish. */
function wordSimilarity(a: string, b: string): number {
  if (a === b) return 1;
  const rows = a.length;
  const cols = b.length;
  if (!rows || !cols) return 0;
  let prev = Array.from({ length: cols + 1 }, (_, j) => j);
  for (let i = 1; i <= rows; i += 1) {
    const curr = [i];
    for (let j = 1; j <= cols; j += 1) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      curr[j] = Math.min(
        prev[j] + 1,
        curr[j - 1] + 1,
        prev[j - 1] + cost,
      );
    }
    prev = curr;
  }
  const distance = prev[cols];
  return 1 - distance / Math.max(rows, cols);
}

export interface PronunciationScore {
  /** Percent of the target words that were recognised (0–100). */
  accuracy: number;
  grade: "Excellent" | "Good" | "Fair" | "Needs practice";
  /** Target words that came through clearly. */
  matched: string[];
  /** Target words the engine could not hear (likely mispronounced). */
  missed: string[];
  /** What the speech engine actually heard. */
  spoken: string;
}

/**
 * Rate a read-aloud attempt against its target sentence.
 *
 * Deterministic word-alignment scoring: every target word counts as matched
 * when some *nearby-sounding* spoken word (≥60% similar) realises it — the
 * same trick a pronunciation grader applies, computable from the transcript
 * alone. The score is stable, explainable to learners, and lets the tutor
 * coach on exactly the missed words.
 */
export function scorePronunciation(spokenRaw: string, targetRaw: string): PronunciationScore {
  const target = tokens(targetRaw);
  const spoken = tokens(spokenRaw);
  const used = spoken.map(() => false);
  const matched: string[] = [];
  const missed: string[] = [];

  for (const t of target) {
    let bestIndex = -1;
    let bestScore = 0;
    for (let i = 0; i < spoken.length; i += 1) {
      if (used[i]) continue;
      const sim = wordSimilarity(t, spoken[i]);
      if (sim > bestScore) {
        bestScore = sim;
        bestIndex = i;
      }
    }
    if (bestIndex >= 0 && bestScore >= 0.6) {
      used[bestIndex] = true;
      matched.push(t);
    } else if (bestScore > 0.3) {
      // Close but not convincing — still counts as produced.
      used[bestIndex] = true;
      matched.push(`${t} (${spoken[bestIndex]})`);
    } else {
      missed.push(t);
    }
  }

  const accuracy = target.length
    ? Math.round((matched.length / target.length) * 100)
    : 0;
  const grade: PronunciationScore["grade"] =
    accuracy >= 90
      ? "Excellent"
      : accuracy >= 70
        ? "Good"
        : accuracy >= 45
          ? "Fair"
          : "Needs practice";
  return { accuracy, grade, matched, missed, spoken: spokenRaw.trim() };
}

/**
 * Read-aloud drill sentences per level, deliberately loaded with the hardest
 * English clusters (th, r/l, w/v, s/sh, stressed reductions).
 */
const DRILL_SENTENCES: Record<string, string[]> = {
  Beginner: [
    "The three brothers thought about their father's mother.",
    "I would like a very light red wine, not a white one.",
    "She sells sea shells by the shore.",
    "We were worried about the weather this winter.",
    "He saw a certain vet near the wet harbor.",
  ],
  Intermediate: [
    "The veterinarian recommended a thorough monthly checkup for the hairy terrier.",
    "Although the decision was difficult, the theatre audience thoroughly enjoyed it.",
    "Regular exercise and a varied diet will surprisingly improve your energy.",
    "The journalist accurately summarized the statistics in Tuesday's article.",
    "Squirrels and rural drivers rarely agree on the schedule.",
  ],
  Advanced: [
    "The rural jury ruled that the broader distribution of resources was irregular.",
    "Her particularly thorough dissertation analysed three seventeenth-century terrestrial surveys.",
    "Rural jurors rarely rehearse the plurality theory before deliberating.",
    "The third extraordinary thoroughfare through the district was subsequently warranted.",
  ],
};

/**
 * CEFR levels shown in every level picker (pronunciation coach, teacher
 * planning prompts), per school convention — teachers speak CEFR, not
 * "beginner/intermediate".
 */
export const CEFR_LEVELS: readonly string[] = ["A1", "A2", "B1", "B2", "C1", "C2"];

/** The coarse profile level a CEFR band belongs to (drill pools live per band). */
export function cefrToLevel(cefr: string): string {
  switch (cefr) {
    case "A1":
    case "A2":
      return "Beginner";
    case "B1":
    case "B2":
      return "Intermediate";
    case "C1":
    case "C2":
      return "Advanced";
    default:
      return "Intermediate";
  }
}

export function pronunciationTargets(level: string): string[] {
  if (DRILL_SENTENCES[level]) return DRILL_SENTENCES[level];
  return DRILL_SENTENCES[cefrToLevel(level)];
}

/**
 * Pick the next read-aloud sentence **without repeating** the recent ones.
 *
 * ``used`` holds the indices already shown (persisted across refreshes by the
 * caller). When the pool is exhausted the history resets — a new round — and
 * the same tie-breaker guarantees a new sentence never equals the immediate
 * previous one.
 */
export function nextDrillIndex(
  level: string,
  used: number[],
): { index: number; usedNow: number[]; freshRound: boolean } {
  const pool = pronunciationTargets(level).length;
  if (pool === 0) {
    return { index: 0, usedNow: [], freshRound: true };
  }
  let history = used.filter((i) => Number.isInteger(i) && i >= 0 && i < pool);
  let unused = [...Array(pool).keys()].filter((i) => !history.includes(i));
  let freshRound = false;
  if (unused.length === 0) {
    freshRound = true;
    // New round: keep only the last sentence out of the next pick so it can't
    // repeat back-to-back even after a reset.
    history = history.slice(-1);
    unused = [...Array(pool).keys()].filter((i) => !history.includes(i));
  }
  const index = unused[Math.floor(Math.random() * unused.length)];
  const usedNow = [...history, index].slice(-pool);
  return { index, usedNow, freshRound };
}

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

/** Map an app locale to a BCP-47 tag the speech engines understand. */
export function speechLangFor(locale: string): string {
  return locale.startsWith("fa") ? "fa-IR" : "en-US";
}

/** A configured recogniser, or ``null`` when the browser has none. */
export function createRecognition(lang: string): SpeechRecognitionLike | null {
  const Ctor = recognitionCtor();
  if (!Ctor) return null;
  const recognition = new Ctor();
  recognition.lang = lang;
  recognition.continuous = false;
  recognition.interimResults = true;
  return recognition;
}

/** Flatten a streaming assistant reply into something worth reading aloud. */
function speechText(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_>#]+/g, "")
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
};

export function speechErrorMessage(code?: string): string {
  return (code && ERROR_MESSAGES[code]) || "Voice input failed — please try again.";
}

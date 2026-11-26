"use client";

/** AI Companion tab: streaming chat, inline quizzes/games and the saved-thread drawer.
 *
 * For teachers the same surface becomes a teaching assistant: the learner practice
 * pills are replaced with planning/feedback prompts, and the learner progress
 * framing is dropped.
 */

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { RefObject } from "react";
import { motion } from "framer-motion";
import ReactMarkdown from "react-markdown";
import {
  BookOpen,
  Check,
  Clock,
  Gamepad2,
  ImageIcon,
  ListChecks,
  Mic,
  MicOff,
  Paperclip,
  PlusCircle,
  Send,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";

import WordOrderGame from "@/components/WordOrderGame";
import LessonPlanCard from "@/components/LessonPlanCard";
import { api, type PublicQuiz, type SessionSummary } from "@/lib/api";
import {
  CEFR_LEVELS,
  createRecognition,
  isSpeechRecognitionSupported,
  isSpeechSynthesisSupported,
  nextDrillIndex,
  pronunciationTargets,
  scorePronunciation,
  speak,
  speechErrorMessage,
  speechLangFor,
  stopSpeaking,
  type PronunciationScore,
  type SpeechRecognitionLike,
} from "@/lib/speech";
import McqCard from "./McqCard";
import type { ChatMessageItem, QuestionStateMap } from "./types";

interface QuickAction {
  emoji: string;
  label: string;
  prompt: string;
  /** Prefill the composer instead of sending immediately (used to finish a phrase). */
  prefill?: boolean;
  /** Turn spoken replies on and treat this as the start of a speaking session. */
  speaking?: boolean;
  /** Special in-tab tools (not a chat prompt). */
  special?: "pronunciation";
}

const LEARNER_ACTIONS: QuickAction[] = [
  {
    emoji: "🗣️",
    label: "Practice Speaking",
    prompt:
      "I'd like to practise speaking English. Start an interesting conversation with me and ask me a question.",
    speaking: true,
  },
  { emoji: "🎯", label: "Pronunciation coach", prompt: "", special: "pronunciation" },
  { emoji: "🧩", label: "Word Order Game", prompt: "Play Word Order Game" },
  { emoji: "✏️", label: "Fill in the blank", prompt: "Give me a fill in the blank exercise" },
  { emoji: "📝", label: "Quiz Me", prompt: "Quiz Me" },
  { emoji: "📖", label: "Reading", prompt: "Give me reading comprehension practice" },
  { emoji: "🔤", label: "Vocabulary", prompt: "Vocabulary practice" },
  { emoji: "🎬", label: "Video", prompt: "Give me a video comprehension exercise with a TED talk at my level." },
  { emoji: "🎬", label: "Video", prompt: "Give me a video comprehension exercise with a TED talk at my level." },
  { emoji: "📖", label: "Reading", prompt: "Give me a reading passage with comprehension questions at my level." },
  { emoji: "🎧", label: "Listening", prompt: "Give me a listening exercise with audio at my level." },
  { emoji: "🎭", label: "Role-play", prompt: "Start a role-play conversation with me at my level. Turn on the microphone so I can speak.", speaking: true },
];

const TEACHER_ACTIONS: QuickAction[] = [
  { emoji: "📋", label: "Lesson plan", prompt: "Draft a lesson plan for ", prefill: true },
  { emoji: "🧪", label: "Make a quiz", prompt: "Create a class quiz on ", prefill: true },
  {
    emoji: "✍️",
    label: "Student feedback",
    prompt: "Help me write feedback on a student's writing:\n\n",
    prefill: true,
  },
  { emoji: "📚", label: "Adapt a text", prompt: "Adapt this text for a lower level:\n\n", prefill: true },
];

/** Prefill prompts that work best with an explicit CEFR target (figure 5: the
 * level button on the coach should exist for these too). */
const LEVELLED_PROMPT_PREFIXES = ["Draft a lesson plan", "Create a class quiz on", "Adapt this text for", "Help me write feedback"];

const SELECT_CLASS_COMPANION =
  "rounded-lg border border-border bg-background px-2 py-1 text-[11px] text-foreground outline-none transition focus:border-brand";

/** A never-changing subscription, used only to detect the client snapshot. */
const emptySubscribe = () => () => {};

/** Chat bubble "kinds": what produced a message, so each gets its own chrome. */
function kindBadge(kind?: string | null) {
  switch (kind) {
    case "game":
      return { icon: Gamepad2, label: "Word-order game" };
    case "quiz":
      return { icon: ListChecks, label: "Practice quiz" };
    case "image":
      return { icon: ImageIcon, label: "Photo practice" };
    case "lesson_plan":
      return { icon: BookOpen, label: "Lesson plan" };
    default:
      return null;
  }
}

export default function CompanionTab({
  messages,
  quizState,
  isTyping,
  agentStatus,
  feedRef,
  inputMessage,
  attachment,
  pastSessions,
  currentSessionId,
  historyOpen,
  role,
  onInputChange,
  onAttachmentChange,
  onSend,
  onNewSession,
  onToggleHistory,
  onCloseHistory,
  onSwitchSession,
  onDeleteSession,
  onAnswer,
}: {
  messages: ChatMessageItem[];
  quizState: QuestionStateMap;
  isTyping: boolean;
  agentStatus: string;
  feedRef: RefObject<HTMLDivElement | null>;
  inputMessage: string;
  attachment: { name: string; mime: string; data: string } | null;
  pastSessions: SessionSummary[];
  currentSessionId: string;
  historyOpen: boolean;
  role: string;
  onInputChange: (value: string) => void;
  onAttachmentChange: (value: {
    name: string;
    mime: string;
    data: string;
  } | null) => void;
  onSend: (text?: string) => void;
  onNewSession: () => void;
  onToggleHistory: () => void;
  onCloseHistory: () => void;
  onSwitchSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
  onAnswer: (qKey: string, option: string, question: PublicQuiz["questions"][number]) => void;
}) {
  const speechLang = speechLangFor();
  const isTeacher = role === "teacher" || role === "admin";
  const actions = isTeacher ? TEACHER_ACTIONS : LEARNER_ACTIONS;

  // Browser capabilities are only knowable on the client. `useSyncExternalStore`
  // reports the client snapshot after hydration — no setState-in-effect, and no
  // server/client markup mismatch.
  const mounted = useSyncExternalStore(emptySubscribe, () => true, () => false);
  const canRecognise = mounted && isSpeechRecognitionSupported();
  const canSynthesise = mounted && isSpeechSynthesisSupported();

  const [listening, setListening] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(false);
  const [speechError, setSpeechError] = useState("");
  // 8D: which agent messages this browser already rated (client-only detail).
  const [rated, setRated] = useState<Record<string, "thumb_up" | "thumb_down">>({});
  // --- pronunciation coach ---
  const [pronOpen, setPronOpen] = useState(false);
  const [pronLevel, setPronLevel] = useState("B1"); // CEFR tag (pools band internally)
  // CEFR target for the teacher's planning prompts (lesson plan / quiz / adapt).
  const [targetLevel, setTargetLevel] = useState("B1");
  const [pronIndex, setPronIndex] = useState(0);
  const [pronListening, setPronListening] = useState(false);
  const [pronHeard, setPronHeard] = useState("");
  const [pronResult, setPronResult] = useState<PronunciationScore | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const wasTypingRef = useRef(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  // Google-Translate-style dictation state: accumulate finished fragments so a
  // breath pause never ends the turn mid-sentence; the recogniser only closes
  // after a quiet stretch, then everything captured is sent as one message.
  const finalsRef = useRef("");
  const lastInterimRef = useRef("");
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const finalizeRef = useRef<(() => void) | null>(null);
  const pointerDownAtRef = useRef(0);
  // When this capture session started (for the longer warm-up silence window).
  const captureStartRef = useRef(0);
  // auto = Google-style silence detection · hold = push-to-talk (release sends)
  const captureModeRef = useRef<"auto" | "hold" | "pron">("auto");

  const rateMessage = (msg: ChatMessageItem, kind: "thumb_up" | "thumb_down") => {
    if (rated[msg.id]) return; // one verdict per message
    setRated((prev) => ({ ...prev, [msg.id]: kind }));
    // Fire-and-forget: the improvement loop only needs the signal.
    void api.feedback
      .send({
        kind,
        context: {
          session_id: currentSessionId,
          excerpt: msg.text.slice(0, 120),
        },
      })
      .catch(() => {
        /* feedback must never interrupt the chat */
      });
  };

  /**
   * Photos travel as data URLs inside the JSON body, so a phone snapshot can
   * grow to megabytes of base64 that proxies (and slow connections) choke on
   * — the teacher's "adapt this text" photo 500'd exactly there. Downscale to
   * a classroom-readable size and re-encode before upload: page text stays
   * legible while the payload shrinks ~10×, far under the server guardrail.
   */
  const compressAttachment = async (file: File): Promise<string | null> => {
    const canvas = document.createElement("canvas");
    const bitmap = await createImageBitmap(file);
    try {
      const maxSide = 1600;
      const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) return null;
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      let quality = 0.82;
      let dataUrl = canvas.toDataURL("image/jpeg", quality);
      while (dataUrl.length > 1_100_000 && quality > 0.4) {
        quality -= 0.15;
        dataUrl = canvas.toDataURL("image/jpeg", quality);
      }
      return dataUrl;
    } finally {
      canvas.width = 0;
      canvas.height = 0;
      bitmap.close?.();
    }
  };

  const pickAttachment = (file: File | undefined) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setSpeechError("Only image files can be attached for now.");
      return;
    }
    setSpeechError("");
    void compressAttachment(file)
      .then((dataUrl) => {
        if (dataUrl) {
          onAttachmentChange({ name: file.name, mime: "image/jpeg", data: dataUrl });
          return;
        }
        // Decode-compress unavailable (or canvas rejected): raw passthrough.
        const reader = new FileReader();
        reader.onload = () => {
          const data = String(reader.result || "");
          // Backstop: still keep the data URL under the server's 2M-char guardrail.
          if (data.length > 1_900_000) {
            setSpeechError("That image is too large — keep attachments under ~1.4 MB.");
            return;
          }
          onAttachmentChange({ name: file.name, mime: file.type || "image/png", data });
        };
        reader.onerror = () => setSpeechError("Couldn't read that file — please try again.");
        reader.readAsDataURL(file);
      })
      .catch(() => setSpeechError("Couldn't read that file — please try again."));
  };

  // Release the microphone and any in-flight speech when the tab unmounts.
  useEffect(
    () => () => {
      if (silenceTimerRef.current) clearTimeout(silenceTimerRef.current);
      recognitionRef.current?.abort();
      stopSpeaking();
    },
    [],
  );

  // A cleared composer (message sent or prefilled prompt swapped out) shrinks
  // back to its single-line height.
  useEffect(() => {
    if (!inputMessage && composerRef.current) {
      composerRef.current.style.height = "";
    }
  }, [inputMessage]);

  // Read the finished reply aloud once the stream stops.
  useEffect(() => {
    if (wasTypingRef.current && !isTyping && speakReplies) {
      const lastAgent = [...messages].reverse().find((message) => message.sender !== "user");
      if (lastAgent?.text) speak(lastAgent.text, speechLang);
    }
    wasTypingRef.current = isTyping;
  }, [isTyping, messages, speakReplies, speechLang]);

  const disarmSilence = () => {
    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
  };

  const armSilence = (delayMs: number) => {
    disarmSilence();
    silenceTimerRef.current = setTimeout(() => {
      silenceTimerRef.current = null;
      finalizeRef.current?.();
    }, delayMs);
  };

  const stopListening = () => {
    disarmSilence();
    captureStartRef.current = 0;
    recognitionRef.current?.abort();
    recognitionRef.current = null;
    setListening(false);
    setCapturing(false);
    setPronListening(false);
  };

  /**
   * Google-Translate-style capture: continuous recognition with live interim
   * transcript and silence-based end-of-turn detection, so a speaking rhythm
   * with pauses is never chopped mid-sentence.
   */
  const beginChatCapture = () => {
    disarmSilence();
    recognitionRef.current?.abort();
    const recognition = createRecognition(speechLang, { continuous: true });
    if (!recognition) {
      setSpeechError("Voice input isn't supported in this browser. Chrome or Edge works best.");
      return;
    }
    setSpeechError("");
    finalsRef.current = "";
    lastInterimRef.current = "";
    recognitionRef.current = recognition;

    const finalize = () => {
      disarmSilence();
      captureStartRef.current = 0;
      recognitionRef.current?.abort();
      recognitionRef.current = null;
      setListening(false);
      setCapturing(false);
      const text = (finalsRef.current || lastInterimRef.current).trim();
      if (text) {
        onInputChange("");
        onSend(text);
      }
    };
    finalizeRef.current = finalize;

    recognition.onresult = (event) => {
      let interim = "";
      const finished: string[] = [];
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal) finished.push(result[0].transcript);
        else interim += result[0].transcript;
      }
      if (finished.length) {
        finalsRef.current = [
          finalsRef.current,
          ...finished.map((f) => f.trim()),
        ]
          .filter(Boolean)
          .join(" ");
      }
      if (interim) lastInterimRef.current = interim;
      // Keep everything visible: finished words hold, the tail blinks as it's spoken.
      onInputChange(finalsRef.current || lastInterimRef.current);
      // Every fresh evidence of speech postpones the end-of-turn — this is the
      // anti-mid-sentence-cut guarantee. In hold mode the finger decides.
      //
      // The window is generous on purpose: a language learner thinking of the
      // next clause pauses far longer than a native speaker's breath. The
      // first stretch of a capture is even more patient, because finishing
      // "one sentence" is usually the opening of several.
      if (captureModeRef.current === "auto" && event.results.length) {
        const speakingForMs = Date.now() - captureStartRef.current;
        armSilence(speakingForMs < 10_000 ? 4000 : 2600);
      }
    };
    recognition.onerror = (event) => {
      // An intentional restart aborts the previous session — its "aborted"
      // event must never surface as a failure to the learner.
      if (event.error === "aborted" || recognitionRef.current !== recognition) return;
      setSpeechError(speechErrorMessage(event.error));
      stopListening();
    };
    recognition.onend = () => {
      // The engine can stop itself after a long quiet stretch. In auto mode
      // ship what was captured instead of leaving the mic silently dead —
      // otherwise the learner taps and speaks into a stopped recogniser.
      if (recognitionRef.current === recognition && captureModeRef.current === "auto") {
        finalize();
        return;
      }
      setListening(false);
      setCapturing(false);
    };
    setListening(true);
    captureStartRef.current = Date.now();
    try {
      recognition.start();
    } catch {
      stopListening();
      setSpeechError("Couldn't start the microphone — please try again.");
    }
  };

  /** Pointer behaviour on the mic button: quick tap → auto-capture, hold → send on release. */
  const micPointerDown = () => {
    if (listening) {
      finalizeRef.current?.(); // second tap: wrap up and send now
      return;
    }
    pointerDownAtRef.current = Date.now();
    setCapturing(true);
    captureModeRef.current = "hold"; // release decides: held → send, tap → auto
    beginChatCapture();
  };

  const micPointerUp = () => {
    if (!pointerDownAtRef.current) {
      setCapturing(false);
      return;
    }
    const held = Date.now() - pointerDownAtRef.current > 350;
    pointerDownAtRef.current = 0;
    setCapturing(false);
    if (!listening) return;
    if (held) {
      finalizeRef.current?.(); // push-to-talk: send on release
    } else {
      captureModeRef.current = "auto"; // quick tap: speak freely, auto-send on the pause
    }
  };

  // --- pronunciation coach: same engine, scoring instead of sending ---
  const PRON_HISTORY_KEY = "asset_pron_used";

  const loadPronHistory = (): Record<string, number[]> => {
    try {
      const parsed = JSON.parse(localStorage.getItem(PRON_HISTORY_KEY) || "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  };

  /** Advance the drill to a sentence this person has not recently read (rotates
   * across refreshes via localStorage — the drill stays dynamic). */
  const rotateDrill = (level: string) => {
    const hist = loadPronHistory();
    const { index, usedNow } = nextDrillIndex(level, hist[level] ?? []);
    localStorage.setItem(
      PRON_HISTORY_KEY,
      JSON.stringify({ ...hist, [level]: usedNow }),
    );
    setPronLevel(level);
    setPronIndex(index);
    setPronResult(null);
    setPronHeard("");
  };

  const closePronCoach = () => {
    if (pronListening) finalizeRef.current?.();
    setPronOpen(false);
  };

  // Escape closes the pronunciation coach — standard panel affordance.
  useEffect(() => {
    if (!pronOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closePronCoach();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pronOpen]);

  const beginPronCapture = () => {
    disarmSilence();
    recognitionRef.current?.abort();
    const recognition = createRecognition(speechLang, { continuous: true });
    if (!recognition) {
      setSpeechError("Voice input isn't supported in this browser. Chrome or Edge works best.");
      return;
    }
    setSpeechError("");
    finalsRef.current = "";
    lastInterimRef.current = "";
    captureModeRef.current = "pron"; // drill: never auto-sends into the chat
    recognitionRef.current = recognition;
    setPronResult(null);
    setPronHeard("");

    const finalize = () => {
      disarmSilence();
      recognitionRef.current?.abort();
      recognitionRef.current = null;
      setPronListening(false);
      const heard = (finalsRef.current || lastInterimRef.current).trim();
      setPronHeard(heard);
      if (heard) {
        setPronResult(
          scorePronunciation(heard, pronunciationTargets(pronLevel)[pronIndex] ?? ""),
        );
      }
    };
    finalizeRef.current = finalize;

    recognition.onresult = (event) => {
      let interim = "";
      const finished: string[] = [];
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal) finished.push(result[0].transcript);
        else interim += result[0].transcript;
      }
      if (finished.length) {
        finalsRef.current = [finalsRef.current, ...finished.map((f) => f.trim())]
          .filter(Boolean)
          .join(" ");
      }
      if (interim) lastInterimRef.current = interim;
      if (event.results.length) armSilence(1200);
    };
    recognition.onerror = (event) => {
      if (event.error === "aborted" || recognitionRef.current !== recognition) return;
      setSpeechError(speechErrorMessage(event.error));
      disarmSilence();
      recognitionRef.current = null;
      setPronListening(false);
    };
    recognition.onend = () => setPronListening(false);
    setPronListening(true);
    try {
      recognition.start();
    } catch {
      disarmSilence();
      recognitionRef.current = null;
      setPronListening(false);
      setSpeechError("Couldn't start the microphone — please try again.");
    }
  };

  const askTutorAboutPronunciation = () => {
    const target = pronunciationTargets(pronLevel)[pronIndex] ?? "";
    const score = pronResult;
    if (!score) return;
    const missed = score.missed.join(", ") || "none";
    onSend(
      `Pronunciation practice: I was asked to read: "${target}". ` +
        `The speech engine heard: "${score.spoken}". ` +
        `Word accuracy: ${score.accuracy}% — words it could not clearly hear: ${missed}. ` +
        "As my pronunciation coach: explain for each missed word how to shape the mouth and stress it, " +
        "give me 2-3 short tips to sound more natural, then end with one fresh similar sentence to try.",
    );
  };

  const toggleSpeakReplies = () => {
    setSpeakReplies((prev) => {
      if (prev) stopSpeaking();
      return !prev;
    });
  };

  const runAction = (action: QuickAction) => {
    setSpeechError("");
    if (action.special === "pronunciation") {
      if (pronOpen) {
        closePronCoach();
      } else {
        rotateDrill(pronLevel); // every open continues the no-repeat rotation
        setPronOpen(true);
      }
      return;
    }
    if (action.prefill) {
      onInputChange(action.prompt);
      return;
    }
    if (action.speaking) setSpeakReplies(true);
    onSend(action.prompt);
  };

  // Teachers get an explicit CEFR target for planning prompts (lesson plan,
  // quiz, adapt-a-text) — figure 5 asked for the coach's level button here too.
  const planningPrefill =
    isTeacher &&
    LEVELLED_PROMPT_PREFIXES.some((prefix) => inputMessage.startsWith(prefix));

  const sendWithLevel = () => {
    if (!planningPrefill) {
      onSend();
      return;
    }
    const base = inputMessage
      .replace(/\s*proficiency level:.*$/m, "")
      .trimEnd();
    const text = `${base}\n\nproficiency level: ${targetLevel} (CEFR)`;
    onInputChange(text);
    onSend(text);
  };

  return (
    <div className="mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col">
      <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-brand-soft bg-brand-soft text-base">
            {isTeacher ? "🧑‍🏫" : "🤖"}
          </div>
          <div>
            <h3 className="text-xs font-bold text-foreground">
              {isTeacher ? "Teaching Assistant" : "Personalized Learning Guide"}
            </h3>
            <p className="flex items-center gap-1.5 text-[10px] font-medium text-success">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" aria-hidden="true" />
              {isTeacher ? "Co-teacher mode • Planning & feedback" : "Active • Validated Pedagogical Engine"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={onNewSession}
            className="flex items-center gap-1.5 rounded-xl border border-brand-soft bg-brand-soft px-3 py-1.5 text-xs font-semibold text-brand-ink transition hover:brightness-105"
          >
            <PlusCircle className="h-3.5 w-3.5" aria-hidden="true" />
            <span>New Chat</span>
          </button>
          <button
            onClick={onToggleHistory}
            className="flex items-center gap-1.5 rounded-xl border border-border bg-surface-2 px-3 py-1.5 text-xs font-semibold text-muted transition hover:text-foreground"
          >
            <Clock className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Past Sessions ({pastSessions.length})</span>
          </button>
        </div>
      </div>

      <div className="relative flex min-h-0 flex-1 gap-4 overflow-hidden">
        <div className="flex min-h-0 flex-1 flex-col justify-between overflow-hidden rounded-2xl border border-border bg-surface p-4 shadow-sm dark:shadow-2xl">
          <div
            ref={feedRef}
            className="flex-1 space-y-4 overflow-y-auto overscroll-contain pe-2"
          >
            {messages.map((msg) => {
              const badge = msg.sender === "user" ? null : kindBadge(msg.kind);
              return (
                <div
                  key={msg.id}
                  className={`flex ${msg.sender === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-4 py-3.5 text-xs leading-relaxed ${
                      msg.sender === "user"
                        ? "rounded-br-none bg-brand text-white shadow-lg shadow-brand/20"
                        : "rounded-bl-none border border-border bg-surface-2 text-foreground shadow-sm"
                    }`}
                  >
                    {badge && (
                      <div className="mb-3 flex items-center gap-2 text-[10px] font-bold uppercase tracking-wider text-brand-ink">
                        <span className="flex h-5 w-5 items-center justify-center rounded-lg bg-brand-soft">
                          <badge.icon className="h-3 w-3" aria-hidden="true" />
                        </span>
                        {badge.label}
                      </div>
                    )}

                    {msg.attachment && (
                      <a
                        href={msg.attachment.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mb-2.5 flex max-w-[60%] flex-col gap-1 rounded-xl bg-white/10 p-1.5"
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={msg.attachment.url}
                          alt={msg.attachment.name}
                          className="h-32 w-auto rounded-lg object-cover"
                        />
                        <span className="text-[9px] text-white/80">📎 {msg.attachment.name}</span>
                      </a>
                    )}

                    <div className="md max-w-none">
                      <ReactMarkdown>{msg.text}</ReactMarkdown>
                    </div>

                    {msg.quiz && msg.quiz.questions && msg.quiz.questions.length > 0 && (
                      <div className="mt-4 space-y-4 border-t border-border pt-3">
                        {msg.quiz.title && (
                          <div className="flex items-center gap-2 text-xs font-bold text-brand-ink">
                            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>{msg.quiz.title}</span>
                          </div>
                        )}

                        {msg.quiz.questions.map((q, qIdx) => {
                          const qKey = `${msg.id}_${q.id}`;
                          const state = quizState[qKey];

                          if (msg.quiz?.kind === "word_order") {
                            return (
                              <WordOrderGame
                                key={qKey}
                                question={q}
                                index={qIdx}
                                state={state}
                                onSubmit={(selected) => onAnswer(qKey, selected, q)}
                              />
                            );
                          }

                          return (
                            <McqCard
                              key={qKey}
                              question={q}
                              index={qIdx}
                              state={state}
                              onSelect={(option) => onAnswer(qKey, option, q)}
                            />
                          );
                        })}
                      </div>
                    )}

                    {msg.plan && <LessonPlanCard plan={msg.plan} />}

                    {!isTeacher && msg.sender !== "user" && (
                      <div className="mt-3 flex items-center gap-1.5 border-t border-border pt-2.5">
                        <span className="me-1 text-[9px] font-semibold uppercase tracking-wider text-muted">
                          Help the tutor learn
                        </span>
                        {(
                          [
                            ["thumb_up", ThumbsUp],
                            ["thumb_down", ThumbsDown],
                          ] as const
                        ).map(([kind, Icon]) => {
                          const picked = rated[msg.id] === kind;
                          return (
                            <button
                              key={kind}
                              type="button"
                              onClick={() => rateMessage(msg, kind)}
                              disabled={Boolean(rated[msg.id]) && !picked}
                              aria-label={
                                kind === "thumb_up" ? "Helpful reply" : "Not helpful reply"
                              }
                              aria-pressed={picked}
                              className={`flex h-6 w-6 items-center justify-center rounded-lg border transition ${
                                picked
                                  ? kind === "thumb_up"
                                    ? "border-success bg-success-soft text-success"
                                    : "border-danger bg-danger-soft text-danger"
                                  : "border-border text-muted hover:border-brand/40 hover:bg-brand-soft hover:text-brand-ink"
                              } disabled:opacity-50`}
                            >
                              <Icon className="h-3 w-3" aria-hidden="true" />
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}

            {isTyping && (
              <div className="flex justify-start">
                <div className="flex items-center gap-2 rounded-2xl border border-border bg-surface-2 px-4 py-2.5">
                  <span className="flex items-center gap-1.5" aria-hidden="true">
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-brand-ink" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-brand-ink [animation-delay:0.2s]" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-brand-ink [animation-delay:0.4s]" />
                  </span>
                  <span className="text-[11px] text-muted" role="status">
                    {agentStatus || "Thinking…"}
                  </span>
                </div>
              </div>
            )}
          </div>

          <div className="no-scrollbar flex shrink-0 gap-2 overflow-x-auto pb-1 pt-3">
            {actions.map((action) => (
              <button
                key={action.label}
                onClick={() => runAction(action)}
                aria-pressed={action.special === "pronunciation" ? pronOpen : undefined}
                className={`shrink-0 rounded-full border px-3 py-1.5 text-[11px] font-semibold whitespace-nowrap transition ${
                  action.special === "pronunciation" && pronOpen
                    ? "border-brand bg-brand-soft text-brand-ink shadow-md shadow-brand/15"
                    : "border-border bg-surface-2 text-muted hover:border-brand/40 hover:bg-brand-soft hover:text-brand-ink"
                }`}
              >
                {action.emoji} {action.label}
              </button>
            ))}
          </div>

          {speechError && (
            <p className="shrink-0 pb-1 text-[11px] text-danger" role="status">
              {speechError}
            </p>
          )}

          {!isTeacher && pronOpen && (
            <motion.div
              role="region"
              aria-label="Pronunciation coach"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18, ease: "easeOut" }}
              className="shrink-0 rounded-2xl border border-border bg-surface-2 p-4"
            >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="flex items-center gap-2 text-xs font-bold text-foreground">
                    🎯 Pronunciation coach
                    <span className="font-normal text-muted">read aloud — get rated</span>
                  </h4>
                  <div className="flex items-center gap-2">
                    <label className="sr-only" htmlFor="pron-level">
                      Drill level
                    </label>
                    <select
                      id="pron-level"
                      value={pronLevel}
                      onChange={(e) => rotateDrill(e.target.value)}
                      className={SELECT_CLASS_COMPANION}
                    >
                      {CEFR_LEVELS.map((level) => (
                        <option key={level} value={level}>
                          {level}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      onClick={closePronCoach}
                      aria-label="Close pronunciation coach"
                      title="Done — close the coach (Esc)"
                      className="flex items-center gap-1.5 rounded-xl bg-brand px-3 py-1.5 text-[11px] font-semibold text-white shadow-md shadow-brand/20 transition hover:brightness-110"
                    >
                      <Check className="h-3.5 w-3.5" aria-hidden="true" />
                      Done
                    </button>
                  </div>
                </div>

              <p className="mt-3 rounded-xl border border-brand/30 bg-brand-soft px-3 py-2.5 text-xs leading-relaxed text-foreground">
                {pronunciationTargets(pronLevel)[pronIndex]}
              </p>

              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => (pronListening ? finalizeRef.current?.() : beginPronCapture())}
                  aria-pressed={pronListening}
                  aria-label={pronListening ? "Reading — tap to finish" : "Read the sentence aloud"}
                  className={`flex items-center gap-1.5 rounded-xl px-3 py-2 text-[11px] font-semibold transition ${
                    pronListening
                      ? "animate-pulse bg-danger text-white"
                      : "bg-brand text-white shadow-md shadow-brand/25 hover:brightness-110"
                  }`}
                >
                  <Mic className="h-3.5 w-3.5" aria-hidden="true" />
                  {pronListening ? "Listening… speak then pause" : "🎤 Read it aloud"}
                </button>
                <button
                  type="button"
                  onClick={() => rotateDrill(pronLevel)}
                  className="rounded-xl border border-border bg-surface px-3 py-2 text-[11px] font-semibold text-muted transition hover:text-foreground"
                >
                  Next sentence
                </button>
                {pronResult && (
                  <button
                    type="button"
                    onClick={() => askTutorAboutPronunciation()}
                    className="rounded-xl border border-success-soft bg-success-soft px-3 py-2 text-[11px] font-semibold text-success transition hover:brightness-105"
                  >
                    Ask my tutor for tips
                  </button>
                )}
              </div>

              {pronHeard && pronResult && (
                <div className="mt-3 space-y-2" aria-live="polite">
                  <div className="flex flex-wrap items-center gap-2 text-[11px]">
                    <span className="font-semibold uppercase tracking-wider text-muted">
                      Engine heard:
                    </span>
                    <span className="font-mono text-foreground">“{pronHeard}”</span>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${
                        pronResult.accuracy >= 70
                          ? "border-success-soft bg-success-soft text-success"
                          : pronResult.accuracy >= 45
                            ? "border-warning-soft bg-warning-soft text-warning"
                            : "border-danger-soft bg-danger-soft text-danger"
                      }`}
                    >
                      {pronResult.accuracy}% · {pronResult.grade}
                    </span>
                  </div>
                  {pronResult.missed.length > 0 && (
                    <p className="text-[11px] text-muted">
                      <span className="font-semibold text-danger">Focus words:</span>{" "}
                      {pronResult.missed.join(", ")} — the engine couldn&apos;t hear these clearly.
                    </p>
                  )}
                </div>
              )}
              {pronHeard && !pronResult && (
                <p className="mt-3 text-[11px] text-muted">
                  I heard something, but it didn&apos;t match the sentence — try once more, a
                  little slower.
                </p>
              )}
              <p className="mt-2 text-[10px] text-muted">
                Word-accuracy is computed from what the speech engine heard vs the sentence; your
                tutor uses the same report to coach you.
              </p>
            </motion.div>
          )}

          {mounted && !isTeacher && !canRecognise && (
            <p className="shrink-0 pb-1 text-[10px] text-muted">
              Voice input needs a browser with speech recognition (Chrome or Edge). You can always type.
            </p>
          )}

          {attachment && (
            <div className="flex shrink-0 items-center gap-2 rounded-xl border border-brand/40 bg-brand-soft px-2.5 py-1.5 text-[10px] font-semibold text-brand-ink">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={attachment.data}
                alt={attachment.name}
                className="h-8 w-8 rounded-md object-cover"
              />
              <span className="max-w-[10rem] truncate">{attachment.name}</span>
              <button
                type="button"
                onClick={() => onAttachmentChange(null)}
                aria-label="Remove attachment"
                className="rounded p-0.5 transition hover:bg-brand/20"
              >
                <Trash2 className="h-3 w-3" aria-hidden="true" />
              </button>
            </div>
          )}

          {planningPrefill && (
            <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 text-[10px] font-semibold text-muted">
              <span>Target level</span>
              <select
                value={targetLevel}
                onChange={(e) => setTargetLevel(e.target.value)}
                aria-label="CEFR target level for the request"
                className={SELECT_CLASS_COMPANION}
              >
                {CEFR_LEVELS.map((level) => (
                  <option key={level} value={level}>
                    {level}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="flex shrink-0 gap-2 border-t border-border pt-2">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => {
                pickAttachment(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              aria-label="Attach an image"
              title="Attach an image (photo practice)"
              className={`rounded-xl border px-3 py-2.5 transition ${
                attachment
                  ? "border-brand-soft bg-brand-soft text-brand-ink"
                  : "border-border bg-surface-2 text-muted hover:text-foreground"
              }`}
            >
              <Paperclip className="h-4 w-4" aria-hidden="true" />
            </button>
            <textarea
              ref={composerRef}
              rows={1}
              value={inputMessage}
              onChange={(e) => {
                onInputChange(e.target.value);
                // Auto-grow with the content (capped by max-h via inline clamp).
                e.target.style.height = "auto";
                e.target.style.height = `${Math.min(e.target.scrollHeight, 128)}px`;
              }}
              onPaste={(e) => {
                const items = e.clipboardData?.items;
                if (!items) return;
                for (const item of Array.from(items)) {
                  if (item.type.startsWith("image/")) {
                    const file = item.getAsFile();
                    if (file) {
                      e.preventDefault();
                      pickAttachment(file);
                      return;
                    }
                  }
                }
              }}
              onKeyDown={(e) => {
                // Enter sends; Shift+Enter inserts a newline so teachers can
                // structure multi-line briefs (lesson plans, feedback notes).
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendWithLevel();
                }
              }}
              aria-label={isTeacher ? "Message the teaching assistant" : "Message the AI companion"}
              placeholder={
                isTeacher
                  ? "Ask your assistant to draft a lesson, a quiz or feedback…"
                  : "Ask anything — tap the mic for hands-free speaking, or tap & hold to talk…"
              }
              className="max-h-32 flex-1 resize-none rounded-xl border border-border bg-background px-4 py-2.5 text-xs leading-relaxed text-foreground outline-none transition placeholder:text-muted focus:border-brand"
            />

            {mounted && canSynthesise && (
              <button
                type="button"
                onClick={toggleSpeakReplies}
                aria-pressed={speakReplies}
                aria-label={speakReplies ? "Turn spoken replies off" : "Turn spoken replies on"}
                title={speakReplies ? "Spoken replies: on" : "Spoken replies: off"}
                className={`rounded-xl border px-3 py-2.5 transition ${
                  speakReplies
                    ? "border-success-soft bg-success-soft text-success"
                    : "border-border bg-surface-2 text-muted hover:text-foreground"
                }`}
              >
                {speakReplies ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
              </button>
            )}

            {mounted && canRecognise && (
              <button
                type="button"
                onPointerDown={(e) => {
                  e.preventDefault();
                  micPointerDown();
                }}
                onPointerUp={micPointerUp}
                onPointerCancel={micPointerUp}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    if (listening) {
                      finalizeRef.current?.();
                    } else {
                      captureModeRef.current = "auto";
                      beginChatCapture(); // keyboard parity with a quick tap
                    }
                  }
                }}
                aria-pressed={listening || capturing}
                aria-label={
                  listening
                    ? capturing
                      ? "Recording — hold to keep talking, release to send"
                      : "Recording — tap to stop and send"
                    : "Voice input — tap to auto-capture, hold for push-to-talk"
                }
                title={
                  listening
                    ? "Listening… pauses are fine — sends after you stop talking (tap once more to send now)"
                    : "Tap to speak a full sentence (auto-captures like Google Translate), or hold the button and release to send"
                }
                className={`rounded-xl border px-3 py-2.5 transition select-none touch-none ${
                  listening || capturing
                    ? "animate-pulse border-danger-soft bg-danger-soft text-danger"
                    : "border-border bg-surface-2 text-muted hover:text-foreground"
                }`}
              >
                {listening || capturing ? (
                  <MicOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Mic className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            )}

            <button
              onClick={sendWithLevel}
              aria-label="Send message"
              className="rounded-xl bg-brand px-4 py-2.5 text-white shadow-lg shadow-brand/25 transition hover:brightness-110"
            >
              <Send className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {historyOpen && (
          <motion.div
            initial={{ width: 0, opacity: 0 }}
            animate={{ width: 280, opacity: 1 }}
            transition={{ duration: 0.22, ease: "easeOut" }}
            className="flex shrink-0 flex-col overflow-hidden rounded-2xl border border-border bg-surface p-4 shadow-lg"
          >
              <div className="mb-4 flex items-center justify-between border-b border-border pb-2">
                <span className="text-xs font-bold text-foreground">Saved Chat Threads</span>
                <button
                  onClick={onCloseHistory}
                  aria-label="Close history"
                  className="text-muted transition hover:text-foreground"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
              <div className="flex-1 space-y-2 overflow-y-auto">
                {pastSessions.length > 0 ? (
                  pastSessions.map((session) => (
                    <div
                      key={session.session_id}
                      onClick={() => onSwitchSession(session.session_id)}
                      className={`group flex items-center justify-between gap-2 cursor-pointer rounded-xl border p-3 transition ${
                        currentSessionId === session.session_id
                          ? "border-brand bg-brand-soft font-semibold text-foreground"
                          : "border-border bg-surface-2 text-muted hover:text-foreground"
                      }`}
                    >
                      <p className="truncate text-xs">{session.title}</p>
                      <button type="button" aria-label="Delete conversation" onClick={(e) => { e.stopPropagation(); onDeleteSession(session.session_id); }} className="opacity-0 group-hover:opacity-100 focus:opacity-100 transition text-muted hover:text-red-500">
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  ))
                ) : (
                  <p className="mt-4 text-center text-xs text-muted">No past sessions.</p>
                )}
              </div>
            </motion.div>
          )}
      </div>
    </div>
  );
}

// Runtime smoke test for the pure helpers in lib/speech.ts (Node 22+ strips TS).
// Run from apps/web:  node scripts/web_speech_smoke.ts
import {
  pronunciationTargets,
  scorePronunciation,
} from "../lib/speech.ts";

const target = "The three brothers thought about their father's mother.";

const perfect = scorePronunciation(target, target);
console.assert(perfect.accuracy === 100 && perfect.grade === "Excellent", "perfect", perfect);
console.assert(perfect.missed.length === 0, "perfect has no misses", perfect.missed);

const accented = scorePronunciation(
  "De free brothers thought about dere fathers mother",
  target,
);
console.assert(
  accented.accuracy >= 50 && accented.accuracy < 100,
  "accented plausible accuracy",
  accented.accuracy,
);
console.assert(accented.missed.length < 3, "accented few misses", accented.missed);

const garbage = scorePronunciation("I like coffee in general", target);
console.assert(garbage.accuracy <= 40, "garbage low accuracy", garbage.accuracy);
console.assert(garbage.grade === "Needs practice", "garbage grade", garbage.grade);

const advanced = pronunciationTargets("Advanced");
console.assert(advanced.length === 4, "advanced list", advanced.length);
console.assert(pronunciationTargets("unknown").length === 5, "fallback to Intermediate");

// No-repeat rotation: never returns a recently used index until the pool
// is exhausted, then starts a fresh round that excludes the last sentence.
const { nextDrillIndex } = await import("../lib/speech.ts");
const pool = pronunciationTargets("Beginner").length;

const first = nextDrillIndex("Beginner", []);
console.assert(
  Number.isInteger(first.index) && first.index >= 0 && first.index < pool,
  "first pick in range",
  first,
);
console.assert(first.usedNow.includes(first.index), "history tracks pick", first.usedNow);

const seen = new Set(first.usedNow);
const resume = nextDrillIndex("Beginner", first.usedNow);
console.assert(!seen.has(resume.index), "no immediate repeat", resume);

const all = [...Array(pool).keys()];
const wrapped = nextDrillIndex("Beginner", all);
console.assert(wrapped.freshRound === true, "fresh round flagged", wrapped);
console.assert(wrapped.index !== all[all.length - 1], "fresh round excludes last", wrapped);

console.log("speech smoke OK");

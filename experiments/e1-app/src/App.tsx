import { useMemo, useState } from "react";
import "./App.css";

const PAIRS = [
  { word: "itinerary", definition: "a detailed plan for a journey, including routes, times, and scheduled stops" },
  { word: "boarding pass", definition: "a document that allows a passenger to board a plane or ship" },
  { word: "luggage", definition: "suitcases and bags used to carry personal belongings during travel" },
  { word: "destination", definition: "the place to which someone is going" },
  { word: "accommodation", definition: "a place where travelers stay overnight, such as a hotel or guesthouse" },
];

function shuffled<T>(items: T[]): T[] {
  const arr = [...items];
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

export default function App() {
  const [seed, setSeed] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [matched, setMatched] = useState<Set<string>>(new Set());
  const [wrong, setWrong] = useState<string | null>(null);
  const [score, setScore] = useState(0);
  const [feedback, setFeedback] = useState("");

  const definitions = useMemo(
    () => shuffled(PAIRS.map((p) => p.definition)),
    [seed],
  );

  const definitionFor = (word: string) =>
    PAIRS.find((p) => p.word === word)?.definition;

  function pickWord(word: string) {
    if (matched.has(word)) return;
    setSelected(word);
    setWrong(null);
  }

  function pickDefinition(definition: string) {
    if (!selected) return;
    if (definitionFor(selected) === definition) {
      const next = new Set(matched).add(selected);
      setMatched(next);
      setScore((s) => s + 1);
      setFeedback(`Correct! ${selected} = ${definition}`);
      setSelected(null);
    } else {
      setWrong(selected);
      setFeedback(`Not quite. ${selected} means: ${definitionFor(selected)}`);
    }
  }

  function restart() {
    setSeed((s) => s + 1);
    setSelected(null);
    setMatched(new Set());
    setWrong(null);
    setScore(0);
    setFeedback("");
  }

  const done = matched.size === PAIRS.length;
  const progress = Math.round((matched.size / PAIRS.length) * 100);

  if (done) {
    return (
      <main className="app">
        <h1>Trip words — finished!</h1>
        <p className="score">Score {score}/{PAIRS.length}</p>
        <button onClick={restart}>Replay</button>
      </main>
    );
  }

  return (
    <main className="app">
      <h1>Trip words</h1>
      <p>Match each travel word with its correct definition. (B1)</p>
      <div className="bar" role="progressbar" aria-valuenow={progress}>
        <div style={{ width: `${progress}%` }} />
      </div>
      <p>Score {score} · Progress {matched.size}/{PAIRS.length}</p>
      {feedback && <p aria-live="polite">{feedback}</p>}
      <div className="board">
        <div className="col">
          {PAIRS.map((p) => (
            <button
              key={p.word}
              disabled={matched.has(p.word)}
              className={
                matched.has(p.word)
                  ? "item done"
                  : selected === p.word
                    ? "item active"
                    : wrong === p.word
                      ? "item wrong"
                      : "item"
              }
              onClick={() => pickWord(p.word)}
            >
              {p.word}
            </button>
          ))}
        </div>
        <div className="col">
          {definitions.map((d) => (
            <button
              key={d}
              className={matched.has(PAIRS.find((p) => p.definition === d)?.word ?? "") ? "item done" : "item"}
              onClick={() => pickDefinition(d)}
            >
              {d}
            </button>
          ))}
        </div>
      </div>
    </main>
  );
}

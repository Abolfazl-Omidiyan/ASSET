"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { isAuthenticated, getUser } from "@/lib/auth";
import AppShell from "@/components/layout/AppShell";
import { Card } from "@/components/ui/Card";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";
import { ClipboardList, CheckCircle2 } from "lucide-react";

interface TestQuestion {
  id: number;
  level: string;
  question: string;
  options: string[];
  answer: string;
  explanation: string;
}

export default function ProficiencyTestPage() {
  const router = useRouter();
  const [questions, setQuestions] = useState<TestQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<{ level: string; message: string } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace("/login");
      return;
    }
    const user = getUser();
    if (user && user.role !== "learner") {
      router.replace("/dashboard");
      return;
    }
    api.proficiencyTest
      .generate()
      .then((data) => setQuestions(data.questions))
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to generate test."))
      .finally(() => setLoading(false));
  }, [router]);

  const handleAnswer = (qid: number, option: string) => {
    setAnswers((prev) => ({ ...prev, [qid]: option }));
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    setError("");
    try {
      const answerList = questions.map((q) => ({
        level: q.level,
        correct: answers[q.id] === q.answer,
      }));
      const res = await api.proficiencyTest.score(answerList);
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to score test.");
    } finally {
      setSubmitting(false);
    }
  };

  const allAnswered = questions.length > 0 && questions.every((q) => answers[q.id]);

  if (result) {
    return (
      <AppShell active="hub">
        <div className="mx-auto max-w-2xl space-y-6">
          <Card className="p-6 text-center">
            <CheckCircle2 className="mx-auto h-12 w-12 text-success" />
            <h2 className="mt-4 text-xl font-bold">Your level: {result.level}</h2>
            <p className="mt-2 text-sm text-muted">{result.message}</p>
            <button
              className="mt-6 rounded-xl bg-brand px-6 py-2 text-sm font-semibold text-white"
              onClick={() => router.push("/dashboard")}
            >
              Go to dashboard
            </button>
          </Card>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell active="hub">
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="flex items-center gap-3">
          <ClipboardList className="h-6 w-6 text-brand" />
          <h1 className="text-xl font-bold">Proficiency Test</h1>
        </div>
        <p className="text-sm text-muted">
          Answer all questions. The test covers Beginner, Intermediate, and Advanced levels.
        </p>

        {error && <div className="rounded-xl bg-danger-soft p-3 text-sm text-danger">{error}</div>}

        {loading ? (
          <Card className="p-6 text-center">
            <p className="text-sm text-muted">Generating your test…</p>
          </Card>
        ) : (
          <>
            {questions.map((q, idx) => (
              <Card key={q.id} className="p-5">
                <p className="mb-3 text-sm font-bold">
                  <span className="me-2 font-mono text-xs text-muted">Q{idx + 1}</span>
                  {q.question}
                </p>
                <div className="grid gap-2">
                  {q.options.map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => handleAnswer(q.id, opt)}
                      className={`rounded-xl border px-4 py-2 text-start text-sm transition ${
                        answers[q.id] === opt
                          ? "border-brand bg-brand-soft font-semibold text-brand-ink"
                          : "border-border bg-surface-2 hover:border-brand/40"
                      }`}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              </Card>
            ))}

            <button
              className="w-full rounded-xl bg-brand px-6 py-3 text-sm font-semibold text-white disabled:opacity-50"
              disabled={!allAnswered || submitting}
              onClick={handleSubmit}
            >
              {submitting ? "Scoring…" : "Submit test"}
            </button>
          </>
        )}
      </div>
    </AppShell>
  );
}

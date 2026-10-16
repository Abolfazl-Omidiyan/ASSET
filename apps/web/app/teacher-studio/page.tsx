'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowLeft, CheckCircle2, Sparkles, Wand2 } from 'lucide-react';

import { api, ApiError, type ContentModule } from '@/lib/api';
import { isAuthenticated, getUser } from '@/lib/auth';
import Brand from '@/components/Brand';
import LocaleSwitcher from '@/components/LocaleSwitcher';
import ThemeToggle from '@/components/ThemeToggle';
import { Card, CardHeader } from '@/components/ui/Card';
import { TextAreaField, SelectField } from '@/components/ui/Field';
import Button from '@/components/ui/Button';
import Badge from '@/components/ui/Badge';
import Alert from '@/components/ui/Alert';
import PageHeader from '@/components/ui/PageHeader';

export default function TeacherStudioPage() {
  const [prompt, setPrompt] = useState('');
  const [moduleType, setModuleType] = useState('quiz');
  const [level, setLevel] = useState('Intermediate');
  const [loading, setLoading] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<ContentModule | null>(null);
  const router = useRouter();

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace('/login');
      return;
    }
    const user = getUser();
    if (user && !['teacher', 'admin'].includes(String(user.role))) {
      router.replace('/dashboard');
    }
  }, [router]);

  const confidencePct = result ? Math.round(result.confidence * 100) : 0;

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim()) return;

    setLoading(true);
    setError('');
    setResult(null);

    try {
      const created = await api.content.generate({
        prompt,
        module_type: moduleType,
        level,
      });
      setResult(created);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : 'Agent generation failed. Check that the API and AI provider are configured.',
      );
    } finally {
      setLoading(false);
    }
  };

  const handlePublish = async () => {
    if (!result) return;
    setPublishing(true);
    try {
      const updated = await api.content.setStatus(result.id, 'published');
      setResult(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not publish this module.');
    } finally {
      setPublishing(false);
    }
  };

  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-8">
        <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <Brand />
          <div className="flex items-center gap-2">
            <LocaleSwitcher />
            <ThemeToggle />
            <Button variant="secondary" size="sm" onClick={() => router.push('/dashboard')}>
              <ArrowLeft className="h-4 w-4" />
              Back to Dashboard
            </Button>
          </div>
        </header>

        <PageHeader
          className="mb-8"
          title="Teacher Agent Studio"
          subtitle="Prompt-to-content pipeline with confidence scoring & publishing"
          actions={
            <Badge tone="brand">
              <Sparkles className="h-3 w-3" />
              Autonomous agent
            </Badge>
          }
        />

        <main id="main-content" className="space-y-6">
          <Card className="p-6">
            <CardHeader
              icon={<Wand2 className="h-5 w-5" />}
              title="Prompt-to-Content Workflow"
              description="Write a curriculum prompt. The agent formats, scripts and structures a custom learning experience, then stores it as a reviewable module."
            />

            <form onSubmit={handleGenerate} className="mt-6 space-y-5">
              <TextAreaField
                id="studio-prompt"
                label="Teacher Curriculum Prompt"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="e.g., Create an intermediate grammar quiz focusing on the past perfect tense with real-world travel examples..."
                rows={3}
                required
              />

              <div className="grid gap-4 sm:grid-cols-2">
                <SelectField
                  id="studio-format"
                  label="Content Format"
                  value={moduleType}
                  onChange={(e) => setModuleType(e.target.value)}
                >
                  <option value="quiz">Interactive Quiz</option>
                  <option value="game">Mini-Game Challenge</option>
                  <option value="lesson">Structured Lesson</option>
                </SelectField>
                <SelectField
                  id="studio-level"
                  label="Target Proficiency Level"
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                >
                  <option value="Beginner">Beginner</option>
                  <option value="Intermediate">Intermediate</option>
                  <option value="Advanced">Advanced</option>
                </SelectField>
              </div>

              <Button type="submit" size="lg" loading={loading}>
                {loading
                  ? 'Agent is reasoning & orchestrating content...'
                  : 'Execute Agent Generation'}
              </Button>

              {error && (
                <Alert tone="error" className="mt-4">
                  {error}
                </Alert>
              )}
            </form>
          </Card>

          {result && (
            <Card className="border-emerald-500/30 p-6">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <h3 className="flex items-center gap-2 text-lg font-bold text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="h-5 w-5" />
                  Agent Review &amp; Approval Sandbox
                </h3>
                <div className="flex items-center gap-2">
                  <Badge tone="success">{result.level}</Badge>
                  <Badge tone={result.status === 'published' ? 'success' : 'warning'}>
                    {result.status}
                  </Badge>
                </div>
              </div>

              <h4 className="mb-2 text-xl font-extrabold text-foreground">{result.title}</h4>
              <p className="mb-2 text-xs text-muted">
                AI confidence:{' '}
                <span className="font-bold text-emerald-600 dark:text-emerald-400">
                  {confidencePct}%
                </span>{' '}
                · {result.questions.length} question(s)
              </p>
              {result.summary && <p className="mb-4 text-sm text-muted">{result.summary}</p>}

              <div className="mb-6 whitespace-pre-wrap rounded-xl border border-border bg-background p-5 text-sm leading-relaxed text-foreground">
                {result.body}
              </div>

              {result.questions.length > 0 && (
                <div className="mb-6 space-y-3">
                  {result.questions.map((q, i) => (
                    <div
                      key={q.id}
                      className="rounded-xl border border-indigo-500/20 bg-background/60 p-4"
                    >
                      <p className="mb-2 text-sm font-bold text-indigo-700 dark:text-indigo-200">
                        Q{i + 1}. {q.question}
                      </p>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {q.options.map((opt, oi) => (
                          <span
                            key={oi}
                            className={`rounded-lg border px-3 py-1.5 text-xs ${
                              opt === q.answer
                                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                                : 'border-border text-muted'
                            }`}
                          >
                            {opt}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <Button
                variant="success"
                size="lg"
                onClick={handlePublish}
                loading={publishing}
                disabled={result.status === 'published'}
              >
                {result.status === 'published'
                  ? '✓ Published to Students'
                  : publishing
                    ? 'Publishing...'
                    : 'Approve & Publish Module to Students'}
              </Button>
            </Card>
          )}
        </main>
      </div>
    </div>
  );
}

'use client';

/**
 * Teacher Agent Studio: prompt-to-content pipeline with confidence scoring.
 *
 * The left column is the brief; the right column is what the agent produced, with
 * its self-reported confidence and the option to publish it to students.
 */

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  CheckCircle2,
  ClipboardList,
  Layers,
  ListChecks,
  Sparkles,
  Wand2,
} from 'lucide-react';

import { api, ApiError, type ContentModule, type GenerationBrief, type ClarificationQuestion, type EditPreviewResponse } from '@/lib/api';
import { isAuthenticated, getUser } from '@/lib/auth';
import { PLAYABLE_GAMES } from '@/lib/playableGames';
import {
  buildTeacherStudioGenerationRequest,
  shouldShowGameTypeSelector,
} from '@/lib/teacherStudioRequest';
import AppShell from '@/components/layout/AppShell';
import { Card, CardHeader } from '@/components/ui/Card';
import { MiniAppChart } from "@/components/dashboard/MiniAppChart";
import { ArtifactRenderer } from "@/components/studio/ArtifactRenderer";
import { GenerationOverlay } from "@/components/studio/GenerationOverlay";
import { TextAreaField, SelectField } from '@/components/ui/Field';
import Button from '@/components/ui/Button';
import Badge from '@/components/ui/Badge';
import Alert from '@/components/ui/Alert';
import EmptyState from '@/components/ui/EmptyState';
import IconTile from '@/components/ui/IconTile';
import LevelBadge from '@/components/ui/LevelBadge';
import PageHeader from '@/components/ui/PageHeader';
import ProgressBar from '@/components/ui/ProgressBar';

/** Audio modules carry their playable mp3 URL directly in `body`. */
function isAudioUrl(value: string | null | undefined): value is string {
  return Boolean(value && /^https?:\/\/[^\s]+\.(mp3|ogg|wav|m4a)(\?.*)?$/i.test(value.trim()));
}

const PIPELINE = [
  {
    icon: Wand2,
    tone: 'brand' as const,
    title: 'You write the brief',
    detail: 'Topic, level and the outcome you want the class to reach.',
  },
  {
    icon: Layers,
    tone: 'accent' as const,
    title: 'The agent drafts',
    detail: 'Body text plus graded questions, structured for the module type you chose.',
  },
  {
    icon: ListChecks,
    tone: 'success' as const,
    title: 'A second pass verifies',
    detail: 'The module is scored for confidence and held for your review before publishing.',
  },
];

export default function TeacherStudioPage() {
  const [prompt, setPrompt] = useState('');
  const [moduleType, setModuleType] = useState('quiz');
  const [gameType, setGameType] = useState<string>(PLAYABLE_GAMES[0].id);
  const [level, setLevel] = useState('Intermediate');
  const [listenLength, setListenLength] = useState('any');
  const [listenSubject, setListenSubject] = useState('any');
  const [loading, setLoading] = useState(false);
  const [generatingType, setGeneratingType] = useState('quiz');
  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<ContentModule | null>(null);
  const [idea, setIdea] = useState('');
  const [brief, setBrief] = useState<GenerationBrief | null>(null);
  const [questions, setQuestions] = useState<ClarificationQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [analyzing, setAnalyzing] = useState(false);
  const [approved, setApproved] = useState(false);
  const [editInstruction, setEditInstruction] = useState('');
  const [editPreview, setEditPreview] = useState<EditPreviewResponse | null>(null);
  const [editing, setEditing] = useState(false);
  const [versions, setVersions] = useState<{ version_number: number; description: string | null; created_at: string | null; version_id: number }[]>([]);
  const [shareUrl, setShareUrl] = useState('');
  const [publishingAction, setPublishingAction] = useState(false);
  // Real pipeline liveness (figure 11): the job polls keep these moving.
  const [stageText, setStageText] = useState('Waking the pipeline…');
  const [progress, setProgress] = useState(5);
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

  const handleAnalyze = async () => {
    if (!idea.trim()) return;
    setAnalyzing(true);
    try {
      const res = await api.content.analyzeRequirements({ prompt: idea, module_type: moduleType, proficiency_level: level });
      setBrief(res.brief);
      setQuestions(res.questions);
      setAnswers({});
      setApproved(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Analysis failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleSubmitAnswers = async () => {
    if (!brief) return;
    setAnalyzing(true);
    try {
      const res = await api.content.analyzeRequirements({ prompt: idea, previous_brief: brief, answers });
      setBrief(res.brief);
      setQuestions(res.questions);
      setAnswers({});
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Analysis failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleApprove = () => {
    setApproved(true);
    if (brief) {
      void handleGenerate(undefined, { prompt: brief.original_request, moduleType: brief.module_type, level: brief.proficiency_level });
    }
  };

  const handleEditPreview = async () => {
    if (!result || !editInstruction.trim()) return;
    setEditing(true);
    try {
      const res = await api.content.editPreview(result.id, { instruction: editInstruction, current_version_id: null });
      setEditPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Edit preview failed.');
    } finally {
      setEditing(false);
    }
  };

  const handleEditApply = async () => {
    if (!result || !editPreview) return;
    setEditing(true);
    try {
      await api.content.editApply(result.id, { instruction: editInstruction, artifact: editPreview.proposed_artifact, expected_version_id: editPreview.current_version_id });
      const updated = await api.content.get(result.id);
      setResult(updated);
      setEditPreview(null);
      setEditInstruction('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Edit apply failed.');
    } finally {
      setEditing(false);
    }
  };

  const handleGenerate = async (e?: React.FormEvent, overrides?: { prompt?: string; moduleType?: string; level?: string }) => {
    if (e) e.preventDefault();
    const p = (overrides?.prompt ?? prompt).trim();
    const mt = overrides?.moduleType ?? moduleType;
    const lvl = overrides?.level ?? level;
    if (!p) return;

    // Pin the skeleton variant to the format actually sent to the pipeline,
    // which can differ from the form state when the approved brief is used.
    setGeneratingType(mt);
    setLoading(true);
    setError('');
    setResult(null);
    setStageText('Waking the pipeline…');
    setProgress(5);

    try {
      let job: { job_id: string; status: string; progress: number; stage: string };
      const generationRequest = buildTeacherStudioGenerationRequest({
        prompt: p,
        moduleType: mt,
        level: lvl,
        gameType,
        listenLength,
        listenSubject,
      });
      try {
        job = await api.content.generateBatchStart(generationRequest);
      } catch (err) {
        // Old builds (or a mid-deploy rotation) don't have the batch endpoint:
        // fall back to the synchronous pipeline so the teacher isn't blocked.
        if (err instanceof ApiError && err.status === 404) {
          const created = await api.content.generate(generationRequest);
          setResult(created);
          return;
        }
        throw err;
      }
      // Poll the small status endpoint every 2s: each poll carries fresh bytes
      // (no idle tunnel timeout), and drives the real Planner → Generator →
      // Verifier progress instead of the old fake 65% bar.
      const stageLabel = (stage: string, fallback: string): string => {
        const map: Record<string, string> = {
          started: 'Waking the pipeline…',
          plan: 'Planning the module outline…',
          generate: 'Drafting the body and questions…',
          regenerate: 'Reworking the draft (verifier asked for changes)…',
          verify: 'Checking quality and level fit…',
          moderation: 'Screening content before review…',
          persist: 'Saving your draft…',
          done: 'Finished.',
          error: 'Failed.',
        };
        return map[stage] ?? fallback;
      };
      const deadline = Date.now() + 8 * 60 * 1000;
      let best = 5;
      for (;;) {
        if (Date.now() > deadline) {
          setError('The pipeline is taking unusually long — no module arrived. Please try again.');
          return;
        }
        await new Promise((r) => setTimeout(r, 2000));
        const status = await api.content.generateBatchStatusLight(job.job_id);
        best = Math.max(best, status.progress);
        setProgress(best);
        setStageText(stageLabel(status.stage, 'Working…'));
        if (status.status === 'done' && status.module_id) {
          const mod = await api.content.get(status.module_id);
          setResult(mod);
          return;
        }
        if (status.status === 'error') {
          setError(status.error || 'The agent pipeline failed — please try again.');
          return;
        }
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setError('The pipeline was interrupted (server restart) — please try again.');
      } else {
        setError(
          err instanceof ApiError
            ? err.message
            : 'Agent generation failed. Check that the API and AI provider are configured.',
        );
      }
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
    <AppShell active="studio">
      {loading && (
        <GenerationOverlay
          moduleType={generatingType}
          stageText={stageText}
          progress={progress}
        />
      )}
      <PageHeader
        className="mb-6"
        title="Agent Studio"
        subtitle="Describe the class, and the agent drafts reviewable material you publish when you are happy with it."
        actions={
          <Badge tone="brand">
            <Sparkles className="h-3 w-3" />
            Autonomous agent
          </Badge>
        }
      />

      <div className="grid min-h-0 gap-6 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        {/* Brief */}
        <div className="space-y-6">
          <Card className="p-6">
            <CardHeader icon={<Sparkles className="h-5 w-5" />} title={<span className="text-base">Describe your idea</span>} description="Tell ASSET what you want in plain language." />
            <div className="mt-4 space-y-3">
              <textarea value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="Create an interactive IELTS Writing Task 1 application for B2 students..." className="w-full rounded-xl border border-border bg-surface-2 p-3 text-xs" rows={3} />
              <Button type="button" onClick={handleAnalyze} disabled={analyzing || !idea.trim()}>{analyzing ? 'Analyzing…' : 'Analyze requirements'}</Button>
            </div>
            {questions.length > 0 && (
              <div className="mt-4 space-y-2">
                {questions.map((q) => (
                  <div key={q.id} className="text-xs">
                    <div className="font-bold">{q.question} {q.optional ? '(optional)' : ''}</div>
                    <input value={answers[q.id] ?? ''} onChange={(e) => setAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))} className="mt-1 w-full rounded-lg border border-border bg-surface-2 px-3 py-1 text-xs" placeholder="Your answer" />
                  </div>
                ))}
                <Button type="button" onClick={handleSubmitAnswers} disabled={analyzing}>{analyzing ? 'Submitting…' : 'Submit answers'}</Button>
              </div>
            )}
            {brief && (
              <div className="mt-4 space-y-2 rounded-xl border border-border bg-surface-2 p-3 text-xs">
                <div className="font-bold">{brief.title}</div>
                <div className="text-muted">Format: {brief.module_type} · Level: {brief.proficiency_level}</div>
                <div className="text-muted">Status: {brief.status}</div>
                {brief.assumptions.length > 0 && <div className="text-muted">Assumptions: {brief.assumptions.join(', ')}</div>}
                <Button type="button" onClick={handleApprove} disabled={approved || brief.status !== 'ready'}>{approved ? 'Approved' : 'Approve Learning Plan'}</Button>
              </div>
            )}
          </Card>
          <Card className="p-6">
            <CardHeader
              icon={<Wand2 className="h-5 w-5" aria-hidden="true" />}
              title={<span className="text-base">Manual generation (advanced)</span>}
              description="The more concrete the prompt, the closer the first draft lands."
            />

            <form onSubmit={handleGenerate} className="mt-6 space-y-5">
              <TextAreaField
                id="studio-prompt"
                label="Curriculum prompt"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="e.g. An intermediate grammar quiz on the past perfect, using real travel examples… Listening modules may name a story (the hare and the tortoise) or stay open — the agent picks the track."
                rows={4}
                required
              />

              <div className="grid gap-4 sm:grid-cols-2">
                <SelectField
                  id="studio-format"
                  label="Content format"
                  value={moduleType}
                  onChange={(e) => setModuleType(e.target.value)}
                >
                  <option value="quiz">Interactive Quiz</option>
                  <option value="game">Mini-Game Challenge</option>
                  <option value="lesson">Structured Lesson</option>
                  <option value="reading">Reading Passage</option>
                  <option value="listening">Listening Audio (curated)</option>
                  <option value="video">Video (TED Talk comprehension)</option>
                  <option value="flashcard">Flashcards (spaced repetition)</option>
                  <option value="mini_app">Interactive Mini-App (graph + task + feedback)</option>
                </SelectField>
                {shouldShowGameTypeSelector(moduleType) && (
                  <SelectField
                    id="studio-game-type"
                    label="Mini-game"
                    value={gameType}
                    onChange={(e) => setGameType(e.target.value)}
                  >
                    {PLAYABLE_GAMES.map((game) => (
                      <option key={game.id} value={game.id}>{game.name}</option>
                    ))}
                  </SelectField>
                )}
                <SelectField
                  id="studio-level"
                  label="Target level"
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                >
                  <option value="Beginner">Beginner (A1–A2)</option>
                  <option value="Intermediate">Intermediate (B1–B2)</option>
                  <option value="Advanced">Advanced (C1–C2)</option>
                </SelectField>
              </div>

              {moduleType === 'listening' && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <SelectField
                    id="studio-length"
                    label="Audio length"
                    value={listenLength}
                    onChange={(e) => setListenLength(e.target.value)}
                  >
                    <option value="any">Any length</option>
                    <option value="short">Short (&lt;2 min)</option>
                    <option value="medium">Medium (2–5 min)</option>
                    <option value="long">Long (&gt;5 min)</option>
                  </SelectField>
                  <SelectField
                    id="studio-subject"
                    label="Subject / topic"
                    value={listenSubject}
                    onChange={(e) => setListenSubject(e.target.value)}
                  >
                    <option value="any">Any subject</option>
                    <option value="fables">Fables</option>
                    <option value="fairy tales">Fairy tales</option>
                    <option value="animals">Animals</option>
                    <option value="people">People</option>
                  </SelectField>
                </div>
              )}

              {moduleType === 'reading' && (
                <div className="grid gap-4 sm:grid-cols-1">
                  <SelectField
                    id="studio-reading-subject"
                    label="Subject / topic"
                    value={listenSubject}
                    onChange={(e) => setListenSubject(e.target.value)}
                  >
                    <option value="any">Any subject</option>
                    <option value="news">News & current events</option>
                    <option value="science">Science & technology</option>
                    <option value="culture">Culture & society</option>
                    <option value="business">Business & economy</option>
                    <option value="environment">Environment & nature</option>
                  </SelectField>
                </div>
              )}

              {moduleType === 'video' && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <SelectField
                    id="studio-video-length"
                    label="Video length"
                    value={listenLength}
                    onChange={(e) => setListenLength(e.target.value)}
                  >
                    <option value="any">Any length</option>
                    <option value="short">Short (&lt;5 min)</option>
                    <option value="medium">Medium (5–15 min)</option>
                    <option value="long">Long (&gt;15 min)</option>
                  </SelectField>
                  <SelectField
                    id="studio-video-subject"
                    label="Subject / topic"
                    value={listenSubject}
                    onChange={(e) => setListenSubject(e.target.value)}
                  >
                    <option value="any">Any subject</option>
                    <option value="education">Education</option>
                    <option value="psychology">Psychology</option>
                    <option value="leadership">Leadership</option>
                    <option value="science">Science</option>
                    <option value="happiness">Happiness</option>
                    <option value="nature">Nature</option>
                  </SelectField>
                </div>
              )}

              <Button type="submit" className="w-full" loading={loading}>
                {loading ? 'Agent is reasoning…' : 'Generate module'}
              </Button>
            </form>
          </Card>

          <Card className="p-6">
            <h3 className="mb-4 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
              How this works
            </h3>
            <ol className="space-y-4">
              {PIPELINE.map(({ icon: Icon, tone, title, detail }, index) => (
                <li key={title} className="flex gap-3">
                  <IconTile tone={tone} size="sm">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </IconTile>
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-foreground">
                      <span className="me-1.5 font-mono text-[10px] text-muted">{index + 1}.</span>
                      {title}
                    </p>
                    <p className="mt-1 text-[11px] leading-relaxed text-muted">{detail}</p>
                  </div>
                </li>
              ))}
            </ol>
          </Card>
        </div>

        {/* Output */}
        <div className="space-y-6">
          {error && <Alert tone="error">{error}</Alert>}

          {!result && !loading && (
            <Card className="p-6">
              <EmptyState
                icon={<ClipboardList className="h-6 w-6" aria-hidden="true" />}
                title="Nothing generated yet"
                description="Write a brief and the draft appears here with its confidence score. Nothing reaches students until you publish it."
              />
            </Card>
          )}

          {result && (
            <Card className="p-6">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="flex items-start gap-3">
                  <IconTile tone="success">
                    <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
                  </IconTile>
                  <div className="min-w-0">
                    <h3 className="text-base font-extrabold text-foreground">{result.title}</h3>
                    <p className="mt-0.5 text-[11px] text-muted">
                      {result.module_type}
                      {result.topic ? ` · ${result.topic}` : ''} · {result.questions.length}{' '}
                      question{result.questions.length === 1 ? '' : 's'}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <LevelBadge level={result.level} />
                  <Badge tone={result.status === 'published' ? 'success' : 'warning'}>
                    {result.status}
                  </Badge>
                </div>
              </div>

              <div className="mt-6">
                <ProgressBar
                  value={confidencePct}
                  tone={confidencePct >= 90 ? 'success' : confidencePct >= 70 ? 'brand' : 'warning'}
                  label="Verifier confidence"
                  hint={
                    confidencePct >= 90
                      ? 'Cleared the 90% review threshold.'
                      : 'Below the 90% threshold — read it closely before publishing.'
                  }
                />
              </div>

              {result.summary && (
                <p className="mt-5 text-xs leading-relaxed text-muted">{result.summary}</p>
              )}

              {result.module_type === "listening" && isAudioUrl(result.body) ? (
                <div className="mt-5 rounded-2xl border border-border bg-surface-2 p-5">
                  <audio
                    controls
                    preload="metadata"
                    src={result.body}
                    className="w-full"
                    aria-label="Curated listening audio"
                  />
                </div>
              ) : (
                <div className="md mt-5 max-h-96 overflow-y-auto whitespace-pre-wrap rounded-2xl border border-border bg-surface-2 p-5 text-foreground">
                  {result.body}
                </div>
              )}

              {result.questions.length > 0 && result.module_type !== 'flashcard' && (
                <div className="mt-6 space-y-3">
                  <h4 className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
                    Answer key — teachers only
                  </h4>
                  {result.questions.map((q, i) => (
                    <div key={q.id} className="rounded-2xl border border-border bg-surface-2 p-4">
                      <p className="mb-2 text-xs font-bold text-foreground">
                        <span className="me-1.5 font-mono text-[10px] text-muted">Q{i + 1}</span>
                        {q.question}
                      </p>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {q.options.map((opt, oi) => (
                          <span
                            key={oi}
                            className={`rounded-lg border px-3 py-1.5 text-[11px] ${
                              opt === q.answer
                                ? 'border-success bg-success-soft font-semibold text-success'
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

               {result.questions.length > 0 && result.module_type === 'flashcard' && (
                <div className="mt-6 space-y-3">
                  <h4 className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
                    Flashcards — {result.questions.length} cards (front / back)
                  </h4>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    {result.questions.map((q, i) => (
                      <div
                        key={q.id}
                        className="rounded-2xl border border-border bg-surface-2 p-4"
                      >
                        <div className="mb-2 flex items-center gap-2">
                          <span className="font-mono text-[10px] font-bold text-muted">#{i + 1}</span>
                        </div>
                        <p className="text-sm font-bold text-foreground">{q.question}</p>
                        <div className="my-2 border-t border-dashed border-border" />
                        <p className="text-xs text-muted">{q.answer}</p>
                        {q.explanation && (
                          <p className="mt-2 text-[10px] italic text-muted">{q.explanation}</p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
               )}

               {result.artifact && (
                 <div className="mt-6 space-y-4">
                   <h4 className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">Structured artifact</h4>
                   <ArtifactRenderer artifact={result.artifact} moduleType={result.module_type} mode="owner_preview" />
                 </div>
               )}

               {result.module_type === 'mini_app' && (
                <div className="mt-6 space-y-4">
                  <h4 className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">
                    Mini-App preview
                  </h4>
                  <MiniAppChart body={result.body ?? ''} />
                  <div className="rounded-2xl border border-border bg-surface-2 p-5">
                    <p className="text-xs leading-relaxed text-foreground whitespace-pre-wrap">
                      {result.body}
                    </p>
                  </div>
                  <p className="text-[11px] text-muted">
                    The mini-app renders the graph, vocabulary, and writing task above.
                    Learners interact with it from the Classroom page once published.
                  </p>
                </div>
               )}

               <div className="mt-6 space-y-3 rounded-2xl border border-border bg-surface-2 p-4">
                  <h4 className="font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-muted">Edit with AI</h4>
                  <textarea value={editInstruction} onChange={(e) => setEditInstruction(e.target.value)} placeholder="e.g. Add five more vocabulary cards" className="w-full rounded-xl border border-border bg-surface p-3 text-xs" rows={2} />
                  <div className="flex gap-2">
                    <Button type="button" onClick={handleEditPreview} disabled={editing || !editInstruction.trim()}>Preview edit</Button>
                    {editPreview && <Button type="button" onClick={handleEditApply} disabled={editing}>Apply edit</Button>}
                    {result && <Button type="button" onClick={async () => { const v = await api.content.listVersions(result.id); setVersions(v); }}>Versions</Button>}
                  </div>
                  {versions.length > 0 && (
                    <div className="text-xs text-muted">
                      {versions.map((v) => (
                        <div key={v.version_id} className="flex items-center justify-between">
                          <span>v{v.version_number} {v.description}</span>
                          <button type="button" className="underline" onClick={async () => { const m = await api.content.restoreVersion(result!.id, v.version_number); setResult(m); const vs = await api.content.listVersions(result!.id); setVersions(vs); }}>Restore</button>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="space-y-2">
                    <div className="text-xs text-muted">
                      Status: {result.status}
                      {result.published_version_id && result.current_version_id && result.published_version_id !== result.current_version_id ? ' · Unpublished changes available' : ''}
                    </div>
                    <div className="flex gap-2 flex-wrap">
                      <Button type="button" onClick={async () => { try { setPublishingAction(true); await api.content.publish(result!.id); const sh = await api.content.getShare(result!.id); setShareUrl(`${window.location.origin}/public/activities/${sh.share_token}`); const updated = await api.content.get(result!.id); setResult(updated); } catch { setError('Publish failed.'); } finally { setPublishingAction(false); } }} disabled={!result || publishingAction}>Publish / Republish</Button>
                      <Button type="button" onClick={async () => { if (!window.confirm('Unpublish? Existing links will stop working.')) return; try { setPublishingAction(true); await api.content.unpublish(result!.id); setShareUrl(''); const updated = await api.content.get(result!.id); setResult(updated); } catch { setError('Unpublish failed.'); } finally { setPublishingAction(false); } }} disabled={!result || publishingAction || result.status !== 'published'}>Unpublish</Button>
                      {shareUrl && <button type="button" className="text-xs underline" onClick={() => navigator.clipboard?.writeText(shareUrl)}>Copy link</button>}
                    </div>
                    {shareUrl && <span className="text-xs text-muted break-all">{shareUrl}</span>}
                  </div>
                  {editPreview && (
                    <div className="space-y-2">
                      <div className="text-xs text-muted">{editPreview.change_summary}</div>
                      <ArtifactRenderer artifact={editPreview.proposed_artifact} moduleType={result.module_type} mode="owner_preview" />
                    </div>
                  )}
                </div>

     <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-border pt-5">
                <Button
                  variant={result.status === 'published' ? 'secondary' : 'success'}
                  onClick={handlePublish}
                  loading={publishing}
                  disabled={result.status === 'published'}
                >
                  {result.status === 'published'
                    ? '✓ Published to students'
                    : publishing
                      ? 'Publishing…'
                      : 'Approve & publish'}
                </Button>
                <p className="text-[11px] text-muted">
                  {result.status === 'published'
                    ? 'Learners in your classes can now be assigned this module.'
                    : 'Publishing makes the module assignable from the Classroom page.'}
                </p>
              </div>
            </Card>
          )}
        </div>
      </div>
    </AppShell>
  );
}

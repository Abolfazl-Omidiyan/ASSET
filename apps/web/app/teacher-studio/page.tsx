'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';

import { api, ApiError, type ContentModule } from '@/lib/api';
import { isAuthenticated, getUser } from '@/lib/auth';
import LocaleSwitcher from '@/components/LocaleSwitcher';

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
    <div className="min-h-screen bg-slate-950 text-white flex flex-col p-8">
      <nav className="max-w-4xl mx-auto w-full flex justify-between items-center mb-8 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold text-indigo-400">ASSET | Teacher Agent Studio</h1>
          <p className="text-xs text-slate-400">
            Prompt-to-content pipeline with confidence scoring &amp; publishing
          </p>
        </div>
        <div className="flex items-center gap-3">
          <LocaleSwitcher />
          <button
            onClick={() => router.push('/dashboard')}
            className="text-sm bg-slate-900 border border-slate-800 px-4 py-2 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800 transition"
          >
            Back to Dashboard
          </button>
        </div>
      </nav>

      <main id="main-content" className="max-w-4xl mx-auto w-full space-y-6">
        <div className="bg-slate-900 border border-slate-800 p-6 rounded-2xl shadow-xl">
          <h2 className="text-lg font-bold mb-2 text-indigo-300">🪄 Prompt-to-Content Agent Workflow</h2>
          <p className="text-slate-400 text-sm mb-6">
            Write a curriculum prompt. The agent formats, scripts and structures a custom learning
            experience, then stores it as a reviewable module.
          </p>

          <form onSubmit={handleGenerate} className="space-y-4">
            <div>
              <label htmlFor="studio-prompt" className="block text-xs font-semibold text-slate-400 uppercase mb-1">
                Teacher Curriculum Prompt
              </label>
              <textarea
                id="studio-prompt"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="e.g., Create an intermediate grammar quiz focusing on the past perfect tense with real-world travel examples..."
                rows={3}
                required
                className="w-full bg-slate-950 border border-slate-800 rounded-xl p-4 text-white focus:outline-none focus:border-indigo-500 text-sm"
              />
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label htmlFor="studio-format" className="block text-xs font-semibold text-slate-400 uppercase mb-1">
                  Content Format
                </label>
                <select
                  id="studio-format"
                  value={moduleType}
                  onChange={(e) => setModuleType(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 text-white text-sm focus:outline-none focus:border-indigo-500"
                >
                  <option value="quiz">Interactive Quiz</option>
                  <option value="game">Mini-Game Challenge</option>
                  <option value="lesson">Structured Lesson</option>
                </select>
              </div>
              <div>
                <label htmlFor="studio-level" className="block text-xs font-semibold text-slate-400 uppercase mb-1">
                  Target Proficiency Level
                </label>
                <select
                  id="studio-level"
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 text-white text-sm focus:outline-none focus:border-indigo-500"
                >
                  <option value="Beginner">Beginner</option>
                  <option value="Intermediate">Intermediate</option>
                  <option value="Advanced">Advanced</option>
                </select>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              aria-busy={loading}
              className="w-full bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 py-3.5 rounded-xl font-semibold transition shadow-lg shadow-indigo-600/20 text-sm"
            >
              {loading ? 'Agent is reasoning & orchestrating content...' : 'Execute Agent Generation'}
            </button>
          </form>

          {error && (
            <div role="alert" className="mt-4 bg-red-500/10 border border-red-500/30 text-red-400 p-3 rounded-xl text-xs">
              {error}
            </div>
          )}
        </div>

        {result && (
          <div className="bg-slate-900 border border-emerald-500/30 p-6 rounded-2xl shadow-xl">
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-emerald-400 font-bold text-lg">✅ Agent Review &amp; Approval Sandbox</h3>
              <div className="flex items-center gap-2">
                <span className="text-xs bg-emerald-500/10 text-emerald-300 border border-emerald-500/30 px-3 py-1 rounded-full uppercase font-semibold">
                  {result.level}
                </span>
                <span
                  className={`text-xs px-3 py-1 rounded-full uppercase font-semibold border ${
                    result.status === 'published'
                      ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                      : 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                  }`}
                >
                  {result.status}
                </span>
              </div>
            </div>

            <h4 className="text-xl font-extrabold text-white mb-2">{result.title}</h4>
            <p className="text-slate-400 text-xs mb-2">
              AI confidence: <span className="text-emerald-300 font-bold">{confidencePct}%</span> ·{' '}
              {result.questions.length} question(s)
            </p>
            {result.summary && <p className="text-slate-300 text-sm mb-4">{result.summary}</p>}

            <div className="bg-slate-950 p-5 rounded-xl border border-slate-800 text-sm text-slate-200 mb-6 whitespace-pre-wrap leading-relaxed">
              {result.body}
            </div>

            {result.questions.length > 0 && (
              <div className="space-y-3 mb-6">
                {result.questions.map((q, i) => (
                  <div key={q.id} className="bg-slate-950/80 p-4 rounded-xl border border-indigo-500/20">
                    <p className="font-bold text-indigo-200 mb-2 text-sm">
                      Q{i + 1}. {q.question}
                    </p>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {q.options.map((opt, oi) => (
                        <span
                          key={oi}
                          className={`text-xs px-3 py-1.5 rounded-lg border ${
                            opt === q.answer
                              ? 'border-emerald-500/40 text-emerald-300 bg-emerald-500/5'
                              : 'border-slate-700 text-slate-300'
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

            <button
              onClick={handlePublish}
              disabled={publishing || result.status === 'published'}
              className="w-full bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 py-3.5 rounded-xl font-semibold transition shadow-lg shadow-emerald-600/20 text-sm"
            >
              {result.status === 'published'
                ? '✓ Published to Students'
                : publishing
                  ? 'Publishing...'
                  : 'Approve & Publish Module to Students'}
            </button>
          </div>
        )}
      </main>
    </div>
  );
}

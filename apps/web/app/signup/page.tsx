'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';

import { api, ApiError } from '@/lib/api';
import { useI18n } from '@/lib/i18n/provider';
import LocaleSwitcher from '@/components/LocaleSwitcher';

export default function SignupPage() {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState('learner');
  const [level, setLevel] = useState('Beginner');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const router = useRouter();
  const { t } = useI18n();

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (password.length < 8) {
      setError(t('signup.passwordTooShort', 'Password must be at least 8 characters.'));
      return;
    }

    setLoading(true);
    try {
      await api.signup({ name, email, password, role, level });
      router.push('/login');
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : t('signup.errorFallback', 'Unable to reach the API. Make sure the FastAPI server is running.');
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-white flex items-center justify-center p-6 selection:bg-indigo-500 selection:text-white">
      <main id="main-content" className="max-w-md w-full bg-slate-900 border border-slate-800 rounded-2xl p-8 shadow-2xl">
        <div className="flex justify-end mb-2">
          <LocaleSwitcher />
        </div>
        <h1 className="text-3xl font-extrabold mb-2 text-center text-indigo-400">
          {t('signup.title', 'Create Account')}
        </h1>
        <p className="text-slate-400 text-center mb-6 text-xs">
          {t('signup.subtitle', 'Join ASSET AI to start your personalized journey')}
        </p>

        {error && (
          <div
            role="alert"
            className="bg-red-500/10 border border-red-500/30 text-red-400 p-3 rounded-xl text-xs mb-4"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSignup} className="space-y-4 text-xs">
          <div>
            <label htmlFor="signup-name" className="block font-semibold text-slate-300 uppercase mb-1">
              {t('signup.name', 'Full Name')}
            </label>
            <input
              id="signup-name"
              name="name"
              type="text"
              autoComplete="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              placeholder="e.g. John Doe"
              className="w-full bg-slate-950 border border-slate-800 rounded-xl px-4 py-2.5 text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
          <div>
            <label htmlFor="signup-email" className="block font-semibold text-slate-300 uppercase mb-1">
              {t('signup.email', 'Email Address')}
            </label>
            <input
              id="signup-email"
              name="email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              placeholder="name@example.com"
              className="w-full bg-slate-950 border border-slate-800 rounded-xl px-4 py-2.5 text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
          <div>
            <label htmlFor="signup-password" className="block font-semibold text-slate-300 uppercase mb-1">
              {t('signup.password', 'Password')}
            </label>
            <input
              id="signup-password"
              name="password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              placeholder="At least 8 characters"
              className="w-full bg-slate-950 border border-slate-800 rounded-xl px-4 py-2.5 text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="signup-role" className="block font-semibold text-slate-300 uppercase mb-1">
                {t('signup.role', 'Role')}
              </label>
              <select
                id="signup-role"
                name="role"
                value={role}
                onChange={(e) => setRole(e.target.value)}
                className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3 py-2.5 text-white focus:outline-none focus:border-indigo-500"
              >
                <option value="learner">{t('role.learner', 'Learner')}</option>
                <option value="teacher">{t('role.teacher', 'Teacher')}</option>
              </select>
            </div>
            <div>
              <label htmlFor="signup-level" className="block font-semibold text-slate-300 uppercase mb-1">
                {t('signup.level', 'Proficiency Level')}
              </label>
              <select
                id="signup-level"
                name="level"
                value={level}
                onChange={(e) => setLevel(e.target.value)}
                className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3 py-2.5 text-white focus:outline-none focus:border-indigo-500"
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
            className="w-full bg-indigo-600 hover:bg-indigo-500 font-bold py-3 rounded-xl transition shadow-lg shadow-indigo-600/20 text-xs disabled:opacity-50"
          >
            {loading ? t('signup.submitting', 'Creating Account...') : t('signup.submit', 'Sign Up')}
          </button>
        </form>

        <p className="text-center text-xs text-slate-400 mt-6">
          {t('signup.haveAccount', 'Already have an account?')}{' '}
          <Link href="/login" className="text-indigo-400 hover:underline">
            {t('signup.loginLink', 'Log in')}
          </Link>
        </p>
      </main>
    </div>
  );
}

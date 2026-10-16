'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';

import { api, ApiError } from '@/lib/api';
import { setSession } from '@/lib/auth';
import { useI18n } from '@/lib/i18n/provider';
import LocaleSwitcher from '@/components/LocaleSwitcher';

export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const router = useRouter();
  const { t } = useI18n();

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      const { tokens, user } = await api.login(email, password);
      setSession(tokens, user);
      router.push('/dashboard');
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : t('login.errorFallback', 'Unable to reach the API. Make sure the FastAPI server is running.');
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
          {t('login.title', 'Welcome Back')}
        </h1>
        <p className="text-slate-400 text-center mb-6 text-xs">
          {t('login.subtitle', 'Log in to your ASSET AI account')}
        </p>

        {error && (
          <div
            role="alert"
            className="bg-red-500/10 border border-red-500/30 text-red-400 p-3 rounded-xl text-xs mb-4"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleLogin} className="space-y-4 text-xs">
          <div>
            <label htmlFor="login-email" className="block font-semibold text-slate-300 uppercase mb-1">
              {t('login.email', 'Email Address')}
            </label>
            <input
              id="login-email"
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
            <label htmlFor="login-password" className="block font-semibold text-slate-300 uppercase mb-1">
              {t('login.password', 'Password')}
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              placeholder="••••••••"
              className="w-full bg-slate-950 border border-slate-800 rounded-xl px-4 py-2.5 text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            aria-busy={loading}
            className="w-full bg-indigo-600 hover:bg-indigo-500 font-bold py-3 rounded-xl transition shadow-lg shadow-indigo-600/20 text-xs disabled:opacity-50"
          >
            {loading ? t('login.submitting', 'Logging In...') : t('login.submit', 'Log In')}
          </button>
        </form>

        <p className="text-center text-xs text-slate-400 mt-6">
          {t('login.noAccount', "Don't have an account?")}{' '}
          <Link href="/signup" className="text-indigo-400 hover:underline">
            {t('login.signupLink', 'Sign up')}
          </Link>
        </p>
      </main>
    </div>
  );
}

'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Lock, Mail } from 'lucide-react';

import { api, ApiError } from '@/lib/api';
import { setSession } from '@/lib/auth';
import { useI18n } from '@/lib/i18n/provider';
import AuthShell, { AuthHeading } from '@/components/auth/AuthShell';
import TextField from '@/components/auth/TextField';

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
    <AuthShell>
      <AuthHeading
        title={t('login.title', 'Welcome Back')}
        subtitle={t('login.subtitle', 'Log in to your ASSET AI account')}
      />

      {error && (
        <div
          role="alert"
          className="mb-4 rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-300"
        >
          {error}
        </div>
      )}

      <form onSubmit={handleLogin} className="space-y-4">
        <TextField
          id="login-email"
          name="email"
          label={t('login.email', 'Email Address')}
          icon={<Mail className="h-4 w-4" />}
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          placeholder="name@example.com"
        />

        <TextField
          id="login-password"
          name="password"
          label={t('login.password', 'Password')}
          icon={<Lock className="h-4 w-4" />}
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          placeholder="••••••••"
        />

        <button
          type="submit"
          disabled={loading}
          aria-busy={loading}
          className="w-full rounded-xl bg-gradient-to-r from-indigo-600 to-rose-600 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-600/25 transition hover:from-indigo-500 hover:to-rose-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-400 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? t('login.submitting', 'Logging In...') : t('login.submit', 'Log In')}
        </button>
      </form>

      <p className="mt-6 text-center text-xs text-slate-400">
        {t('login.noAccount', "Don't have an account?")}{' '}
        <Link href="/signup" className="font-semibold text-indigo-400 hover:text-indigo-300 hover:underline">
          {t('login.signupLink', 'Sign up')}
        </Link>
      </p>
    </AuthShell>
  );
}

'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Lock, Mail } from 'lucide-react';

import { api, ApiError } from '@/lib/api';
import { setSession } from '@/lib/auth';
import { useI18n } from '@/lib/i18n/provider';
import AuthShell, { AuthHeading } from '@/components/auth/AuthShell';
import { TextField } from '@/components/ui/Field';
import Alert from '@/components/ui/Alert';
import Button from '@/components/ui/Button';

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
        <Alert tone="error" className="mb-4">
          {error}
        </Alert>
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

        <Button type="submit" size="lg" loading={loading}>
          {loading ? t('login.submitting', 'Logging In...') : t('login.submit', 'Log In')}
        </Button>
      </form>

      <p className="mt-6 text-center text-xs text-muted">
        {t('login.noAccount', "Don't have an account?")}{' '}
        <Link href="/signup" className="font-semibold text-indigo-600 hover:text-indigo-500 hover:underline dark:text-indigo-400 dark:hover:text-indigo-300">
          {t('login.signupLink', 'Sign up')}
        </Link>
      </p>
    </AuthShell>
  );
}

'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import { Gauge, Lock, Mail, UserRound } from 'lucide-react';

import { api, ApiError } from '@/lib/api';
import { useI18n } from '@/lib/i18n/provider';
import AuthShell, { AuthHeading } from '@/components/auth/AuthShell';
import { SelectField, TextField } from '@/components/ui/Field';
import RolePicker, { type RoleOption } from '@/components/auth/RolePicker';
import Alert from '@/components/ui/Alert';
import Button from '@/components/ui/Button';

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

  const isLearner = role === 'learner';

  const roleOptions: RoleOption[] = [
    {
      value: 'learner',
      label: t('role.learner', 'Learner'),
      description: t('signup.roleLearnerDesc', 'I want to learn English'),
    },
    {
      value: 'teacher',
      label: t('role.teacher', 'Teacher'),
      description: t('signup.roleTeacherDesc', 'I want to teach and create lessons'),
    },
  ];

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (password.length < 8) {
      setError(t('signup.passwordTooShort', 'Password must be at least 8 characters.'));
      return;
    }

    setLoading(true);
    try {
      // Proficiency is a learner attribute: teachers never send it, so the
      // server keeps its default rather than storing a value that means nothing.
      await api.signup({
        name,
        email,
        password,
        role,
        ...(isLearner ? { level } : {}),
      });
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
    <AuthShell>
      <AuthHeading
        title={t('signup.title', 'Create Account')}
        subtitle={t('signup.subtitle', 'Join ASSET AI to start your personalized journey')}
      />

      {error && (
        <Alert tone="error" className="mb-4">
          {error}
        </Alert>
      )}

      <form onSubmit={handleSignup} className="space-y-4">
        <TextField
          id="signup-name"
          name="name"
          label={t('signup.name', 'Full Name')}
          icon={<UserRound className="h-4 w-4" />}
          type="text"
          autoComplete="name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          placeholder="e.g. John Doe"
        />

        <TextField
          id="signup-email"
          name="email"
          label={t('signup.email', 'Email Address')}
          icon={<Mail className="h-4 w-4" />}
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          placeholder="name@example.com"
        />

        <TextField
          id="signup-password"
          name="password"
          label={t('signup.password', 'Password')}
          icon={<Lock className="h-4 w-4" />}
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          minLength={8}
          placeholder="At least 8 characters"
        />

        <RolePicker
          label={t('signup.role', 'Role')}
          value={role}
          options={roleOptions}
          onChange={setRole}
        />

        {/* Proficiency level applies to learners only — hidden (and un-sent) for teachers. */}
        <AnimatePresence initial={false}>
          {isLearner && (
            <motion.div
              key="level"
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              transition={{ duration: 0.25, ease: 'easeOut' }}
              className="overflow-hidden"
            >
              <div className="pt-1">
                <SelectField
                  id="signup-level"
                  name="level"
                  label={t('signup.level', 'Proficiency Level')}
                  icon={<Gauge className="h-4 w-4" />}
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                  hint={t('signup.levelHint', 'You can change this any time from your profile.')}
                >
                  <option value="Beginner">Beginner</option>
                  <option value="Intermediate">Intermediate</option>
                  <option value="Advanced">Advanced</option>
                </SelectField>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        <Button type="submit" size="lg" loading={loading}>
          {loading ? t('signup.submitting', 'Creating Account...') : t('signup.submit', 'Sign Up')}
        </Button>
      </form>

      <p className="mt-6 text-center text-xs text-muted">
        {t('signup.haveAccount', 'Already have an account?')}{' '}
        <Link href="/login" className="font-semibold text-indigo-600 hover:text-indigo-500 hover:underline dark:text-indigo-400 dark:hover:text-indigo-300">
          {t('signup.loginLink', 'Log in')}
        </Link>
      </p>
    </AuthShell>
  );
}

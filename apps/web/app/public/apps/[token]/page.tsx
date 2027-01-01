'use client';

/**
 * Public learner runtime for a published Studio application (T2-C).
 *
 * The game runs in the same sandboxed iframe as the teacher preview
 * (scripts only, opaque origin, CSP `connect-src 'none'` on served docs).
 * Graded submission goes through the shared trusted-parent bridge
 * (`useAppAttemptBridge`): this page mints the scoped attempt capability
 * with the *learner's own* session and submits answers — never scores —
 * to the existing graded endpoint. Unauthenticated visitors can play
 * practice pairs locally but cannot submit verified attempts.
 */
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';

import { api, type StudioAppPublicInfo } from '@/lib/api';
import { isAuthenticated } from '@/lib/auth';
import { useAppAttemptBridge } from '@/components/studio/appAttemptBridge';

export default function PublicAppPage() {
  const params = useParams();
  const token = String(params?.token ?? '');
  const [info, setInfo] = useState<StudioAppPublicInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [signedIn, setSignedIn] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  useEffect(() => {
    if (!token) return;
    let active = true;
    api.studio
      .publicAppInfo(token)
      .then((d) => {
        if (active) {
          setSignedIn(isAuthenticated());
          setInfo(d);
        }
      })
      .catch(() => {
        if (active) setError('Application not found or unavailable.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  useAppAttemptBridge({
    iframeRef,
    enabled: Boolean(info),
    projectId: info?.project_id ?? null,
    shareToken: token || null,
    published: Boolean(info),
  });

  if (loading) return <div className="p-6 text-xs text-muted">Loading…</div>;
  if (error || !info) {
    return (
      <div className="mx-auto max-w-2xl p-6" role="alert">
        <p className="text-sm font-bold text-danger">{error || 'Application not found.'}</p>
        <p className="mt-2 text-xs text-muted">
          This link may be invalid, or the application may no longer be published.
        </p>
      </div>
    );
  }

  return (
    <main className="mx-auto max-w-4xl space-y-4 p-6">
      <h1 className="text-xl font-bold">{info.title}</h1>
      <p className="text-xs text-muted">
        Published version v{info.published_version_number} · Scores are calculated and
        verified by the server after you submit.
      </p>
      {!signedIn && (
        <p className="rounded-xl border border-border bg-surface-2 p-3 text-xs" role="status">
          You are browsing as a guest. Practice freely —{' '}
          <Link
            href={`/login?next=/public/apps/${encodeURIComponent(token)}`}
            className="font-bold text-brand underline"
          >
            sign in
          </Link>{' '}
          to submit answers and save your verified result.
        </p>
      )}
      <iframe
        ref={iframeRef}
        name="game-preview"
        title="Generated application preview"
        src={`/api/v1/studio/public/apps/${encodeURIComponent(token)}`}
        sandbox="allow-scripts"
        allow="camera 'none'; microphone 'none'; geolocation 'none'; payment 'none'; usb 'none'; serial 'none'; bluetooth 'none'; display-capture 'none'"
        referrerPolicy="no-referrer"
        className="h-[640px] w-full rounded-xl border border-border bg-white"
      />
    </main>
  );
}

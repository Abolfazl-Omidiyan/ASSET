'use client';
import { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { api, type PublicActivityResponse } from '@/lib/api';
import { ArtifactRenderer } from '@/components/studio/ArtifactRenderer';

export default function PublicActivityPage() {
  const params = useParams();
  const token = String(params?.token ?? '');
  const [data, setData] = useState<PublicActivityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    api.content.publicActivity(token).then(setData).catch(() => setError('Activity not found or unavailable.')).finally(() => setLoading(false));
  }, [token]);

  if (loading) return <div className="p-6 text-xs text-muted">Loading…</div>;
  if (error || !data) return <div className="p-6 text-xs text-muted">{error || 'Activity not found.'}</div>;

  return (
    <div className="mx-auto max-w-3xl p-6 space-y-4">
      <h1 className="text-lg font-bold">{data.title}</h1>
      <div className="text-xs text-muted">{data.level} · {data.module_type}</div>
      {data.body && <div className="text-xs whitespace-pre-wrap">{data.body}</div>}
      {data.artifact && <ArtifactRenderer artifact={data.artifact} moduleType={data.module_type} />}
    </div>
  );
}
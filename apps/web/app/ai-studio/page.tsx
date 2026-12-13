"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import AppShell from "@/components/layout/AppShell";
import { StudioProjectPicker } from "@/components/studio/StudioProjectPicker";
import { api, ApiError, type StudioProject } from "@/lib/api";
import { getUser, isAuthenticated } from "@/lib/auth";

export default function AIStudioPage() {
  const router = useRouter();
  const [projects, setProjects] = useState<StudioProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace("/login");
      return;
    }
    const user = getUser();
    if (user && !["teacher", "admin"].includes(String(user.role))) {
      router.replace("/dashboard");
      return;
    }
    let active = true;
    api.studio
      .projects()
      .then((rows) => {
        if (active) setProjects(rows);
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof ApiError ? err.message : "Could not load projects.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [router]);

  return (
    <AppShell active="studio">
      <StudioProjectPicker
        projects={projects}
        loading={loading}
        error={error}
        onCreate={async (title) => {
          const created = await api.studio.createProject({ title });
          setProjects((prev) => [created, ...prev]);
          router.push(`/ai-studio/${created.id}`);
        }}
        onOpen={(project) => router.push(`/ai-studio/${project.id}`)}
      />
    </AppShell>
  );
}

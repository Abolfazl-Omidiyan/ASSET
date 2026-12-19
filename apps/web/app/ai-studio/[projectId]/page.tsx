"use client";

import { useEffect } from "react";
import { useParams, useRouter } from "next/navigation";

import AppShell from "@/components/layout/AppShell";
import { StudioProjectLoader } from "@/components/studio/StudioProjectLoader";
import { getUser, isAuthenticated } from "@/lib/auth";

export default function AIStudioProjectPage() {
  const params = useParams();
  const router = useRouter();
  const projectId = Number(params?.projectId);

  useEffect(() => {
    if (!isAuthenticated()) {
      router.replace("/login");
      return;
    }
    const user = getUser();
    if (user && !["teacher", "admin"].includes(String(user.role))) {
      router.replace("/dashboard");
    }
  }, [router]);

  return (
    <AppShell active="studio">
      {Number.isInteger(projectId) && projectId > 0 ? (
        <StudioProjectLoader
          projectId={projectId}
          onBack={() => router.push("/ai-studio")}
          onOpenProject={(project) => router.push(`/ai-studio/${project.id}`)}
        />
      ) : (
        <main className="mx-auto max-w-5xl p-6">
          <div
            className="rounded-xl border border-danger-soft bg-danger-soft p-4 text-xs text-danger"
            role="alert"
          >
            Invalid project ID.
          </div>
        </main>
      )}
    </AppShell>
  );
}

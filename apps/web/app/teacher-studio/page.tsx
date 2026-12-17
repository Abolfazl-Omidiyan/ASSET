import { redirect } from "next/navigation";

/**
 * Legacy Agent Studio route.
 *
 * The canonical application-building interface is the conversational AI
 * Studio at `/ai-studio` (project picker) and `/ai-studio/[projectId]`
 * (workspace with agent chat, interactive preview, version history and
 * publishing). This compatibility route only forwards old links.
 */
export default function TeacherStudioPage() {
  redirect("/ai-studio");
}

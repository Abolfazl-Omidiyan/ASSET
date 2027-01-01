import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import { clearSession, setSession } from "@/lib/auth";
import PublicAppPage from "../../../app/public/apps/[token]/page";

vi.mock("next/navigation", () => ({
  useParams: () => ({ token: "tok123" }),
}));

const INFO = {
  project_id: 9,
  title: "Travel Game",
  published_version_id: 4,
  published_version_number: 2,
};

describe("public learner runtime (T2-C)", () => {
  beforeEach(() => {
    clearSession();
    vi.spyOn(api.studio, "publicAppInfo").mockResolvedValue(INFO);
  });

  it("unauthenticated learner sees sign-in prompt and playable sandboxed iframe", async () => {
    render(<PublicAppPage />);
    expect(await screen.findByText(/sign in/i)).toBeInTheDocument();
    const frame = screen.getByTitle("Generated application preview");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    expect(frame.getAttribute("sandbox") ?? "").not.toContain("allow-same-origin");
    expect(frame.getAttribute("allow") ?? "").toContain("camera 'none'");
    expect(frame.getAttribute("allow") ?? "").toContain("microphone 'none'");
    expect(frame).toHaveAttribute("src", "/api/v1/studio/public/apps/tok123");
  });

  it("authenticated learner does not see the sign-in prompt", async () => {
    setSession(
      { access_token: "a", refresh_token: "r", token_type: "bearer", expires_in: 900 },
      { id: 5, name: "Learner", email: "l@example.com", role: "learner" } as never,
    );
    render(<PublicAppPage />);
    await waitFor(() =>
      expect(screen.getByTitle("Generated application preview")).toBeInTheDocument(),
    );
    expect(screen.queryByText(/sign in/i)).not.toBeInTheDocument();
  });

  it("invalid link shows fail-closed unavailable state", async () => {
    vi.spyOn(api.studio, "publicAppInfo").mockRejectedValue(new Error("404"));
    render(<PublicAppPage />);
    expect(
      await screen.findByText(/Application not found or unavailable/),
    ).toBeInTheDocument();
    expect(screen.queryByTitle("Generated application preview")).not.toBeInTheDocument();
  });
});

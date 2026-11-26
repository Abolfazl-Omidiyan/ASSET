import type { NextConfig } from "next";

// Extra hostnames the dev server should accept requests from (e.g. a tunnel used
// to share the app). Comma-separated, hostnames only — no scheme, no port, e.g.
// DEV_ALLOWED_ORIGINS=my-app.ngrok-free.app
const extraDevOrigins = (process.env.DEV_ALLOWED_ORIGINS ?? "")
  .split(",")
  .map((origin) => origin.trim())
  .filter(Boolean);

const nextConfig: NextConfig = {
  // Emit a self-contained server bundle for a minimal production Docker image.
  output: "standalone",
  // Next.js blocks cross-origin requests to dev assets unless the request's
  // Origin hostname is listed here. `*` matches exactly one hostname label, so
  // these cover the free static domains ngrok hands out (`*.ngrok-free.app` and
  // the newer `*.ngrok-free.dev`).
  allowedDevOrigins: [
    "*.trycloudflare.com",
    "*.ngrok-free.app",
    "*.ngrok-free.dev",
    ...extraDevOrigins,
    "localhost",
    "127.0.0.1",
  ],
  async redirects() {
    // Send legacy Render hostname to the custom domain in production.
    if (process.env.NODE_ENV !== "production") return [];
    return [
      {
        source: "/:path*",
        has: [{ type: "host", value: "asset-wuss.onrender.com" }],
        destination: "https://assetaihub.ir/:path*",
        permanent: true,
      },
    ];
  },
  async rewrites() {
    // Single proxy for all API traffic. In dev this forwards to the local
    // FastAPI server; override API_BASE_URL when deploying.
    const apiBase = process.env.API_BASE_URL || "http://127.0.0.1:8000";
    return [
      {
        source: "/api/:path*",
        destination: `${apiBase}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
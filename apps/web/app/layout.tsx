import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

import { I18nProvider } from "@/lib/i18n/provider";
import { THEME_INIT_SCRIPT, ThemeProvider } from "@/lib/theme/provider";

const inter = Inter({ subsets: ["latin"] });

export const metadata: Metadata = {
  title: "ASSET AI — Autonomous Pedagogical Agent",
  description: "AI-powered intelligent learning system for English acquisition.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    // `dark` is the server default; THEME_INIT_SCRIPT repaints from the cookie
    // before the body renders, so opting into light never flashes.
    <html lang="en" className="h-full dark" suppressHydrationWarning>
      <body
        className={`${inter.className} min-h-full flex flex-col bg-background text-foreground antialiased`}
        suppressHydrationWarning
      >
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
        <ThemeProvider>
          <I18nProvider>
            <a href="#main-content" className="skip-link">
              Skip to content
            </a>
            {children}
          </I18nProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}

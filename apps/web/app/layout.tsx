import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

import { I18nProvider } from "@/lib/i18n/provider";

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
    <html lang="en" className="h-full">
      <body className={`${inter.className} min-h-full flex flex-col bg-[#030712] text-slate-100 antialiased`} suppressHydrationWarning>
        <I18nProvider>
          <a href="#main-content" className="skip-link">
            Skip to content
          </a>
          {children}
        </I18nProvider>
      </body>
    </html>
  );
}

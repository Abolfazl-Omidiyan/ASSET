import Link from 'next/link';

export default function TermsPage() {
  return (
    <div className="min-h-screen bg-[#07091e] text-slate-100 p-8 flex flex-col justify-between">
      <div id="main-content" className="max-w-3xl mx-auto w-full py-12">
        <Link href="/" className="text-xs font-mono text-rose-400 hover:underline mb-6 inline-block">← Back to Home</Link>
        <h1 className="text-4xl font-extrabold tracking-tight mb-6">Terms of Service</h1>
        <div className="space-y-4 text-slate-300 text-sm leading-relaxed">
          <p>
            By accessing or using ASSET AI, you agree to be bound by these Terms of Service. Our platform provides AI-driven language acquisition tools, multiplayer educational environments, and community features.
          </p>
          <p>
            Users are expected to maintain a respectful, supportive environment within our global community channels. Misuse of the AI generation tools or violation of community standards may result in account suspension.
          </p>
        </div>
      </div>
      <footer className="text-center text-xs text-slate-500 py-6 border-t border-indigo-950/50">
        © 2026 ASSET AI Research & Educational Systems.
      </footer>
    </div>
  );
}
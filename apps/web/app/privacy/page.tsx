import Link from 'next/link';

export default function PrivacyPage() {
  return (
    <div className="min-h-screen bg-[#07091e] text-slate-100 p-8 flex flex-col justify-between">
      <div id="main-content" className="max-w-3xl mx-auto w-full py-12">
        <Link href="/" className="text-xs font-mono text-rose-400 hover:underline mb-6 inline-block">← Back to Home</Link>
        <h1 className="text-4xl font-extrabold tracking-tight mb-6">Privacy Policy</h1>
        <div className="space-y-4 text-slate-300 text-sm leading-relaxed">
          <p>
            At ASSET AI, your privacy is our highest priority. We encrypt all multi-turn conversation logs, user progress tracking metrics, and custom profile parameters securely using industry-standard relational database protocols.
          </p>
          <p>
            We do not sell, trade, or share your personal data with third-party advertisers. Your information is used strictly to power your personalized AI agent learning loops and global community connections.
          </p>
        </div>
      </div>
      <footer className="text-center text-xs text-slate-500 py-6 border-t border-indigo-950/50">
        © 2026 ASSET AI Research & Educational Systems.
      </footer>
    </div>
  );
}
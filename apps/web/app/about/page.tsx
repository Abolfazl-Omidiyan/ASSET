import Link from 'next/link';

export default function AboutPage() {
  return (
    <div className="min-h-screen bg-[#07091e] text-slate-100 p-8 flex flex-col justify-between">
      <div id="main-content" className="max-w-3xl mx-auto w-full py-12">
        <Link href="/" className="text-xs font-mono text-rose-400 hover:underline mb-6 inline-block">← Back to Home</Link>
        <h1 className="text-4xl font-extrabold tracking-tight mb-6">About ASSET AI</h1>
        <div className="space-y-4 text-slate-300 text-sm leading-relaxed">
          <p>
            ASSET AI is an autonomous pedagogical agent platform designed to transform how individuals acquire professional English fluency. By blending advanced LLM agent orchestration with cognitive learning loops, we replace tedious memorization with immersive, gamified exploration and personalized AI tutoring.
          </p>
          <p>
            Our mission is to break down geographical and social barriers through education, empowering learners globally to connect, collaborate, and master language naturally.
          </p>
        </div>
      </div>
      <footer className="text-center text-xs text-slate-500 py-6 border-t border-indigo-950/50">
        © 2026 ASSET AI Research & Educational Systems.
      </footer>
    </div>
  );
}
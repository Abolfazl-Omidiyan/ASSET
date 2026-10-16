'use client';

import React from 'react';
import Link from 'next/link';
import { motion, useScroll, useTransform, type Variants } from 'framer-motion';
import { 
  Workflow, 
  BookOpen, 
  BarChart3, 
  ShieldCheck, 
  Cpu, 
  ArrowRight, 
  Sparkles, 
  GraduationCap, 
  Users 
} from 'lucide-react';

export default function Home() {
  // Smoothly binds to window scroll (0 at top, 1 at bottom)
  const { scrollYProgress } = useScroll();

  const backgroundDynamic = useTransform(
    scrollYProgress,
    [0, 0.5, 1],
    ['#030712', '#1e1b4b', '#2e1065']
  );

  const nodeY1 = useTransform(scrollYProgress, [0, 1], [0, -150]);
  const nodeY2 = useTransform(scrollYProgress, [0, 1], [0, 200]);

  const staggerContainer: Variants = {
    hidden: { opacity: 0 },
    show: {
      opacity: 1,
      transition: { staggerChildren: 0.15 }
    }
  };

  const fadeInUp: Variants = {
    hidden: { opacity: 0, y: 25 },
    show: { 
      opacity: 1, 
      y: 0, 
      transition: { duration: 0.5, ease: 'easeOut' as const } 
    }
  };

  return (
    <motion.div 
      style={{ background: backgroundDynamic }}
      className="min-h-screen text-slate-100 flex flex-col justify-between selection:bg-rose-500 selection:text-white relative overflow-hidden font-sans"
    >
      {/* Background Parallax Glow Elements */}
      <motion.div 
        style={{ y: nodeY1 }} 
        className="absolute top-10 left-10 w-96 h-96 bg-indigo-600/15 rounded-full blur-[140px] pointer-events-none -z-10" 
      />
      <motion.div 
        style={{ y: nodeY2 }} 
        className="absolute top-1/2 right-10 w-[450px] h-[450px] bg-rose-600/10 rounded-full blur-[140px] pointer-events-none -z-10" 
      />

      {/* 1. Navigation Bar */}
      <header className="sticky top-0 z-50 backdrop-blur-xl bg-slate-950/70 border-b border-white/10 px-6 lg:px-12 py-4 flex justify-between items-center max-w-7xl mx-auto w-full">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-rose-500 flex items-center justify-center font-black text-white shadow-lg shadow-indigo-500/25 ring-1 ring-white/20">
            A
          </div>
          <span className="text-sm font-extrabold tracking-wider text-white">
            ASSET <span className="text-rose-400 font-normal">AI</span>
          </span>
        </div>

        <nav className="hidden md:flex items-center gap-8 text-xs font-semibold text-slate-300">
          <a href="#for-teachers" className="hover:text-rose-400 transition">For Teachers</a>
          <a href="#for-students" className="hover:text-rose-400 transition">For Students</a>
          <a href="#features" className="hover:text-rose-400 transition">Features</a>
          <a href="#research" className="hover:text-rose-400 transition">Research</a>
        </nav>

        <div className="flex items-center gap-4">
          <Link href="/login" className="text-xs font-semibold text-slate-300 hover:text-white transition">
            Sign In
          </Link>
          <Link 
            href="/signup" 
            className="px-4 py-2.5 text-xs font-bold bg-gradient-to-r from-rose-500 to-indigo-600 hover:from-rose-600 hover:to-indigo-500 text-white rounded-xl shadow-lg shadow-rose-500/25 transition transform hover:-translate-y-0.5"
          >
            Request Access
          </Link>
        </div>
      </header>

      {/* 2. Hero Section */}
      <main id="main-content" className="px-6 pt-16 pb-24 max-w-5xl mx-auto w-full flex flex-col items-center text-center z-10">
        
        <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full bg-white/[0.04] ring-1 ring-white/10 text-xs font-mono tracking-wide mb-6 text-indigo-300">
          <Sparkles className="w-3.5 h-3.5 text-rose-400 animate-pulse" />
          <span>AI-Agent-Powered English Language Learning Platform</span>
        </div>

        <h1 className="text-4xl sm:text-6xl lg:text-7xl font-extrabold tracking-tight leading-[1.08] max-w-4xl mb-6 bg-gradient-to-b from-white via-slate-100 to-slate-400 bg-clip-text text-transparent">
          Transform English Education with Autonomous AI Agents.
        </h1>

        <p className="text-sm sm:text-base text-slate-300 max-w-2xl mx-auto leading-relaxed mb-10 font-normal">
          ASSET empowers teachers to instantly generate customized lessons, games, and exams, while providing students with a fully adaptive, engaging learning experience.
        </p>

        <div className="flex flex-col sm:flex-row justify-center gap-4 w-full max-w-md mb-16">
          <Link 
            href="/signup" 
            className="px-7 py-4 text-xs font-bold bg-gradient-to-r from-rose-500 to-indigo-600 rounded-xl hover:from-rose-600 hover:to-indigo-500 shadow-xl shadow-rose-500/25 transition transform hover:-translate-y-0.5 flex items-center justify-center gap-2 text-white ring-1 ring-rose-400/30"
          >
            <span>Start Generating (Teachers)</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
          <Link 
            href="/signup" 
            className="px-7 py-4 text-xs font-semibold bg-white/[0.04] hover:bg-white/[0.08] text-slate-200 rounded-xl transition ring-1 ring-white/15 backdrop-blur-sm text-center"
          >
            Start Learning (Students)
          </Link>
        </div>

        {/* Hero Interactive UI Preview Card */}
        <div className="w-full max-w-4xl bg-slate-900/60 border border-white/10 rounded-3xl p-6 sm:p-8 shadow-2xl backdrop-blur-xl relative overflow-hidden mb-20">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 text-left">
            <div className="bg-slate-950/70 border border-white/10 p-5 rounded-2xl">
              <div className="flex items-center gap-3 mb-3 text-indigo-400">
                <GraduationCap className="w-5 h-5" />
                <span className="text-xs font-bold uppercase tracking-wider text-white">Teacher Mode</span>
              </div>
              <p className="text-xs text-slate-300 font-mono mb-2">Prompt: &quot;Intermediate past tense exam&quot;</p>
              <div className="bg-indigo-950/40 border border-indigo-500/20 p-3 rounded-xl text-[11px] text-indigo-200 font-mono">
                ✓ Generated 15 questions + interactive fill-in tasks. Published to class feed.
              </div>
            </div>

            <div className="bg-slate-950/70 border border-white/10 p-5 rounded-2xl">
              <div className="flex items-center gap-3 mb-3 text-rose-400">
                <Users className="w-5 h-5" />
                <span className="text-xs font-bold uppercase tracking-wider text-white">Student Mode</span>
              </div>
              <p className="text-xs text-slate-300 font-mono mb-2">Activity: Past Tense Mastery Quest</p>
              <div className="bg-rose-950/40 border border-rose-500/20 p-3 rounded-xl text-[11px] text-rose-200 font-mono">
                🎯 Correct! Agent adapted next difficulty level to Advanced.
              </div>
            </div>
          </div>
        </div>

        {/* 3. The ASSET Pipeline */}
        <section id="for-teachers" className="w-full text-left mb-24">
          <div className="text-center max-w-3xl mx-auto mb-12">
            <h2 className="text-xs font-bold uppercase tracking-widest text-rose-400 mb-2">Workflow Architecture</h2>
            <h3 className="text-2xl sm:text-4xl font-extrabold tracking-tight">The ASSET Pipeline</h3>
            <p className="text-slate-300 text-xs sm:text-sm mt-2">From educator intent to student mastery in three frictionless steps.</p>
          </div>

          <motion.div 
            variants={staggerContainer}
            initial="hidden"
            whileInView="show"
            viewport={{ once: true }}
            className="grid grid-cols-1 md:grid-cols-3 gap-6"
          >
            <motion.div variants={fadeInUp} className="bg-slate-900/50 border border-white/10 p-8 rounded-3xl backdrop-blur-md shadow-xl">
              <div className="w-12 h-12 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400 font-bold mb-6">01</div>
              <h4 className="text-lg font-bold text-white mb-2">Teacher Prompts</h4>
              <p className="text-slate-300 text-xs sm:text-sm leading-relaxed">Educators define their goals, curriculum focus, and proficiency levels using natural language instructions.</p>
            </motion.div>

            <motion.div variants={fadeInUp} className="bg-slate-900/50 border border-white/10 p-8 rounded-3xl backdrop-blur-md shadow-xl">
              <div className="w-12 h-12 rounded-2xl bg-purple-500/10 border border-purple-500/20 flex items-center justify-center text-purple-400 font-bold mb-6">02</div>
              <h4 className="text-lg font-bold text-white mb-2">AI Generates</h4>
              <p className="text-slate-300 text-xs sm:text-sm leading-relaxed">Our autonomous agents create structured, high-quality content including exams, interactive tasks, and stories.</p>
            </motion.div>

            <motion.div variants={fadeInUp} className="bg-slate-900/50 border border-white/10 p-8 rounded-3xl backdrop-blur-md shadow-xl">
              <div className="w-12 h-12 rounded-2xl bg-rose-500/10 border border-rose-500/20 flex items-center justify-center text-rose-400 font-bold mb-6">03</div>
              <h4 className="text-lg font-bold text-white mb-2">Students Engage</h4>
              <p className="text-slate-300 text-xs sm:text-sm leading-relaxed">Learners access personalized content, complete gamified tasks, and receive instant, context-aware feedback.</p>
            </motion.div>
          </motion.div>
        </section>

        {/* 4. Core Features Grid */}
        <section id="features" className="w-full text-left mb-24">
          <div className="text-center max-w-3xl mx-auto mb-12">
            <h2 className="text-xs font-bold uppercase tracking-widest text-indigo-400 mb-2">Capabilities</h2>
            <h3 className="text-2xl sm:text-4xl font-extrabold tracking-tight">Core Features Grid</h3>
          </div>

          <motion.div 
            variants={staggerContainer}
            initial="hidden"
            whileInView="show"
            viewport={{ once: true }}
            className="grid grid-cols-1 md:grid-cols-2 gap-6"
          >
            <motion.div variants={fadeInUp} className="bg-slate-900/40 border border-white/10 p-8 rounded-3xl backdrop-blur-md flex items-start gap-5 shadow-xl">
              <div className="w-12 h-12 rounded-2xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400 shrink-0">
                <Workflow className="w-6 h-6" />
              </div>
              <div>
                <h4 className="text-base font-bold text-white mb-2">Agent-Generated Content Pipeline</h4>
                <p className="text-slate-300 text-xs sm:text-sm leading-relaxed">Turn a simple prompt into a full curriculum module in seconds, complete with review gates and publishing controls.</p>
              </div>
            </motion.div>

            <motion.div variants={fadeInUp} className="bg-slate-900/40 border border-white/10 p-8 rounded-3xl backdrop-blur-md flex items-start gap-5 shadow-xl">
              <div className="w-12 h-12 rounded-2xl bg-purple-500/15 border border-purple-500/30 flex items-center justify-center text-purple-400 shrink-0">
                <BookOpen className="w-6 h-6" />
              </div>
              <div>
                <h4 className="text-base font-bold text-white mb-2">Adaptive Learning Arena</h4>
                <p className="text-slate-300 text-xs sm:text-sm leading-relaxed">Fill-in-the-blanks, drag-and-drop, and interactive tasks that dynamically adapt to student proficiency.</p>
              </div>
            </motion.div>

            <motion.div variants={fadeInUp} className="bg-slate-900/40 border border-white/10 p-8 rounded-3xl backdrop-blur-md flex items-start gap-5 shadow-xl">
              <div className="w-12 h-12 rounded-2xl bg-rose-500/15 border border-rose-500/30 flex items-center justify-center text-rose-400 shrink-0">
                <BarChart3 className="w-6 h-6" />
              </div>
              <div>
                <h4 className="text-base font-bold text-white mb-2">Deep Progress Analytics</h4>
                <p className="text-slate-300 text-xs sm:text-sm leading-relaxed">Identify student strengths and weaknesses with real-time data visualization and automated dashboards.</p>
              </div>
            </motion.div>

            <motion.div variants={fadeInUp} className="bg-slate-900/40 border border-white/10 p-8 rounded-3xl backdrop-blur-md flex items-start gap-5 shadow-xl">
              <div className="w-12 h-12 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
                <ShieldCheck className="w-6 h-6" />
              </div>
              <div>
                <h4 className="text-base font-bold text-white mb-2">Secure & Scalable</h4>
                <p className="text-slate-300 text-xs sm:text-sm leading-relaxed">Built on robust architecture with separate environments for personal testing and business enterprise scaling.</p>
              </div>
            </motion.div>
          </motion.div>
        </section>

        {/* 5. Research & Impact Section */}
        <section id="research" className="w-full mb-20">
          <div className="bg-gradient-to-r from-indigo-950/60 via-purple-950/50 to-slate-900 border border-indigo-500/30 p-10 sm:p-12 rounded-3xl shadow-2xl backdrop-blur-xl relative overflow-hidden text-center">
            <div className="w-12 h-12 rounded-2xl bg-indigo-500/20 border border-indigo-500/40 flex items-center justify-center text-indigo-300 mx-auto mb-6">
              <Cpu className="w-6 h-6" />
            </div>
            <h3 className="text-2xl sm:text-3xl font-extrabold tracking-tight mb-4 text-white">Backed by Academic Research.</h3>
            <p className="text-slate-300 text-sm sm:text-base leading-relaxed max-w-2xl mx-auto font-normal">
              ASSET isn&apos;t just software; it&apos;s a research-driven initiative exploring how agentic AI enhances teacher AI competency, reshapes professional identity, and fosters entrepreneurial practices in digital education.
            </p>
          </div>
        </section>

        {/* 6. Final Call-to-Action */}
        <div className="w-full bg-gradient-to-r from-rose-950/60 via-indigo-950/60 to-purple-950/60 border border-rose-500/30 p-12 rounded-3xl shadow-2xl backdrop-blur-xl text-center">
          <h3 className="text-3xl sm:text-4xl font-extrabold tracking-tight mb-4 text-white">Ready to revolutionize your English classroom?</h3>
          <p className="text-slate-300 text-sm max-w-xl mx-auto mb-8 font-normal">
            Join innovative educators and students experiencing the future of agent-driven language learning.
          </p>
          <Link 
            href="/signup" 
            className="inline-flex items-center gap-2 px-8 py-4 text-sm font-bold bg-white text-slate-950 rounded-2xl hover:bg-slate-200 shadow-xl transition transform hover:-translate-y-0.5"
          >
            <span>Request Access Now</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>

      </main>

      {/* Footer */}
      <footer className="px-8 py-8 text-center text-xs text-slate-400 border-t border-white/10 flex flex-col sm:flex-row justify-between items-center max-w-7xl mx-auto w-full gap-4 z-10 bg-slate-950/90 backdrop-blur-md">
        <div className="flex items-center gap-2">
          <span className="font-bold text-white">ASSET AI</span>
          <span>© 2026 All rights reserved.</span>
        </div>
        <div className="flex gap-6 text-slate-400 font-medium">
          <a href="#for-teachers" className="hover:text-rose-400 transition">For Teachers</a>
          <a href="#for-students" className="hover:text-rose-400 transition">For Students</a>
          <a href="#research" className="hover:text-rose-400 transition">Research</a>
          <Link href="/login" className="hover:text-rose-400 transition">Sign In</Link>
        </div>
      </footer>
    </motion.div>
  );
}
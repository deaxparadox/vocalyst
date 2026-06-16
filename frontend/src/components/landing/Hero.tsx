import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import HeroDemo from "./HeroDemo";
import { serif } from "./primitives/theme";

const ease = [0.21, 0.47, 0.32, 0.98] as const;

export default function Hero() {
  return (
    <section
      id="top"
      className="relative z-10 px-4 sm:px-6 lg:px-8 pt-16 sm:pt-20 lg:pt-24 pb-16 sm:pb-20"
    >
      <div className="mx-auto max-w-[1180px] grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] gap-12 lg:gap-10 items-center">
        {/* Copy */}
        <div className="text-center lg:text-left">
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease }}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full border border-blue-500/20 bg-blue-500/[0.06] mb-7"
          >
            <span className="w-[5px] h-[5px] rounded-full bg-blue-400 animate-pulse" />
            <span className="text-[11px] sm:text-[12px] text-blue-300/90 font-medium tracking-wide">
              Voice AI for outbound sales
            </span>
          </motion.div>

          <motion.h1
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease, delay: 0.05 }}
            className="text-[38px] sm:text-[52px] lg:text-[60px] leading-[1.04] font-bold text-white tracking-tight"
            style={serif}
          >
            AI voice agents that{" "}
            <span
              style={{
                background: "linear-gradient(135deg, #60a5fa 0%, #a78bfa 100%)",
                WebkitBackgroundClip: "text",
                WebkitTextFillColor: "transparent",
                backgroundClip: "text",
              }}
            >
              book qualified meetings
            </span>
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease, delay: 0.12 }}
            className="mt-5 text-[15px] sm:text-[17px] text-white/45 leading-relaxed max-w-[520px] mx-auto lg:mx-0"
          >
            Launch AI-powered voice agents that engage prospects, qualify leads,
            handle objections, and book meetings directly into your team's
            calendar — at scale, around the clock.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease, delay: 0.18 }}
            className="flex flex-col sm:flex-row items-stretch sm:items-center justify-center lg:justify-start gap-3 mt-8"
          >
            <Link
              to="/signup"
              className="px-7 py-3.5 rounded-xl text-[14px] font-semibold text-white bg-blue-600 hover:bg-blue-500 transition-all hover:scale-[1.02] active:scale-[0.99] text-center"
              style={{ boxShadow: "0 10px 36px -8px rgba(37,99,235,0.6)" }}
            >
              Start your first campaign →
            </Link>
            <a
              href="https://tellaigent.ai"
              target="_blank"
              rel="noopener noreferrer"
              className="px-7 py-3.5 rounded-xl text-[14px] font-medium text-white/65 border border-white/[0.12] hover:border-white/25 hover:text-white hover:bg-white/[0.03] transition-all text-center"
            >
              Book a demo ↗
            </a>
          </motion.div>

          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.6, delay: 0.3 }}
            className="flex flex-wrap items-center justify-center lg:justify-start gap-x-5 gap-y-2 mt-8 text-[12px] text-white/35"
          >
            <span className="inline-flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              No credit card required
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
              SOC 2 ready
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-violet-400" />
              CRM native
            </span>
          </motion.div>
        </div>

        {/* Live demo */}
        <motion.div
          initial={{ opacity: 0, y: 30, scale: 0.97 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ duration: 0.8, ease, delay: 0.2 }}
        >
          <HeroDemo />
        </motion.div>
      </div>
    </section>
  );
}

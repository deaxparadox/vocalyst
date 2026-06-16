import type { ReactNode } from "react";
import { motion } from "framer-motion";
import {
  Brain,
  CalendarCheck,
  Database,
  LineChart,
  Lock,
  MessagesSquare,
  Network,
  Target,
} from "lucide-react";
import SectionHeading from "./SectionHeading";
import { staggerContainer, staggerItem } from "./primitives/Reveal";

interface Tile {
  icon: ReactNode;
  title: string;
  desc: string;
  span: string;
  accent: string;
}

const TILES: Tile[] = [
  {
    icon: <MessagesSquare className="w-5 h-5" />,
    title: "Human-like conversations",
    desc: "Natural, low-latency voice that listens, pauses, and adapts like a top SDR — not a robotic script.",
    span: "lg:col-span-3",
    accent: "rgba(59,130,246,0.5)",
  },
  {
    icon: <Network className="w-5 h-5" />,
    title: "Multi-agent orchestration",
    desc: "Spin up fleets of agents that work accounts in parallel, respect dialing windows, and never miss a follow-up.",
    span: "lg:col-span-3",
    accent: "rgba(167,139,250,0.5)",
  },
  {
    icon: <Target className="w-5 h-5" />,
    title: "Real-time qualification",
    desc: "Score every prospect against your rules during the call.",
    span: "lg:col-span-2",
    accent: "rgba(52,211,153,0.5)",
  },
  {
    icon: <CalendarCheck className="w-5 h-5" />,
    title: "Automatic scheduling",
    desc: "Meetings booked into the right calendar, instantly.",
    span: "lg:col-span-2",
    accent: "rgba(59,130,246,0.5)",
  },
  {
    icon: <Database className="w-5 h-5" />,
    title: "CRM integration",
    desc: "Native two-way sync with HubSpot & Salesforce.",
    span: "lg:col-span-2",
    accent: "rgba(167,139,250,0.5)",
  },
  {
    icon: <LineChart className="w-5 h-5" />,
    title: "Actionable insights",
    desc: "Pipeline impact, objections, and outcomes in one view.",
    span: "lg:col-span-2",
    accent: "rgba(34,211,238,0.5)",
  },
  {
    icon: <Lock className="w-5 h-5" />,
    title: "Enterprise-grade security",
    desc: "SOC 2-ready, encrypted, and access-controlled by default.",
    span: "lg:col-span-2",
    accent: "rgba(52,211,153,0.5)",
  },
  {
    icon: <Brain className="w-5 h-5" />,
    title: "Conversation intelligence",
    desc: "Full transcripts, summaries, and next steps — automatically.",
    span: "lg:col-span-2",
    accent: "rgba(59,130,246,0.5)",
  },
];

export default function BentoGrid() {
  return (
    <section
      id="why"
      className="relative z-10 px-4 sm:px-6 lg:px-8 py-20 sm:py-28 scroll-mt-20"
    >
      <div className="mx-auto max-w-[1180px]">
        <SectionHeading
          eyebrow="Why Tellaigent"
          title="Built to win meetings, not just make calls"
          subtitle="Every capability is designed around one outcome: more qualified meetings on your reps' calendars."
          className="mb-14 sm:mb-16"
        />

        <motion.div
          variants={staggerContainer}
          initial="hidden"
          whileInView="show"
          viewport={{ once: true, margin: "-60px" }}
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-4 sm:gap-5 auto-rows-fr"
        >
          {TILES.map((t) => (
            <motion.div
              key={t.title}
              variants={staggerItem}
              className={`group relative overflow-hidden rounded-2xl border border-white/[0.08] bg-white/[0.025] backdrop-blur-xl p-6 transition-all duration-300 hover:-translate-y-1 hover:border-white/20 ${t.span}`}
            >
              {/* hover glow */}
              <div
                className="absolute -top-16 -right-16 w-44 h-44 rounded-full opacity-0 group-hover:opacity-100 transition-opacity duration-500 pointer-events-none"
                style={{ background: `radial-gradient(circle, ${t.accent} 0%, transparent 70%)`, filter: "blur(30px)" }}
              />
              <div className="relative">
                <span
                  className="flex items-center justify-center w-11 h-11 rounded-xl border text-white mb-4 transition-transform duration-300 group-hover:scale-105"
                  style={{ background: "rgba(255,255,255,0.04)", borderColor: "rgba(255,255,255,0.1)" }}
                >
                  {t.icon}
                </span>
                <h3 className="text-[16px] font-semibold text-white mb-2">{t.title}</h3>
                <p className="text-[13px] text-white/45 leading-relaxed">{t.desc}</p>
              </div>
            </motion.div>
          ))}
        </motion.div>
      </div>
    </section>
  );
}

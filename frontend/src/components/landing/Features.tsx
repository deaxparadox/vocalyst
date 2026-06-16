import { useState, type ReactNode } from "react";
import {
  AudioLines,
  BarChart3,
  CalendarClock,
  Database,
  FileText,
  ShieldAlert,
  Target,
  Users,
} from "lucide-react";
import SectionHeading from "./SectionHeading";
import { motion } from "framer-motion";
import Waveform from "./primitives/Waveform";
import AnimatedCounter from "./primitives/AnimatedCounter";
import Typewriter from "./primitives/Typewriter";
import { useInView } from "./primitives/hooks";
import { staggerContainer, staggerItem } from "./primitives/Reveal";
import { mono } from "./primitives/theme";

// --- mini live visuals -----------------------------------------------------

function VoiceVisual({ active }: { active: boolean }) {
  return (
    <Waveform active={active} bars={26} className="h-10 w-full" barClassName="bg-blue-400/70" />
  );
}

function AgentsVisual({ active }: { active: boolean }) {
  return (
    <div className="flex items-center justify-between">
      <div className="flex -space-x-2">
        {["#3b82f6", "#a78bfa", "#22d3ee", "#34d399"].map((c, i) => (
          <span
            key={c}
            className="w-7 h-7 rounded-full border-2 border-[#0a0c18] flex items-center justify-center text-[9px] font-semibold text-white"
            style={{ background: c, animation: active ? `demo-dot 2s ease-in-out ${i * 0.2}s infinite` : "none" }}
          >
            A{i + 1}
          </span>
        ))}
      </div>
      <div className="text-right">
        <div className="text-[18px] font-bold text-white" style={mono}>
          <AnimatedCounter to={12} active={active} suffix=" live" />
        </div>
        <div className="text-[9px] text-white/35">agents calling</div>
      </div>
    </div>
  );
}

function QualifyVisual({ active }: { active: boolean }) {
  return (
    <div>
      <div className="flex items-center justify-between mb-1.5">
        <span className="text-[10px] text-white/40">Qualification score</span>
        <span className="text-[12px] font-semibold text-emerald-300" style={mono}>
          <AnimatedCounter to={88} active={active} suffix="/100" />
        </span>
      </div>
      <div className="h-2 rounded-full bg-white/[0.06] overflow-hidden">
        <div
          className="h-full rounded-full bg-gradient-to-r from-blue-500 to-emerald-400 transition-[width] duration-[1400ms] ease-out"
          style={{ width: active ? "88%" : "6%" }}
        />
      </div>
    </div>
  );
}

function ScheduleVisual({ active }: { active: boolean }) {
  return (
    <div className="grid grid-cols-4 gap-1">
      {Array.from({ length: 8 }).map((_, i) => {
        const hit = i === 5;
        return (
          <span
            key={i}
            className="h-6 rounded-md border text-[8px] flex items-center justify-center"
            style={{
              fontFamily: "var(--font-mono)",
              background: hit && active ? "rgba(37,99,235,0.2)" : "rgba(255,255,255,0.03)",
              borderColor: hit && active ? "rgba(37,99,235,0.5)" : "rgba(255,255,255,0.07)",
              color: hit && active ? "#93c5fd" : "rgba(255,255,255,0.4)",
            }}
          >
            {9 + i}:00
          </span>
        );
      })}
    </div>
  );
}

function CrmVisual({ active }: { active: boolean }) {
  return (
    <motion.div
      initial={false}
      animate={active ? { opacity: 1, x: 0 } : { opacity: 0.3, x: -8 }}
      transition={{ duration: 0.6 }}
      className="flex items-center gap-2 rounded-lg bg-violet-500/[0.1] border border-violet-500/25 px-2.5 py-2"
    >
      <Database className="w-4 h-4 text-violet-300" />
      <div>
        <div className="text-[10px] text-white/80">Synced to HubSpot</div>
        <div className="text-[9px] text-white/40">contact · notes · next step</div>
      </div>
    </motion.div>
  );
}

function AnalyticsVisual({ active }: { active: boolean }) {
  const heights = [40, 65, 50, 80, 60, 92, 70];
  return (
    <div className="flex items-end gap-1.5 h-12">
      {heights.map((h, i) => (
        <span
          key={i}
          className="flex-1 rounded-t bg-gradient-to-t from-blue-500/40 to-blue-400/80 transition-[height] duration-700 ease-out"
          style={{ height: active ? `${h}%` : "8%", transitionDelay: `${i * 60}ms` }}
        />
      ))}
    </div>
  );
}

function ObjectionVisual({ active }: { active: boolean }) {
  return (
    <div className="space-y-1.5">
      <div className="flex justify-end">
        <span className="text-[10px] px-2 py-1 rounded-lg rounded-br-sm bg-violet-500/[0.15] text-white/80 max-w-[85%]">
          "Too expensive for us."
        </span>
      </div>
      <div className="flex justify-start">
        <span className="text-[10px] px-2 py-1 rounded-lg rounded-bl-sm bg-white/[0.05] text-white/75 max-w-[90%]">
          <Typewriter
            key={`obj-${active}`}
            text="Handled · ROI reframed →"
            active={active}
            speed={42}
          />
        </span>
      </div>
    </div>
  );
}

function TranscriptVisual({ active }: { active: boolean }) {
  return (
    <div className="space-y-1 text-[10px] text-white/55 leading-relaxed" style={mono}>
      <div>
        <Typewriter key={`t1-${active}`} text="› intent: high" active={active} speed={36} showCaret={false} />
      </div>
      <div className="text-white/35">
        <Typewriter key={`t2-${active}`} text="› budget: confirmed" active={active} startDelay={900} speed={36} showCaret={false} />
      </div>
      <div className="text-emerald-300/70">
        <Typewriter key={`t3-${active}`} text="› next: demo booked" active={active} startDelay={1800} speed={36} />
      </div>
    </div>
  );
}

// --- feature data ----------------------------------------------------------

interface Feature {
  icon: ReactNode;
  title: string;
  desc: string;
  visual: (active: boolean) => ReactNode;
}

const FEATURES: Feature[] = [
  { icon: <AudioLines className="w-5 h-5" />, title: "AI Voice Agents", desc: "Human-like agents that speak, listen, and adapt mid-conversation.", visual: (a) => <VoiceVisual active={a} /> },
  { icon: <Users className="w-5 h-5" />, title: "Multi-Agent Campaigns", desc: "Run dozens of agents in parallel across accounts and time zones.", visual: (a) => <AgentsVisual active={a} /> },
  { icon: <Target className="w-5 h-5" />, title: "Real-Time Qualification", desc: "Score and qualify every prospect against your rules, live.", visual: (a) => <QualifyVisual active={a} /> },
  { icon: <CalendarClock className="w-5 h-5" />, title: "Meeting Scheduling", desc: "Book directly into the right rep's calendar with full context.", visual: (a) => <ScheduleVisual active={a} /> },
  { icon: <Database className="w-5 h-5" />, title: "CRM Integration", desc: "Two-way sync to HubSpot and Salesforce — no manual entry.", visual: (a) => <CrmVisual active={a} /> },
  { icon: <BarChart3 className="w-5 h-5" />, title: "Call Analytics", desc: "Outcomes, connect rates, and pipeline impact in one view.", visual: (a) => <AnalyticsVisual active={a} /> },
  { icon: <ShieldAlert className="w-5 h-5" />, title: "Objection Tracking", desc: "Capture every objection and how the agent resolved it.", visual: (a) => <ObjectionVisual active={a} /> },
  { icon: <FileText className="w-5 h-5" />, title: "Transcript Intelligence", desc: "Summaries, signals, and next steps extracted automatically.", visual: (a) => <TranscriptVisual active={a} /> },
];

function FeatureTile({ feature }: { feature: Feature }) {
  const { ref, inView } = useInView<HTMLDivElement>("-10% 0px -10% 0px");
  const [hover, setHover] = useState(false);

  return (
    <motion.div
      ref={ref}
      variants={staggerItem}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      className="group relative flex flex-col rounded-2xl border bg-white/[0.025] backdrop-blur-xl p-5 transition-all duration-300"
      style={{
        borderColor: hover ? "rgba(96,165,250,0.3)" : "rgba(255,255,255,0.08)",
        transform: hover ? "translateY(-4px)" : "translateY(0)",
        boxShadow: hover ? "0 22px 50px -22px rgba(37,99,235,0.4)" : "none",
      }}
    >
      <div className="flex items-center gap-3 mb-4">
        <span
          className="flex items-center justify-center w-10 h-10 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-300 transition-transform duration-300"
          style={{ transform: hover ? "scale(1.08)" : "scale(1)" }}
        >
          {feature.icon}
        </span>
        <h3 className="text-[15px] font-semibold text-white">{feature.title}</h3>
      </div>

      {/* live mini visual */}
      <div className="rounded-xl border border-white/[0.06] bg-black/20 p-3 mb-4 min-h-[78px] flex flex-col justify-center">
        {feature.visual(inView)}
      </div>

      <p className="text-[13px] text-white/45 leading-relaxed mt-auto">
        {feature.desc}
      </p>
    </motion.div>
  );
}

export default function Features() {
  return (
    <section
      id="features"
      className="relative z-10 px-4 sm:px-6 lg:px-8 py-20 sm:py-28 scroll-mt-20"
    >
      <div className="mx-auto max-w-[1180px]">
        <SectionHeading
          eyebrow="Features"
          title="Everything you need to run AI outbound"
          subtitle="A complete voice-AI sales stack — from the first dial to the booked meeting and the CRM update."
          className="mb-14 sm:mb-16"
        />

        <motion.div
          variants={staggerContainer}
          initial="hidden"
          whileInView="show"
          viewport={{ once: true, margin: "-60px" }}
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-5"
        >
          {FEATURES.map((f) => (
            <FeatureTile key={f.title} feature={f} />
          ))}
        </motion.div>
      </div>
    </section>
  );
}

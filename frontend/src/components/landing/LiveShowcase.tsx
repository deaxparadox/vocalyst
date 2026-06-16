import { motion } from "framer-motion";
import {
  Building2,
  CalendarCheck,
  ChevronRight,
  Database,
  PhoneCall,
  Target,
} from "lucide-react";
import SectionHeading from "./SectionHeading";
import Reveal from "./primitives/Reveal";
import Waveform from "./primitives/Waveform";
import { glass, mono } from "./primitives/theme";
import { useDemoLoop, useInView, type DemoScene } from "./primitives/hooks";

const SCENES: DemoScene[] = [
  { id: "account", duration: 2200 },
  { id: "call", duration: 2800 },
  { id: "qualify", duration: 2400 },
  { id: "meeting", duration: 2400 },
  { id: "crm", duration: 2600 },
];

const STAGES = [
  { label: "Target account", icon: Building2, hint: "Finlo · Series B SaaS" },
  { label: "AI conversation", icon: PhoneCall, hint: '"Worth 15 minutes?"' },
  { label: "Qualification", icon: Target, hint: "Score 88 · Qualified" },
  { label: "Meeting scheduled", icon: CalendarCheck, hint: "Thu · 13:30" },
  { label: "CRM updated", icon: Database, hint: "HubSpot synced" },
];

export default function LiveShowcase() {
  const { ref, inView } = useInView<HTMLDivElement>("-10% 0px -10% 0px");
  const { index } = useDemoLoop(SCENES, inView);

  return (
    <section className="relative z-10 px-4 sm:px-6 lg:px-8 py-20 sm:py-28">
      <div className="mx-auto max-w-[1180px]">
        <SectionHeading
          eyebrow="Live product"
          title="Watch a deal move in real time"
          subtitle="From a cold target account to a CRM-synced meeting — fully autonomous, end to end."
          className="mb-14 sm:mb-16"
        />

        <Reveal>
          <div
            ref={ref}
            className={`relative rounded-3xl ${glass} p-5 sm:p-8`}
          >
            {/* ambient glow */}
            <div
              className="absolute inset-0 -z-10 rounded-3xl pointer-events-none opacity-60"
              style={{
                background:
                  "radial-gradient(80% 120% at 50% 0%, rgba(37,99,235,0.12) 0%, transparent 60%)",
              }}
            />

            <div className="grid grid-cols-1 lg:grid-cols-5 gap-3 lg:gap-2">
              {STAGES.map((stage, i) => {
                const Icon = stage.icon;
                const isActive = i === index;
                const isDone = i < index;
                return (
                  <div key={stage.label} className="relative flex lg:flex-col items-stretch gap-3 lg:gap-0">
                    <motion.div
                      animate={{
                        borderColor: isActive
                          ? "rgba(96,165,250,0.5)"
                          : "rgba(255,255,255,0.08)",
                        backgroundColor: isActive
                          ? "rgba(37,99,235,0.08)"
                          : "rgba(255,255,255,0.02)",
                        scale: isActive ? 1.015 : 1,
                      }}
                      transition={{ duration: 0.4 }}
                      className="flex-1 rounded-2xl border p-4"
                    >
                      <span
                        className="flex items-center justify-center w-9 h-9 rounded-lg mb-3 transition-colors duration-500"
                        style={{
                          background: isActive
                            ? "rgba(37,99,235,0.25)"
                            : isDone
                            ? "rgba(16,185,129,0.15)"
                            : "rgba(255,255,255,0.05)",
                          color: isActive ? "#93c5fd" : isDone ? "#6ee7b7" : "rgba(255,255,255,0.45)",
                        }}
                      >
                        <Icon className="w-4 h-4" />
                      </span>
                      <div className="text-[10px] text-blue-300/70 mb-1" style={mono}>
                        {String(i + 1).padStart(2, "0")}
                      </div>
                      <div className="text-[13px] font-semibold text-white mb-1.5">
                        {stage.label}
                      </div>

                      {/* live hint area */}
                      <div className="min-h-[26px]">
                        {i === 1 && isActive ? (
                          <Waveform active bars={14} className="h-5 w-full" barClassName="bg-blue-400/70" />
                        ) : (
                          <motion.div
                            initial={false}
                            animate={{ opacity: isActive || isDone ? 1 : 0.4 }}
                            className="text-[10px] text-white/45 truncate"
                          >
                            {stage.hint}
                          </motion.div>
                        )}
                      </div>
                    </motion.div>

                    {/* connector */}
                    {i < STAGES.length - 1 && (
                      <span className="hidden lg:flex absolute -right-1 top-1/2 -translate-y-1/2 z-10 items-center justify-center">
                        <ChevronRight
                          className="w-4 h-4 transition-colors duration-500"
                          style={{ color: i < index ? "#6ee7b7" : "rgba(255,255,255,0.25)" }}
                        />
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

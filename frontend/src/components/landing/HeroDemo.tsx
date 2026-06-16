import { AnimatePresence, motion } from "framer-motion";
import {
  Bot,
  Brain,
  CalendarCheck,
  CheckCircle2,
  Database,
  PhoneCall,
  Users,
} from "lucide-react";
import AppWindow from "./chrome/AppWindow";
import Waveform from "./primitives/Waveform";
import { useDemoLoop, type DemoScene } from "./primitives/hooks";

const SCENES: DemoScene[] = [
  { id: "dialing", duration: 2200 },
  { id: "talking", duration: 2600 },
  { id: "objection", duration: 2800 },
  { id: "thinking", duration: 2000 },
  { id: "qualified", duration: 2400 },
  { id: "booked", duration: 2600 },
  { id: "synced", duration: 2800 },
];

const PIPELINE = [
  { label: "Prospect list", icon: Users, at: 0 },
  { label: "AI voice agent", icon: PhoneCall, at: 1 },
  { label: "Qualification", icon: Brain, at: 4 },
  { label: "Meeting booked", icon: CalendarCheck, at: 5 },
  { label: "CRM synced", icon: Database, at: 6 },
];

interface Msg {
  role: "agent" | "prospect";
  text: string;
  scene: number;
}

const MESSAGES: Msg[] = [
  { role: "agent", text: "Hi Sarah, this is Ava from Tellaigent — is now a bad time?", scene: 1 },
  { role: "prospect", text: "We already use another tool, honestly.", scene: 2 },
  { role: "agent", text: "Totally fair — most teams switch for the auto-booking. Worth 15 mins?", scene: 2 },
];

export default function HeroDemo() {
  const { index } = useDemoLoop(SCENES, true);
  const id = SCENES[index].id;

  const connected = index >= 1;
  const activeStep = PIPELINE.reduce(
    (acc, step, i) => (index >= step.at ? i : acc),
    0
  );
  const visibleMsgs = MESSAGES.filter((m) => index >= m.scene);

  return (
    <div className="relative w-full">
      {/* Ambient glow behind the window */}
      <div
        className="absolute -inset-6 pointer-events-none -z-10"
        style={{
          background:
            "radial-gradient(60% 60% at 50% 40%, rgba(37,99,235,0.22) 0%, transparent 70%)",
          filter: "blur(40px)",
        }}
      />

      <AppWindow
        title="tellaigent / live-campaign"
        badge={
          <span className="flex items-center gap-1.5 text-[10px] text-emerald-300/90">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            Live · 3 agents active
          </span>
        }
        className="w-full"
      >
        <div className="grid grid-cols-1 sm:grid-cols-[150px_1fr] gap-3 min-h-[340px]">
          {/* Pipeline rail */}
          <div className="hidden sm:flex flex-col gap-1 pr-3 border-r border-white/[0.06]">
            <div className="text-[9px] uppercase tracking-wider text-white/30 mb-1.5">
              Pipeline
            </div>
            {PIPELINE.map((step, i) => {
              const Icon = step.icon;
              const isActive = i === activeStep;
              const isDone = i < activeStep;
              return (
                <div key={step.label} className="relative">
                  <div
                    className="flex items-center gap-2 rounded-lg px-2 py-1.5 transition-all duration-500"
                    style={{
                      background: isActive
                        ? "rgba(37,99,235,0.14)"
                        : "transparent",
                    }}
                  >
                    <span
                      className="flex items-center justify-center w-5 h-5 rounded-md shrink-0 transition-colors duration-500"
                      style={{
                        background: isActive
                          ? "rgba(37,99,235,0.3)"
                          : isDone
                          ? "rgba(16,185,129,0.18)"
                          : "rgba(255,255,255,0.05)",
                        color: isActive
                          ? "#93c5fd"
                          : isDone
                          ? "#6ee7b7"
                          : "rgba(255,255,255,0.4)",
                      }}
                    >
                      {isDone ? (
                        <CheckCircle2 className="w-3 h-3" />
                      ) : (
                        <Icon className="w-3 h-3" />
                      )}
                    </span>
                    <span
                      className="text-[10px] transition-colors duration-500"
                      style={{
                        color: isActive
                          ? "rgba(255,255,255,0.9)"
                          : "rgba(255,255,255,0.45)",
                      }}
                    >
                      {step.label}
                    </span>
                  </div>
                  {i < PIPELINE.length - 1 && (
                    <span
                      className="absolute left-[18px] top-[30px] w-px h-[10px] transition-colors duration-500"
                      style={{
                        background:
                          i < activeStep
                            ? "rgba(16,185,129,0.4)"
                            : "rgba(255,255,255,0.08)",
                      }}
                    />
                  )}
                </div>
              );
            })}
          </div>

          {/* Live conversation */}
          <div className="flex flex-col gap-2.5 min-w-0">
            {/* Agent header */}
            <div className="flex items-center gap-2.5 rounded-xl bg-white/[0.03] border border-white/[0.06] px-3 py-2.5">
              <span className="relative flex items-center justify-center w-8 h-8 rounded-full bg-blue-500/15 border border-blue-500/25 text-blue-300">
                <Bot className="w-4 h-4" />
                {connected && (
                  <span className="absolute inset-0 rounded-full border border-blue-400/40 animate-ping" />
                )}
              </span>
              <div className="flex-1 min-w-0">
                <div className="text-[11px] text-white/80 font-medium">
                  Ava · Tellaigent Agent
                </div>
                <div className="text-[9px] text-white/35">
                  {connected ? "Calling Sarah R. · Finlo" : "Dialing…"}
                </div>
              </div>
              <Waveform
                active={connected && (id === "talking" || id === "objection")}
                bars={20}
                className="w-24 h-7"
                barClassName="bg-blue-400/70"
              />
            </div>

            {/* Transcript */}
            <div className="flex-1 flex flex-col justify-end gap-1.5 min-h-[150px]">
              <AnimatePresence mode="popLayout">
                {visibleMsgs.map((m, i) => {
                  const isAgent = m.role === "agent";
                  return (
                    <motion.div
                      key={`${m.scene}-${i}-${m.text.slice(0, 6)}`}
                      layout
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.4 }}
                      className="flex items-end gap-1.5"
                      style={{ flexDirection: isAgent ? "row" : "row-reverse" }}
                    >
                      <span
                        className={`flex items-center justify-center w-5 h-5 rounded-full shrink-0 ${
                          isAgent
                            ? "bg-blue-500/15 text-blue-300"
                            : "bg-violet-500/15 text-violet-300"
                        }`}
                      >
                        <Bot className="w-2.5 h-2.5" style={{ display: isAgent ? "block" : "none" }} />
                        {!isAgent && <span className="text-[8px] font-semibold">SR</span>}
                      </span>
                      <span
                        className={`max-w-[78%] text-[11px] leading-snug px-2.5 py-1.5 rounded-xl ${
                          isAgent
                            ? "bg-white/[0.05] text-white/80 rounded-bl-sm"
                            : "bg-violet-500/[0.15] text-white/85 rounded-br-sm"
                        }`}
                      >
                        {m.text}
                      </span>
                    </motion.div>
                  );
                })}
              </AnimatePresence>

              {/* AI thinking indicator */}
              <AnimatePresence>
                {id === "thinking" && (
                  <motion.div
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                    className="flex items-center gap-2 self-start rounded-lg bg-white/[0.04] border border-white/[0.06] px-2.5 py-1.5"
                  >
                    <Brain className="w-3 h-3 text-blue-300 animate-pulse" />
                    <span className="text-[10px] text-white/50">
                      Analyzing intent & qualification…
                    </span>
                    <span className="flex gap-0.5">
                      {[0, 1, 2].map((d) => (
                        <span
                          key={d}
                          className="w-1 h-1 rounded-full bg-blue-300/70"
                          style={{ animation: `demo-dot 1.2s ease-in-out ${d * 0.18}s infinite` }}
                        />
                      ))}
                    </span>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            {/* Notifications */}
            <div className="space-y-1.5">
              <AnimatePresence>
                {index >= 4 && (
                  <motion.div
                    key="qualified"
                    initial={{ opacity: 0, x: 12 }}
                    animate={{ opacity: 1, x: 0 }}
                    className="flex items-center gap-2 rounded-lg bg-emerald-500/[0.1] border border-emerald-500/25 px-2.5 py-1.5"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300 shrink-0" />
                    <span className="text-[10px] text-white/80">
                      Lead qualified — score 88/100
                    </span>
                  </motion.div>
                )}
              </AnimatePresence>
              <AnimatePresence>
                {index >= 5 && (
                  <motion.div
                    key="booked"
                    initial={{ opacity: 0, x: 12 }}
                    animate={{ opacity: 1, x: 0 }}
                    className="flex items-center gap-2 rounded-lg bg-blue-500/[0.1] border border-blue-500/25 px-2.5 py-1.5"
                  >
                    <CalendarCheck className="w-3.5 h-3.5 text-blue-300 shrink-0" />
                    <span className="text-[10px] text-white/80">
                      Meeting booked · Thu 13:30 with AE
                    </span>
                  </motion.div>
                )}
              </AnimatePresence>
              <AnimatePresence>
                {index >= 6 && (
                  <motion.div
                    key="synced"
                    initial={{ opacity: 0, x: 12 }}
                    animate={{ opacity: 1, x: 0 }}
                    className="flex items-center gap-2 rounded-lg bg-violet-500/[0.1] border border-violet-500/25 px-2.5 py-1.5"
                  >
                    <Database className="w-3.5 h-3.5 text-violet-300 shrink-0" />
                    <span className="text-[10px] text-white/80">
                      Synced to HubSpot · contact + notes updated
                    </span>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>
        </div>
      </AppWindow>
    </div>
  );
}

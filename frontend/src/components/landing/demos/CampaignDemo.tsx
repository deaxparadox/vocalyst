import { Check } from "lucide-react";
import AppWindow from "../chrome/AppWindow";
import Typewriter from "../primitives/Typewriter";
import { useDemoLoop, type DemoScene } from "../primitives/hooks";

const SCENES: DemoScene[] = [
  { id: "icp", duration: 2600 },
  { id: "playbook", duration: 1600 },
  { id: "rules", duration: 2000 },
  { id: "ready", duration: 2400 },
];

const RULES = ["Budget confirmed", "Decision maker", "Active project"];

export default function CampaignDemo({ active }: { active: boolean }) {
  const { index } = useDemoLoop(SCENES, active);

  const showPlaybook = index >= 1;
  const rulesShown = index >= 2 ? RULES.length : 0;
  const ready = index >= 3;

  return (
    <AppWindow
      title="campaigns / new"
      badge={
        <span
          className="text-[9px] px-1.5 py-0.5 rounded-full bg-blue-500/10 border border-blue-500/20 text-blue-300/80"
          style={{ fontFamily: "var(--font-mono)" }}
        >
          Draft
        </span>
      }
      className="h-full"
    >
      <div className="flex flex-col gap-3 h-full">
        {/* ICP field */}
        <div>
          <div className="text-[9px] uppercase tracking-wider text-white/30 mb-1">
            Ideal customer profile
          </div>
          <div className="h-8 rounded-md bg-white/[0.04] border border-white/[0.09] px-2.5 flex items-center text-[11px] text-white/80">
            <Typewriter
              key={`icp-${active}`}
              text="B2B SaaS · Series A–C · 50–500 employees"
              active={active && index === 0}
            />
            {index > 0 && (
              <Check className="ml-auto w-3 h-3 text-emerald-400/80" />
            )}
          </div>
        </div>

        {/* Playbook select */}
        <div
          className="transition-all duration-500"
          style={{ opacity: showPlaybook ? 1 : 0.3 }}
        >
          <div className="text-[9px] uppercase tracking-wider text-white/30 mb-1">
            Playbook
          </div>
          <div className="h-8 rounded-md bg-white/[0.04] border border-white/[0.09] px-2.5 flex items-center justify-between text-[11px] text-white/80">
            <span>{showPlaybook ? "Outbound Discovery" : "Select…"}</span>
            <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-white/30">
              <polyline points="6 9 12 15 18 9" />
            </svg>
          </div>
        </div>

        {/* Qualification rules */}
        <div className="flex-1">
          <div className="text-[9px] uppercase tracking-wider text-white/30 mb-1.5">
            Qualification rules
          </div>
          <div className="flex flex-col gap-1.5">
            {RULES.map((rule, i) => {
              const on = i < rulesShown;
              return (
                <div
                  key={rule}
                  className="flex items-center justify-between text-[11px] transition-all duration-500"
                  style={{
                    opacity: on ? 1 : 0.3,
                    transform: on ? "translateX(0)" : "translateX(-4px)",
                  }}
                >
                  <span className="text-white/70">{rule}</span>
                  <span
                    className={`w-6 h-3.5 rounded-full p-[2px] transition-colors duration-300 ${
                      on ? "bg-emerald-500/50" : "bg-white/10"
                    }`}
                  >
                    <span
                      className="block w-2.5 h-2.5 rounded-full bg-white transition-transform duration-300"
                      style={{ transform: on ? "translateX(10px)" : "translateX(0)" }}
                    />
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Launch bar */}
        <button
          type="button"
          className="h-8 rounded-md text-[11px] font-semibold text-white transition-all duration-500"
          style={{
            background: ready ? "rgb(37,99,235)" : "rgba(37,99,235,0.25)",
            boxShadow: ready ? "0 0 18px rgba(37,99,235,0.4)" : "none",
          }}
        >
          {ready ? "Launch campaign →" : "Configuring…"}
        </button>
      </div>
    </AppWindow>
  );
}

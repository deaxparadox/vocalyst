import { TrendingUp } from "lucide-react";
import AppWindow from "../chrome/AppWindow";
import AnimatedCounter from "../primitives/AnimatedCounter";
import { useDemoLoop, type DemoScene } from "../primitives/hooks";

const SCENES: DemoScene[] = [
  { id: "scan", duration: 2000 },
  { id: "score", duration: 2200 },
  { id: "qualified", duration: 3000 },
];

const TRANSCRIPT = [
  "Confirmed budget for Q3",
  "Reports to VP of Sales",
  "Wants a demo next week",
];

export default function InsightsDemo({ active }: { active: boolean }) {
  const { index, cycle } = useDemoLoop(SCENES, active);
  const linesShown = index >= 1 ? TRANSCRIPT.length : Math.min(1, index + 1);
  const scored = index >= 1;
  const qualified = index >= 2;

  return (
    <AppWindow
      title="transcripts / insight"
      badge={
        <span
          className="text-[9px] px-1.5 py-0.5 rounded-full transition-colors duration-500"
          style={{
            background: qualified ? "rgba(16,185,129,0.12)" : "rgba(255,255,255,0.05)",
            color: qualified ? "rgb(110,231,183)" : "rgba(255,255,255,0.45)",
            border: qualified
              ? "1px solid rgba(16,185,129,0.3)"
              : "1px solid rgba(255,255,255,0.08)",
          }}
        >
          {qualified ? "Qualified" : "Analyzing…"}
        </span>
      }
      className="h-full"
    >
      <div className="flex flex-col h-full gap-2.5">
        {/* Metric tiles */}
        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-lg bg-white/[0.03] border border-white/[0.06] px-2.5 py-2">
            <div className="text-[8px] uppercase tracking-wider text-white/30 mb-0.5">
              Calls completed
            </div>
            <div
              className="text-[17px] font-semibold text-white/90"
              style={{ fontFamily: "var(--font-mono)" }}
            >
              <AnimatedCounter key={`calls-${cycle}`} to={52} active={active} />
            </div>
          </div>
          <div className="rounded-lg bg-white/[0.03] border border-white/[0.06] px-2.5 py-2">
            <div className="text-[8px] uppercase tracking-wider text-white/30 mb-0.5">
              Qual. score
            </div>
            <div
              className="text-[17px] font-semibold text-emerald-300/90 flex items-center gap-1"
              style={{ fontFamily: "var(--font-mono)" }}
            >
              <AnimatedCounter
                key={`score-${cycle}-${scored}`}
                to={scored ? 84 : 0}
                active={active && scored}
              />
              <TrendingUp className="w-3 h-3 text-emerald-400/70" />
            </div>
          </div>
        </div>

        {/* Score progress */}
        <div>
          <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-blue-500 to-emerald-400 transition-[width] duration-[1200ms] ease-out"
              style={{ width: scored ? "84%" : "8%" }}
            />
          </div>
        </div>

        {/* Captured insights */}
        <div className="flex-1">
          <div className="text-[8px] uppercase tracking-wider text-white/30 mb-1.5">
            Captured signals
          </div>
          <div className="flex flex-col gap-1">
            {TRANSCRIPT.map((t, i) => {
              const shown = i < linesShown;
              return (
                <div
                  key={t}
                  className="flex items-center gap-1.5 text-[10px] text-white/65 transition-all duration-500"
                  style={{
                    opacity: shown ? 1 : 0,
                    transform: shown ? "translateX(0)" : "translateX(-4px)",
                  }}
                >
                  <span className="w-1 h-1 rounded-full bg-emerald-400/70 shrink-0" />
                  {t}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </AppWindow>
  );
}

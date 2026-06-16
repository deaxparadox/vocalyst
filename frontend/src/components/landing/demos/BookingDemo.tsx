import { Calendar, Check } from "lucide-react";
import AppWindow from "../chrome/AppWindow";
import { useDemoLoop, type DemoScene } from "../primitives/hooks";

const SCENES: DemoScene[] = [
  { id: "scan", duration: 1800 },
  { id: "select", duration: 2000 },
  { id: "booked", duration: 2800 },
];

const SLOTS = ["09:30", "11:00", "13:30", "15:00", "16:30", "17:15"];
const SELECTED = 3;

export default function BookingDemo({ active }: { active: boolean }) {
  const { index } = useDemoLoop(SCENES, active);
  const selecting = index >= 1;
  const booked = index >= 2;

  return (
    <AppWindow
      title="calendar / booking"
      badge={
        <span className="flex items-center gap-1 text-[9px] text-white/40">
          <Calendar className="w-2.5 h-2.5" />
          Thu, Jun 18
        </span>
      }
      className="h-full"
    >
      <div className="flex flex-col h-full gap-2.5">
        <div className="text-[9px] uppercase tracking-wider text-white/30">
          Available slots
        </div>

        {/* Slot grid */}
        <div className="grid grid-cols-3 gap-1.5">
          {SLOTS.map((slot, i) => {
            const isTarget = i === SELECTED;
            const highlighted = selecting && isTarget;
            return (
              <div
                key={slot}
                className="h-8 rounded-md border flex items-center justify-center text-[10px] transition-all duration-500"
                style={{
                  fontFamily: "var(--font-mono)",
                  background: highlighted ? "rgba(37,99,235,0.18)" : "rgba(255,255,255,0.03)",
                  borderColor: highlighted ? "rgba(37,99,235,0.5)" : "rgba(255,255,255,0.07)",
                  color: highlighted ? "rgb(147,197,253)" : "rgba(255,255,255,0.55)",
                  transform: highlighted ? "scale(1.04)" : "scale(1)",
                  fontWeight: highlighted ? 600 : 400,
                }}
              >
                {slot}
              </div>
            );
          })}
        </div>

        {/* Confirmation toast */}
        <div className="flex-1 flex items-end">
          <div
            className="w-full rounded-lg border px-2.5 py-2 flex items-center gap-2 transition-all duration-500"
            style={{
              opacity: booked ? 1 : 0,
              transform: booked ? "translateY(0)" : "translateY(10px)",
              background: "rgba(16,185,129,0.08)",
              borderColor: "rgba(16,185,129,0.25)",
            }}
          >
            <span className="flex items-center justify-center w-6 h-6 rounded-full bg-emerald-500/20 text-emerald-300">
              <Check className="w-3.5 h-3.5" />
            </span>
            <div className="min-w-0">
              <div className="text-[10px] font-medium text-white/85">
                Meeting booked · 13:30
              </div>
              <div className="text-[9px] text-white/45 flex items-center gap-1">
                Synced to CRM
                <span className="w-1 h-1 rounded-full bg-emerald-400/70" />
                Invite sent
              </div>
            </div>
          </div>
        </div>
      </div>
    </AppWindow>
  );
}

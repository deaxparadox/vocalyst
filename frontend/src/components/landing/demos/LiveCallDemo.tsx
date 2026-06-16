import { Bot, Phone, User } from "lucide-react";
import AppWindow from "../chrome/AppWindow";
import Waveform from "../primitives/Waveform";
import { useDemoLoop, type DemoScene } from "../primitives/hooks";

const SCENES: DemoScene[] = [
  { id: "dialing", duration: 1800 },
  { id: "agent-1", duration: 2400 },
  { id: "prospect-1", duration: 2200 },
  { id: "agent-2", duration: 2600 },
];

interface Line {
  role: "agent" | "prospect";
  text: string;
}

const LINES: Line[] = [
  { role: "agent", text: "Hi Sarah — quick call about your outbound workflow." },
  { role: "prospect", text: "Sure, we're evaluating tools right now." },
  { role: "agent", text: "Great. Are you the decision maker for this?" },
];

export default function LiveCallDemo({ active }: { active: boolean }) {
  const { index } = useDemoLoop(SCENES, active);
  const connected = index >= 1;
  // Number of transcript lines revealed.
  const linesShown = Math.max(0, index);

  return (
    <AppWindow
      title="calls / live-room"
      badge={
        <span className="flex items-center gap-1 text-[9px] text-emerald-300/80">
          <span className="w-[5px] h-[5px] rounded-full bg-emerald-400 animate-pulse" />
          {connected ? "Live" : "Dialing"}
        </span>
      }
      className="h-full"
    >
      <div className="flex flex-col h-full gap-2.5">
        {/* Agent header + waveform */}
        <div className="flex items-center gap-2.5 rounded-lg bg-white/[0.03] border border-white/[0.06] px-2.5 py-2">
          <span className="relative flex items-center justify-center w-7 h-7 rounded-full bg-blue-500/15 border border-blue-500/25 text-blue-300">
            {connected ? <Bot className="w-3.5 h-3.5" /> : <Phone className="w-3.5 h-3.5" />}
            {connected && (
              <span className="absolute inset-0 rounded-full border border-blue-400/40 animate-ping" />
            )}
          </span>
          <div className="flex-1 min-w-0">
            <div className="text-[10px] text-white/70 font-medium">Tellaigent Agent</div>
            <div className="text-[9px] text-white/35">
              {connected ? "00:0" + Math.min(9, index + 2) + " · outbound" : "Connecting…"}
            </div>
          </div>
          <Waveform active={active && connected} bars={18} className="w-20 h-6" barClassName="bg-blue-400/70" />
        </div>

        {/* Transcript flow */}
        <div className="flex-1 flex flex-col justify-end gap-1.5 overflow-hidden">
          {LINES.map((line, i) => {
            const shown = i < linesShown;
            const isAgent = line.role === "agent";
            return (
              <div
                key={i}
                className="flex items-end gap-1.5 transition-all duration-500"
                style={{
                  opacity: shown ? 1 : 0,
                  transform: shown ? "translateY(0)" : "translateY(8px)",
                  flexDirection: isAgent ? "row" : "row-reverse",
                }}
              >
                <span
                  className={`flex items-center justify-center w-4 h-4 rounded-full shrink-0 ${
                    isAgent
                      ? "bg-blue-500/15 text-blue-300"
                      : "bg-violet-500/15 text-violet-300"
                  }`}
                >
                  {isAgent ? <Bot className="w-2.5 h-2.5" /> : <User className="w-2.5 h-2.5" />}
                </span>
                <span
                  className={`max-w-[80%] text-[10px] leading-snug px-2 py-1.5 rounded-lg ${
                    isAgent
                      ? "bg-white/[0.05] text-white/75 rounded-bl-sm"
                      : "bg-violet-500/[0.15] text-white/85 rounded-br-sm"
                  }`}
                >
                  {line.text}
                </span>
              </div>
            );
          })}

          {/* Typing indicator for the next line */}
          {connected && linesShown < LINES.length && (
            <div className="flex items-center gap-1 px-2 py-1.5 self-start rounded-lg bg-white/[0.05]">
              {[0, 1, 2].map((d) => (
                <span
                  key={d}
                  className="w-1 h-1 rounded-full bg-white/40"
                  style={{ animation: `demo-dot 1.2s ease-in-out ${d * 0.18}s infinite` }}
                />
              ))}
            </div>
          )}
        </div>
      </div>
    </AppWindow>
  );
}

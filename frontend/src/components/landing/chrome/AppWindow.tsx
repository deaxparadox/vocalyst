import type { ReactNode } from "react";

interface AppWindowProps {
  title: string;
  /** Optional small label shown on the right of the title bar (e.g. status). */
  badge?: ReactNode;
  children: ReactNode;
  className?: string;
}

/**
 * A miniature application-window frame (traffic lights + title bar) so each
 * demo reads as a real product surface rather than a marketing graphic.
 * Mirrors the app's dark panel tokens (#0c0c10 / white-alpha borders).
 */
export default function AppWindow({
  title,
  badge,
  children,
  className,
}: AppWindowProps) {
  return (
    <div
      className={`flex flex-col overflow-hidden rounded-2xl border border-white/[0.08] bg-[#0a0c18]/90 backdrop-blur-xl ${className ?? ""}`}
      style={{ boxShadow: "0 24px 60px -24px rgba(0,0,0,0.8), inset 0 1px 0 rgba(255,255,255,0.04)" }}
    >
      {/* Title bar */}
      <div className="flex items-center gap-2 px-3 h-8 border-b border-white/[0.06] bg-white/[0.02] shrink-0">
        <span className="flex items-center gap-1.5">
          <span className="w-[9px] h-[9px] rounded-full bg-[#ff5f57]/80" />
          <span className="w-[9px] h-[9px] rounded-full bg-[#febc2e]/80" />
          <span className="w-[9px] h-[9px] rounded-full bg-[#28c840]/80" />
        </span>
        <span
          className="ml-1 text-[10px] text-white/35 truncate"
          style={{ fontFamily: "var(--font-mono)" }}
        >
          {title}
        </span>
        {badge && <span className="ml-auto">{badge}</span>}
      </div>

      {/* Viewport */}
      <div className="relative flex-1 min-h-0 p-3.5">{children}</div>
    </div>
  );
}

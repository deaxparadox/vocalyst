import { usePrefersReducedMotion } from "./hooks";

interface WaveformProps {
  active: boolean;
  bars?: number;
  className?: string;
  /** Tailwind background color class for the bars. */
  barClassName?: string;
}

/**
 * A lightweight voice waveform: a row of bars that scale vertically on a
 * staggered loop. Pure CSS transform animation (GPU-friendly).
 */
export default function Waveform({
  active,
  bars = 28,
  className,
  barClassName = "bg-blue-400/70",
}: WaveformProps) {
  const reduced = usePrefersReducedMotion();
  const animate = active && !reduced;

  return (
    <div className={`flex items-center gap-[3px] h-8 ${className ?? ""}`}>
      {Array.from({ length: bars }).map((_, i) => (
        <span
          key={i}
          className={`w-[2px] rounded-full ${barClassName}`}
          style={{
            height: "100%",
            transformOrigin: "center",
            transform: animate ? undefined : "scaleY(0.18)",
            animation: animate
              ? `demo-wave 1.1s ease-in-out ${(i % 7) * 0.09}s infinite`
              : "none",
          }}
        />
      ))}
    </div>
  );
}

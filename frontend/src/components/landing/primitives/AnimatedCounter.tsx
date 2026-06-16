import { useEffect, useRef, useState } from "react";
import { usePrefersReducedMotion } from "./hooks";

interface AnimatedCounterProps {
  to: number;
  active: boolean;
  /** Animation length in ms. */
  duration?: number;
  className?: string;
  suffix?: string;
  prefix?: string;
}

/** Counts up from 0 to `to` using requestAnimationFrame when active. */
export default function AnimatedCounter({
  to,
  active,
  duration = 900,
  className,
  suffix = "",
  prefix = "",
}: AnimatedCounterProps) {
  const reduced = usePrefersReducedMotion();
  const [value, setValue] = useState(0);
  const raf = useRef<number | null>(null);

  useEffect(() => {
    if (reduced) {
      setValue(to);
      return;
    }
    if (!active) {
      setValue(0);
      return;
    }
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      // easeOutCubic
      const eased = 1 - Math.pow(1 - t, 3);
      setValue(Math.round(eased * to));
      if (t < 1) raf.current = requestAnimationFrame(step);
    };
    raf.current = requestAnimationFrame(step);
    return () => {
      if (raf.current) cancelAnimationFrame(raf.current);
    };
  }, [active, reduced, to, duration]);

  return (
    <span className={className}>
      {prefix}
      {value.toLocaleString()}
      {suffix}
    </span>
  );
}

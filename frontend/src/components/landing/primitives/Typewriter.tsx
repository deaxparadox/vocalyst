import { useEffect, useState } from "react";
import { usePrefersReducedMotion } from "./hooks";

interface TypewriterProps {
  text: string;
  /** Only types while true; resets to empty when false. */
  active: boolean;
  /** ms per character. */
  speed?: number;
  /** ms before typing begins. */
  startDelay?: number;
  className?: string;
  showCaret?: boolean;
}

/** Types a string out character-by-character. Caret blinks while typing. */
export default function Typewriter({
  text,
  active,
  speed = 45,
  startDelay = 250,
  className,
  showCaret = true,
}: TypewriterProps) {
  const reduced = usePrefersReducedMotion();
  const [count, setCount] = useState(0);

  useEffect(() => {
    if (reduced) {
      setCount(text.length);
      return;
    }
    if (!active) {
      setCount(0);
      return;
    }
    let i = 0;
    let interval: ReturnType<typeof setInterval>;
    const start = setTimeout(() => {
      interval = setInterval(() => {
        i += 1;
        setCount(i);
        if (i >= text.length) clearInterval(interval);
      }, speed);
    }, startDelay);
    return () => {
      clearTimeout(start);
      clearInterval(interval);
    };
  }, [active, reduced, text, speed, startDelay]);

  const done = count >= text.length;

  return (
    <span className={className}>
      {text.slice(0, count)}
      {showCaret && active && !done && (
        <span className="inline-block w-[1px] h-[1em] -mb-[2px] ml-[1px] bg-blue-400/80 animate-[demo-caret_0.9s_steps(1)_infinite]" />
      )}
    </span>
  );
}

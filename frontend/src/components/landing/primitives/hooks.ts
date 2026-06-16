import { useEffect, useRef, useState } from "react";

/**
 * Tracks whether an element is currently visible in the viewport. Unlike a
 * "once" trigger, this reflects live visibility so demos can pause their loops
 * when scrolled off-screen (saving CPU on the landing page).
 */
export function useInView<T extends HTMLElement = HTMLDivElement>(
  rootMargin = "0px"
): { ref: React.RefObject<T | null>; inView: boolean } {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const obs = new IntersectionObserver(
      ([entry]) => setInView(entry.isIntersecting),
      { rootMargin, threshold: 0.25 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [rootMargin]);

  return { ref, inView };
}

/** True when the user has requested reduced motion at the OS level. */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(mq.matches);
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  return reduced;
}

export interface DemoScene {
  id: string;
  duration: number;
}

/**
 * Drives a looping sequence of timed "scenes" for a demo card.
 *
 * - Advances to the next scene after each scene's duration, then loops.
 * - Pauses entirely when `active` is false (off-screen / hidden tab) so we
 *   never animate work the visitor can't see.
 * - When reduced motion is requested, locks to the final scene and never
 *   advances, so the card shows a calm, representative end state.
 */
export function useDemoLoop(
  scenes: DemoScene[],
  active: boolean
): { index: number; id: string; cycle: number } {
  const reduced = usePrefersReducedMotion();
  const [index, setIndex] = useState(0);
  const [cycle, setCycle] = useState(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (reduced) {
      setIndex(scenes.length - 1);
      return;
    }
    if (!active) {
      if (timer.current) clearTimeout(timer.current);
      return;
    }

    const tick = () => {
      setIndex((prev) => {
        const next = (prev + 1) % scenes.length;
        if (next === 0) setCycle((c) => c + 1);
        return next;
      });
    };

    timer.current = setTimeout(tick, scenes[index]?.duration ?? 2000);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [active, index, reduced, scenes]);

  // Restart the sequence cleanly whenever the card re-enters view.
  useEffect(() => {
    if (active && !reduced) setIndex(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  return { index, id: scenes[index]?.id ?? scenes[0].id, cycle };
}

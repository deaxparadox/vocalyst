/**
 * Shared dark design-system tokens for the landing page. Centralized so every
 * section (and the live demos) reads from one consistent enterprise theme.
 */
export const BG = "#05060f";

/** Glass panel surface used across cards. */
export const glass =
  "bg-white/[0.03] border border-white/[0.08] backdrop-blur-xl";

export const glassHover =
  "hover:border-blue-400/30 hover:bg-white/[0.05]";

/** Eyebrow label (Inter, uppercase, tracked, blue) — clean SaaS section kicker. */
export const eyebrow =
  "text-[11px] font-semibold uppercase tracking-[0.16em] text-blue-400/80";

export const eyebrowStyle = {
  fontFamily: "var(--font-sans)",
  fontWeight: 600,
} as const;

/**
 * Display heading style. (Name kept as `serif` for backwards-compat with the
 * many call sites — it now renders Inter with confident weight + tight tracking
 * à la Linear / Stripe / Vercel, not a serif typeface.)
 */
export const serif = {
  fontFamily: "var(--font-sans)",
  fontWeight: 700,
  letterSpacing: "-0.025em",
} as const;

/** Tabular / data style: clean system monospace for numbers, IDs, and code. */
export const mono = {
  fontFamily: "var(--font-mono)",
  fontVariantNumeric: "tabular-nums",
} as const;

export const gradientText = {
  background: "linear-gradient(135deg, #60a5fa 0%, #a78bfa 100%)",
  WebkitBackgroundClip: "text",
  WebkitTextFillColor: "transparent",
  backgroundClip: "text",
} as const;

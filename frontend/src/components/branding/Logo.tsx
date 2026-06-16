import { Link } from "react-router-dom";

/**
 * Brand assets live in /public so they are served as static, cacheable files.
 *  - "dark"  : dark artwork, use it on LIGHT backgrounds.
 *  - "light" : light/white artwork, use it on DARK backgrounds.
 *
 * The source PNGs are high-resolution (≈791px wide) so they stay crisp when
 * downscaled on retina / HiDPI displays.
 */
const SRC = {
  dark: "/tellaigent-logo-dark.png",
  light: "/tellaigent-logo-light.png",
} as const;

// Intrinsic pixel dimensions of each asset. Passing these as the img
// width/height attributes lets the browser reserve the correct aspect ratio
// box up front, eliminating layout shift (CLS) while the image loads.
const INTRINSIC = {
  dark: { w: 791, h: 172 },
  light: { w: 791, h: 175 },
} as const;

type Variant = keyof typeof SRC;

interface LogoProps {
  /** Which artwork to render. "light" for dark backgrounds, "dark" for light backgrounds. */
  variant?: Variant;
  /** Rendered height in px. Aspect ratio is preserved automatically. */
  height?: number;
  /** Link target. A hash (e.g. "#top") renders an anchor, a path renders a router Link, null renders no link. */
  to?: string | null;
  /** Eager-load + high priority. Use for above-the-fold placements like the navbar. */
  priority?: boolean;
  className?: string;
}

export default function Logo({
  variant = "light",
  height = 44,
  to = "/",
  priority = false,
  className = "",
}: LogoProps) {
  const { w, h } = INTRINSIC[variant];
  const width = Math.round((height * w) / h);

  const img = (
    <img
      src={SRC[variant]}
      alt="Tellaigent"
      width={width}
      height={height}
      decoding="async"
      loading={priority ? "eager" : "lazy"}
      fetchPriority={priority ? "high" : "auto"}
      draggable={false}
      style={{ height, width: "auto", display: "block" }}
      className="select-none"
    />
  );

  if (!to) {
    return <span className={`inline-flex items-center ${className}`}>{img}</span>;
  }

  const interactive =
    "inline-flex items-center rounded-md transition-all duration-200 ease-out hover:opacity-90 hover:scale-[1.02] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/50";

  // In-page anchors (landing page) use a plain <a>; everything else uses the router.
  if (to.startsWith("#")) {
    return (
      <a href={to} aria-label="Tellaigent — home" className={`${interactive} ${className}`}>
        {img}
      </a>
    );
  }

  return (
    <Link to={to} aria-label="Tellaigent — home" className={`${interactive} ${className}`}>
      {img}
    </Link>
  );
}

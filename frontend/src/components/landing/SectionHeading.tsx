import type { ReactNode } from "react";
import Reveal from "./primitives/Reveal";
import { eyebrow, eyebrowStyle, serif } from "./primitives/theme";

interface SectionHeadingProps {
  eyebrow: string;
  title: ReactNode;
  subtitle?: string;
  className?: string;
}

export default function SectionHeading({
  eyebrow: eyebrowText,
  title,
  subtitle,
  className,
}: SectionHeadingProps) {
  return (
    <Reveal className={`text-center max-w-[640px] mx-auto ${className ?? ""}`}>
      <p className={`${eyebrow} mb-3`} style={eyebrowStyle}>
        {eyebrowText}
      </p>
      <h2
        className="text-[28px] sm:text-[38px] leading-[1.1] font-bold text-white tracking-tight"
        style={serif}
      >
        {title}
      </h2>
      {subtitle && (
        <p className="mt-4 text-[15px] sm:text-[16px] text-white/45 leading-relaxed">
          {subtitle}
        </p>
      )}
    </Reveal>
  );
}

import AnimatedCounter from "./primitives/AnimatedCounter";
import { useInView } from "./primitives/hooks";
import Reveal from "./primitives/Reveal";
import { glass, mono } from "./primitives/theme";

interface Stat {
  label: string;
  to: number;
  prefix?: string;
  suffix?: string;
}

const STATS: Stat[] = [
  { label: "Calls completed", to: 128400, suffix: "+" },
  { label: "Conversations handled", to: 96200, suffix: "+" },
  { label: "Meetings booked", to: 7800, suffix: "+" },
  { label: "Qualification rate", to: 73, suffix: "%" },
  { label: "Response rate", to: 41, suffix: "%" },
  { label: "Revenue influenced", to: 18, prefix: "$", suffix: "M" },
];

export default function Metrics() {
  const { ref, inView } = useInView<HTMLDivElement>("-60px");

  return (
    <section className="relative z-10 px-4 sm:px-6 lg:px-8 py-8 sm:py-12">
      <div className="mx-auto max-w-[1180px]">
        <Reveal className="text-center mb-8">
          <p className="text-[12px] text-white/35">
            Powering outbound for high-growth revenue teams
          </p>
        </Reveal>

        <div
          ref={ref}
          className={`grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-px rounded-2xl overflow-hidden ${glass}`}
        >
          {STATS.map((s) => (
            <div
              key={s.label}
              className="px-4 py-6 text-center bg-white/[0.01] hover:bg-blue-500/[0.04] transition-colors duration-300"
            >
              <div
                className="text-[22px] sm:text-[26px] font-bold text-white"
                style={mono}
              >
                <AnimatedCounter
                  to={s.to}
                  active={inView}
                  duration={1400}
                  prefix={s.prefix}
                  suffix={s.suffix}
                />
              </div>
              <div className="mt-1.5 text-[11px] text-white/40 leading-tight">
                {s.label}
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

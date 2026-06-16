import type { ReactNode } from "react";
import { ClipboardList, PhoneCall, Sparkles, CalendarCheck } from "lucide-react";
import SectionHeading from "./SectionHeading";
import Reveal from "./primitives/Reveal";
import { glass, mono } from "./primitives/theme";
import CampaignDemo from "./demos/CampaignDemo";
import LiveCallDemo from "./demos/LiveCallDemo";
import InsightsDemo from "./demos/InsightsDemo";
import BookingDemo from "./demos/BookingDemo";
import { useInView } from "./primitives/hooks";

interface Step {
  num: string;
  title: string;
  desc: string;
  icon: ReactNode;
  bullets: string[];
  demo: (active: boolean) => ReactNode;
}

const STEPS: Step[] = [
  {
    num: "01",
    title: "Define your campaign",
    desc: "Define your ICP, target accounts, messaging, qualification rules, and meeting criteria.",
    icon: <ClipboardList className="w-5 h-5" />,
    bullets: ["Audience filters", "Qualification settings", "Account selection"],
    demo: (a) => <CampaignDemo active={a} />,
  },
  {
    num: "02",
    title: "AI agents engage prospects",
    desc: "Tellaigent runs voice-led outbound conversations and adapts to prospect responses in real time.",
    icon: <PhoneCall className="w-5 h-5" />,
    bullets: ["Live waveform", "Speaking indicators", "Real-time transcript"],
    demo: (a) => <LiveCallDemo active={a} />,
  },
  {
    num: "03",
    title: "Qualify and capture insight",
    desc: "Every call outcome, objection, transcript, summary, and next step is automatically captured for complete visibility.",
    icon: <Sparkles className="w-5 h-5" />,
    bullets: ["Lead scoring", "Call summaries", "Transcript analysis"],
    demo: (a) => <InsightsDemo active={a} />,
  },
  {
    num: "04",
    title: "Book valid meetings",
    desc: "Qualified prospects are automatically routed into the correct sales calendar with full context for the sales rep.",
    icon: <CalendarCheck className="w-5 h-5" />,
    bullets: ["Calendar booking", "CRM sync", "Sales handoff summary"],
    demo: (a) => <BookingDemo active={a} />,
  },
];

function StepRow({ step, flip }: { step: Step; flip: boolean }) {
  const { ref, inView } = useInView<HTMLDivElement>("-15% 0px -15% 0px");

  return (
    <div
      ref={ref}
      className="grid grid-cols-1 lg:grid-cols-2 gap-8 lg:gap-14 items-center"
    >
      {/* Copy */}
      <Reveal className={flip ? "lg:order-2" : ""} y={28}>
        <div className="flex items-center gap-3 mb-4">
          <span
            className="text-[40px] sm:text-[52px] font-bold leading-none"
            style={{
              ...mono,
              background: "linear-gradient(135deg, #3b82f6 0%, #a78bfa 100%)",
              WebkitBackgroundClip: "text",
              WebkitTextFillColor: "transparent",
              backgroundClip: "text",
              opacity: 0.9,
            }}
          >
            {step.num}
          </span>
          <span className="flex items-center justify-center w-10 h-10 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-300">
            {step.icon}
          </span>
        </div>
        <h3 className="text-[22px] sm:text-[26px] font-bold text-white mb-3 tracking-tight">
          {step.title}
        </h3>
        <p className="text-[14px] sm:text-[15px] text-white/45 leading-relaxed max-w-[460px]">
          {step.desc}
        </p>
        <div className="flex flex-wrap gap-2 mt-5">
          {step.bullets.map((b) => (
            <span
              key={b}
              className="text-[11px] text-white/60 px-2.5 py-1 rounded-full border border-white/[0.08] bg-white/[0.03]"
            >
              {b}
            </span>
          ))}
        </div>
      </Reveal>

      {/* Demo */}
      <Reveal className={flip ? "lg:order-1" : ""} y={28} delay={0.1}>
        <div className="relative">
          <div
            className="absolute -inset-4 -z-10 pointer-events-none"
            style={{
              background:
                "radial-gradient(60% 60% at 50% 50%, rgba(37,99,235,0.16) 0%, transparent 70%)",
              filter: "blur(36px)",
            }}
          />
          <div className="aspect-[5/4] max-w-[460px] mx-auto">{step.demo(inView)}</div>
        </div>
      </Reveal>
    </div>
  );
}

export default function HowItWorks() {
  return (
    <section
      id="how-it-works"
      className="relative z-10 px-4 sm:px-6 lg:px-8 py-20 sm:py-28 scroll-mt-20"
    >
      <div className="mx-auto max-w-[1100px]">
        <SectionHeading
          eyebrow="How it works"
          title="From campaign setup to qualified meetings"
          subtitle="From campaign setup to qualified meetings in four simple steps."
          className="mb-16 sm:mb-20"
        />

        <div className="relative flex flex-col gap-20 sm:gap-28">
          {/* Vertical gradient connector */}
          <div
            className="hidden lg:block absolute left-1/2 top-10 bottom-10 w-px -translate-x-1/2 pointer-events-none"
            style={{
              background:
                "linear-gradient(to bottom, transparent, rgba(59,130,246,0.3), rgba(167,139,250,0.3), transparent)",
            }}
          />
          {STEPS.map((step, i) => (
            <div key={step.num} className="relative">
              {/* Connector node */}
              <span
                className={`${glass} hidden lg:flex absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-3 h-3 rounded-full bg-blue-500/40 border-blue-400/40 shadow-[0_0_16px_rgba(59,130,246,0.6)]`}
              />
              <StepRow step={step} flip={i % 2 === 1} />
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

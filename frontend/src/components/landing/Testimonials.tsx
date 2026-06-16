import type { CSSProperties } from "react";
import SectionHeading from "./SectionHeading";
import Reveal from "./primitives/Reveal";

interface Testimonial {
  quote: string;
  name: string;
  role: string;
  company: string;
  initials: string;
  color: string;
  metric: string;
}

const TESTIMONIALS: Testimonial[] = [
  {
    quote:
      "We booked 18 qualified meetings in our first week — without adding a single SDR.",
    name: "Sarah R.",
    role: "Head of Sales",
    company: "Finlo",
    initials: "SR",
    color: "#a78bfa",
    metric: "+18 meetings / wk",
  },
  {
    quote:
      "The agents handle objections better than half my team. Connect rates jumped overnight.",
    name: "Marcus T.",
    role: "VP Revenue",
    company: "Northbeam",
    initials: "MT",
    color: "#3b82f6",
    metric: "2.4× connect rate",
  },
  {
    quote:
      "Every call is transcribed, scored, and synced to HubSpot. Our reps just show up to booked demos.",
    name: "Priya N.",
    role: "RevOps Lead",
    company: "Cadence",
    initials: "PN",
    color: "#22d3ee",
    metric: "100% CRM coverage",
  },
  {
    quote:
      "We scaled outbound 5× while keeping our team flat. The ROI was obvious in a month.",
    name: "Daniel K.",
    role: "Founder",
    company: "Loophole",
    initials: "DK",
    color: "#34d399",
    metric: "5× outbound volume",
  },
  {
    quote:
      "It feels like having a tireless SDR fleet that never forgets a follow-up.",
    name: "Elena V.",
    role: "Demand Gen",
    company: "Brightpath",
    initials: "EV",
    color: "#f472b6",
    metric: "+37% pipeline",
  },
  {
    quote:
      "Ramp time for new campaigns went from weeks to a single afternoon. Genuinely wild.",
    name: "James O.",
    role: "Growth Lead",
    company: "Vantage",
    initials: "JO",
    color: "#60a5fa",
    metric: "−90% ramp time",
  },
  {
    quote:
      "Our calendars stay full and the call summaries are sharper than what my team used to write.",
    name: "Aisha M.",
    role: "CRO",
    company: "Latch",
    initials: "AM",
    color: "#fbbf24",
    metric: "3× booked demos",
  },
  {
    quote:
      "We replaced three point tools with one agent stack. Cleaner data, lower spend, happier reps.",
    name: "Tom B.",
    role: "Ops Director",
    company: "Kindred",
    initials: "TB",
    color: "#f87171",
    metric: "−42% tool spend",
  },
  {
    quote:
      "The voice agents sound human enough that prospects keep thanking us for the great call.",
    name: "Lena F.",
    role: "Sales Manager",
    company: "Orbit",
    initials: "LF",
    color: "#c084fc",
    metric: "4.8★ call rating",
  },
  {
    quote:
      "Pipeline coverage doubled in a quarter and forecasting finally feels trustworthy.",
    name: "Ravi P.",
    role: "VP Sales",
    company: "Sequel",
    initials: "RP",
    color: "#2dd4bf",
    metric: "2× pipeline coverage",
  },
  {
    quote:
      "Follow-ups that used to slip through the cracks now run themselves around the clock.",
    name: "Nina S.",
    role: "Account Exec",
    company: "Mosaic",
    initials: "NS",
    color: "#38bdf8",
    metric: "24/7 follow-up",
  },
  {
    quote:
      "Onboarding took an afternoon and we saw our first booked meeting before lunch the next day.",
    name: "Carlos D.",
    role: "Founder",
    company: "Relay",
    initials: "CD",
    color: "#a3e635",
    metric: "<1 day to value",
  },
  {
    quote:
      "Reps spend their time closing instead of dialing. Morale and quota attainment both jumped.",
    name: "Grace H.",
    role: "Sales Director",
    company: "Polaris",
    initials: "GH",
    color: "#fb923c",
    metric: "+28% quota attain",
  },
  {
    quote:
      "The handoffs to live reps are seamless — context is always there, nothing gets dropped.",
    name: "Omar Z.",
    role: "RevOps",
    company: "Driftwood",
    initials: "OZ",
    color: "#818cf8",
    metric: "0 dropped handoffs",
  },
  {
    quote:
      "We finally have a system of record for every conversation, not just the ones reps log.",
    name: "Maya L.",
    role: "Head of GTM",
    company: "Northwind",
    initials: "ML",
    color: "#f472b6",
    metric: "100% logged calls",
  },
  {
    quote:
      "It's the cheapest, hardest-working teammate we've ever hired — and it never takes a day off.",
    name: "Ethan W.",
    role: "CEO",
    company: "Ferrous",
    initials: "EW",
    color: "#22d3ee",
    metric: "−63% cost / meeting",
  },
];

function Card({ t }: { t: Testimonial }) {
  return (
    <figure className="group/card flex h-[184px] w-[260px] sm:w-[288px] shrink-0 flex-col rounded-xl border border-white/[0.08] bg-white/[0.025] backdrop-blur-xl p-5 mx-2 transition-all duration-300 ease-out will-change-transform hover:-translate-y-1 hover:scale-[1.03] hover:border-blue-400/40 hover:bg-white/[0.05] hover:shadow-[0_20px_50px_-18px_rgba(59,130,246,0.45)]">
      <div className="flex gap-0.5 mb-3">
        {Array.from({ length: 5 }).map((_, i) => (
          <svg key={i} width="12" height="12" viewBox="0 0 24 24" fill="#fbbf24">
            <path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z" />
          </svg>
        ))}
      </div>
      <blockquote className="flex-1 text-[13px] text-white/75 leading-relaxed line-clamp-3 overflow-hidden">
        "{t.quote}"
      </blockquote>
      <figcaption className="mt-4 flex items-center gap-2.5">
        <span
          className="flex items-center justify-center w-8 h-8 rounded-full text-[10px] font-semibold shrink-0"
          style={{ background: `${t.color}33`, border: `1px solid ${t.color}66`, color: t.color }}
        >
          {t.initials}
        </span>
        <div className="min-w-0">
          <div className="text-[12.5px] text-white/85 font-medium truncate leading-tight">{t.name}</div>
          <div className="text-[11px] text-white/40 truncate">{t.company}</div>
        </div>
      </figcaption>
    </figure>
  );
}

function MarqueeRow({
  items,
  reverse = false,
  duration,
}: {
  items: Testimonial[];
  reverse?: boolean;
  duration: number;
}) {
  // Duplicate the row so translateX(-50%) loops seamlessly with no visible jump.
  const loop = [...items, ...items];

  return (
    <div className="marquee-row relative overflow-hidden">
      <div
        className="marquee-track"
        data-reverse={reverse}
        style={{ "--marquee-duration": `${duration}s` } as CSSProperties}
      >
        {loop.map((t, i) => (
          <Card key={`${t.name}-${i}`} t={t} />
        ))}
      </div>
    </div>
  );
}

export default function Testimonials() {
  const half = Math.ceil(TESTIMONIALS.length / 2);
  const rowOne = TESTIMONIALS.slice(0, half);
  const rowTwo = TESTIMONIALS.slice(half);

  return (
    <section className="relative z-10 py-20 sm:py-28 overflow-hidden">
      <div className="px-4 sm:px-6 lg:px-8">
        <SectionHeading
          eyebrow="Customers"
          title="Loved by modern revenue teams"
          subtitle="Teams use Tellaigent to scale outbound, lift connect rates, and fill calendars with qualified meetings."
          className="mb-14 sm:mb-16"
        />
      </div>

      <Reveal className="relative">
        {/* edge fades */}
        <div className="pointer-events-none absolute inset-y-0 left-0 w-16 sm:w-32 z-10 bg-gradient-to-r from-[#05060f] via-[#05060f]/80 to-transparent" />
        <div className="pointer-events-none absolute inset-y-0 right-0 w-16 sm:w-32 z-10 bg-gradient-to-l from-[#05060f] via-[#05060f]/80 to-transparent" />

        <div className="flex flex-col gap-5 py-1">
          {/* Row one: right → left */}
          <MarqueeRow items={rowOne} duration={52} />
          {/* Row two: left → right, slower for a layered, dynamic feel */}
          <MarqueeRow items={rowTwo} reverse duration={64} />
        </div>
      </Reveal>
    </section>
  );
}

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Plus } from "lucide-react";
import SectionHeading from "./SectionHeading";
import Reveal from "./primitives/Reveal";

const FAQS = [
  {
    q: "How do the AI voice agents actually sound?",
    a: "Tellaigent uses low-latency, natural-sounding voice models that listen, pause, and respond in real time. Most prospects can't tell they're speaking with an AI — and agents adapt their pitch based on each response.",
  },
  {
    q: "How does qualification work?",
    a: "You define your ICP and qualification rules during campaign setup. On every call, the agent scores the prospect against those rules, captures objections and intent, and only books meetings that meet your criteria.",
  },
  {
    q: "Which CRMs and calendars do you integrate with?",
    a: "We integrate natively with HubSpot and Salesforce for two-way sync, and book directly into Google Calendar and Outlook. Contacts, notes, transcripts, and next steps are written back automatically.",
  },
  {
    q: "Can I run multiple agents and campaigns at once?",
    a: "Yes. You can orchestrate fleets of agents across multiple campaigns, accounts, and time zones simultaneously, with dialing windows and retry logic handled for you.",
  },
  {
    q: "Is my data secure?",
    a: "Security is built in by default — encryption in transit and at rest, role-based access control, and SOC 2-ready processes. Your conversation data is never used to train third-party models.",
  },
  {
    q: "How quickly can I launch my first campaign?",
    a: "Most teams launch their first campaign in under an hour: define your ICP and rules, connect your CRM and calendar, upload a list, and your agents start dialing.",
  },
];

function Item({ q, a, index }: { q: string; a: string; index: number }) {
  const [open, setOpen] = useState(false);
  return (
    <Reveal delay={index * 0.04}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full text-left rounded-2xl border border-white/[0.08] bg-white/[0.025] backdrop-blur-xl px-5 sm:px-6 py-5 transition-colors duration-300 hover:border-white/15"
      >
        <div className="flex items-center justify-between gap-4">
          <span className="text-[15px] sm:text-[16px] font-medium text-white/90">
            {q}
          </span>
          <motion.span
            animate={{ rotate: open ? 45 : 0 }}
            transition={{ duration: 0.25 }}
            className="flex items-center justify-center w-7 h-7 rounded-lg border border-white/10 text-blue-300 shrink-0"
          >
            <Plus className="w-4 h-4" />
          </motion.span>
        </div>
        <AnimatePresence initial={false}>
          {open && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.3, ease: [0.21, 0.47, 0.32, 0.98] }}
              className="overflow-hidden"
            >
              <p className="text-[14px] text-white/50 leading-relaxed pt-4 max-w-[640px]">
                {a}
              </p>
            </motion.div>
          )}
        </AnimatePresence>
      </button>
    </Reveal>
  );
}

export default function FAQ() {
  return (
    <section
      id="faq"
      className="relative z-10 px-4 sm:px-6 lg:px-8 py-20 sm:py-28 scroll-mt-20"
    >
      <div className="mx-auto max-w-[820px]">
        <SectionHeading
          eyebrow="FAQ"
          title="Questions, answered"
          subtitle="Everything you need to know about running AI-powered outbound with Tellaigent."
          className="mb-14 sm:mb-16"
        />
        <div className="flex flex-col gap-3">
          {FAQS.map((f, i) => (
            <Item key={f.q} q={f.q} a={f.a} index={i} />
          ))}
        </div>
      </div>
    </section>
  );
}

import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import Reveal from "./primitives/Reveal";
import { serif } from "./primitives/theme";

export default function FinalCTA() {
  return (
    <section className="relative z-10 px-4 sm:px-6 lg:px-8 pt-10 pb-24 sm:pb-32">
      <Reveal className="mx-auto max-w-[1100px]">
        <div
          className="relative overflow-hidden rounded-[28px] border border-white/[0.08] px-6 sm:px-12 lg:px-16 py-16 sm:py-24 text-center"
          style={{
            background:
              "radial-gradient(120% 140% at 50% 0%, rgba(37,99,235,0.22) 0%, rgba(124,58,237,0.12) 45%, rgba(255,255,255,0.015) 100%)",
          }}
        >
          {/* animated glows */}
          <motion.div
            aria-hidden
            className="absolute pointer-events-none"
            style={{
              top: "-30%",
              left: "20%",
              width: 480,
              height: 360,
              borderRadius: "50%",
              background: "radial-gradient(circle, rgba(59,130,246,0.4) 0%, transparent 70%)",
              filter: "blur(60px)",
            }}
            animate={{ x: [0, 40, 0], opacity: [0.6, 0.9, 0.6] }}
            transition={{ duration: 9, repeat: Infinity, ease: "easeInOut" }}
          />
          <motion.div
            aria-hidden
            className="absolute pointer-events-none"
            style={{
              bottom: "-40%",
              right: "15%",
              width: 460,
              height: 360,
              borderRadius: "50%",
              background: "radial-gradient(circle, rgba(167,139,250,0.35) 0%, transparent 70%)",
              filter: "blur(70px)",
            }}
            animate={{ x: [0, -40, 0], opacity: [0.5, 0.85, 0.5] }}
            transition={{ duration: 11, repeat: Infinity, ease: "easeInOut" }}
          />
          {/* grid texture */}
          <div
            className="absolute inset-0 pointer-events-none opacity-[0.06]"
            style={{
              backgroundImage:
                "linear-gradient(to right, #fff 1px, transparent 1px), linear-gradient(to bottom, #fff 1px, transparent 1px)",
              backgroundSize: "48px 48px",
              maskImage: "radial-gradient(100% 100% at 50% 0%, #000, transparent 70%)",
              WebkitMaskImage: "radial-gradient(100% 100% at 50% 0%, #000, transparent 70%)",
            }}
          />

          <div className="relative">
            <h2
              className="text-[30px] sm:text-[44px] lg:text-[52px] leading-[1.06] font-bold text-white max-w-[680px] mx-auto tracking-tight"
              style={serif}
            >
              Ready to automate outbound at scale?
            </h2>
            <p className="mt-5 text-[15px] sm:text-[17px] text-white/55 max-w-[520px] mx-auto leading-relaxed">
              Launch AI-powered voice agents that qualify prospects and book
              meetings automatically.
            </p>
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-center gap-3 mt-9">
              <a
                href="https://tellaigent.ai"
                target="_blank"
                rel="noopener noreferrer"
                className="px-8 py-3.5 rounded-xl text-[14px] font-semibold text-white bg-blue-600 hover:bg-blue-500 transition-all hover:scale-[1.02] active:scale-[0.99] text-center"
                style={{ boxShadow: "0 12px 40px -8px rgba(37,99,235,0.7)" }}
              >
                Book a demo →
              </a>
              <Link
                to="/signup"
                className="px-8 py-3.5 rounded-xl text-[14px] font-medium text-white border border-white/20 hover:border-white/40 hover:bg-white/[0.05] transition-all text-center"
              >
                Start your first campaign
              </Link>
            </div>
          </div>
        </div>
      </Reveal>
    </section>
  );
}

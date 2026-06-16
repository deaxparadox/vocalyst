import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { Menu, X } from "lucide-react";
import Logo from "@/components/branding/Logo";

const NAV_LINKS = [
  { label: "Features", href: "#features" },
  { label: "How it works", href: "#how-it-works" },
  { label: "Why Tellaigent", href: "#why" },
  { label: "FAQ", href: "#faq" },
];

export default function Navbar() {
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Lock body scroll while the mobile drawer is open.
  useEffect(() => {
    document.body.style.overflow = open ? "hidden" : "";
    return () => {
      document.body.style.overflow = "";
    };
  }, [open]);

  return (
    <motion.header
      initial={{ y: -24, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.5, ease: [0.21, 0.47, 0.32, 0.98] }}
      className={`fixed inset-x-0 top-0 z-50 transition-all duration-300 ${
        scrolled || open
          ? "border-b border-white/[0.08] bg-[#05060f]/80 backdrop-blur-lg shadow-[0_8px_30px_-12px_rgba(0,0,0,0.7)]"
          : "border-b border-transparent bg-transparent"
      }`}
    >
      <div className="mx-auto max-w-[1200px] flex items-center justify-between gap-6 px-4 sm:px-6 lg:px-8 h-16">
        <Logo variant="light" to="#top" priority height={44} />

        {/* Desktop links */}
        <nav className="hidden md:flex items-center gap-1">
          {NAV_LINKS.map((l) => (
            <a
              key={l.label}
              href={l.href}
              className="relative px-3 py-2 text-[13px] text-white/55 hover:text-white transition-colors font-medium group"
            >
              {l.label}
              <span className="absolute bottom-1 left-3 right-3 h-px bg-blue-400/70 scale-x-0 group-hover:scale-x-100 transition-transform origin-left" />
            </a>
          ))}
        </nav>

        <div className="hidden sm:flex items-center gap-2">
          <Link
            to="/login"
            className="px-3 py-2 text-[13px] text-white/60 hover:text-white transition-colors rounded-lg hover:bg-white/[0.05] font-medium"
          >
            Login
          </Link>
          <Link
            to="/signup"
            className="px-4 py-2 text-[13px] font-semibold text-white rounded-lg bg-blue-600 hover:bg-blue-500 transition-all hover:scale-[1.03] active:scale-[0.98]"
            style={{ boxShadow: "0 0 22px rgba(37,99,235,0.45)" }}
          >
            Book a demo
          </Link>
        </div>

        {/* Mobile toggle */}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-label="Toggle menu"
          className="sm:hidden flex items-center justify-center w-9 h-9 rounded-lg border border-white/10 text-white/70 hover:bg-white/[0.05]"
        >
          {open ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
        </button>
      </div>

      {/* Mobile drawer */}
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.25 }}
            className="sm:hidden overflow-hidden border-t border-white/[0.07] bg-[#05060f]/95 backdrop-blur-xl"
          >
            <div className="px-4 py-4 flex flex-col gap-1">
              {NAV_LINKS.map((l) => (
                <a
                  key={l.label}
                  href={l.href}
                  onClick={() => setOpen(false)}
                  className="px-3 py-2.5 text-[14px] text-white/70 hover:text-white hover:bg-white/[0.05] rounded-lg transition-colors font-medium"
                >
                  {l.label}
                </a>
              ))}
              <div className="h-px bg-white/[0.07] my-2" />
              <Link
                to="/login"
                className="px-3 py-2.5 text-[14px] text-white/70 hover:bg-white/[0.05] rounded-lg font-medium"
              >
                Login
              </Link>
              <Link
                to="/signup"
                className="px-3 py-2.5 text-[14px] font-semibold text-white text-center rounded-lg bg-blue-600 hover:bg-blue-500 transition-colors"
                style={{ boxShadow: "0 0 22px rgba(37,99,235,0.45)" }}
              >
                Book a demo
              </Link>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.header>
  );
}

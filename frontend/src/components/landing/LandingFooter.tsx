import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Mail, MapPin } from "lucide-react";
import { mono } from "./primitives/theme";
import Logo from "@/components/branding/Logo";

interface FooterLink {
  label: string;
  to?: string;
  href?: string;
}

interface FooterColumn {
  title: string;
  links: FooterLink[];
}

const COLUMNS: FooterColumn[] = [
  {
    title: "Product",
    links: [
      { label: "Features", to: "/#features" },
      { label: "How it works", to: "/#how-it-works" },
      { label: "Why Tellaigent", to: "/#why" },
      { label: "Pricing", href: "https://tellaigent.ai" },
    ],
  },
  {
    title: "Resources",
    links: [
      { label: "Documentation", to: "/documentation" },
      { label: "API reference", to: "/documentation" },
      { label: "Guides", to: "/documentation" },
      { label: "FAQ", to: "/#faq" },
    ],
  },
  {
    title: "Company",
    links: [
      { label: "About", href: "https://tellaigent.ai" },
      { label: "Careers", href: "https://tellaigent.ai" },
      { label: "Blog", href: "https://tellaigent.ai" },
      { label: "Contact", href: "mailto:alex.buckley@aifuturegroup.ai" },
    ],
  },
  {
    title: "Legal",
    links: [
      { label: "Privacy Policy", href: "https://tellaigent.ai" },
      { label: "Terms of Service", href: "https://tellaigent.ai" },
      { label: "Security", href: "https://tellaigent.ai" },
      { label: "Status", href: "https://tellaigent.ai" },
    ],
  },
];

const SOCIALS: { label: string; href: string; icon: ReactNode }[] = [
  {
    label: "X",
    href: "https://tellaigent.ai",
    icon: (
      <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
        <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
      </svg>
    ),
  },
  {
    label: "LinkedIn",
    href: "https://tellaigent.ai",
    icon: (
      <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
        <path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 0 1-2.063-2.065 2.064 2.064 0 1 1 2.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z" />
      </svg>
    ),
  },
  {
    label: "GitHub",
    href: "https://tellaigent.ai",
    icon: (
      <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
        <path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.083-.729.083-.729 1.205.084 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.107-.775.418-1.305.762-1.604-2.665-.305-5.467-1.334-5.467-5.931 0-1.311.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.322 3.301 1.23A11.509 11.509 0 0 1 12 5.803c1.02.005 2.047.138 3.006.404 2.291-1.552 3.297-1.23 3.297-1.23.653 1.653.242 2.874.118 3.176.77.84 1.235 1.91 1.235 3.221 0 4.609-2.807 5.624-5.479 5.921.43.372.823 1.102.823 2.222 0 1.606-.014 2.898-.014 3.293 0 .322.216.694.825.576C20.565 22.092 24 17.595 24 12.297c0-6.627-5.373-12-12-12" />
      </svg>
    ),
  },
];

function FooterLinkItem({ link }: { link: FooterLink }) {
  const className =
    "group/link inline-flex items-center text-[13px] text-white/40 hover:text-white transition-colors duration-200";
  const content = (
    <span className="relative">
      {link.label}
      <span className="absolute -bottom-0.5 left-0 h-px w-0 bg-blue-400/70 transition-all duration-300 group-hover/link:w-full" />
    </span>
  );
  if (link.to) {
    return (
      <Link to={link.to} className={className}>
        {content}
      </Link>
    );
  }
  const external = link.href?.startsWith("http");
  return (
    <a
      href={link.href}
      className={className}
      {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
    >
      {content}
    </a>
  );
}

export default function LandingFooter() {
  const year = new Date().getFullYear();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);

  return (
    <footer className="relative z-10 border-t border-white/[0.07] bg-white/[0.012]">
      <div className="mx-auto max-w-[1200px] px-5 sm:px-8 lg:px-10 pt-16 pb-10">
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-12 gap-x-6 gap-y-10">
          {/* Brand + newsletter */}
          <div className="col-span-2 sm:col-span-3 lg:col-span-4 lg:pr-8">
            <div className="mb-4">
              <Logo variant="light" to="/" height={40} />
            </div>
            <p className="text-[13px] text-white/40 leading-relaxed max-w-[300px]">
              AI voice agents that engage prospects, qualify leads, and book
              meetings automatically — outbound that runs itself.
            </p>

            {/* Newsletter */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (email.trim()) setSent(true);
              }}
              className="mt-6 max-w-[320px]"
            >
              <label className="text-[11px] uppercase tracking-[0.16em] text-white/45 font-semibold" style={mono}>
                Stay in the loop
              </label>
              <div className="mt-2.5 flex items-center gap-2 rounded-xl border border-white/[0.1] bg-white/[0.03] p-1 pl-3 focus-within:border-blue-400/40 transition-colors">
                <Mail className="w-4 h-4 text-white/30 shrink-0" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setSent(false);
                  }}
                  placeholder="alex.buckley@aifuturegroup.ai"
                  className="flex-1 min-w-0 bg-transparent text-[13px] text-white placeholder-white/25 outline-none"
                />
                <button
                  type="submit"
                  aria-label="Subscribe"
                  className="flex items-center justify-center w-8 h-8 rounded-lg bg-blue-600 hover:bg-blue-500 text-white transition-colors shrink-0"
                >
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
              <p className="mt-2 text-[11px] h-3 text-emerald-300/80">
                {sent ? "Thanks — you're on the list." : ""}
              </p>
            </form>

            {/* Socials */}
            <div className="flex items-center gap-2.5 mt-5">
              {SOCIALS.map((s) => (
                <a
                  key={s.label}
                  href={s.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={s.label}
                  className="flex items-center justify-center w-9 h-9 rounded-lg border border-white/[0.08] bg-white/[0.02] text-white/40 hover:text-white hover:border-blue-500/30 hover:bg-blue-500/[0.08] transition-all duration-200 hover:-translate-y-0.5"
                >
                  {s.icon}
                </a>
              ))}
            </div>
          </div>

          {/* Link columns */}
          {COLUMNS.map((col) => (
            <div key={col.title} className="lg:col-span-2">
              <h3 className="text-[11px] uppercase tracking-[0.16em] text-white/45 font-semibold mb-4" style={mono}>
                {col.title}
              </h3>
              <ul className="space-y-2.5">
                {col.links.map((link) => (
                  <li key={link.label}>
                    <FooterLinkItem link={link} />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        {/* Contact strip */}
        <div className="mt-12 flex flex-wrap items-center gap-x-6 gap-y-2 text-[12px] text-white/40">
          <a href="mailto:alex.buckley@aifuturegroup.ai" className="inline-flex items-center gap-1.5 hover:text-white/70 transition-colors">
            <Mail className="w-3.5 h-3.5" />
            alex.buckley@aifuturegroup.ai
          </a>
          <span className="inline-flex items-center gap-1.5">
            <MapPin className="w-3.5 h-3.5" />
            London, United Kingdom
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-[6px] h-[6px] rounded-full bg-emerald-400 animate-pulse" />
            All systems operational
          </span>
        </div>

        {/* Divider */}
        <div className="mt-8 mb-6 h-px bg-gradient-to-r from-transparent via-white/[0.08] to-transparent" />

        {/* Bottom bar */}
        <div className="flex flex-col-reverse sm:flex-row items-center justify-between gap-4 text-[12px] text-white/30">
          <div className="flex items-center gap-2 text-center sm:text-left">
            <span>© {year} Tellaigent.</span>
            <span className="text-white/12">·</span>
            <span>
              Provided by{" "}
              <a
                href="https://tellaigent.ai"
                target="_blank"
                rel="noopener noreferrer"
                className="hover:text-white/55 transition-colors underline underline-offset-2 decoration-white/15"
              >
                AI Future Group Ltd.
              </a>
            </span>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2">
            {[
              { label: "Privacy", href: "https://tellaigent.ai" },
              { label: "Terms", href: "https://tellaigent.ai" },
              { label: "Contact", href: "mailto:alex.buckley@aifuturegroup.ai" },
            ].map((l) => {
              const external = l.href.startsWith("http");
              return (
                <a
                  key={l.label}
                  href={l.href}
                  {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
                  className="hover:text-white/70 transition-colors duration-200"
                >
                  {l.label}
                </a>
              );
            })}
          </div>
        </div>
      </div>
    </footer>
  );
}

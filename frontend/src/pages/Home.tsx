import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import Navbar from "@/components/landing/Navbar";
import Hero from "@/components/landing/Hero";
import Metrics from "@/components/landing/Metrics";
import HowItWorks from "@/components/landing/HowItWorks";
import Features from "@/components/landing/Features";
import BentoGrid from "@/components/landing/BentoGrid";
import LiveShowcase from "@/components/landing/LiveShowcase";
import Testimonials from "@/components/landing/Testimonials";
import FAQ from "@/components/landing/FAQ";
import FinalCTA from "@/components/landing/FinalCTA";
import LandingFooter from "@/components/landing/LandingFooter";

export default function Home() {
  const location = useLocation();

  useEffect(() => {
    if (location.pathname !== "/" || !location.hash) return;
    const id = location.hash.slice(1);
    let cancelled = false;

    const scrollToSection = () => {
      if (cancelled) return true;
      const el = document.getElementById(id);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "start" });
        return true;
      }
      return false;
    };

    if (scrollToSection()) {
      return () => {
        cancelled = true;
      };
    }

    const frame = requestAnimationFrame(() => {
      scrollToSection();
    });
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
    };
  }, [location.pathname, location.hash]);

  return (
    <div className="lp relative min-h-screen bg-[#05060f] text-white/80 overflow-x-hidden font-sans antialiased">
      {/* Global dark background: dot grid + brand glows */}
      <div className="pointer-events-none fixed inset-0 z-0">
        {/* dot grid */}
        <div
          className="absolute inset-0"
          style={{
            backgroundImage:
              "radial-gradient(rgba(255,255,255,0.05) 1px, transparent 1px)",
            backgroundSize: "28px 28px",
            maskImage:
              "radial-gradient(120% 90% at 50% 0%, #000 0%, transparent 70%)",
            WebkitMaskImage:
              "radial-gradient(120% 90% at 50% 0%, #000 0%, transparent 70%)",
          }}
        />
        {/* top glow */}
        <div
          className="absolute"
          style={{
            top: "-220px",
            left: "50%",
            transform: "translateX(-50%)",
            width: 1000,
            height: 700,
            borderRadius: "50%",
            background:
              "radial-gradient(circle, rgba(37,99,235,0.16) 0%, transparent 70%)",
            filter: "blur(70px)",
          }}
        />
        <div
          className="absolute"
          style={{
            top: "40px",
            right: "-120px",
            width: 460,
            height: 460,
            borderRadius: "50%",
            background:
              "radial-gradient(circle, rgba(124,58,237,0.12) 0%, transparent 70%)",
            filter: "blur(80px)",
          }}
        />
      </div>

      <Navbar />
      {/* Spacer offsets the fixed navbar height so content never hides behind it. */}
      <div aria-hidden className="h-16" />

      <main className="relative z-10">
        <Hero />
        {/* <Metrics /> */}
        <HowItWorks />
        <Features />
        <BentoGrid />
        <LiveShowcase />
        {/* <Testimonials /> */}
        <FAQ />
        <FinalCTA />
      </main>

      <LandingFooter />
    </div>
  );
}

import { Link } from "react-router-dom";
import { useEffect, useRef } from "react";

export default function Home() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;

    const dots: { x: number; y: number; vx: number; vy: number; r: number; o: number }[] = [];
    for (let i = 0; i < 55; i++) {
      dots.push({
        x: Math.random() * canvas.width,
        y: Math.random() * canvas.height,
        vx: (Math.random() - 0.5) * 0.25,
        vy: (Math.random() - 0.5) * 0.25,
        r: Math.random() * 1.2 + 0.4,
        o: Math.random() * 0.3 + 0.08,
      });
    }

    let raf: number;
    function draw() {
      if (!ctx || !canvas) return;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (const d of dots) {
        d.x += d.vx;
        d.y += d.vy;
        if (d.x < 0 || d.x > canvas.width) d.vx *= -1;
        if (d.y < 0 || d.y > canvas.height) d.vy *= -1;
        ctx.beginPath();
        ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(37,99,235,${d.o})`;
        ctx.fill();
      }
      for (let i = 0; i < dots.length; i++) {
        for (let j = i + 1; j < dots.length; j++) {
          const dx = dots[i].x - dots[j].x;
          const dy = dots[i].y - dots[j].y;
          const dist = Math.sqrt(dx * dx + dy * dy);
          if (dist < 130) {
            ctx.beginPath();
            ctx.moveTo(dots[i].x, dots[i].y);
            ctx.lineTo(dots[j].x, dots[j].y);
            ctx.strokeStyle = `rgba(37,99,235,${0.07 * (1 - dist / 130)})`;
            ctx.lineWidth = 0.5;
            ctx.stroke();
          }
        }
      }
      raf = requestAnimationFrame(draw);
    }
    draw();

    const onResize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    window.addEventListener("resize", onResize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
    };
  }, []);

  return (
    <div className="relative min-h-screen bg-[#05050a] overflow-hidden font-sans">
      {/* Animated particle canvas */}
      <canvas
        ref={canvasRef}
        className="absolute inset-0 w-full h-full pointer-events-none"
      />

      {/* Glow orbs */}
      <div
        className="absolute pointer-events-none"
        style={{
          top: "-8%",
          left: "30%",
          width: 700,
          height: 700,
          borderRadius: "50%",
          background: "radial-gradient(circle, rgba(37,99,235,0.13) 0%, transparent 70%)",
          filter: "blur(40px)",
        }}
      />
      <div
        className="absolute pointer-events-none"
        style={{
          top: "15%",
          right: "8%",
          width: 420,
          height: 420,
          borderRadius: "50%",
          background: "radial-gradient(circle, rgba(124,58,237,0.09) 0%, transparent 70%)",
          filter: "blur(60px)",
        }}
      />
      <div
        className="absolute pointer-events-none"
        style={{
          bottom: "10%",
          left: "5%",
          width: 380,
          height: 380,
          borderRadius: "50%",
          background: "radial-gradient(circle, rgba(37,99,235,0.07) 0%, transparent 70%)",
          filter: "blur(80px)",
        }}
      />

      {/* Top announcement banner */}
      <div className="relative z-10 flex items-center justify-center gap-2 px-4 py-2.5 border-b border-white/[0.04] bg-white/[0.015] text-[11px] sm:text-[12px] text-white/35">
        <span className="w-[5px] h-[5px] rounded-full bg-emerald-400 animate-pulse" />
        <span>AI Sales Automation Platform</span>
        <span className="text-white/15">·</span>
        <a
          href="https://www.aifuturegroup.ai"
          target="_blank"
          rel="noopener noreferrer"
          className="text-blue-400/80 hover:text-blue-300 transition-colors font-medium"
        >
          Visit AI Future Group →
        </a>
      </div>

      {/* Nav */}
      <header className="relative z-10 flex items-center justify-between gap-3 px-4 sm:px-6 lg:px-10 h-16 border-b border-white/[0.05]">
        <span
          className="text-sm font-semibold tracking-[0.18em] text-white/90"
          style={{ fontFamily: "'DM Mono', monospace" }}
        >
          AIF<span className="text-violet-400">F</span>ICIENT
        </span>

        {/* Nav links + CTA */}
        <nav className="flex items-center gap-1 sm:gap-2">
          <Link
            to="/documentation"
            className="hidden sm:inline-flex px-3 py-2 text-[13px] text-white/40 hover:text-white/75 transition-colors rounded-lg hover:bg-white/[0.04] font-medium"
          >
            Docs
          </Link>
          <Link
            to="/login"
            className="px-3 sm:px-4 py-2 text-[13px] text-white/50 hover:text-white/85 transition-colors rounded-lg hover:bg-white/[0.04] font-medium"
          >
            Login
          </Link>
          <Link
            to="/signup"
            className="ml-1 px-4 py-2 text-[13px] font-semibold text-white rounded-lg bg-blue-600 hover:bg-blue-500 transition-all hover:scale-[1.02] active:scale-[0.99]"
            style={{ boxShadow: "0 0 20px rgba(37,99,235,0.35)" }}
          >
            Get started
          </Link>
        </nav>
      </header>

      {/* Hero */}
      <section className="relative z-10 flex flex-col items-center justify-center text-center pt-20 sm:pt-28 lg:pt-32 pb-16 sm:pb-20 px-4 sm:px-6">

        {/* Badge */}
        <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full border border-blue-500/20 bg-blue-500/[0.06] mb-8 sm:mb-10">
          <span className="w-[5px] h-[5px] rounded-full bg-blue-400 animate-pulse" />
          <span className="text-[11px] sm:text-[12px] text-blue-300/90 font-medium tracking-wide">
            AI-powered outbound sales
          </span>
        </div>

        {/* Headline */}
        <h1
          className="text-[36px] sm:text-[50px] md:text-[62px] lg:text-[72px] leading-[1.05] font-bold text-white max-w-[760px] tracking-tight"
          style={{ fontFamily: "'DM Serif Display', serif" }}
        >
          Autonomous sales agents
          <br />
          for{" "}
          <span
            style={{
              background: "linear-gradient(135deg, #60a5fa 0%, #a78bfa 100%)",
              WebkitBackgroundClip: "text",
              WebkitTextFillColor: "transparent",
              backgroundClip: "text",
            }}
          >
            modern revenue teams.
          </span>
        </h1>

        <p className="mt-5 sm:mt-6 text-[15px] sm:text-[17px] text-white/35 max-w-[520px] leading-relaxed">
          Tellaigent helps B2B businesses automate outbound calling, qualification,
          follow-up and meeting booking using AI-powered sales agents.
        </p>

        {/* CTAs */}
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 mt-9 sm:mt-11 w-full max-w-[320px] sm:max-w-none sm:w-auto">
          <Link
            to="/signup"
            className="px-7 py-3.5 rounded-xl text-[14px] font-semibold text-white bg-blue-600 hover:bg-blue-500 transition-all hover:scale-[1.02] active:scale-[0.99] text-center"
            style={{ boxShadow: "0 4px 24px rgba(37,99,235,0.4)" }}
          >
            Get Started Free →
          </Link>
          <a
            href="https://www.aifuturegroup.ai"
            target="_blank"
            rel="noopener noreferrer"
            className="px-7 py-3.5 rounded-xl text-[14px] font-medium text-white/50 border border-white/[0.1] hover:border-white/20 hover:text-white/80 transition-all text-center hover:bg-white/[0.03]"
          >
            Learn more ↗
          </a>
        </div>

        {/* Social proof */}
        <div className="flex flex-wrap items-center justify-center gap-3 mt-10 sm:mt-12">
          <span className="text-[11px] text-white/20 uppercase tracking-widest mr-1">Trusted by</span>
          {["B2B SaaS", "Series A–C", "SDR Teams", "RevOps"].map((t) => (
            <span
              key={t}
              className="text-[11px] font-medium text-white/28 border border-white/[0.06] px-3 py-1 rounded-full"
            >
              {t}
            </span>
          ))}
        </div>
      </section>

      {/* Divider */}
      <div className="relative z-10 mx-5 sm:mx-8 lg:mx-12 h-px bg-gradient-to-r from-transparent via-white/[0.07] to-transparent mb-12 sm:mb-16" />

      {/* How it works */}
      <section className="relative z-10 mx-4 sm:mx-6 lg:mx-10 mb-16 sm:mb-20">
        <p
          className="text-[10px] text-white/25 uppercase tracking-[0.2em] font-semibold mb-8 text-center"
          style={{ fontFamily: "'DM Mono', monospace" }}
        >
          How it works
        </p>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 rounded-2xl overflow-hidden border border-white/[0.05]"
          style={{ background: "rgba(255,255,255,0.015)", backdropFilter: "blur(8px)" }}
        >
          {[
            {
              num: "01",
              title: "Define your campaign",
              desc: "Set your ICP, target accounts, messaging, qualification rules and meeting criteria.",
              icon: (
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
                  <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
                </svg>
              ),
            },
            {
              num: "02",
              title: "AI agents engage prospects",
              desc: "Tellaigent runs voice-led outbound conversations and adapts to prospect responses in real time.",
              icon: (
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z" />
                  <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                  <line x1="12" y1="19" x2="12" y2="23" />
                  <line x1="8" y1="23" x2="16" y2="23" />
                </svg>
              ),
            },
            {
              num: "03",
              title: "Qualify and capture insight",
              desc: "Every call outcome, objection, transcript and next step is captured for full visibility.",
              icon: (
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                  <polyline points="22 12 18 12 15 21 9 3 6 12 2 12" />
                </svg>
              ),
            },
            {
              num: "04",
              title: "Book valid meetings",
              desc: "Qualified prospects are routed into the right sales calendar with context for the human seller.",
              icon: (
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                  <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
                  <line x1="16" y1="2" x2="16" y2="6" />
                  <line x1="8" y1="2" x2="8" y2="6" />
                  <line x1="3" y1="10" x2="21" y2="10" />
                  <path d="M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01" />
                </svg>
              ),
            },
          ].map((step, i) => (
            <div
              key={i}
              className="p-6 sm:p-8 border-b lg:border-b-0 lg:border-r border-white/[0.05] last:border-b-0 lg:last:border-r-0 group transition-all duration-300"
              style={{ cursor: "default" }}
              onMouseEnter={(e) => { (e.currentTarget as HTMLElement).style.background = "rgba(37,99,235,0.04)"; }}
              onMouseLeave={(e) => { (e.currentTarget as HTMLElement).style.background = "transparent"; }}
            >
              <div className="w-8 h-8 rounded-lg bg-blue-500/10 border border-blue-500/15 flex items-center justify-center mb-5 text-blue-400/70">
                {step.icon}
              </div>
              <div
                className="text-[10px] font-semibold text-blue-500/50 mb-2 tracking-widest"
                style={{ fontFamily: "'DM Mono', monospace" }}
              >
                {step.num}
              </div>
              <div className="text-[14px] font-semibold text-white/85 mb-2">{step.title}</div>
              <div className="text-[13px] text-white/32 leading-relaxed">{step.desc}</div>
            </div>
          ))}
        </div>
      </section>

      {/* Footer */}
      <footer className="relative z-10 border-t border-white/[0.04] px-5 sm:px-8 lg:px-12 py-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3 opacity-30">
          <div style={{ width: 90, height: 16, overflow: "hidden", position: "relative" }}>
            <img
              src="/tellaigent-logo.png"
              alt="Tellaigent"
              draggable={false}
              style={{ width: 90, position: "absolute", top: -32, left: 0 }}
            />
          </div>
          <span className="text-[12px] text-white/18">
            Provided by{" "}
            <a
              href="https://www.aifuturegroup.ai"
              target="_blank"
              rel="noopener noreferrer"
              className="hover:text-white/35 transition-colors underline underline-offset-2"
            >
              AI Future Group Ltd.
            </a>
          </span>
        </div>
        <div className="flex flex-wrap gap-5 sm:gap-6">
          {["Privacy", "Terms", "Docs"].map((l) => (
            <span
              key={l}
              className="text-[12px] text-white/22 hover:text-white/50 cursor-pointer transition-colors"
            >
              {l}
            </span>
          ))}
        </div>
      </footer>
    </div>
  );
}

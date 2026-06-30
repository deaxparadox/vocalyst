import { useForm } from "react-hook-form";
import { useLocation, useNavigate, useSearchParams, Link } from "react-router-dom";
import { useEffect, useState } from "react";
import { useTheme } from "next-themes";
import { login, forgotPassword, formatAuthError } from "@/services/auth";
import { useAuth } from "@/store/auth";
import Logo from "@/components/branding/Logo";
import { getSafeRedirect, signupPathWithRedirect } from "@/lib/redirect";

type LoginForm = {
  email: string;
  password: string;
  rememberMe: boolean;
};

type ForgotForm = {
  forgotEmail: string;
};

export default function Login() {
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>();

  const {
    register: registerForgot,
    handleSubmit: handleForgotSubmit,
    formState: { isSubmitting: isForgotSubmitting },
    reset: resetForgotForm,
  } = useForm<ForgotForm>();

  const nav = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const setAuth = useAuth((s) => s.setAuth);
  const token = useAuth((s) => s.token);

  const redirectTo =
    getSafeRedirect(searchParams.get("redirect")) ??
    getSafeRedirect(location.state?.from?.pathname);

  useEffect(() => {
    if (token) {
      nav(redirectTo ?? "/dashboard", { replace: true });
    }
  }, [token, redirectTo, nav]);
  const { resolvedTheme } = useTheme();
  const logoVariant = resolvedTheme === "light" ? "dark" : "light";

  const [error, setError] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showForgot, setShowForgot] = useState(false);
  const [forgotSent, setForgotSent] = useState(false);
  const [forgotError, setForgotError] = useState("");

  const submit = async (data: LoginForm) => {
    setError("");
    try {
      const res = await login(data);
      setAuth(res.access_token, res.refresh_token);
      nav(redirectTo ?? "/dashboard", { replace: true });
    } catch (err) {
      setError(formatAuthError(err));
    }
  };

  const submitForgot = async (data: ForgotForm) => {
    setForgotError("");
    try {
      await forgotPassword(data.forgotEmail.trim().toLowerCase());
      setForgotSent(true);
    } catch (err) {
      setForgotError(formatAuthError(err));
    }
  };

  const closeForgot = () => {
    setShowForgot(false);
    setForgotSent(false);
    setForgotError("");
    resetForgotForm();
  };

  return (
    <div className="min-h-screen bg-background flex font-sans">

      {/* Left branding panel */}
      <div className="hidden lg:flex w-[380px] xl:w-[420px] flex-shrink-0 flex-col justify-between p-8 xl:p-10 border-r border-white/[0.05] relative overflow-hidden">
        <div
          className="absolute inset-0 pointer-events-none"
          style={{
            background:
              "radial-gradient(ellipse 80% 60% at 10% 90%, rgba(37,99,235,0.18) 0%, transparent 65%)",
          }}
        />
        <Logo variant={logoVariant} to="/" height={34} className="relative" />

        <div className="relative space-y-6">
          <p
            className="text-[13px] text-white/30 uppercase tracking-widest font-medium"
            style={{ fontFamily: "var(--font-sans)" }}
          >
            Secure platform access
          </p>
          <p className="text-[14px] text-white/40 leading-relaxed max-w-[280px]">
            Manage your campaigns, AI agents, call results, transcripts and meeting outcomes — all in one place.
          </p>
        </div>

        <p
          className="relative text-[13px] text-white/20 leading-relaxed"
        >
          Tellaigent is provided by{" "}
          <a
            href="https://tellaigent.ai"
            target="_blank"
            rel="noopener noreferrer"
            className="text-white/35 hover:text-white/55 transition-colors underline underline-offset-2"
          >
            AI Future Group Ltd.
          </a>
        </p>
      </div>

      {/* Right form panel */}
      <div className="flex-1 flex items-center justify-center px-4 sm:px-6 py-10 sm:py-14">
        <div className="w-full max-w-[380px]">

          {/* Mobile logo */}
          <div className="lg:hidden mb-8">
            <Logo variant={logoVariant} to="/" height={32} />
          </div>

          {/* ── Forgot Password panel ── */}
          {showForgot ? (
            <div>
              <button
                type="button"
                onClick={closeForgot}
                className="flex items-center gap-1.5 text-[12px] text-white/35 hover:text-white/60 transition-colors mb-6"
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M19 12H5M12 5l-7 7 7 7" />
                </svg>
                Back to sign in
              </button>

              <h1
                className="text-[26px] font-semibold text-white leading-tight mb-1"
                style={{ fontFamily: "var(--font-sans)" }}
              >
                Reset your password
              </h1>
              <p className="text-[13px] text-white/40 mb-8">
                Enter your email and we'll send you a reset link.
              </p>

              {forgotSent ? (
                <div className="px-4 py-4 rounded-[10px] bg-blue-500/10 border border-blue-500/25 text-[13px] text-blue-300 leading-relaxed">
                  <p className="font-medium mb-1">Check your inbox</p>
                  <p className="text-blue-300/70">
                    If that email is registered, a reset link has been sent. It expires in 1 hour.
                  </p>
                  <button
                    type="button"
                    onClick={closeForgot}
                    className="mt-4 w-full bg-blue-600 hover:bg-blue-500 text-white text-[13px] font-semibold py-2.5 rounded-[9px] transition-all"
                  >
                    Back to sign in
                  </button>
                </div>
              ) : (
                <form onSubmit={handleForgotSubmit(submitForgot)} noValidate>
                  <div className="mb-4">
                    <label className="block text-[11px] font-medium text-white/40 tracking-wide mb-1.5">
                      Email address
                    </label>
                    <input
                      type="email"
                      placeholder="you@company.com"
                      autoComplete="email"
                      className="w-full bg-white/[0.04] border border-white/[0.08] rounded-[8px] px-3 py-2.5 text-[13px] text-white placeholder-white/20 outline-none transition-all focus:border-blue-500/50 focus:ring-2 focus:ring-blue-500/10"
                      {...registerForgot("forgotEmail", { required: true })}
                    />
                  </div>

                  {forgotError && (
                    <div className="mb-4 px-3 py-2.5 rounded-[8px] bg-red-500/8 border border-red-500/20 text-[12px] text-red-400">
                      {forgotError}
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={isForgotSubmitting}
                    className="w-full bg-blue-600 hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed text-white text-[14px] font-semibold py-2.5 rounded-[9px] transition-all hover:scale-[1.01] active:scale-[0.99]"
                  >
                    {isForgotSubmitting ? (
                      <span className="flex items-center justify-center gap-2">
                        <svg className="animate-spin w-4 h-4" viewBox="0 0 24 24" fill="none">
                          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" />
                          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
                        </svg>
                        Sending…
                      </span>
                    ) : (
                      "Send reset link →"
                    )}
                  </button>
                </form>
              )}
            </div>
          ) : (
            /* ── Login panel ── */
            <div>
              <p
                className="text-[11px] text-white/30 uppercase tracking-widest font-medium mb-5"
                style={{ fontFamily: "var(--font-sans)" }}
              >
                Secure platform access
              </p>

              <h1
                className="text-[28px] font-semibold text-white leading-tight mb-1"
                style={{ fontFamily: "var(--font-sans)" }}
              >
                Log in to Tellaigent
              </h1>
              <p className="text-[13px] text-white/40 mb-8">
                Access your campaigns, AI agents, call results, transcripts and meeting outcomes.
              </p>

              <form onSubmit={handleSubmit(submit)} noValidate>
                {/* Email */}
                <div className="mb-3">
                  <label className="block text-[11px] font-medium text-white/40 tracking-wide mb-1.5">
                    Email address
                  </label>
                  <input
                    type="email"
                    placeholder="you@company.com"
                    autoComplete="email"
                    className={`w-full bg-white/[0.04] border rounded-[8px] px-3 py-2.5 text-[13px] text-white placeholder-white/20 outline-none transition-all
                      ${errors.email
                        ? "border-red-500/50 focus:border-red-500/70 focus:ring-2 focus:ring-red-500/10"
                        : "border-white/[0.08] focus:border-blue-500/50 focus:ring-2 focus:ring-blue-500/10"
                      }`}
                    {...register("email", { required: true })}
                  />
                </div>

                {/* Password */}
                <div className="mb-4">
                  <div className="flex items-center justify-between mb-1.5">
                    <label className="block text-[11px] font-medium text-white/40 tracking-wide">
                      Password
                    </label>
                    <button
                      type="button"
                      onClick={() => setShowForgot(true)}
                      className="text-[11px] text-blue-400/70 hover:text-blue-400 cursor-pointer transition-colors bg-transparent border-0 p-0"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <div className="relative">
                    <input
                      type={showPassword ? "text" : "password"}
                      placeholder="••••••••"
                      autoComplete="current-password"
                      className={`w-full bg-white/[0.04] border rounded-[8px] px-3 py-2.5 pr-9 text-[13px] text-white placeholder-white/20 outline-none transition-all
                        ${errors.password
                          ? "border-red-500/50 focus:border-red-500/70 focus:ring-2 focus:ring-red-500/10"
                          : "border-white/[0.08] focus:border-blue-500/50 focus:ring-2 focus:ring-blue-500/10"
                        }`}
                      {...register("password", { required: true })}
                    />
                    <button
                      type="button"
                      tabIndex={-1}
                      onClick={() => setShowPassword((v) => !v)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-white/30 hover:text-white/60 transition-colors"
                    >
                      {showPassword ? (
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
                          <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
                          <line x1="1" y1="1" x2="23" y2="23" />
                        </svg>
                      ) : (
                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                          <circle cx="12" cy="12" r="3" />
                        </svg>
                      )}
                    </button>
                  </div>
                </div>

                {/* Remember me */}
                <div className="flex items-center gap-2 mb-5">
                  <input
                    type="checkbox"
                    id="rememberMe"
                    className="w-4 h-4 rounded border border-white/[0.12] bg-white/[0.04] accent-blue-500 cursor-pointer"
                    {...register("rememberMe")}
                  />
                  <label
                    htmlFor="rememberMe"
                    className="text-[13px] text-white/40 cursor-pointer select-none"
                  >
                    Remember me
                  </label>
                </div>

                {error && (
                  <div className="mb-4 px-3 py-2.5 rounded-[8px] bg-red-500/8 border border-red-500/20 text-[12px] text-red-400">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full bg-blue-600 hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed text-white text-[14px] font-semibold py-2.5 rounded-[9px] transition-all hover:scale-[1.01] active:scale-[0.99]"
                >
                  {isSubmitting ? (
                    <span className="flex items-center justify-center gap-2">
                      <svg className="animate-spin w-4 h-4" viewBox="0 0 24 24" fill="none">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
                      </svg>
                      Signing in…
                    </span>
                  ) : (
                    "Log in"
                  )}
                </button>

                <p className="mt-6 text-center text-[12px] text-white/25 leading-relaxed">
                  Need access? Contact your administrator or email{" "}
                  <a
                    href="mailto:alex.buckley@aifuturegroup.ai"
                    className="text-blue-400/70 hover:text-blue-400 transition-colors"
                  >
                    alex.buckley@aifuturegroup.ai
                  </a>
                </p>

                <p className="mt-5 text-center text-[13px] text-white/35">
                  Don&apos;t have an account?{" "}
                  <Link
                    to={signupPathWithRedirect(redirectTo)}
                    className="text-blue-400 hover:text-blue-300 transition-colors font-medium"
                  >
                    Sign up
                  </Link>
                </p>
              </form>
            </div>
          )}

          {/* Footer note */}
          <div className="mt-10 text-center text-[11px] text-white/20 leading-relaxed">
            Tellaigent is provided by AI Future Group Ltd.{" "}
            <a
              href="https://tellaigent.ai"
              target="_blank"
              rel="noopener noreferrer"
              className="hover:text-white/35 transition-colors underline underline-offset-2"
            >
              tellaigent.ai
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}

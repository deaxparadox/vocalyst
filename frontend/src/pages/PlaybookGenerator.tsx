import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTheme } from "next-themes";
import {
  generatePlaybook,
  type CreatePlaybookInput,
  type GeneratePlaybookInput,
  type PlaybookFramework,
} from "@/services/playbook";
import { formatAuthError } from "@/services/auth";
import Logo from "@/components/branding/Logo";

type FormValues = {
  url: string;
  brief: string;
  framework: PlaybookFramework;
  persona_name: string;
  agent_name: string;
};

/** Render the draft as a single labeled text block (mirrors the CLI output). */
function buildLabeledText(pb: CreatePlaybookInput): string {
  const lines: string[] = [];
  const section = (label: string, value?: string | null) => {
    lines.push(`=== ${label} ===`);
    lines.push((value ?? "").trim() || "(none)");
    lines.push("");
  };
  section("NAME", pb.name);
  section("FRAMEWORK", pb.framework);
  section("PERSONA", pb.persona_name);
  section("AGENT NAME", pb.agent_name);
  section("COMPANY NAME", pb.company_name);
  section("COMPANY INTRO", pb.company_intro);
  section("COMPANY DESCRIPTION", pb.company_description);
  section("VALUE PROPOSITION", pb.value_proposition);
  section("OPENING LINE", pb.opening_line);
  section("DEFAULT OBJECTIVE", pb.default_objective);

  lines.push("=== QUALIFICATION FIELDS ===");
  (pb.fields ?? []).forEach((f, i) => {
    lines.push(
      `  ${i + 1}. ${f.display_name} (key: ${f.key}, weight: ${f.weight}, required: ${
        f.required ? "yes" : "no"
      })`
    );
    if (f.description) lines.push(`     ${f.description.trim()}`);
  });
  lines.push("");

  lines.push("=== OBJECTIONS ===");
  (pb.objections ?? []).forEach((o) => {
    const trigger = o.objection_trigger ? ` | trigger: "${o.objection_trigger}"` : "";
    lines.push(`  - type: ${o.objection_type || "custom"}${trigger}`);
    lines.push(`    response: ${o.objection_response.trim()}`);
    if (o.fallback_response) lines.push(`    fallback: ${o.fallback_response.trim()}`);
  });
  lines.push("");
  lines.push("=== NOTE ===");
  lines.push("Pick a voice in the UI. Review every field for accuracy before saving.");
  return lines.join("\n");
}

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const onCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };
  return (
    <button
      type="button"
      onClick={onCopy}
      className="text-[11px] px-2.5 py-1 rounded-md border border-white/15 text-white/60 hover:bg-white/5 hover:text-white/90 transition-colors shrink-0"
    >
      {copied ? "Copied!" : label}
    </button>
  );
}

/** One labeled field with its own copy button. */
function Field({ label, value }: { label: string; value?: string | null }) {
  const text = (value ?? "").trim();
  return (
    <div className="rounded-lg border border-white/10 bg-white/[0.02] p-4">
      <div className="flex items-start justify-between gap-3 mb-1.5">
        <span className="text-[11px] uppercase tracking-wider text-white/40 font-medium">
          {label}
        </span>
        {text && <CopyButton text={text} />}
      </div>
      <p className="text-[14px] text-white/85 whitespace-pre-wrap leading-relaxed">
        {text || <span className="text-white/30">(none)</span>}
      </p>
    </div>
  );
}

export default function PlaybookGenerator() {
  const { resolvedTheme } = useTheme();
  const logoVariant = resolvedTheme === "light" ? "dark" : "light";

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    defaultValues: { framework: "BANT", persona_name: "outbound_sdr", agent_name: "" },
  });

  const [error, setError] = useState("");
  const [draft, setDraft] = useState<CreatePlaybookInput | null>(null);

  const submit = async (data: FormValues) => {
    setError("");
    setDraft(null);
    const payload: GeneratePlaybookInput = {
      url: data.url.trim(),
      brief: data.brief.trim(),
      framework: data.framework,
      persona_name: data.persona_name.trim() || "outbound_sdr",
      agent_name: data.agent_name.trim() || null,
    };
    try {
      const result = await generatePlaybook(payload);
      setDraft(result);
    } catch (err) {
      setError(formatAuthError(err));
    }
  };

  const inputCls =
    "w-full rounded-lg bg-white/[0.03] border border-white/10 px-3.5 py-2.5 text-[14px] text-white/90 placeholder:text-white/25 focus:outline-none focus:border-violet-500/60 transition-colors";

  return (
    <div className="min-h-screen bg-[#07070a] text-white font-sans">
      <div className="max-w-3xl mx-auto px-4 sm:px-6 py-10 sm:py-14">
        <div className="mb-8">
          <Logo variant={logoVariant} to="/" height={30} />
          <h1 className="text-xl font-semibold mt-6">Playbook Generator</h1>
          <p className="text-[13px] text-white/40 mt-1.5 leading-relaxed">
            Enter a company website and what you want the call to achieve. We&apos;ll
            scrape the site and draft a full playbook you can copy into the app. Nothing
            is saved — review every field before using it.
          </p>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit(submit)} className="space-y-4">
          <div>
            <label className="text-[12px] text-white/55 mb-1.5 block">
              Website URL
            </label>
            <input
              {...register("url", {
                required: "Website URL is required",
                pattern: {
                  value: /^https?:\/\/.+/i,
                  message: "URL must start with http:// or https://",
                },
              })}
              placeholder="https://www.example.com"
              className={inputCls}
            />
            {errors.url && (
              <p className="text-[12px] text-red-600 dark:text-red-400 mt-1">{errors.url.message}</p>
            )}
          </div>

          <div>
            <label className="text-[12px] text-white/55 mb-1.5 block">
              Brief — what should the call achieve?
            </label>
            <textarea
              {...register("brief", { required: "A brief is required" })}
              rows={3}
              placeholder="e.g. Book a 15-minute discovery call for their marketing services. Targets: UK SMBs."
              className={inputCls}
            />
            {errors.brief && (
              <p className="text-[12px] text-red-600 dark:text-red-400 mt-1">{errors.brief.message}</p>
            )}
          </div>

          {/* <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="text-[12px] text-white/55 mb-1.5 block">Framework</label>
              <select {...register("framework")} className={inputCls}>
                <option value="BANT">BANT</option>
                <option value="MEDDICC">MEDDICC</option>
                <option value="CUSTOM">CUSTOM</option>
              </select>
            </div>
            <div>
              <label className="text-[12px] text-white/55 mb-1.5 block">Persona</label>
              <input {...register("persona_name")} className={inputCls} />
            </div>
            <div>
              <label className="text-[12px] text-white/55 mb-1.5 block">
                Agent name <span className="text-white/25">(optional)</span>
              </label>
              <input
                {...register("agent_name")}
                placeholder="auto"
                className={inputCls}
              />
            </div>
          </div> */}

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full sm:w-auto px-5 py-2.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-50 disabled:cursor-not-allowed text-[14px] font-medium transition-colors"
          >
            {isSubmitting ? "Generating… (20–40s)" : "Generate playbook"}
          </button>
        </form>

        {isSubmitting && (
          <p className="text-[13px] text-white/40 mt-4">
            Scraping the website and drafting the playbook — this can take up to a minute.
          </p>
        )}

        {error && (
          <div className="mt-6 rounded-lg border border-red-500/30 bg-red-500/10 px-4 py-3 text-[13px] text-red-700 dark:text-red-300">
            {error}
          </div>
        )}

        {/* Result */}
        {draft && (
          <div className="mt-10">
            <div className="flex items-center justify-between gap-3 mb-4">
              <h2 className="text-[15px] font-semibold">Draft playbook</h2>
              <CopyButton text={buildLabeledText(draft)} label="Copy all" />
            </div>

            <div className="space-y-3">
              <Field label="Name" value={draft.name} />
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <Field label="Framework" value={draft.framework} />
                <Field label="Persona" value={draft.persona_name} />
                <Field label="Agent name" value={draft.agent_name} />
              </div>
              <Field label="Company name" value={draft.company_name} />
              <Field label="Company intro" value={draft.company_intro} />
              <Field label="Company description" value={draft.company_description} />
              <Field label="Value proposition" value={draft.value_proposition} />
              <Field label="Opening line" value={draft.opening_line} />
              <Field label="Default objective" value={draft.default_objective} />

              {/* Qualification fields */}
              <div className="rounded-lg border border-white/10 bg-white/[0.02] p-4">
                <span className="text-[11px] uppercase tracking-wider text-white/40 font-medium">
                  Qualification fields
                </span>
                <div className="mt-3 space-y-3">
                  {(draft.fields ?? []).map((f, i) => (
                    <div
                      key={f.key + i}
                      className="border-l-2 border-violet-500/40 pl-3"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <span className="text-[13px] text-white/90 font-medium">
                          {f.display_name}
                        </span>
                        <CopyButton text={f.display_name} />
                      </div>
                      <p className="text-[11px] text-white/40 mt-0.5">
                        key: {f.key} · weight: {f.weight} · required:{" "}
                        {f.required ? "yes" : "no"}
                      </p>
                      {f.description && (
                        <p className="text-[13px] text-white/70 mt-1 whitespace-pre-wrap">
                          {f.description}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              {/* Objections */}
              <div className="rounded-lg border border-white/10 bg-white/[0.02] p-4">
                <span className="text-[11px] uppercase tracking-wider text-white/40 font-medium">
                  Objections
                </span>
                <div className="mt-3 space-y-3">
                  {(draft.objections ?? []).map((o, i) => (
                    <div
                      key={o.objection_type + i}
                      className="border-l-2 border-white/15 pl-3"
                    >
                      <p className="text-[11px] text-white/40">
                        type: {o.objection_type || "custom"}
                        {o.objection_trigger
                          ? ` · trigger: "${o.objection_trigger}"`
                          : ""}
                      </p>
                      <div className="flex items-start justify-between gap-3 mt-1">
                        <p className="text-[13px] text-white/80 whitespace-pre-wrap">
                          {o.objection_response}
                        </p>
                        <CopyButton text={o.objection_response} />
                      </div>
                      {o.fallback_response && (
                        <p className="text-[12px] text-white/50 mt-1 whitespace-pre-wrap">
                          Fallback: {o.fallback_response}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <p className="text-[12px] text-white/35 mt-5 leading-relaxed">
              Note: pick a voice in the app. The content is AI-generated from the website
              — review every field for accuracy before saving.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

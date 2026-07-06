import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, Mailbox, Send } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { canManageMembers, isSesEnabled, useMe } from "@/store/me";
import {
  getSendingMode,
  setSendingMode,
  type EmailSendingMode,
} from "@/services/emailRouting";

const OPTIONS: {
  value: "ses" | "mailbox";
  label: string;
  description: string;
  icon: typeof Send;
}[] = [
  {
    value: "ses",
    label: "AWS SES",
    description:
      "Send from your verified organization sender identity. Disables Gmail and Microsoft mailbox connections while active.",
    icon: Send,
  },
  {
    value: "mailbox",
    label: "Customer Mailbox",
    description:
      "Send from a connected Gmail or Microsoft 365 mailbox. Only one mailbox may be connected at a time; AWS SES sending is disabled while active.",
    icon: Mailbox,
  },
];

export default function EmailSendingModeCard() {
  const me = useMe((s) => s.data);
  const meLoading = useMe((s) => s.loading);
  const canManage = canManageMembers(me?.role);
  const sesEnabled = isSesEnabled(me);
  // Deployment-level kill switch (SES_ENABLED=false) — remove the AWS SES
  // choice entirely rather than disabling it, per the flag's intent.
  // Customer Mailbox stays fully selectable either way.
  const visibleOptions = OPTIONS.filter((opt) => opt.value !== "ses" || sesEnabled);

  const [mode, setMode] = useState<EmailSendingMode>(null);
  const [selected, setSelected] = useState<"ses" | "mailbox" | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getSendingMode()
      .then((m) => {
        setMode(m);
        setSelected(m);
      })
      .catch(() => toast.error("Failed to load email sending mode"))
      .finally(() => setLoading(false));
  }, []);

  async function save() {
    if (!selected || selected === mode) return;
    setSaving(true);
    try {
      const updated = await setSendingMode(selected);
      setMode(updated);
      toast.success(
        `Email sending mode set to ${updated === "ses" ? "AWS SES" : "Customer Mailbox"}.`
      );
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to update sending mode");
      setSelected(mode);
    } finally {
      setSaving(false);
    }
  }

  if (meLoading) return null;

  if (!canManage) {
    return (
      <p className="text-[13px] text-white/40">
        Only Owners and Admins can manage the email sending mode.
      </p>
    );
  }

  return (
    <div className="space-y-4 max-w-lg" data-testid="email-sending-mode">
      <div>
        <h2 className="text-[15px] font-medium text-white">Email Sending Mode</h2>
        <p className="text-[12px] text-white/40 mt-0.5">
          {sesEnabled
            ? "Choose how this organization sends outbound campaign and reply emails. AWS SES and Customer Mailbox are mutually exclusive."
            : "Choose how this organization sends outbound campaign and reply emails."}
        </p>
      </div>

      {loading ? (
        <div className="p-5 flex justify-center">
          <Loader2 className="w-4 h-4 animate-spin text-white/30" />
        </div>
      ) : (
        <>
          {mode === null && (
            <p className="text-[12px] text-amber-400/80">
              No sending mode configured yet — campaigns with email steps
              cannot activate until you choose one.
            </p>
          )}

          <div className="grid gap-2">
            {visibleOptions.map((opt) => {
              const Icon = opt.icon;
              const active = selected === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setSelected(opt.value)}
                  className={`text-left rounded-xl border p-4 transition-colors ${
                    active
                      ? "border-violet-500/60 bg-violet-500/[0.08]"
                      : "border-white/[0.06] bg-white/[0.03] hover:bg-white/[0.05]"
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    <Icon className="w-4 h-4 text-white/70 shrink-0" />
                    <span className="text-[13px] font-medium text-white">
                      {opt.label}
                    </span>
                    {mode === opt.value && (
                      <span className="flex items-center gap-1 text-[11px] text-emerald-400">
                        <CheckCircle2 className="w-3 h-3" />
                        Active
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-white/40 mt-1.5">
                    {opt.description}
                  </p>
                </button>
              );
            })}
          </div>

          <Button
            onClick={save}
            disabled={saving || !selected || selected === mode}
            className="bg-violet-600 hover:bg-violet-500 text-white text-[12px]"
          >
            {saving ? <Loader2 size={14} className="animate-spin" /> : "Save"}
          </Button>
        </>
      )}
    </div>
  );
}

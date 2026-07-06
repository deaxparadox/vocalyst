import { useEffect, useState, type ReactNode } from "react";
import { CheckCircle2, Clock, Loader2, MailWarning, XCircle } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/store/auth";
import { canManageMembers, isSesEnabled, useMe } from "@/store/me";
import {
  getEmailSettings,
  saveEmailSettings,
  verifyEmail,
  getVerificationStatus,
  sendTestEmail,
  type VerificationStatus,
} from "@/services/organizationEmail";
import { getSendingMode, type EmailSendingMode } from "@/services/emailRouting";

function StatusBadge({ status }: { status: VerificationStatus }) {
  const map: Record<
    VerificationStatus,
    { label: string; className: string; icon: ReactNode }
  > = {
    verified: {
      label: "Verified",
      className: "text-emerald-400 bg-emerald-500/[0.08] border-emerald-500/20",
      icon: <CheckCircle2 className="w-3 h-3" />,
    },
    pending: {
      label: "Pending",
      className: "text-amber-400 bg-amber-500/[0.08] border-amber-500/20",
      icon: <Clock className="w-3 h-3" />,
    },
    failed: {
      label: "Failed",
      className: "text-red-400 bg-red-500/[0.08] border-red-500/20",
      icon: <XCircle className="w-3 h-3" />,
    },
    not_verified: {
      label: "Not Verified",
      className: "text-white/50 bg-white/[0.05] border-white/[0.1]",
      icon: <MailWarning className="w-3 h-3" />,
    },
  };
  const s = map[status] ?? map.not_verified;
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full border text-[11px] font-medium ${s.className}`}
    >
      {s.icon}
      {s.label}
    </span>
  );
}

export default function EmailSettingsCard() {
  const me = useMe((s) => s.data);
  const meLoading = useMe((s) => s.loading);
  const token =
    useAuth((s) => s.token) ??
    (typeof window !== "undefined" ? localStorage.getItem("token") : null);
  const canManage = canManageMembers(me?.role);

  const [senderName, setSenderName] = useState("");
  const [senderEmail, setSenderEmail] = useState("");
  const [status, setStatus] = useState<VerificationStatus>("not_verified");
  const [verificationError, setVerificationError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [checking, setChecking] = useState(false);
  const [testRecipient, setTestRecipient] = useState("");
  const [sendingTest, setSendingTest] = useState(false);
  const [sendingMode, setSendingModeState] = useState<EmailSendingMode>(null);

  useEffect(() => {
    getSendingMode()
      .then(setSendingModeState)
      .catch(() => setSendingModeState(null));
  }, []);

  const sesModeActive = sendingMode === "ses";

  useEffect(() => {
    if (meLoading) return;

    if (!token) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    setLoading(true);

    getEmailSettings()
      .then((s) => {
        if (cancelled) return;
        if (s) {
          setSenderName(s.sender_name ?? "");
          setSenderEmail(s.sender_email ?? "");
          setStatus(s.verification_status);
          setVerificationError(s.verification_error);
        }
      })
      .catch(() => {
        if (!cancelled) {
          toast.error("Failed to load email settings");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [token, meLoading]);

  useEffect(() => {
    if (me?.email && !testRecipient) {
      setTestRecipient(me.email);
    }
  }, [me?.email, testRecipient]);

  async function save() {
    if (!senderName.trim() || !senderEmail.trim()) {
      toast.error("Sender name and email are required");
      return;
    }
    setSaving(true);
    try {
      const s = await saveEmailSettings(senderName.trim(), senderEmail.trim());
      setStatus(s.verification_status);
      setVerificationError(s.verification_error);
      toast.success("Email settings saved");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to save");
    } finally {
      setSaving(false);
    }
  }

  async function verify() {
    setVerifying(true);
    try {
      const r = await verifyEmail();
      setStatus(r.verification_status);
      setVerificationError(r.verification_error);
      toast.success(
        "Verification email sent. Check the inbox for the sender address."
      );
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to start verification");
    } finally {
      setVerifying(false);
    }
  }

  async function refreshStatus() {
    setChecking(true);
    try {
      const r = await getVerificationStatus();
      setStatus(r.verification_status);
      setVerificationError(r.verification_error);
      if (r.verified) toast.success("Sender email is verified");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to check status");
    } finally {
      setChecking(false);
    }
  }

  async function sendTest() {
    if (!testRecipient.trim()) {
      toast.error("Recipient email is required");
      return;
    }
    setSendingTest(true);
    try {
      await sendTestEmail(testRecipient.trim());
      toast.success(`Test email sent to ${testRecipient.trim()}`);
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to send test email");
    } finally {
      setSendingTest(false);
    }
  }

  if (meLoading) return null;

  // Deployment-level kill switch (SES_ENABLED=false) — hide entirely
  // rather than just disabling, per the flag's intent of fully removing
  // SES from the UI on deployments that don't offer it.
  if (!isSesEnabled(me)) return null;

  if (!canManage) {
    return (
      <p className="text-[13px] text-white/40">
        Only Owners and Admins can manage email settings.
      </p>
    );
  }

  return (
    <div className="space-y-5" data-testid="email-settings">
      <div>
        <div className="flex items-center gap-2.5">
          <h2 className="text-[15px] font-medium text-white">Email Settings</h2>
          <StatusBadge status={status} />
        </div>
        <p className="text-[12px] text-white/40 mt-0.5">
          Set the sender identity used as the From address for all platform
          emails. The email must be verified with AWS SES before sending.
        </p>
      </div>

      {!sesModeActive && (
        <p className="text-[12px] text-amber-400/80">
          Disabled while AWS SES isn't the organization's email sending mode
          — set it above first.
        </p>
      )}

      <div className="space-y-1.5">
        <Label htmlFor="sender-name" className="text-[12px] text-white/60">
          Sender Name
        </Label>
        <Input
          id="sender-name"
          value={senderName}
          onChange={(e) => setSenderName(e.target.value)}
          placeholder="Nolimit Gaming"
          disabled={!sesModeActive}
          className="bg-white/[0.03] border-white/[0.08]"
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="sender-email" className="text-[12px] text-white/60">
          Sender Email
        </Label>
        <Input
          id="sender-email"
          type="email"
          value={senderEmail}
          onChange={(e) => setSenderEmail(e.target.value)}
          placeholder="info@nolimitgaming.bet"
          disabled={!sesModeActive}
          className="bg-white/[0.03] border-white/[0.08]"
        />
        <p className="text-[11px] text-white/35">
          Emails will be sent as: {senderName || "Sender Name"} &lt;
          {senderEmail || "email@domain.com"}&gt;
        </p>
      </div>

      {verificationError && status === "failed" && (
        <p className="text-[11px] text-red-400/80 break-words">
          {verificationError}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <Button
          onClick={save}
          disabled={saving || loading || !sesModeActive}
          className="bg-violet-600 hover:bg-violet-500 shrink-0"
        >
          {saving ? <Loader2 size={14} className="animate-spin" /> : "Save"}
        </Button>
        <Button
          onClick={verify}
          disabled={
            verifying || !senderEmail.trim() || status === "verified" || !sesModeActive
          }
          variant="outline"
          className="border-white/[0.08] shrink-0"
        >
          {verifying ? (
            <Loader2 size={14} className="animate-spin" />
          ) : (
            "Verify Email"
          )}
        </Button>
        {(status === "pending" || status === "failed") && (
          <Button
            onClick={refreshStatus}
            disabled={checking || !sesModeActive}
            variant="ghost"
            className="text-white/60 hover:text-white shrink-0"
          >
            {checking ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              "Check status"
            )}
          </Button>
        )}
      </div>

      {status === "verified" && sesModeActive && (
        <div className="space-y-3 pt-2 border-t border-white/[0.05]">
          <div>
            <h3 className="text-[13px] font-medium text-white">Send test email</h3>
            <p className="text-[11px] text-white/35 mt-0.5">
              Send a one-off message using your verified sender identity.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Input
              id="test-recipient"
              type="email"
              value={testRecipient}
              onChange={(e) => setTestRecipient(e.target.value)}
              placeholder="recipient@example.com"
              className="bg-white/[0.03] border-white/[0.08] max-w-sm"
            />
            <Button
              onClick={sendTest}
              disabled={sendingTest || !testRecipient.trim()}
              variant="outline"
              className="border-white/[0.08] shrink-0"
            >
              {sendingTest ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                "Send test email"
              )}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

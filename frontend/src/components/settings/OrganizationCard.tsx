import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import {
  CheckCircle2,
  Clock,
  Loader2,
  MailWarning,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

import {
  deleteOrganization,
  getOrganization,
  renameOrganization,
  transferOwnership,
} from "@/services/organization";
import { listMembers, type Member } from "@/services/members";
import {
  getEmailSettings,
  saveEmailSettings,
  verifyEmail,
  getVerificationStatus,
  sendTestEmail,
  type VerificationStatus,
} from "@/services/organizationEmail";
import { useAuth } from "@/store/auth";
import { useMe, canManageMembers, isOwner } from "@/store/me";

function EmailStatusBadge({ status }: { status: VerificationStatus }) {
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

export default function OrganizationCard() {
  const nav = useNavigate();
  const me = useMe((s) => s.data);
  const meLoading = useMe((s) => s.loading);
  const loadMe = useMe((s) => s.load);
  const logout = useAuth((s) => s.logout);
  const resetMe = useMe((s) => s.reset);
  const token =
    useAuth((s) => s.token) ??
    (typeof window !== "undefined" ? localStorage.getItem("token") : null);

  const canManage = canManageMembers(me?.role);
  const owner = isOwner(me?.role);

  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [members, setMembers] = useState<Member[]>([]);
  const [transferTo, setTransferTo] = useState("");
  const [transferring, setTransferring] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [deleting, setDeleting] = useState(false);

  const [senderName, setSenderName] = useState("");
  const [senderEmail, setSenderEmail] = useState("");
  const [emailStatus, setEmailStatus] =
    useState<VerificationStatus>("not_verified");
  const [verificationError, setVerificationError] = useState<string | null>(null);
  const [emailLoading, setEmailLoading] = useState(true);
  const [emailSaving, setEmailSaving] = useState(false);
  const [emailVerifying, setEmailVerifying] = useState(false);
  const [emailChecking, setEmailChecking] = useState(false);
  const [testRecipient, setTestRecipient] = useState("");
  const [sendingTest, setSendingTest] = useState(false);

  useEffect(() => {
    getOrganization()
      .then((org) => setName(org.name))
      .catch(() => toast.error("Failed to load organization"));
  }, []);

  useEffect(() => {
    if (!owner) return;
    listMembers()
      .then(setMembers)
      .catch(() => {});
  }, [owner]);

  useEffect(() => {
    if (meLoading || !canManage) {
      setEmailLoading(false);
      return;
    }
    if (!token) {
      setEmailLoading(false);
      return;
    }

    let cancelled = false;
    setEmailLoading(true);

    getEmailSettings()
      .then((s) => {
        if (cancelled) return;
        if (s) {
          setSenderName(s.sender_name ?? "");
          setSenderEmail(s.sender_email ?? "");
          setEmailStatus(s.verification_status);
          setVerificationError(s.verification_error);
        }
      })
      .catch(() => {
        if (!cancelled) toast.error("Failed to load email settings");
      })
      .finally(() => {
        if (!cancelled) setEmailLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [token, meLoading, canManage]);

  useEffect(() => {
    if (me?.email && !testRecipient) {
      setTestRecipient(me.email);
    }
  }, [me?.email, testRecipient]);

  const transferCandidates = members.filter(
    (m) => m.membership_id !== me?.membership_id && m.role !== "owner"
  );

  async function saveName() {
    if (!name.trim()) return;
    setSaving(true);
    try {
      const org = await renameOrganization(name.trim());
      setName(org.name);
      await loadMe();
      toast.success("Organization renamed");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to rename");
    } finally {
      setSaving(false);
    }
  }

  async function saveEmail() {
    if (!senderName.trim() || !senderEmail.trim()) {
      toast.error("Sender name and email are required");
      return;
    }
    setEmailSaving(true);
    try {
      const s = await saveEmailSettings(senderName.trim(), senderEmail.trim());
      setEmailStatus(s.verification_status);
      setVerificationError(s.verification_error);
      toast.success("Email settings saved");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to save");
    } finally {
      setEmailSaving(false);
    }
  }

  async function verifySenderEmail() {
    setEmailVerifying(true);
    try {
      const r = await verifyEmail();
      setEmailStatus(r.verification_status);
      setVerificationError(r.verification_error);
      toast.success(
        "Verification email sent. Check the inbox for the sender address."
      );
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to start verification");
    } finally {
      setEmailVerifying(false);
    }
  }

  async function refreshEmailStatus() {
    setEmailChecking(true);
    try {
      const r = await getVerificationStatus();
      setEmailStatus(r.verification_status);
      setVerificationError(r.verification_error);
      if (r.verified) toast.success("Sender email is verified");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Failed to check status");
    } finally {
      setEmailChecking(false);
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

  async function transfer() {
    if (!transferTo) return;
    setTransferring(true);
    try {
      await transferOwnership(transferTo);
      await loadMe();
      toast.success("Ownership transferred");
      setTransferTo("");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Transfer failed");
    } finally {
      setTransferring(false);
    }
  }

  async function deleteOrg() {
    if (deleteConfirm !== name) {
      toast.error("Organization name does not match");
      return;
    }
    setDeleting(true);
    try {
      await deleteOrganization();
      logout();
      resetMe();
      nav("/login");
      toast.success("Organization deleted");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail ?? "Delete failed");
    } finally {
      setDeleting(false);
      setDeleteOpen(false);
    }
  }

  if (!canManage) {
    return (
      <p className="text-[13px] text-white/40">
        Only Owners and Admins can manage organization settings.
      </p>
    );
  }

  return (
    <div className="space-y-8 max-w-lg">
      <section className="space-y-3">
        <div>
          <h2 className="text-[15px] font-medium text-white">Organization</h2>
          <p className="text-[12px] text-white/40 mt-0.5">
            Rename your workspace.
          </p>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="org-name" className="text-[12px] text-white/60">
            Name
          </Label>
          <div className="flex gap-2">
            <Input
              id="org-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="bg-white/[0.03] border-white/[0.08]"
            />
            <Button
              onClick={saveName}
              disabled={saving}
              className="bg-violet-600 hover:bg-violet-500 shrink-0"
            >
              {saving ? <Loader2 size={14} className="animate-spin" /> : "Save"}
            </Button>
          </div>
        </div>
      </section>

      <section
        id="org-email-settings"
        className="space-y-5 pt-6 border-t border-white/5"
      >
        <div>
          <div className="flex items-center gap-2.5">
            <h2 className="text-[15px] font-medium text-white">
              Email Settings
            </h2>
            <EmailStatusBadge status={emailStatus} />
          </div>
          <p className="text-[12px] text-white/40 mt-0.5">
            Set the sender identity used as the From address for campaign,
            meeting, and AI-reply emails. Verify with AWS SES before sending.
          </p>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="sender-name" className="text-[12px] text-white/60">
            Sender Name
          </Label>
          <Input
            id="sender-name"
            value={senderName}
            onChange={(e) => setSenderName(e.target.value)}
            placeholder="Nolimit Gaming"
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
            className="bg-white/[0.03] border-white/[0.08]"
          />
          <p className="text-[11px] text-white/35">
            Emails will be sent as: {senderName || "Sender Name"} &lt;
            {senderEmail || "email@domain.com"}&gt;
          </p>
        </div>

        {verificationError && emailStatus === "failed" && (
          <p className="text-[11px] text-red-400/80 break-words">
            {verificationError}
          </p>
        )}

        <div className="flex flex-wrap gap-2">
          <Button
            onClick={saveEmail}
            disabled={emailSaving || emailLoading}
            className="bg-violet-600 hover:bg-violet-500 shrink-0"
          >
            {emailSaving ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              "Save"
            )}
          </Button>
          <Button
            onClick={verifySenderEmail}
            disabled={
              emailVerifying || !senderEmail.trim() || emailStatus === "verified"
            }
            variant="outline"
            className="border-white/[0.08] shrink-0"
          >
            {emailVerifying ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              "Verify Email"
            )}
          </Button>
          {(emailStatus === "pending" || emailStatus === "failed") && (
            <Button
              onClick={refreshEmailStatus}
              disabled={emailChecking}
              variant="ghost"
              className="text-white/60 hover:text-white shrink-0"
            >
              {emailChecking ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                "Check status"
              )}
            </Button>
          )}
        </div>

        {emailStatus === "verified" && (
          <div className="space-y-3 pt-2 border-t border-white/[0.05]">
            <div>
              <h3 className="text-[13px] font-medium text-white">
                Send test email
              </h3>
              <p className="text-[11px] text-white/35 mt-0.5">
                Send a one-off message using your verified sender identity.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Input
                id="org-test-recipient"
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
      </section>

      {owner && (
        <>
          <section className="space-y-3 pt-6 border-t border-white/[0.05]">
            <div>
              <h2 className="text-[15px] font-medium text-white">
                Transfer ownership
              </h2>
              <p className="text-[12px] text-white/40 mt-0.5">
                Make another member the Owner. You will become an Admin.
              </p>
            </div>

            <div className="flex gap-2">
              <Select value={transferTo} onValueChange={setTransferTo}>
                <SelectTrigger className="bg-white/[0.03] border-white/[0.08] flex-1">
                  <SelectValue placeholder="Select member" />
                </SelectTrigger>
                <SelectContent className="bg-[#111114] border-white/[0.08]">
                  {transferCandidates.map((m) => (
                    <SelectItem
                      key={m.membership_id}
                      value={m.membership_id}
                      className="text-[12px]"
                    >
                      {m.full_name} ({m.email})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                onClick={transfer}
                disabled={!transferTo || transferring}
                variant="outline"
                className="border-white/[0.08] shrink-0"
              >
                {transferring ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  "Transfer"
                )}
              </Button>
            </div>
          </section>

          <section className="space-y-3 pt-6 border-t border-white/[0.05]">
            <div>
              <h2 className="text-[15px] font-medium text-red-400">
                Danger zone
              </h2>
              <p className="text-[12px] text-white/40 mt-0.5">
                Permanently delete this organization and all memberships.
              </p>
            </div>

            <Button
              variant="outline"
              className="border-red-500/30 text-red-400 hover:bg-red-500/[0.08] hover:text-red-300"
              onClick={() => {
                setDeleteConfirm("");
                setDeleteOpen(true);
              }}
            >
              Delete organization
            </Button>
          </section>
        </>
      )}

      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent className="bg-[#0f0f12] border-white/[0.08]">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-[15px] font-medium text-red-400">
              Delete {name}?
            </AlertDialogTitle>
            <AlertDialogDescription className="text-[12px] text-white/45">
              This cannot be undone. Type{" "}
              <span className="text-white/80 font-mono">{name}</span> to confirm.
            </AlertDialogDescription>
          </AlertDialogHeader>

          <Input
            value={deleteConfirm}
            onChange={(e) => setDeleteConfirm(e.target.value)}
            placeholder={name}
            className="bg-white/[0.03] border-white/[0.08]"
          />

          <AlertDialogFooter>
            <AlertDialogCancel className="bg-transparent border-white/[0.08] text-white/70">
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={deleteOrg}
              disabled={deleting || deleteConfirm !== name}
              className="bg-red-600 hover:bg-red-500"
            >
              {deleting ? "Deleting…" : "Delete forever"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

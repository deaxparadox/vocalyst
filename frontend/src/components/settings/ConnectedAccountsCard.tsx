import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  Loader2,
  Mail,
  SendHorizonal,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useMe } from "@/store/me";
import {
  deleteEmailAccount,
  listEmailAccounts,
  startGmailConnect,
  startMicrosoftConnect,
  testEmailAccount,
  type EmailAccount,
  type EmailProvider,
} from "@/services/emailAccounts";
import { getSendingMode, type EmailSendingMode } from "@/services/emailRouting";
import { toast } from "sonner";

const PROVIDER_LABELS: Record<EmailProvider, string> = {
  gmail: "Gmail",
  microsoft: "Microsoft 365",
};

export default function ConnectedAccountsCard() {
  const me = useMe((s) => s.data);
  const [accounts, setAccounts] = useState<EmailAccount[] | undefined>(undefined);
  const [mode, setMode] = useState<EmailSendingMode>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const refresh = () => {
    listEmailAccounts()
      .then(setAccounts)
      .catch(() => setAccounts([]));
    getSendingMode()
      .then(setMode)
      .catch(() => setMode(null));
  };

  useEffect(() => {
    refresh();
  }, []);

  const hasActiveMailbox = (accounts ?? []).some((a) => a.is_active);
  const mailboxModeActive = mode === "mailbox";
  const connectDisabled = !mailboxModeActive || hasActiveMailbox;

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const connected = params.get("email_connected");
    if (connected) {
      const label = PROVIDER_LABELS[connected as EmailProvider] ?? connected;
      toast.success(`${label} account connected successfully!`);
      window.history.replaceState({}, "", window.location.pathname);
      refresh();
    }
    if (params.get("email_error")) {
      toast.error("Mailbox connection failed. Please try again.");
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, []);

  const handleConnect = async (provider: EmailProvider) => {
    const orgId = me?.organization?.id;
    if (!orgId) return;
    setBusy(provider);
    try {
      const authUrl =
        provider === "gmail"
          ? await startGmailConnect(orgId)
          : await startMicrosoftConnect(orgId);
      window.location.href = authUrl;
    } catch {
      toast.error(`Failed to start ${PROVIDER_LABELS[provider]} connection.`);
      setBusy(null);
    }
  };

  const handleRemove = async (id: string) => {
    setBusy(id);
    try {
      await deleteEmailAccount(id);
      setAccounts((prev) => (prev ?? []).filter((a) => a.id !== id));
      toast.success("Mailbox removed.");
    } catch {
      toast.error("Failed to remove mailbox.");
    } finally {
      setBusy(null);
    }
  };

  const handleTest = async (id: string) => {
    setBusy(id);
    try {
      await testEmailAccount(id);
      toast.success("Test email sent to your account.");
    } catch {
      toast.error("Test email failed.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4 max-w-lg">
      <div>
        <h2 className="text-[15px] font-medium text-white">Connected Accounts</h2>
        <p className="text-[12px] text-white/40 mt-0.5">
          Connect a mailbox so campaigns send from your company domain.
        </p>
      </div>

      {!mailboxModeActive ? (
        <p className="text-[12px] text-amber-400/80">
          Mailbox connections require Customer Mailbox as the sending mode —
          set it above first.
        </p>
      ) : hasActiveMailbox ? (
        <p className="text-[12px] text-white/40">
          Only one mailbox can be connected at a time. Remove the current one
          below to connect a different mailbox.
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          onClick={() => handleConnect("gmail")}
          disabled={busy === "gmail" || connectDisabled}
          className="bg-violet-600 hover:bg-violet-500 text-white text-[12px] gap-1.5"
        >
          {busy === "gmail" ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <ExternalLink className="w-3.5 h-3.5" />
          )}
          Connect Gmail
        </Button>
        <Button
          size="sm"
          onClick={() => handleConnect("microsoft")}
          disabled={busy === "microsoft" || connectDisabled}
          className="bg-violet-600 hover:bg-violet-500 text-white text-[12px] gap-1.5"
        >
          {busy === "microsoft" ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <ExternalLink className="w-3.5 h-3.5" />
          )}
          Connect Microsoft 365
        </Button>
      </div>

      <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] divide-y divide-white/[0.06]">
        {accounts === undefined ? (
          <div className="p-5 flex justify-center">
            <Loader2 className="w-4 h-4 animate-spin text-white/30" />
          </div>
        ) : accounts.length === 0 ? (
          <p className="p-5 text-[12px] text-white/40">No mailboxes connected yet.</p>
        ) : (
          accounts.map((acct) => (
            <div
              key={acct.id}
              className="flex items-center justify-between gap-4 p-4"
            >
              <div className="flex items-center gap-3 min-w-0">
                <div className="w-9 h-9 rounded-lg bg-white/[0.07] flex items-center justify-center shrink-0">
                  <Mail className="w-4 h-4 text-white/70" />
                </div>
                <div className="min-w-0">
                  <p className="text-[13px] text-white truncate">
                    {acct.display_name ? `${acct.display_name} · ` : ""}
                    {acct.email}
                  </p>
                  <div className="flex items-center gap-1.5 mt-0.5">
                    <CheckCircle2
                      className={`w-3 h-3 ${
                        acct.is_active ? "text-emerald-400" : "text-amber-400"
                      }`}
                    />
                    <span className="text-[11px] text-white/40">
                      {PROVIDER_LABELS[acct.provider] ?? acct.provider} ·{" "}
                      {acct.is_active ? "Active" : "Reconnect needed"}
                    </span>
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                <Button
                  size="icon"
                  variant="ghost"
                  onClick={() => handleTest(acct.id)}
                  disabled={busy === acct.id}
                  className="h-8 w-8 text-white/40 hover:text-white"
                  title="Send test email"
                >
                  <SendHorizonal className="w-4 h-4" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  onClick={() => handleRemove(acct.id)}
                  disabled={busy === acct.id}
                  className="h-8 w-8 text-red-400/70 hover:text-red-300"
                  title="Remove mailbox"
                >
                  <Trash2 className="w-4 h-4" />
                </Button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

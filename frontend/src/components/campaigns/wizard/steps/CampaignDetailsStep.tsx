import { useEffect, useState } from "react";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { WizardDraft } from "../types";
import { COMMON_TIMEZONES } from "../types";
import { CAMPAIGN_LANGUAGES, type CampaignLanguage } from "@/types/campaign";
import {
  listEmailAccounts,
  type EmailAccount,
} from "@/services/emailAccounts";
import { getSendingMode, type EmailSendingMode } from "@/services/emailRouting";
import { isSesEnabled, useMe } from "@/store/me";
import { Link } from "react-router-dom";
import { listFolders } from "@/services/folders";
import type { Folder } from "@/types/folder";

interface Props {
  draft: WizardDraft;
  onChange: (partial: Partial<WizardDraft>) => void;
}

export default function CampaignDetailsStep({ draft, onChange }: Props) {
  const me = useMe((s) => s.data);
  const sesEnabled = isSesEnabled(me);
  const [accounts, setAccounts] = useState<EmailAccount[]>([]);
  const [mode, setMode] = useState<EmailSendingMode>(null);
  const [folders, setFolders] = useState<Folder[]>([]);

  useEffect(() => {
    listEmailAccounts()
      .then(setAccounts)
      .catch(() => setAccounts([]));
    getSendingMode()
      .then(setMode)
      .catch(() => setMode(null));
    listFolders()
      .then(setFolders)
      .catch(() => setFolders([]));
  }, []);

  const activeMailbox = accounts.find((a) => a.is_active);

  // The org sends from at most one channel at a time — sync the draft's
  // sender field to reflect it rather than offering a per-campaign choice.
  useEffect(() => {
    if (mode === "mailbox") {
      onChange({ email_account_id: activeMailbox?.id ?? null });
    } else if (mode === "ses") {
      onChange({ email_account_id: null });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, activeMailbox?.id]);

  return (
    <div className="flex flex-col gap-8">
      <div>
        <p className="text-[13px] text-white/40 mt-0.5">
          Give your campaign a name and set the operating timezone.
        </p>
      </div>

      <div className="flex flex-col gap-6">
        {/* Name */}
        <div className="flex flex-col gap-2">
          <Label className="text-white/55 text-[10px] uppercase tracking-[0.12em] font-semibold">
            Campaign Name <span className="text-rose-400">*</span>
          </Label>
          <Input
            value={draft.name}
            onChange={(e) => onChange({ name: e.target.value })}
            placeholder="e.g. Q3 Cold Outreach"
            maxLength={200}
            className="bg-white/[0.04] border-white/[0.10] text-white placeholder:text-white/20 h-11 text-[14px] focus:border-violet-500/60 focus:bg-white/[0.06] transition-colors"
          />
          {draft.name.trim().length === 0 ? (
            <p className="text-[11px] text-rose-400/60">Name is required to continue</p>
          ) : (
            <p className="text-[11px] text-white/25">{draft.name.trim().length}/200 characters</p>
          )}
        </div>

        {/* Folder */}
        <div className="flex flex-col gap-2">
          <Label className="text-white/55 text-[10px] uppercase tracking-[0.12em] font-semibold">
            Folder
          </Label>
          <Select
            value={draft.folder_id ?? "__none__"}
            onValueChange={(v) => onChange({ folder_id: v === "__none__" ? null : v })}
          >
            <SelectTrigger className="bg-white/[0.04] border-white/[0.10] text-white h-11 focus:border-violet-500/60 focus:bg-white/[0.06] transition-colors">
              <SelectValue placeholder="Unfiled" />
            </SelectTrigger>
            <SelectContent className="bg-[#111114] border-white/[0.10] shadow-2xl shadow-black/50">
              <SelectItem value="__none__" className="text-white/60 focus:bg-violet-900/30 focus:text-white">
                Unfiled
              </SelectItem>
              {folders.map((f) => (
                <SelectItem key={f.id} value={f.id} className="text-white/80 focus:bg-violet-900/30 focus:text-white">
                  {f.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-[11px] text-white/25">
            Group this campaign with a client's lead lists and playbooks
          </p>
        </div>

        {/* Language */}
        <div className="flex flex-col gap-2">
          <Label className="text-white/55 text-[10px] uppercase tracking-[0.12em] font-semibold">
            Campaign Language <span className="text-rose-400">*</span>
          </Label>
          <Select
            value={draft.language}
            onValueChange={(v) => onChange({ language: v as CampaignLanguage })}
          >
            <SelectTrigger className="bg-white/[0.04] border-white/[0.10] text-white h-11 focus:border-violet-500/60 focus:bg-white/[0.06] transition-colors">
              <SelectValue placeholder="Select language…" />
            </SelectTrigger>
            <SelectContent className="bg-[#111114] border-white/[0.10] shadow-2xl shadow-black/50">
              {CAMPAIGN_LANGUAGES.map((l) => (
                <SelectItem key={l.value} value={l.value} className="text-white/80 focus:bg-violet-900/30 focus:text-white">
                  {l.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-[11px] text-white/25">
            Drives voice calls, and is the language email/LinkedIn content
            should be authored in. Locked once the campaign leaves draft.
          </p>
        </div>

        {/* Timezone */}
        <div className="flex flex-col gap-2">
          <Label className="text-white/55 text-[10px] uppercase tracking-[0.12em] font-semibold">
            Timezone
          </Label>
          <Select
            value={draft.timezone}
            onValueChange={(v) => onChange({ timezone: v })}
          >
            <SelectTrigger className="bg-white/[0.04] border-white/[0.10] text-white h-11 focus:border-violet-500/60 focus:bg-white/[0.06] transition-colors">
              <SelectValue placeholder="Select timezone…" />
            </SelectTrigger>
            <SelectContent className="bg-[#111114] border-white/[0.10] shadow-2xl shadow-black/50">
              {COMMON_TIMEZONES.map((tz) => (
                <SelectItem key={tz} value={tz} className="text-white/80 focus:bg-violet-900/30 focus:text-white">
                  {tz}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-[11px] text-white/25">
            Used for scheduling and business-hours enforcement
          </p>
        </div>

        <div className="flex flex-col gap-2">
          <Label className="text-white/55 text-[10px] uppercase tracking-[0.12em] font-semibold">
            Email Sender
          </Label>
          {mode === "ses" && sesEnabled ? (
            <p className="text-[13px] text-white/70">
              AWS SES — organization default sender
            </p>
          ) : mode === "ses" ? (
            <p className="text-[13px] text-white/70">
              Organization default sender
            </p>
          ) : mode === "mailbox" ? (
            activeMailbox ? (
              <p className="text-[13px] text-white/70">
                {activeMailbox.display_name ? `${activeMailbox.display_name} · ` : ""}
                {activeMailbox.email}
              </p>
            ) : (
              <p className="text-[12px] text-white/40">
                No mailbox connected.{" "}
                <Link to="/settings?tab=integrations" className="text-violet-400 hover:underline">
                  Connect one in Settings
                </Link>
              </p>
            )
          ) : (
            <p className="text-[12px] text-amber-400/80">
              No email sending mode configured.{" "}
              <Link to="/settings?tab=integrations" className="text-violet-400 hover:underline">
                Set one in Settings
              </Link>
            </p>
          )}
          <p className="text-[11px] text-white/25">
            Set organization-wide in Settings → Integrations — every campaign
            with email steps sends from this channel.
          </p>
        </div>
      </div>
    </div>
  );
}

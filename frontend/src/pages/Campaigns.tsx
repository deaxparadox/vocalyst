import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  FolderIcon,
  GitBranch,
  Loader2,
  Megaphone,
  PauseCircle,
  Pencil,
  Plus,
  Rocket,
  Trash2,
  Users,
  Voicemail,
} from "lucide-react";
import { toast } from "sonner";

import { useNavigate } from "react-router-dom";
import AppLayout from "@/components/layout/AppLayout";
import CreateCampaignDialog from "@/components/campaign/CreateCampaignDialog";
import CampaignWizardDialog from "@/components/campaigns/wizard/CampaignWizardDialog";
import VoicemailDialog from "@/components/campaign/VoicemailDialog";
import MoveToFolderDialog from "@/components/folders/MoveToFolderDialog";
import { Button } from "@/components/ui/button";
import {
  activateCampaign,
  deleteCampaign,
  listCampaigns,
  moveCampaignToFolder,
  pauseCampaign,
} from "@/services/campaign";
import { listFolders } from "@/services/folders";
import { useMe, canUseCampaigns } from "@/store/me";
import type { CampaignOut } from "@/types/campaign";
import type { Folder } from "@/types/folder";

const STATUS_STYLES: Record<string, string> = {
  draft: "bg-amber-500/10 text-amber-300 border-amber-500/20",
  scheduled: "bg-sky-500/10 text-sky-300 border-sky-500/20",
  active: "bg-emerald-500/10 text-emerald-300 border-emerald-500/20",
  paused: "bg-white/10 text-white/60 border-white/20",
  completed: "bg-violet-500/10 text-violet-300 border-violet-500/20",
  archived: "bg-white/5 text-white/40 border-white/10",
};

export default function Campaigns() {
  const me = useMe((s) => s.data);
  const canCreate = canUseCampaigns(me?.role);

  const [campaigns, setCampaigns] = useState<CampaignOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<CampaignOut | null>(null);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [voicemailFor, setVoicemailFor] = useState<CampaignOut | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [movingCampaign, setMovingCampaign] = useState<CampaignOut | null>(null);
  const [bulkMoveOpen, setBulkMoveOpen] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const { campaigns } = await listCampaigns();
      setCampaigns(campaigns);
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Failed to load campaigns"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    listFolders().then(setFolders).catch(() => setFolders([]));
  }, [refresh]);

  function toggleSelected(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function handleMoveOne(folderId: string | null) {
    if (!movingCampaign) return;
    try {
      await moveCampaignToFolder(movingCampaign.id, folderId);
      toast.success(`"${movingCampaign.name}" moved`);
      setMovingCampaign(null);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to move campaign");
      throw err;
    }
  }

  async function handleMoveBulk(folderId: string | null) {
    const ids = [...selectedIds];
    if (ids.length === 0) return;
    try {
      await Promise.all(ids.map((id) => moveCampaignToFolder(id, folderId)));
      toast.success(`${ids.length} campaign${ids.length === 1 ? "" : "s"} moved`);
      setBulkMoveOpen(false);
      setSelectedIds(new Set());
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to move some campaigns");
      throw err;
    }
  }

  async function handleDelete(id: string) {
    setBusyId(id);
    try {
      await deleteCampaign(id);
      toast.success("Campaign deleted");
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusyId(null);
    }
  }

  async function handleLaunch(c: CampaignOut) {
    setBusyId(c.id);
    try {
      const res = await activateCampaign(c.id);
      if (res.scheduled) {
        toast.success(res.message ?? `"${c.name}" scheduled`);
      } else {
        const n = res.enqueued_leads ?? 0;
        toast.success(
          `"${c.name}" launched` +
            (n ? ` · ${n} lead${n === 1 ? "" : "s"} queued` : "")
        );
      }
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Launch failed");
    } finally {
      setBusyId(null);
    }
  }

  async function handlePause(c: CampaignOut) {
    setBusyId(c.id);
    try {
      await pauseCampaign(c.id);
      toast.success(`"${c.name}" paused`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Pause failed");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AppLayout>
      <div className="max-w-6xl space-y-6">
        <div className="flex flex-col sm:flex-row sm:justify-between sm:items-start gap-3">
          <div className="min-w-0">
            <h1 className="text-xl sm:text-2xl font-medium text-white">
              Campaigns
            </h1>
            <p className="text-[13px] text-white/40 mt-1">
              {canCreate
                ? "Configure AI outbound campaigns, schedule them, and launch when ready"
                : "View-only access — contact an admin to create campaigns"}
            </p>
          </div>

          {canCreate && (
            <div className="self-start sm:self-auto">
              <Button
                onClick={() => setWizardOpen(true)}
                className="bg-violet-600 hover:bg-violet-500 text-white h-9 px-4 text-[13px]"
              >
                <Plus size={14} className="mr-1.5" />
                Create Campaign
              </Button>
            </div>
          )}
        </div>

        {canCreate && selectedIds.size > 0 && (
          <div className="flex items-center justify-between rounded-[10px] border border-violet-500/25 bg-violet-500/10 px-3.5 py-2.5">
            <span className="text-[12px] text-white/75">
              {selectedIds.size} selected
            </span>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                className="h-7 px-2.5 text-[11px] bg-violet-600 hover:bg-violet-500 text-white"
                onClick={() => setBulkMoveOpen(true)}
              >
                <FolderIcon size={11} />
                Move to folder…
              </Button>
              <Button
                size="sm"
                variant="ghost"
                className="h-7 px-2.5 text-[11px] text-white/50 hover:text-white"
                onClick={() => setSelectedIds(new Set())}
              >
                Clear
              </Button>
            </div>
          </div>
        )}

        {loading ? (
          <div className="flex items-center justify-center py-20 text-white/45">
            <Loader2 size={18} className="animate-spin mr-2" />
            Loading campaigns…
          </div>
        ) : campaigns.length === 0 ? (
          <EmptyState canCreate={canCreate} onCreate={() => setWizardOpen(true)} />
        ) : (
          <CampaignsList
            campaigns={campaigns}
            canCreate={canCreate}
            busyId={busyId}
            folders={folders}
            selectedIds={selectedIds}
            onEdit={setEditing}
            onDelete={handleDelete}
            onLaunch={handleLaunch}
            onPause={handlePause}
            onVoicemail={setVoicemailFor}
            onToggleSelected={toggleSelected}
            onMove={setMovingCampaign}
          />
        )}
      </div>

      {/* Voicemail / AMD settings dialog. */}
      {voicemailFor && (
        <VoicemailDialog
          campaign={voicemailFor}
          open={Boolean(voicemailFor)}
          onOpenChange={(o) => {
            if (!o) setVoicemailFor(null);
          }}
          onSaved={refresh}
        />
      )}

      {/* Campaign creation wizard */}
      <CampaignWizardDialog
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCreated={refresh}
      />

      {/* Controlled edit dialog (no trigger of its own). */}
      {editing && (
        <CreateCampaignDialog
          campaign={editing}
          open={Boolean(editing)}
          onOpenChange={(o) => {
            if (!o) setEditing(null);
          }}
          onCreated={refresh}
          onSaved={refresh}
        />
      )}

      {movingCampaign && (
        <MoveToFolderDialog
          open={Boolean(movingCampaign)}
          onOpenChange={(o) => { if (!o) setMovingCampaign(null); }}
          folders={folders}
          title={`Move "${movingCampaign.name}"`}
          initialFolderId={movingCampaign.folder_id ?? null}
          onConfirm={handleMoveOne}
        />
      )}

      <MoveToFolderDialog
        open={bulkMoveOpen}
        onOpenChange={setBulkMoveOpen}
        folders={folders}
        title={`Move ${selectedIds.size} campaign${selectedIds.size === 1 ? "" : "s"}`}
        onConfirm={handleMoveBulk}
      />
    </AppLayout>
  );
}

function EmptyState({ canCreate, onCreate }: { canCreate: boolean; onCreate: () => void }) {
  return (
    <div className="rounded-[12px] border border-white/[0.06] bg-white/[0.02] py-16 flex flex-col items-center text-center">
      <div className="h-11 w-11 rounded-full bg-violet-500/10 border border-violet-500/20 flex items-center justify-center mb-3">
        <Megaphone size={18} className="text-violet-300" />
      </div>
      <div className="text-[14px] text-white font-medium">No campaigns yet</div>
      <p className="text-[12px] text-white/45 mt-1 max-w-sm">
        {canCreate
          ? "Create your first campaign to assign a playbook, pick a lead list, and start dialing."
          : "Once an admin creates a campaign it'll show up here."}
      </p>
      {canCreate && (
        <Button
          onClick={onCreate}
          className="mt-5 bg-violet-600 hover:bg-violet-500 text-white h-9 px-5 text-[13px]"
        >
          <Plus size={14} className="mr-1.5" />
          Create Campaign
        </Button>
      )}
    </div>
  );
}

function CampaignsList({
  campaigns,
  canCreate,
  busyId,
  folders,
  selectedIds,
  onEdit,
  onDelete,
  onLaunch,
  onPause,
  onVoicemail,
  onToggleSelected,
  onMove,
}: {
  campaigns: CampaignOut[];
  canCreate: boolean;
  busyId: string | null;
  folders: Folder[];
  selectedIds: Set<string>;
  onEdit: (c: CampaignOut) => void;
  onDelete: (id: string) => void;
  onLaunch: (c: CampaignOut) => void;
  onPause: (c: CampaignOut) => void;
  onVoicemail: (c: CampaignOut) => void;
  onToggleSelected: (id: string) => void;
  onMove: (c: CampaignOut) => void;
}) {
  const folderById = new Map(folders.map((f) => [f.id, f.name]));
  return (
    <section className="grid grid-cols-1 md:grid-cols-2 gap-3">
      {campaigns.map((c) => (
        <CampaignCard
          key={c.id}
          campaign={c}
          canCreate={canCreate}
          busy={busyId === c.id}
          folderName={c.folder_id ? folderById.get(c.folder_id) : undefined}
          isSelected={selectedIds.has(c.id)}
          onEdit={onEdit}
          onDelete={onDelete}
          onLaunch={onLaunch}
          onPause={onPause}
          onVoicemail={onVoicemail}
          onToggleSelected={onToggleSelected}
          onMove={onMove}
        />
      ))}
    </section>
  );
}

function CampaignCard({
  campaign,
  canCreate,
  busy,
  folderName,
  isSelected,
  onEdit,
  onDelete,
  onLaunch,
  onPause,
  onVoicemail,
  onToggleSelected,
  onMove,
}: {
  campaign: CampaignOut;
  canCreate: boolean;
  busy: boolean;
  folderName?: string;
  isSelected: boolean;
  onEdit: (c: CampaignOut) => void;
  onDelete: (id: string) => void;
  onLaunch: (c: CampaignOut) => void;
  onPause: (c: CampaignOut) => void;
  onVoicemail: (c: CampaignOut) => void;
  onToggleSelected: (id: string) => void;
  onMove: (c: CampaignOut) => void;
}) {
  const navigate = useNavigate();
  const scheduleLabel = useMemo(() => {
    if (campaign.scheduled_at) {
      const d = new Date(campaign.scheduled_at);
      return `${d.toLocaleString()}${
        campaign.timezone ? ` (${campaign.timezone})` : ""
      }`;
    }
    return "Starts immediately";
  }, [campaign]);

  const created = campaign.created_at
    ? new Date(campaign.created_at).toLocaleDateString()
    : "—";

  const statusStyle =
    STATUS_STYLES[campaign.status] ?? STATUS_STYLES["draft"];

  const canLaunch =
    canCreate && ["draft", "scheduled", "paused"].includes(campaign.status);
  const canPause =
    canCreate && campaign.status === "active";

  return (
    <div
      className={`rounded-[12px] border p-4 transition-colors flex flex-col ${
        isSelected
          ? "border-violet-500/30 bg-violet-500/[0.06]"
          : "border-white/[0.07] bg-white/[0.02] hover:bg-white/[0.03]"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex items-start gap-2.5">
          {canCreate && (
            <input
              type="checkbox"
              checked={isSelected}
              onChange={() => onToggleSelected(campaign.id)}
              className="w-3.5 h-3.5 mt-1 rounded accent-violet-500 shrink-0"
            />
          )}
          <div className="min-w-0">
            <div className="text-[14px] text-white font-medium truncate">
              {campaign.name || "Untitled campaign"}
            </div>
            <div className="text-[11px] text-white/40 mt-0.5">
              Created {created}
            </div>
          </div>
        </div>
        <span
          className={`text-[10px] font-medium uppercase tracking-wider px-1.5 py-0.5 rounded-full border ${statusStyle}`}
        >
          {campaign.status}
        </span>
      </div>

      <div className="mt-3 space-y-1.5 text-[12px] text-white/65">
        <CardLine icon={<BookOpen size={11} />}>
          {campaign.playbook_name
            ? `Playbook: ${campaign.playbook_name}`
            : "No playbook assigned"}
        </CardLine>
        <CardLine icon={<Users size={11} />}>
          {campaign.lead_list_name
            ? `Leads: ${campaign.lead_list_name}` +
              (campaign.lead_count != null
                ? ` (${campaign.lead_count.toLocaleString()})`
                : "")
            : "No lead list selected"}
        </CardLine>
        <CardLine icon={<CalendarClock size={11} />}>{scheduleLabel}</CardLine>
        <CardLine icon={<Voicemail size={11} />}>
          <VoicemailSummary vm={campaign.voicemail_config} />
        </CardLine>
        <CardLine icon={<FolderIcon size={11} />}>
          {folderName ?? "Unfiled"}
        </CardLine>
      </div>

      {canCreate && (
        <div className="mt-3 pt-3 border-t border-white/[0.05] flex flex-wrap items-center gap-x-0.5 gap-y-1">
          <Button
            variant="ghost"
            size="xs"
            disabled={busy}
            onClick={() => navigate(`/campaigns/${campaign.id}/workflow`)}
            className="text-white/55 hover:text-sky-200 px-2 h-7 text-[11px]"
          >
            <GitBranch size={11} />
            Workflow
          </Button>
          <Button
            variant="ghost"
            size="xs"
            disabled={busy}
            onClick={() => navigate(`/campaigns/${campaign.id}/monitor`)}
            className="text-white/55 hover:text-emerald-200 px-2 h-7 text-[11px]"
          >
            <Activity size={11} />
            Monitor
          </Button>
          <Button
            variant="ghost"
            size="xs"
            disabled={busy}
            onClick={() => onVoicemail(campaign)}
            className="text-white/55 hover:text-violet-200 px-2 h-7 text-[11px]"
          >
            <Voicemail size={11} />
            Voicemail
          </Button>
          <Button
            variant="ghost"
            size="xs"
            disabled={busy}
            onClick={() => onMove(campaign)}
            className="text-white/55 hover:text-white px-2 h-7 text-[11px]"
          >
            <FolderIcon size={11} />
            Move
          </Button>
          {canLaunch && (
            <Button
              variant="ghost"
              size="xs"
              disabled={busy}
              onClick={() => onLaunch(campaign)}
              className="text-emerald-300/80 hover:text-emerald-200 px-2 h-7 text-[11px]"
            >
              {busy ? (
                <Loader2 size={11} className="animate-spin" />
              ) : (
                <Rocket size={11} />
              )}
              Launch
            </Button>
          )}
          {canPause && (
            <Button
              variant="ghost"
              size="xs"
              disabled={busy}
              onClick={() => onPause(campaign)}
              className="text-amber-300/80 hover:text-amber-200 px-2 h-7 text-[11px]"
            >
              {busy ? (
                <Loader2 size={11} className="animate-spin" />
              ) : (
                <PauseCircle size={11} />
              )}
              Pause
            </Button>
          )}
          <div className="flex-1" />
          <Button
            variant="ghost"
            size="xs"
            disabled={busy}
            onClick={() => onEdit(campaign)}
            className="text-white/55 hover:text-white px-2 h-7 text-[11px]"
          >
            <Pencil size={11} />
            Edit
          </Button>
          <Button
            variant="ghost"
            size="xs"
            disabled={busy}
            onClick={() => onDelete(campaign.id)}
            className="text-white/45 hover:text-red-300 px-2 h-7 text-[11px]"
          >
            <Trash2 size={11} />
            Delete
          </Button>
        </div>
      )}
    </div>
  );
}

function VoicemailSummary({
  vm,
}: {
  vm: CampaignOut["voicemail_config"];
}) {
  if (!vm || !vm.voicemail_enabled) {
    return <span className="text-white/40">Voicemail drop off</span>;
  }
  const hasRecording = Boolean(vm.voicemail_message_url);
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="inline-flex items-center gap-1 text-emerald-300">
        <CheckCircle2 size={11} /> Voicemail on
      </span>
      <span className="text-white/30">·</span>
      <span className={hasRecording ? "text-white/65" : "text-amber-300"}>
        {hasRecording ? "recording set" : "no recording"}
      </span>
      {vm.retry_on_voicemail && (
        <>
          <span className="text-white/30">·</span>
          <span className="text-white/65">retry</span>
        </>
      )}
    </span>
  );
}

function CardLine({
  icon,
  children,
}: {
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-white/35 shrink-0">{icon}</span>
      <span className="truncate">{children}</span>
    </div>
  );
}

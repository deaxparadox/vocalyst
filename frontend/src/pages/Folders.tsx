import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  BookOpen,
  FileText,
  FolderIcon,
  Loader2,
  Megaphone,
  Plus,
  Trash2,
  Users,
} from "lucide-react";
import { toast } from "sonner";

import AppLayout from "@/components/layout/AppLayout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { useMe, canAccessWorkspace, canUseCampaigns } from "@/store/me";
import {
  createFolder,
  deleteFolder,
  formatFolderError,
  getFolderContents,
  listFolders,
} from "@/services/folders";
import type { Folder, FolderContents } from "@/types/folder";
import LeadListsDialog from "@/components/leads/LeadListsDialog";
import CampaignWizardDialog from "@/components/campaigns/wizard/CampaignWizardDialog";
import CreateCampaignDialog from "@/components/campaign/CreateCampaignDialog";
import { getCampaign } from "@/services/campaign";
import type { CampaignOut } from "@/types/campaign";

export default function Folders() {
  const me = useMe((s) => s.data);
  const canCreate = canAccessWorkspace(me?.role);
  const navigate = useNavigate();

  // The selected folder lives in the URL (/folders/:folderId), not local
  // state — so navigating here (e.g. "return to this folder after creating
  // a campaign") lands directly on the right folder, including on a fresh
  // page load / bookmark / back button.
  const { folderId } = useParams<{ folderId?: string }>();

  const [folders, setFolders] = useState<Folder[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setFolders(await listFolders());
    } catch (err) {
      toast.error(formatFolderError(err, "Failed to load folders"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const selected = folderId
    ? folders.find((f) => f.id === folderId) ?? null
    : null;

  return (
    <AppLayout>
      <div className="max-w-6xl space-y-6">
        {folderId && loading ? (
          <div className="flex items-center justify-center py-20 text-white/45">
            <Loader2 size={18} className="animate-spin mr-2" />
            Loading folder…
          </div>
        ) : selected ? (
          <FolderDetail
            folder={selected}
            onBack={() => navigate("/folders")}
            onDeleted={() => {
              navigate("/folders");
              void refresh();
            }}
          />
        ) : folderId ? (
          <FolderNotFound onBack={() => navigate("/folders")} />
        ) : (
          <FolderListView
            folders={folders}
            loading={loading}
            canCreate={canCreate}
            onOpen={(f) => navigate(`/folders/${f.id}`)}
            onCreated={refresh}
          />
        )}
      </div>
    </AppLayout>
  );
}

function FolderNotFound({ onBack }: { onBack: () => void }) {
  return (
    <div className="py-16 flex flex-col items-center text-center">
      <div className="h-12 w-12 rounded-full bg-white/[0.04] border border-white/[0.06] flex items-center justify-center mb-4">
        <FolderIcon size={18} className="text-white/30" />
      </div>
      <p className="text-[14px] font-medium text-white/70">Folder not found</p>
      <p className="text-[12px] text-white/35 mt-1 max-w-[280px]">
        It may have been deleted.
      </p>
      <Button onClick={onBack} variant="ghost" className="mt-4 text-white/60 hover:text-white">
        <ArrowLeft size={13} />
        Back to folders
      </Button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Folder list
// ---------------------------------------------------------------------------

function FolderListView({
  folders,
  loading,
  canCreate,
  onOpen,
  onCreated,
}: {
  folders: Folder[];
  loading: boolean;
  canCreate: boolean;
  onOpen: (f: Folder) => void;
  onCreated: () => void;
}) {
  const [createOpen, setCreateOpen] = useState(false);

  return (
    <>
      <div className="flex flex-col sm:flex-row sm:justify-between sm:items-start gap-3">
        <div className="min-w-0">
          <h1 className="text-xl sm:text-2xl font-medium text-white">
            Folders
          </h1>
          <p className="text-[13px] text-white/40 mt-1">
            Group a client's lead lists, campaigns, and playbooks together to
            manage them at scale.
          </p>
        </div>
        {canCreate && (
          <Button
            onClick={() => setCreateOpen(true)}
            className="bg-violet-600 hover:bg-violet-500 text-white h-9 px-4 text-[13px] self-start sm:self-auto"
          >
            <Plus size={14} className="mr-1.5" />
            New folder
          </Button>
        )}
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-20 text-white/45">
          <Loader2 size={18} className="animate-spin mr-2" />
          Loading folders…
        </div>
      ) : folders.length === 0 ? (
        <div className="py-16 flex flex-col items-center text-center">
          <div className="h-12 w-12 rounded-full bg-white/[0.04] border border-white/[0.06] flex items-center justify-center mb-4">
            <FolderIcon size={18} className="text-white/30" />
          </div>
          <p className="text-[14px] font-medium text-white/70">
            No folders yet
          </p>
          <p className="text-[12px] text-white/35 mt-1 max-w-[280px]">
            Create a folder per client to keep their lead lists, campaigns,
            and playbooks together.
          </p>
          {canCreate && (
            <Button
              onClick={() => setCreateOpen(true)}
              className="mt-4 bg-violet-600 hover:bg-violet-500 text-white"
            >
              <Plus size={13} />
              Create folder
            </Button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {folders.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => onOpen(f)}
              className="text-left rounded-[10px] border border-white/[0.06] bg-white/[0.015] hover:bg-white/[0.03] hover:border-white/[0.1] transition-colors p-4"
            >
              <div className="flex items-center gap-2.5">
                <div className="h-8 w-8 shrink-0 rounded-[8px] bg-violet-500/10 border border-violet-500/20 flex items-center justify-center">
                  <FolderIcon size={14} className="text-violet-600 dark:text-violet-300" />
                </div>
                <span className="text-[14px] text-white/90 truncate">{f.name}</span>
              </div>
              {f.description && (
                <p className="text-[12px] text-white/35 mt-2 line-clamp-2">
                  {f.description}
                </p>
              )}
              <div className="flex items-center gap-3 mt-3 text-[11px] text-white/45">
                <span className="inline-flex items-center gap-1">
                  <Users size={10} /> {f.lead_list_count}
                </span>
                <span className="inline-flex items-center gap-1">
                  <Megaphone size={10} /> {f.campaign_count}
                </span>
                <span className="inline-flex items-center gap-1">
                  <BookOpen size={10} /> {f.playbook_count}
                </span>
                <span className="inline-flex items-center gap-1">
                  <FileText size={10} /> {f.transcript_count}
                </span>
              </div>
            </button>
          ))}
        </div>
      )}

      <CreateFolderDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        onCreated={onCreated}
      />
    </>
  );
}

function CreateFolderDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setName("");
      setDescription("");
    }
  }, [open]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setSaving(true);
    try {
      await createFolder({
        name: trimmed,
        description: description.trim() || undefined,
      });
      toast.success(`Folder "${trimmed}" created`);
      onOpenChange(false);
      onCreated();
    } catch (err) {
      toast.error(formatFolderError(err, "Failed to create folder"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-[#0c0c10] border border-white/[0.08] sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="text-white text-[15px]">New folder</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-3 pt-1">
          <Input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Client / company name *"
            className="h-9 bg-white/[0.04] border-white/[0.1] text-[13px] text-white placeholder:text-white/30"
            required
          />
          <Input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Description (optional)"
            className="h-9 bg-white/[0.04] border-white/[0.1] text-[13px] text-white placeholder:text-white/30"
          />
          <div className="flex items-center gap-2 justify-end pt-1">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="text-white/50 hover:text-white"
              onClick={() => onOpenChange(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              disabled={!name.trim() || saving}
              className="bg-violet-600 hover:bg-violet-500 text-white disabled:opacity-40"
            >
              {saving && <Loader2 size={13} className="animate-spin" />}
              Create
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// Folder detail
// ---------------------------------------------------------------------------

function FolderDetail({
  folder,
  onBack,
  onDeleted,
}: {
  folder: Folder;
  onBack: () => void;
  onDeleted: () => void;
}) {
  const me = useMe((s) => s.data);
  const canCreateLists = canAccessWorkspace(me?.role);
  const canCreateCampaigns = canUseCampaigns(me?.role);

  const navigate = useNavigate();

  const [contents, setContents] = useState<FolderContents | null>(null);
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState(false);
  const [newListOpen, setNewListOpen] = useState(false);
  const [newCampaignOpen, setNewCampaignOpen] = useState(false);
  const [viewingListId, setViewingListId] = useState<string | null>(null);
  const [viewingCampaign, setViewingCampaign] = useState<CampaignOut | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setContents(await getFolderContents(folder.id));
    } catch (err) {
      toast.error(formatFolderError(err, "Failed to load folder"));
    } finally {
      setLoading(false);
    }
  }, [folder.id]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleDelete() {
    setDeleting(true);
    try {
      await deleteFolder(folder.id);
      toast.success(`Folder "${folder.name}" deleted`);
      onDeleted();
    } catch (err) {
      toast.error(formatFolderError(err, "Failed to delete folder"));
      setDeleting(false);
    }
  }

  async function handleViewCampaign(id: string) {
    try {
      setViewingCampaign(await getCampaign(id));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load campaign");
    }
  }

  const counts = contents?.folder ?? folder;

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onBack}
          className="h-7 w-7 flex items-center justify-center rounded-[6px] text-white/40 hover:text-white hover:bg-white/[0.05] transition-colors"
        >
          <ArrowLeft size={15} />
        </button>
        <div className="h-9 w-9 shrink-0 rounded-[10px] bg-violet-500/10 border border-violet-500/25 flex items-center justify-center">
          <FolderIcon size={16} className="text-violet-600 dark:text-violet-300" />
        </div>
        <div className="flex-1 min-w-0">
          <h1 className="text-lg font-medium text-white truncate">{folder.name}</h1>
          {folder.description && (
            <p className="text-[12px] text-white/40 mt-0.5">{folder.description}</p>
          )}
        </div>

        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button
              variant="outline"
              size="sm"
              className="border-red-500/25 bg-red-500/5 text-red-300 hover:bg-red-500/15"
            >
              <Trash2 size={13} />
              Delete folder
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent className="bg-[#0c0c10] border-white/[0.08]">
            <AlertDialogHeader>
              <AlertDialogTitle className="text-white">
                Delete "{folder.name}"?
              </AlertDialogTitle>
              <AlertDialogDescription className="text-white/50">
                This folder contains {counts.lead_list_count} lead list
                {counts.lead_list_count === 1 ? "" : "s"},{" "}
                {counts.campaign_count} campaign
                {counts.campaign_count === 1 ? "" : "s"}, and{" "}
                {counts.playbook_count} playbook
                {counts.playbook_count === 1 ? "" : "s"}. Deleting the folder
                will NOT delete these — they'll become Unfiled.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogAction
                onClick={handleDelete}
                disabled={deleting}
                className="bg-red-600 hover:bg-red-500 text-white"
              >
                {deleting ? <Loader2 size={13} className="animate-spin" /> : "Delete folder"}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-16 text-white/45">
          <Loader2 size={18} className="animate-spin mr-2" />
          Loading…
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          <ContentSection
            icon={<Users size={13} />}
            title="Lead lists"
            items={contents?.lead_lists ?? []}
            emptyLabel="No lead lists in this folder yet"
            onCreate={canCreateLists ? () => setNewListOpen(true) : undefined}
            onItemClick={(id) => setViewingListId(id)}
          />
          <ContentSection
            icon={<Megaphone size={13} />}
            title="Campaigns"
            items={contents?.campaigns ?? []}
            emptyLabel="No campaigns in this folder yet"
            onCreate={canCreateCampaigns ? () => setNewCampaignOpen(true) : undefined}
            onItemClick={handleViewCampaign}
          />
          <ContentSection
            icon={<BookOpen size={13} />}
            title="Playbooks"
            items={contents?.playbooks ?? []}
            emptyLabel="No playbooks in this folder yet"
            onItemClick={(id) => navigate(`/playbooks?id=${id}`)}
          />
          <ContentSection
            icon={<FileText size={13} />}
            title="Transcripts"
            items={(contents?.transcripts ?? []).map((t) => ({
              id: t.call_id,
              name: t.lead_name || t.call_id,
            }))}
            emptyLabel="No transcripts for this folder's campaigns yet"
            onItemClick={(callId) => navigate(`/transcripts?call_id=${callId}`)}
          />
        </div>
      )}

      <LeadListsDialog
        open={newListOpen || Boolean(viewingListId)}
        onOpenChange={(o) => {
          if (!o) {
            setNewListOpen(false);
            setViewingListId(null);
          }
        }}
        onImportIntoList={() => {
          setNewListOpen(false);
          setViewingListId(null);
        }}
        onListsChanged={load}
        initialFolderId={newListOpen ? folder.id : undefined}
        initialListId={viewingListId}
      />

      <CampaignWizardDialog
        open={newCampaignOpen}
        onClose={() => setNewCampaignOpen(false)}
        onCreated={load}
        initialFolderId={folder.id}
      />

      {viewingCampaign && (
        <CreateCampaignDialog
          campaign={viewingCampaign}
          open={Boolean(viewingCampaign)}
          onOpenChange={(o) => {
            if (!o) setViewingCampaign(null);
          }}
          onCreated={load}
          onSaved={load}
        />
      )}
    </div>
  );
}

function ContentSection({
  icon,
  title,
  items,
  emptyLabel,
  onCreate,
  onItemClick,
}: {
  icon: React.ReactNode;
  title: string;
  items: { id: string; name: string }[];
  emptyLabel: string;
  onCreate?: () => void;
  onItemClick?: (id: string) => void;
}) {
  return (
    <div className="rounded-[10px] border border-white/[0.06] bg-white/[0.015] p-4">
      <div className="flex items-center gap-2 text-[12px] font-medium text-white/70 mb-3">
        {icon}
        {title}
        <span className="text-white/35">({items.length})</span>
        {onCreate && (
          <button
            type="button"
            onClick={onCreate}
            title={`New ${title.toLowerCase().replace(/s$/, "")}`}
            className="ml-auto text-white/35 hover:text-white transition-colors"
          >
            <Plus size={13} />
          </button>
        )}
      </div>
      {items.length === 0 ? (
        <p className="text-[11px] text-white/35">{emptyLabel}</p>
      ) : (
        <ul className="space-y-1.5">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onItemClick?.(item.id)}
                disabled={!onItemClick}
                className="w-full text-left text-[12px] text-white/75 truncate rounded-[6px] px-2 py-1.5 bg-white/[0.02] enabled:hover:bg-white/[0.05] enabled:hover:text-white transition-colors disabled:cursor-default"
              >
                {item.name}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

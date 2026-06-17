import { useCallback, useEffect, useState } from "react";
import { AlertCircle, Globe, Loader2, Plus, RefreshCw, Upload } from "lucide-react";
import { toast } from "sonner";

import AddWebsiteDialog from "@/components/knowledge/AddWebsiteDialog";
import { KnowledgeSourcesTable } from "@/components/knowledge/KnowledgeSourcesTable";
import UploadKnowledgeDialog from "@/components/knowledge/UploadKnowledgeDialog";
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
import { Button } from "@/components/ui/button";
import { formatApiError } from "@/lib/apiError";
import {
  deleteKnowledgeSource,
  listKnowledgeSources,
  reprocessKnowledgeSource,
  type KnowledgeSource,
} from "@/services/knowledge";
import { canManageMembers, useMe } from "@/store/me";

const POLL_MS = 5000;

export default function KnowledgeCard() {
  const me = useMe((s) => s.data);
  const meLoading = useMe((s) => s.loading);
  const canManage = canManageMembers(me?.role);

  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [websiteOpen, setWebsiteOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeSource | null>(null);
  const [reprocessTarget, setReprocessTarget] = useState<KnowledgeSource | null>(
    null
  );
  const [actionSourceId, setActionSourceId] = useState<string | null>(null);

  const load = useCallback(async (opts?: { silent?: boolean }) => {
    const silent = opts?.silent ?? false;
    if (!silent) setLoading(true);
    else setRefreshing(true);

    try {
      const list = await listKnowledgeSources();
      setSources(list);
      setLoadError(null);
    } catch (err) {
      const message = formatApiError(err, "Failed to load knowledge sources");
      setLoadError(message);
      if (!silent) {
        toast.error(message);
      }
    } finally {
      if (!silent) setLoading(false);
      else setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    if (meLoading) return;
    load();
  }, [meLoading, load]);

  const hasProcessing = sources.some((s) => s.status === "processing");

  useEffect(() => {
    if (!hasProcessing) return;
    const timer = window.setInterval(() => {
      load({ silent: true });
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [hasProcessing, load]);

  async function confirmDelete() {
    if (!deleteTarget) return;
    setActionSourceId(deleteTarget.id);
    try {
      await deleteKnowledgeSource(deleteTarget.id);
      setSources((prev) => prev.filter((s) => s.id !== deleteTarget.id));
      toast.success(`Deleted ${deleteTarget.name}`);
    } catch (err) {
      toast.error(formatApiError(err, "Failed to delete source"));
    } finally {
      setActionSourceId(null);
      setDeleteTarget(null);
    }
  }

  async function confirmReprocess() {
    if (!reprocessTarget) return;
    setActionSourceId(reprocessTarget.id);
    try {
      const result = await reprocessKnowledgeSource(reprocessTarget.id);
      setSources((prev) =>
        prev.map((s) => (s.id === result.source.id ? result.source : s))
      );
      toast.success(`Reprocessing ${result.source.name}`);
    } catch (err) {
      toast.error(formatApiError(err, "Failed to reprocess source"));
    } finally {
      setActionSourceId(null);
      setReprocessTarget(null);
    }
  }

  if (meLoading) {
    return (
      <div className="flex items-center gap-2 text-white/40 text-[13px] py-8">
        <Loader2 size={14} className="animate-spin" />
        Loading…
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-[15px] font-medium text-white">Company Knowledge</h2>
          <p className="text-[12px] text-white/40 mt-0.5 max-w-2xl">
            Websites and documents your AI agents can reference during calls and
            conversations.
          </p>
          {!canManage && (
            <p className="text-[12px] text-white/35 mt-2">
              Only Owners and Admins can add or manage knowledge sources.
            </p>
          )}
        </div>

        {canManage && (
          <div className="flex flex-wrap items-center gap-2 self-start">
            <Button
              variant="outline"
              size="sm"
              onClick={() => load({ silent: true })}
              disabled={loading || refreshing}
              className="h-8 text-[12px] border-white/[0.08] bg-transparent text-white/70 hover:bg-white/[0.04]"
            >
              {refreshing ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <RefreshCw size={14} />
              )}
              <span className="ml-1.5">Refresh</span>
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setWebsiteOpen(true)}
              className="h-8 text-[12px] border-white/[0.08] bg-transparent text-white/70 hover:bg-white/[0.04]"
            >
              <Globe size={14} className="mr-1.5" />
              Add website
            </Button>
            <Button
              size="sm"
              onClick={() => setUploadOpen(true)}
              className="bg-violet-600 hover:bg-violet-500 h-8 text-[12px] font-medium"
            >
              <Upload size={14} className="mr-1.5" />
              Upload file
            </Button>
          </div>
        )}
      </div>

      {loadError && !loading && (
        <div className="rounded-[10px] border border-red-500/20 bg-red-500/[0.06] px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="flex items-start gap-2 text-[13px] text-red-200/90">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{loadError}</span>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => load()}
            className="h-8 text-[12px] border-red-500/20 bg-transparent text-red-200 hover:bg-red-500/[0.08] self-start sm:self-auto"
          >
            Retry
          </Button>
        </div>
      )}

      {!loadError && canManage && !loading && sources.length === 0 && (
        <div className="rounded-[10px] border border-dashed border-white/[0.08] bg-white/[0.02] px-6 py-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <p className="text-[13px] text-white/70 font-medium">
              Build your company knowledge base
            </p>
            <p className="text-[12px] text-white/35 mt-1 max-w-md">
              Start by crawling your marketing site or uploading product docs.
              Content is chunked, embedded, and indexed for retrieval.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setWebsiteOpen(true)}
              className="h-8 text-[12px] border-white/[0.08] bg-transparent text-white/70 hover:bg-white/[0.04]"
            >
              <Plus size={14} className="mr-1.5" />
              Add website
            </Button>
            <Button
              size="sm"
              onClick={() => setUploadOpen(true)}
              className="bg-violet-600 hover:bg-violet-500 h-8 text-[12px]"
            >
              <Upload size={14} className="mr-1.5" />
              Upload file
            </Button>
          </div>
        </div>
      )}

      <div className="rounded-[10px] border border-white/[0.05] overflow-hidden">
        <KnowledgeSourcesTable
          sources={sources}
          loading={loading}
          canManage={canManage}
          actionSourceId={actionSourceId}
          onReprocess={(source) => setReprocessTarget(source)}
          onDelete={(source) => setDeleteTarget(source)}
        />
      </div>

      {canManage && (
        <>
          <AddWebsiteDialog
            open={websiteOpen}
            onOpenChange={setWebsiteOpen}
            onCreated={() => load({ silent: true })}
          />
          <UploadKnowledgeDialog
            open={uploadOpen}
            onOpenChange={setUploadOpen}
            onUploaded={() => load({ silent: true })}
          />

          <AlertDialog
            open={!!deleteTarget}
            onOpenChange={(open) => !open && setDeleteTarget(null)}
          >
            <AlertDialogContent className="bg-[#0f0f12] border-white/[0.08]">
              <AlertDialogHeader>
                <AlertDialogTitle className="text-white">
                  Delete knowledge source?
                </AlertDialogTitle>
                <AlertDialogDescription className="text-white/50">
                  This removes <strong>{deleteTarget?.name}</strong> and all
                  indexed documents. This action cannot be undone.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel className="border-white/[0.08] bg-transparent text-white/70 hover:bg-white/[0.04]">
                  Cancel
                </AlertDialogCancel>
                <AlertDialogAction
                  onClick={confirmDelete}
                  className="bg-red-600 hover:bg-red-500"
                >
                  Delete
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>

          <AlertDialog
            open={!!reprocessTarget}
            onOpenChange={(open) => !open && setReprocessTarget(null)}
          >
            <AlertDialogContent className="bg-[#0f0f12] border-white/[0.08]">
              <AlertDialogHeader>
                <AlertDialogTitle className="text-white">
                  Reprocess source?
                </AlertDialogTitle>
                <AlertDialogDescription className="text-white/50">
                  This clears existing indexed content for{" "}
                  <strong>{reprocessTarget?.name}</strong> and runs ingestion
                  again from scratch.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel className="border-white/[0.08] bg-transparent text-white/70 hover:bg-white/[0.04]">
                  Cancel
                </AlertDialogCancel>
                <AlertDialogAction
                  onClick={confirmReprocess}
                  className="bg-violet-600 hover:bg-violet-500"
                >
                  Reprocess
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </>
      )}
    </div>
  );
}

import {
  FileText,
  Globe,
  Loader2,
  MoreHorizontal,
  RefreshCw,
  Trash2,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { KnowledgeStatusBadge } from "@/components/knowledge/KnowledgeStatusBadge";
import {
  KNOWLEDGE_TYPE_LABELS,
  knowledgeSourceDetail,
} from "@/lib/knowledgeCopy";
import type { KnowledgeSource } from "@/services/knowledge";

type Props = {
  sources: KnowledgeSource[];
  loading: boolean;
  canManage: boolean;
  actionSourceId: string | null;
  onReprocess: (source: KnowledgeSource) => void;
  onDelete: (source: KnowledgeSource) => void;
};

function SourceTypeIcon({ source }: { source: KnowledgeSource }) {
  if (source.source_type === "url") {
    return <Globe className="h-3.5 w-3.5 text-sky-300 shrink-0" />;
  }
  return <FileText className="h-3.5 w-3.5 text-violet-300 shrink-0" />;
}

export function KnowledgeSourcesTable({
  sources,
  loading,
  canManage,
  actionSourceId,
  onReprocess,
  onDelete,
}: Props) {
  return (
    <Table>
      <TableHeader>
        <TableRow className="border-white/[0.05] hover:bg-transparent">
          <TableHead className="text-white/40 font-medium text-[11px] uppercase tracking-wider">
            Source
          </TableHead>
          <TableHead className="text-white/40 font-medium text-[11px] uppercase tracking-wider">
            Type
          </TableHead>
          <TableHead className="text-white/40 font-medium text-[11px] uppercase tracking-wider">
            Documents
          </TableHead>
          <TableHead className="text-white/40 font-medium text-[11px] uppercase tracking-wider">
            Status
          </TableHead>
          <TableHead className="text-white/40 font-medium text-[11px] uppercase tracking-wider">
            Updated
          </TableHead>
          {canManage && <TableHead className="w-12" />}
        </TableRow>
      </TableHeader>

      <TableBody>
        {loading && (
          <TableRow>
            <TableCell colSpan={canManage ? 6 : 5} className="py-10">
              <div className="flex items-center justify-center gap-2 text-white/40 text-[13px]">
                <Loader2 size={14} className="animate-spin" />
                Loading knowledge sources…
              </div>
            </TableCell>
          </TableRow>
        )}

        {!loading && sources.length === 0 && (
          <TableRow>
            <TableCell colSpan={canManage ? 6 : 5} className="py-12">
              <div className="flex flex-col items-center text-center gap-2">
                <div className="h-10 w-10 rounded-full bg-white/[0.04] border border-white/[0.06] flex items-center justify-center">
                  <Globe className="h-4 w-4 text-white/30" />
                </div>
                <p className="text-[13px] text-white/60">No knowledge sources yet</p>
                <p className="text-[12px] text-white/35 max-w-sm">
                  Add a website or upload documents so your AI agents can answer
                  with company-specific context.
                </p>
              </div>
            </TableCell>
          </TableRow>
        )}

        {!loading &&
          sources.map((source) => {
            const detail = knowledgeSourceDetail(source);
            const isProcessing = source.status === "processing";
            const isBusy = actionSourceId === source.id;

            return (
              <TableRow
                key={source.id}
                className="border-white/[0.05] hover:bg-white/[0.02]"
              >
                <TableCell>
                  <div className="flex items-start gap-2 min-w-0">
                    <SourceTypeIcon source={source} />
                    <div className="min-w-0">
                      <p className="text-[13px] font-medium text-white/90 truncate">
                        {source.name}
                      </p>
                      {detail && (
                        <p className="text-[11px] text-white/35 truncate max-w-[280px]">
                          {detail}
                        </p>
                      )}
                      {source.description && (
                        <p className="text-[11px] text-white/30 truncate max-w-[280px] mt-0.5">
                          {source.description}
                        </p>
                      )}
                      {source.status === "failed" &&
                        (source.error_message ||
                          (typeof source.extra_data?.last_error === "string" &&
                            source.extra_data.last_error)) && (
                          <p className="text-[11px] text-red-300/80 truncate max-w-[280px] mt-0.5">
                            {source.error_message ||
                              String(source.extra_data?.last_error)}
                          </p>
                        )}
                    </div>
                  </div>
                </TableCell>
                <TableCell className="text-[12px] text-white/55 capitalize">
                  {KNOWLEDGE_TYPE_LABELS[source.source_type] ?? source.source_type}
                </TableCell>
                <TableCell className="text-[13px] text-white/70 tabular-nums">
                  {source.document_count}
                </TableCell>
                <TableCell>
                  <KnowledgeStatusBadge status={source.status} />
                </TableCell>
                <TableCell className="text-[12px] text-white/45">
                  {new Date(source.updated_at).toLocaleDateString()}
                </TableCell>
                {canManage && (
                  <TableCell className="text-right">
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7 text-white/40 hover:text-white"
                          disabled={isBusy}
                          aria-label="Source actions"
                        >
                          {isBusy ? (
                            <Loader2 size={14} className="animate-spin" />
                          ) : (
                            <MoreHorizontal size={14} />
                          )}
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent
                        align="end"
                        className="w-44 bg-[#111114] border-white/[0.08]"
                      >
                        <DropdownMenuLabel className="text-[11px] text-white/40 font-normal">
                          Manage source
                        </DropdownMenuLabel>
                        <DropdownMenuSeparator className="bg-white/[0.06]" />
                        <DropdownMenuItem
                          className="text-[12px]"
                          disabled={isBusy}
                          onClick={() => onReprocess(source)}
                        >
                          <RefreshCw className="mr-2 h-3.5 w-3.5" />
                          {isProcessing ? "Retry" : "Reprocess"}
                        </DropdownMenuItem>
                        <DropdownMenuSeparator className="bg-white/[0.06]" />
                        <DropdownMenuItem
                          className="text-[12px] text-red-400 focus:text-red-400 focus:bg-red-500/[0.08]"
                          disabled={isBusy}
                          onClick={() => onDelete(source)}
                        >
                          <Trash2 className="mr-2 h-3.5 w-3.5" />
                          Delete
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </TableCell>
                )}
              </TableRow>
            );
          })}
      </TableBody>
    </Table>
  );
}

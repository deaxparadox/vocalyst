import { Loader2, ArrowRight } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import type { WorkflowTemplate } from "@/types/workflow";

const NODE_COLORS: Record<string, { dot: string; text: string; bg: string }> = {
  EMAIL:     { dot: "bg-violet-500",  text: "text-violet-700 dark:text-violet-200",  bg: "bg-violet-100 dark:bg-violet-900/40 border-violet-200 dark:border-violet-700/50" },
  CALL:      { dot: "bg-indigo-500",  text: "text-indigo-700 dark:text-indigo-200",  bg: "bg-indigo-100 dark:bg-indigo-900/40 border-indigo-200 dark:border-indigo-700/50" },
  WAIT:      { dot: "bg-amber-500",   text: "text-amber-700 dark:text-amber-200",    bg: "bg-amber-100 dark:bg-amber-900/40 border-amber-200 dark:border-amber-700/50" },
  CONDITION: { dot: "bg-yellow-500",  text: "text-yellow-700 dark:text-yellow-200",  bg: "bg-yellow-100 dark:bg-yellow-900/40 border-yellow-200 dark:border-yellow-700/50" },
  LINKEDIN:  { dot: "bg-sky-500",     text: "text-sky-700 dark:text-sky-200",        bg: "bg-sky-100 dark:bg-sky-900/40 border-sky-200 dark:border-sky-700/50" },
  STOP:      { dot: "bg-rose-500",    text: "text-rose-700 dark:text-rose-200",      bg: "bg-rose-100 dark:bg-rose-900/40 border-rose-200 dark:border-rose-700/50" },
};

function NodeFlowPreview({ nodes }: { nodes: WorkflowTemplate["nodes"] }) {
  return (
    <div className="flex items-center flex-wrap gap-2 p-4 rounded-lg bg-white/[0.03] border border-white/[0.07]">
      {nodes.map((n, i) => {
        const type = (n.type as string).toUpperCase();
        const colors = NODE_COLORS[type] ?? {
          dot: "bg-muted-foreground/30",
          text: "text-muted-foreground",
          bg: "bg-muted border-border",
        };
        return (
          <span key={n.id as string} className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-mono font-medium ${colors.bg} ${colors.text}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${colors.dot}`} />
              {type}
            </span>
            {i < nodes.length - 1 && (
              <ArrowRight size={12} className="text-muted-foreground/40 shrink-0" />
            )}
          </span>
        );
      })}
    </div>
  );
}

interface Props {
  template: WorkflowTemplate;
  applying: boolean;
  onUse: () => void;
  onCancel: () => void;
}

export default function TemplatePreviewModal({ template, applying, onUse, onCancel }: Props) {
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onCancel(); }}>
      <DialogContent className="max-w-lg bg-popover border-border text-popover-foreground">
        <DialogHeader>
          <div className="flex items-center gap-2 mb-1">
            {template.category && (
              <span className="text-[10px] px-2 py-0.5 rounded border border-border bg-muted text-muted-foreground uppercase tracking-widest">
                {template.category}
              </span>
            )}
            {template.is_system && (
              <span className="text-[10px] px-2 py-0.5 rounded border border-violet-300 dark:border-violet-700/40 bg-violet-100 dark:bg-violet-900/30 text-violet-600 dark:text-violet-400 uppercase tracking-widest">
                System
              </span>
            )}
          </div>
          <DialogTitle className="text-popover-foreground text-lg">{template.name}</DialogTitle>
          {template.description && (
            <DialogDescription className="text-muted-foreground text-sm leading-relaxed">
              {template.description}
            </DialogDescription>
          )}
        </DialogHeader>

        {/* Node flow preview */}
        <div className="my-2 flex flex-col gap-2">
          <p className="text-[11px] text-muted-foreground uppercase tracking-widest">Workflow preview</p>
          <NodeFlowPreview nodes={template.nodes} />
        </div>

        {/* Stats */}
        <div className="flex gap-4 text-[12px] text-muted-foreground">
          <span>{template.nodes.length} nodes</span>
          <span>{template.edges.length} connections</span>
        </div>

        <DialogFooter className="gap-2">
          <Button
            variant="ghost"
            onClick={onCancel}
            className="text-muted-foreground hover:text-foreground"
          >
            Cancel
          </Button>
          <Button
            onClick={onUse}
            disabled={applying}
            className="bg-violet-600 hover:bg-violet-500 text-white"
          >
            {applying ? (
              <>
                <Loader2 size={13} className="animate-spin mr-1.5" />
                Applying…
              </>
            ) : (
              "Use Template"
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

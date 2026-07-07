/**
 * Reusable "move to folder" picker — shared by Lead Lists and Campaigns
 * (single-item and bulk). Callers supply an already-loaded `folders` list
 * (avoids a redundant fetch every time the dialog opens) and an `onConfirm`
 * that performs the actual move(s) via the existing PATCH endpoints and
 * throws on failure so the dialog stays open for a retry.
 */
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { Folder } from "@/types/folder";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  folders: Folder[];
  title: string;
  description?: string;
  /** Pre-selected folder — e.g. the item's current folder for a single move. */
  initialFolderId?: string | null;
  onConfirm: (folderId: string | null) => Promise<void>;
}

export default function MoveToFolderDialog({
  open,
  onOpenChange,
  folders,
  title,
  description,
  initialFolderId = null,
  onConfirm,
}: Props) {
  const [selected, setSelected] = useState<string | null>(initialFolderId);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) setSelected(initialFolderId);
  }, [open, initialFolderId]);

  async function handleConfirm() {
    setSubmitting(true);
    try {
      await onConfirm(selected);
      onOpenChange(false);
    } catch {
      // Caller already surfaced a toast; keep the dialog open for a retry.
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-[#0c0c10] border border-white/[0.08] sm:max-w-sm">
        <DialogHeader>
          <DialogTitle className="text-white text-[15px]">{title}</DialogTitle>
          {description && (
            <DialogDescription className="text-white/45 text-[12px]">
              {description}
            </DialogDescription>
          )}
        </DialogHeader>

        <Select
          value={selected ?? "__none__"}
          onValueChange={(v) => setSelected(v === "__none__" ? null : v)}
        >
          <SelectTrigger className="w-full h-9 bg-white/[0.04] border-white/[0.1] text-[13px] text-white">
            <SelectValue placeholder="Unfiled" />
          </SelectTrigger>
          <SelectContent className="bg-[#111114] border-white/[0.08]" position="popper">
            <SelectItem value="__none__">
              <span className="text-white/40 text-[13px]">Unfiled</span>
            </SelectItem>
            {folders.map((f) => (
              <SelectItem key={f.id} value={f.id}>
                {f.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <div className="flex items-center gap-2 justify-end pt-2">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="text-white/50 hover:text-white"
            onClick={() => onOpenChange(false)}
            disabled={submitting}
          >
            Cancel
          </Button>
          <Button
            type="button"
            size="sm"
            onClick={handleConfirm}
            disabled={submitting}
            className="bg-violet-600 hover:bg-violet-500 text-white disabled:opacity-40"
          >
            {submitting && <Loader2 size={13} className="animate-spin" />}
            Move
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

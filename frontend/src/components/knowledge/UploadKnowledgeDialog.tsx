import { useCallback, useEffect, useRef, useState } from "react";
import { FileText, Loader2, Upload, X } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { formatApiError } from "@/lib/apiError";
import { KNOWLEDGE_ACCEPTED_EXTENSIONS } from "@/lib/knowledgeCopy";
import { uploadKnowledgeFile } from "@/services/knowledge";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUploaded: () => void;
}

function isAcceptedFile(file: File): boolean {
  const lower = file.name.toLowerCase();
  return KNOWLEDGE_ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export default function UploadKnowledgeDialog({
  open,
  onOpenChange,
  onUploaded,
}: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [dragging, setDragging] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const reset = useCallback(() => {
    setFile(null);
    setName("");
    setTitle("");
    setDescription("");
    setDragging(false);
    setSubmitting(false);
  }, []);

  useEffect(() => {
    if (!open) reset();
  }, [open, reset]);

  function pickFile(next: File | null) {
    if (!next) {
      setFile(null);
      return;
    }
    if (!isAcceptedFile(next)) {
      toast.error("Supported formats: PDF, DOCX, PPTX");
      return;
    }
    setFile(next);
    if (!name.trim()) {
      setName(next.name.replace(/\.[^.]+$/, "").trim());
    }
    if (!title.trim()) {
      setTitle(next.name.replace(/\.[^.]+$/, "").trim());
    }
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault();
    setDragging(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) pickFile(dropped);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      toast.error("Choose a file to upload");
      return;
    }

    setSubmitting(true);
    try {
      const result = await uploadKnowledgeFile({
        file,
        name: name.trim() || undefined,
        title: title.trim() || undefined,
        description: description.trim() || undefined,
      });
      toast.success(`Started processing ${result.source.name}`);
      onOpenChange(false);
      onUploaded();
    } catch (err) {
      toast.error(formatApiError(err, "Failed to upload file"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-[#0f0f12] border-white/[0.08] sm:max-w-md">
        <DialogHeader>
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-[8px] bg-violet-500/10 border border-violet-500/20">
              <Upload className="h-4 w-4 text-violet-300" />
            </div>
            <div>
              <DialogTitle className="text-white text-[15px]">
                Upload file
              </DialogTitle>
              <DialogDescription className="text-white/40 text-[12px]">
                Add PDF, DOCX, or PPTX documents to your company knowledge base.
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4 pt-1">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            onClick={() => inputRef.current?.click()}
            className={cn(
              "rounded-[10px] border border-dashed px-4 py-8 text-center cursor-pointer transition-colors",
              dragging
                ? "border-violet-500/40 bg-violet-500/[0.06]"
                : "border-white/[0.1] bg-white/[0.02] hover:bg-white/[0.03]"
            )}
          >
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.docx,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation"
              className="hidden"
              onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
            />

            {file ? (
              <div className="flex items-center justify-center gap-2 text-[13px] text-white/80">
                <FileText className="h-4 w-4 text-violet-300" />
                <span className="truncate max-w-[220px]">{file.name}</span>
                <button
                  type="button"
                  className="text-white/40 hover:text-white"
                  onClick={(e) => {
                    e.stopPropagation();
                    pickFile(null);
                  }}
                  aria-label="Remove file"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <>
                <Upload className="mx-auto h-5 w-5 text-white/30 mb-2" />
                <p className="text-[13px] text-white/70">
                  Drop a file here or click to browse
                </p>
                <p className="text-[11px] text-white/35 mt-1">
                  PDF, DOCX, PPTX · max 25 MB
                </p>
              </>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="knowledge-file-name" className="text-[12px] text-white/60">
              Source name <span className="text-white/30">(optional)</span>
            </Label>
            <Input
              id="knowledge-file-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Defaults to the filename"
              className="bg-white/[0.03] border-white/[0.08] text-[13px]"
              disabled={submitting}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="knowledge-file-title" className="text-[12px] text-white/60">
              Document title <span className="text-white/30">(optional)</span>
            </Label>
            <Input
              id="knowledge-file-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Shown in search results"
              className="bg-white/[0.03] border-white/[0.08] text-[13px]"
              disabled={submitting}
            />
          </div>

          <div className="space-y-1.5">
            <Label
              htmlFor="knowledge-file-description"
              className="text-[12px] text-white/60"
            >
              Description <span className="text-white/30">(optional)</span>
            </Label>
            <Textarea
              id="knowledge-file-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What this document covers"
              rows={2}
              className="bg-white/[0.03] border-white/[0.08] text-[13px] resize-none"
              disabled={submitting}
            />
          </div>

          <DialogFooter className="gap-2 sm:gap-0">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={submitting}
              className="border-white/[0.08] bg-transparent text-white/70 hover:bg-white/[0.04]"
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={submitting || !file}
              className="bg-violet-600 hover:bg-violet-500"
            >
              {submitting ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Uploading…
                </>
              ) : (
                "Upload & process"
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

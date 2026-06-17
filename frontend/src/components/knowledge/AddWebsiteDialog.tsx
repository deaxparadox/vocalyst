import { useEffect, useState } from "react";
import { Globe, Loader2 } from "lucide-react";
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
import { formatApiError } from "@/lib/apiError";
import { createWebsiteSource } from "@/services/knowledge";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
}

export default function AddWebsiteDialog({ open, onOpenChange, onCreated }: Props) {
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [crawlLimit, setCrawlLimit] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) {
      setWebsiteUrl("");
      setName("");
      setDescription("");
      setCrawlLimit("");
      setSubmitting(false);
    }
  }, [open]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!websiteUrl.trim()) {
      toast.error("Website URL is required");
      return;
    }

    let parsedCrawlLimit: number | undefined;
    if (crawlLimit.trim()) {
      parsedCrawlLimit = Number.parseInt(crawlLimit.trim(), 10);
      if (!Number.isFinite(parsedCrawlLimit) || parsedCrawlLimit < 1) {
        toast.error("Page limit must be a positive number");
        return;
      }
      if (parsedCrawlLimit > 500) {
        toast.error("Page limit cannot exceed 500");
        return;
      }
    }

    setSubmitting(true);
    try {
      const result = await createWebsiteSource({
        website_url: websiteUrl.trim(),
        name: name.trim() || undefined,
        description: description.trim() || undefined,
        crawl_limit: parsedCrawlLimit,
      });
      toast.success(`Started crawling ${result.source.name}`);
      onOpenChange(false);
      onCreated();
    } catch (err) {
      toast.error(formatApiError(err, "Failed to add website"));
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
              <Globe className="h-4 w-4 text-violet-300" />
            </div>
            <div>
              <DialogTitle className="text-white text-[15px]">
                Add website
              </DialogTitle>
              <DialogDescription className="text-white/40 text-[12px]">
                Crawl a public site and index its content for your AI agents.
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4 pt-1">
          <div className="space-y-1.5">
            <Label htmlFor="knowledge-website-url" className="text-[12px] text-white/60">
              Website URL
            </Label>
            <Input
              id="knowledge-website-url"
              value={websiteUrl}
              onChange={(e) => setWebsiteUrl(e.target.value)}
              placeholder="https://example.com"
              className="bg-white/[0.03] border-white/[0.08] text-[13px]"
              disabled={submitting}
              autoFocus
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="knowledge-website-name" className="text-[12px] text-white/60">
              Display name <span className="text-white/30">(optional)</span>
            </Label>
            <Input
              id="knowledge-website-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Defaults to the site hostname"
              className="bg-white/[0.03] border-white/[0.08] text-[13px]"
              disabled={submitting}
            />
          </div>

          <div className="space-y-1.5">
            <Label
              htmlFor="knowledge-website-crawl-limit"
              className="text-[12px] text-white/60"
            >
              Page limit <span className="text-white/30">(optional)</span>
            </Label>
            <Input
              id="knowledge-website-crawl-limit"
              type="number"
              min={1}
              max={500}
              value={crawlLimit}
              onChange={(e) => setCrawlLimit(e.target.value)}
              placeholder="Defaults to server limit (e.g. 50)"
              className="bg-white/[0.03] border-white/[0.08] text-[13px]"
              disabled={submitting}
            />
            <p className="text-[11px] text-white/30">
              Lower values finish faster — limits URLs discovered and indexed.
            </p>
          </div>

          <div className="space-y-1.5">
            <Label
              htmlFor="knowledge-website-description"
              className="text-[12px] text-white/60"
            >
              Description <span className="text-white/30">(optional)</span>
            </Label>
            <Textarea
              id="knowledge-website-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What this source is used for"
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
              disabled={submitting}
              className="bg-violet-600 hover:bg-violet-500"
            >
              {submitting ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Starting…
                </>
              ) : (
                "Add website"
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

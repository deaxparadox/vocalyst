import type {
  KnowledgeSourceStatus,
  KnowledgeSourceType,
} from "@/services/knowledge";

export const KNOWLEDGE_STATUS_META: Record<
  KnowledgeSourceStatus,
  { label: string; pill: string; description: string }
> = {
  processing: {
    label: "Processing",
    pill: "border-amber-500/20 bg-amber-500/[0.08] text-amber-300",
    description: "Content is being crawled, parsed, and indexed.",
  },
  completed: {
    label: "Ready",
    pill: "border-emerald-500/20 bg-emerald-500/[0.08] text-emerald-300",
    description: "Indexed and available for AI retrieval.",
  },
  failed: {
    label: "Failed",
    pill: "border-red-500/20 bg-red-500/[0.08] text-red-300",
    description: "Ingestion failed. Try reprocessing or check the source.",
  },
  active: {
    label: "Active",
    pill: "border-sky-500/20 bg-sky-500/[0.08] text-sky-300",
    description: "Source is active.",
  },
  archived: {
    label: "Archived",
    pill: "border-white/[0.08] bg-white/[0.03] text-white/50",
    description: "Archived and hidden from default lists.",
  },
};

export const KNOWLEDGE_TYPE_LABELS: Record<KnowledgeSourceType, string> = {
  url: "Website",
  upload: "File",
  manual: "Manual",
};

export const KNOWLEDGE_ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".pptx"];

export function knowledgeSourceDetail(source: {
  source_type: KnowledgeSourceType;
  extra_data: Record<string, unknown> | null;
}): string | null {
  const extra = source.extra_data ?? {};
  if (source.source_type === "url") {
    const url = extra.root_url;
    return typeof url === "string" ? url : null;
  }
  if (source.source_type === "upload") {
    const filename = extra.filename;
    return typeof filename === "string" ? filename : null;
  }
  return null;
}

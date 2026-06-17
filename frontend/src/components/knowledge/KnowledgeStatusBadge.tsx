import {
  AlertCircle,
  Archive,
  CheckCircle2,
  Clock,
  Loader2,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { KNOWLEDGE_STATUS_META } from "@/lib/knowledgeCopy";
import type { KnowledgeSourceStatus } from "@/services/knowledge";

export function KnowledgeStatusBadge({
  status,
}: {
  status: KnowledgeSourceStatus;
}) {
  const meta = KNOWLEDGE_STATUS_META[status] ?? KNOWLEDGE_STATUS_META.active;

  const icon =
    status === "processing" ? (
      <Loader2 className="w-3 h-3 animate-spin" />
    ) : status === "completed" ? (
      <CheckCircle2 className="w-3 h-3" />
    ) : status === "failed" ? (
      <AlertCircle className="w-3 h-3" />
    ) : status === "archived" ? (
      <Archive className="w-3 h-3" />
    ) : (
      <Clock className="w-3 h-3" />
    );

  return (
    <Badge
      variant="outline"
      title={meta.description}
      className={`inline-flex items-center gap-1.5 font-normal text-[11px] capitalize ${meta.pill}`}
    >
      {icon}
      {meta.label}
    </Badge>
  );
}

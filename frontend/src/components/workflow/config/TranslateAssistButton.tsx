import { useState } from "react";
import { Languages, Loader2, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { translateTemplate } from "@/services/ai";
import { CAMPAIGN_LANGUAGES } from "@/types/campaign";

/**
 * Authoring-time "Translate to <language>" assist — shared across any
 * node-content editor (Email today; LinkedIn/future channels later) since
 * the backend endpoint's contract is field-name-keyed, not channel-specific.
 * See docs/specs/multilingual-campaign-spec.md.
 *
 * Manual, human-gated: populates the caller's fields with a draft
 * translation via `onTranslated` — never auto-saves. A one-click "Undo"
 * restores the pre-translation snapshot captured at click-time.
 */

interface Props {
  /** Current field values to translate, keyed by name (e.g. subject/body). */
  fields: Record<string, string>;
  /** Target BCP-47 language code, e.g. "fr", "es-MX". */
  targetLanguage: string;
  /** Called with the translated fields (same keys) — caller applies them. */
  onTranslated: (fields: Record<string, string>) => void;
}

function languageLabel(code: string): string {
  return CAMPAIGN_LANGUAGES.find((l) => l.value === code)?.label ?? code;
}

export default function TranslateAssistButton({
  fields,
  targetLanguage,
  onTranslated,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [undoSnapshot, setUndoSnapshot] = useState<Record<string, string> | null>(
    null
  );

  const hasContent = Object.values(fields).some((v) => v.trim().length > 0);
  const label = languageLabel(targetLanguage);

  async function handleTranslate() {
    if (loading || !hasContent) return;
    setLoading(true);
    const before = { ...fields };
    try {
      const result = await translateTemplate({
        fields,
        target_language: targetLanguage,
      });
      onTranslated(result.fields);
      setUndoSnapshot(before);

      const warnings = Object.values(result.token_warnings).flat();
      if (warnings.length > 0) {
        toast.warning(
          `Translated, but review variables — ${warnings.join("; ")}`
        );
      } else {
        toast.success(`Translated to ${label}`);
      }
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Translation failed — please retry"
      );
    } finally {
      setLoading(false);
    }
  }

  function handleUndo() {
    if (!undoSnapshot) return;
    onTranslated(undoSnapshot);
    setUndoSnapshot(null);
  }

  return (
    <div className="flex items-center gap-2">
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => void handleTranslate()}
        disabled={loading || !hasContent}
        className="h-7 gap-1.5 text-[11px]"
      >
        {loading ? (
          <Loader2 size={12} className="animate-spin" />
        ) : (
          <Languages size={12} />
        )}
        Translate to {label}
      </Button>
      {undoSnapshot && !loading && (
        <button
          type="button"
          onClick={handleUndo}
          className="flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground transition-colors"
        >
          <RotateCcw size={11} />
          Undo
        </button>
      )}
    </div>
  );
}

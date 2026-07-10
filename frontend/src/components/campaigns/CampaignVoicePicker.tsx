import { useEffect, useMemo, useRef, useState } from "react";
import { Loader2, Play, Square } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  getVoiceRegistry,
  previewVoice,
  type RegistryVoice,
  type VoiceRegistry,
} from "@/services/tts";
import { getPlaybook } from "@/services/playbook";
import type { CampaignVoiceFields } from "@/types/campaign";

/**
 * Campaign Voice Configuration — explicit "Use Playbook Default Voice" vs.
 * "Override Voice Settings" choice, backed entirely by whether the
 * campaign's voice_* fields are null (default) or set (override). No
 * backend changes — this only changes how the choice is presented; the
 * resolution precedence (campaign override wins when set, else playbook
 * default) is unchanged in telephony/service.py::initiate_outbound.
 * See docs/specs/multilingual-campaign-spec.md §12.
 */

// A short, natural sentence per language for the preview button — reusing
// VoiceSettings.tsx's fixed English PREVIEW_TEXT verbatim would ask a
// French/Hindi voice to speak an English sentence, which doesn't show how
// it'll actually sound in the campaign's real language.
const PREVIEW_TEXT_BY_LANGUAGE: Record<string, string> = {
  en: "Hi, this is your AI agent. Thank you for taking my call.",
  fr: "Bonjour, ici votre assistant IA. Merci d'avoir pris cet appel.",
  de: "Hallo, hier ist Ihr KI-Assistent. Danke, dass Sie abgenommen haben.",
  nl: "Hallo, dit is uw AI-assistent. Bedankt dat u opneemt.",
  "es-mx": "Hola, soy tu asistente de IA. Gracias por responder mi llamada.",
  hi: "Namaste, main aapka AI sahayak hoon. Call lene ke liye dhanyavaad.",
};

function previewTextFor(language: string): string {
  return (
    PREVIEW_TEXT_BY_LANGUAGE[language.toLowerCase()] ??
    PREVIEW_TEXT_BY_LANGUAGE.en
  );
}

function genderLabel(g: string): string {
  return g.charAt(0).toUpperCase() + g.slice(1);
}

function voiceOptionLabel(v: RegistryVoice): string {
  return v.accent ? `${v.name} (${v.accent})` : v.name;
}

function voiceSummary(name: string | null, gender: string | null, accent: string | null): string {
  const bits = [gender ? genderLabel(gender) : null, accent].filter(Boolean);
  return bits.length ? `${name} (${bits.join(", ")})` : String(name);
}

const selectClass =
  "w-full h-9 bg-white/[0.04] border border-white/[0.09] rounded-[8px] px-3 text-[13px] text-white disabled:opacity-50";

type PlaybookVoice = {
  voice_provider: string | null;
  voice_id: string | null;
  voice_name: string | null;
  voice_gender: string | null;
  voice_accent: string | null;
};

type Mode = "default" | "override";

interface Props {
  language: string;
  value: CampaignVoiceFields;
  onChange: (patch: Partial<CampaignVoiceFields>) => void;
  /** The campaign's attached playbook, to look up + display its default voice.
   *  Pass `null` when no playbook is selected yet (e.g. earlier wizard steps). */
  playbookId: string | null;
  /** The campaign's own id, once it exists (edit dialog only — the wizard's
   *  draft campaign doesn't exist yet). When set and in "default" mode,
   *  preview resolves server-side via the campaign so it can never diverge
   *  from what the live call will actually use. */
  campaignId?: string | null;
  disabled?: boolean;
}

const EMPTY_OVERRIDE: CampaignVoiceFields = {
  voice_provider: null,
  voice_id: null,
  voice_name: null,
  voice_gender: null,
  voice_accent: null,
};

export default function CampaignVoicePicker({
  language,
  value,
  onChange,
  playbookId,
  campaignId,
  disabled,
}: Props) {
  const [registry, setRegistry] = useState<VoiceRegistry | null>(null);
  const [loadingRegistry, setLoadingRegistry] = useState(true);
  const [playbookVoice, setPlaybookVoice] = useState<PlaybookVoice | null>(null);
  const [loadingPlaybookVoice, setLoadingPlaybookVoice] = useState(false);
  const [previewing, setPreviewing] = useState(false);

  // Explicit mode, not purely derived from `value` — a user picking Gender
  // first (before Voice) must stay in "override" mode with voice_id still
  // null, rather than the UI snapping back to "default".
  const [mode, setMode] = useState<Mode>(value.voice_id ? "override" : "default");

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const urlRef = useRef<string | null>(null);

  useEffect(() => {
    let alive = true;
    getVoiceRegistry()
      .then((reg) => alive && setRegistry(reg))
      .catch(() => {})
      .finally(() => alive && setLoadingRegistry(false));
    return () => {
      alive = false;
    };
  }, []);

  // Fetch the attached playbook's own voice fields whenever it changes, so
  // "Use Playbook Default Voice" can show what that actually is instead of
  // just naming the concept.
  useEffect(() => {
    if (!playbookId) {
      setPlaybookVoice(null);
      return;
    }
    let alive = true;
    setLoadingPlaybookVoice(true);
    getPlaybook(playbookId)
      .then((pb) => {
        if (!alive) return;
        setPlaybookVoice({
          voice_provider: pb.voice_provider,
          voice_id: pb.voice_id,
          voice_name: pb.voice_name,
          voice_gender: pb.voice_gender,
          voice_accent: pb.voice_accent,
        });
      })
      .catch(() => alive && setPlaybookVoice(null))
      .finally(() => alive && setLoadingPlaybookVoice(false));
    return () => {
      alive = false;
    };
  }, [playbookId]);

  useEffect(() => {
    return () => {
      audioRef.current?.pause();
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    };
  }, []);

  const filteredVoices: RegistryVoice[] = useMemo(() => {
    if (!registry) return [];
    return registry.voices.filter((v) => {
      if (v.language.toLowerCase() !== language.toLowerCase()) return false;
      if (value.voice_gender && v.gender !== value.voice_gender) return false;
      return true;
    });
  }, [registry, language, value.voice_gender]);

  // Changing Language or Gender invalidates a previously-picked voice that
  // no longer matches — clear it rather than silently keeping a stale,
  // mismatched selection.
  useEffect(() => {
    if (mode !== "override" || !registry || !value.voice_id) return;
    const stillMatches = filteredVoices.some(
      (v) => v.voice_id === value.voice_id
    );
    if (!stillMatches) {
      onChange({
        voice_id: null,
        voice_name: null,
        voice_provider: null,
        voice_gender: value.voice_gender, // gender itself is the user's choice, keep it
        voice_accent: null,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [language, value.voice_gender, registry, mode]);

  function switchMode(next: Mode) {
    setMode(next);
    if (next === "default") {
      // Explicitly clear any override — the backend keys off voice_id being
      // non-null, so leaving stale values here would silently keep the
      // override active even though the UI now says "using default".
      onChange(EMPTY_OVERRIDE);
    }
  }

  function selectGender(gender: string) {
    onChange({ voice_gender: gender || null });
  }

  function selectVoice(voiceId: string) {
    const v = registry?.voices.find((x) => x.voice_id === voiceId);
    if (!v) {
      onChange({ voice_id: null, voice_name: null, voice_provider: null, voice_accent: null });
      return;
    }
    onChange({
      voice_provider: v.provider,
      voice_id: v.voice_id,
      voice_name: v.name,
      voice_gender: v.gender,
      voice_accent: v.accent,
    });
  }

  function stopPreview() {
    audioRef.current?.pause();
    if (audioRef.current) audioRef.current.currentTime = 0;
    setPreviewing(false);
  }

  // The voice that will actually be used: the campaign's override in
  // "override" mode, the playbook's own voice in "default" mode — preview
  // always reflects whichever one is really in effect.
  const effectiveVoiceId =
    mode === "override" ? value.voice_id : playbookVoice?.voice_id;
  const effectiveVoiceProvider =
    mode === "override" ? value.voice_provider : playbookVoice?.voice_provider;

  async function handlePreview() {
    if (previewing) {
      stopPreview();
      return;
    }
    setPreviewing(true);
    try {
      // In "default" mode with a real campaign, let the server resolve the
      // effective voice via the campaign — the exact precedence the live
      // call uses, so this can't drift from `playbookVoice` going stale.
      // "override" mode always sends the pending (possibly unsaved) client
      // selection directly — resolving via campaign_id here would silently
      // preview the last *saved* voice instead of what's on screen.
      const url =
        mode === "default" && campaignId
          ? await previewVoice({
              campaign_id: campaignId,
              text: previewTextFor(language),
            })
          : await previewVoice({
              voice_id: effectiveVoiceId || undefined,
              provider: effectiveVoiceProvider || "elevenlabs",
              text: previewTextFor(language),
            });
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
      urlRef.current = url;
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => setPreviewing(false);
      audio.onerror = () => {
        setPreviewing(false);
        toast.error("Could not play the preview audio.");
      };
      await audio.play();
    } catch (err) {
      setPreviewing(false);
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data
          ?.detail ||
        (err instanceof Error ? err.message : "Preview failed");
      toast.error(msg);
    }
  }

  const genders = registry?.genders ?? ["female", "male"];
  const noVoicesAvailable =
    Boolean(value.voice_gender) && filteredVoices.length === 0;
  const voiceSelectDisabled = disabled || noVoicesAvailable;

  return (
    <div className="space-y-3">
      {/* Mode toggle */}
      <div className="flex gap-2">
        <Button
          type="button"
          size="sm"
          variant={mode === "default" ? "default" : "outline"}
          disabled={disabled}
          onClick={() => switchMode("default")}
          className={mode === "default" ? "bg-violet-600 hover:bg-violet-500" : ""}
        >
          Use Playbook Default Voice
        </Button>
        <Button
          type="button"
          size="sm"
          variant={mode === "override" ? "default" : "outline"}
          disabled={disabled}
          onClick={() => switchMode("override")}
          className={mode === "override" ? "bg-violet-600 hover:bg-violet-500" : ""}
        >
          Override Voice Settings
        </Button>
      </div>

      {mode === "default" ? (
        <div className="rounded-[8px] border border-white/[0.08] bg-white/[0.02] px-3 py-2.5">
          {loadingPlaybookVoice ? (
            <span className="flex items-center gap-2 text-[12px] text-white/45">
              <Loader2 size={13} className="animate-spin" /> Loading playbook
              voice…
            </span>
          ) : !playbookId ? (
            <span className="text-[12px] text-white/45">
              Select a playbook to see its default voice.
            </span>
          ) : !playbookVoice?.voice_id ? (
            <span className="text-[12px] text-white/45">
              This playbook has no voice configured — calls will fall back to
              the account default.
            </span>
          ) : (
            <span className="text-[13px] text-white/80">
              Playbook default:{" "}
              <strong>
                {voiceSummary(
                  playbookVoice.voice_name,
                  playbookVoice.voice_gender,
                  playbookVoice.voice_accent
                )}
              </strong>
            </span>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-[10px] uppercase tracking-wide font-medium text-white/40 mb-1.5">
              Gender
            </label>
            <select
              className={selectClass}
              disabled={disabled || loadingRegistry}
              value={value.voice_gender ?? ""}
              onChange={(e) => selectGender(e.target.value)}
            >
              <option value="">Any</option>
              {genders.map((g) => (
                <option key={g} value={g}>
                  {genderLabel(g)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[10px] uppercase tracking-wide font-medium text-white/40 mb-1.5">
              Voice
            </label>
            <select
              className={selectClass}
              disabled={voiceSelectDisabled || loadingRegistry}
              value={value.voice_id ?? ""}
              onChange={(e) => selectVoice(e.target.value)}
            >
              {noVoicesAvailable ? (
                <option value="">No voices available</option>
              ) : (
                <>
                  <option value="">Select a voice…</option>
                  {filteredVoices.map((v) => (
                    <option key={v.voice_id} value={v.voice_id}>
                      {voiceOptionLabel(v)}
                    </option>
                  ))}
                </>
              )}
            </select>
            {noVoicesAvailable && (
              <p className="text-[10px] text-amber-600/70 dark:text-amber-300/70 mt-1">
                No {value.voice_gender} voices available for this language.
              </p>
            )}
          </div>
        </div>
      )}

      <div className="flex items-center gap-3 flex-wrap">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={!effectiveVoiceId}
          onClick={handlePreview}
        >
          {previewing ? (
            <>
              <Square size={13} className="mr-1.5" />
              Stop
            </>
          ) : (
            <>
              <Play size={13} className="mr-1.5" />
              Preview voice
            </>
          )}
        </Button>
        <span className="text-[11px] text-white/40">
          {effectiveVoiceId
            ? `Plays: "${previewTextFor(language)}"`
            : "No voice available to preview yet."}
        </span>
      </div>
    </div>
  );
}

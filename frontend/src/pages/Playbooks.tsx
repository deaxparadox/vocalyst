import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  BookOpen,
  Building2,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  Copy,
  Loader2,
  MessageCircleHeart,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Trash2,
  Users,
  Volume2,
} from "lucide-react";
import { toast } from "sonner";

import AppLayout from "@/components/layout/AppLayout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useMe, canManageMembers } from "@/store/me";
import {
  archivePlaybook,
  createPlaybook,
  duplicatePlaybook,
  flushPlaybookUpdate,
  getPlaybook,
  listPlaybooks,
  publishPlaybook,
  updatePlaybook,
  type PlaybookDetail,
  type PlaybookFramework,
  type PlaybookSummary,
  type UpdatePlaybookInput,
} from "@/services/playbook";
import { listFolders } from "@/services/folders";
import type { Folder } from "@/types/folder";
import { listPersonas, type Persona } from "@/services/ai";
import PlaybookFieldEditor from "@/components/playbooks/PlaybookFieldEditor";
import ObjectionHandling from "@/components/playbooks/ObjectionHandling";
import CompanyIntroduction from "@/components/playbooks/CompanyIntroduction";
import VoiceSettings from "@/components/playbooks/VoiceSettings";
import {
  validateAgentName,
  validateCompanyFields,
} from "@/lib/playbookCompany";
import {
  defaultFieldsForFramework,
  frameworkSwitchMessage,
  shouldReplaceFieldsOnFrameworkChange,
} from "@/lib/playbookFieldPresets";
import {
  FRAMEWORK_META,
  FRAMEWORK_PILL_CLASS,
  STATUS_META,
  personaLabel,
} from "@/lib/playbookCopy";

const FRAMEWORKS: PlaybookFramework[] = ["BANT", "MEDDICC", "CUSTOM"];

function applyFrameworkChange(
  detail: PlaybookDetail,
  newFramework: PlaybookFramework
): PlaybookDetail | null {
  if (newFramework === detail.framework) return detail;
  if (
    shouldReplaceFieldsOnFrameworkChange(
      detail.fields,
      detail.framework,
      newFramework
    )
  ) {
    if (!window.confirm(frameworkSwitchMessage(newFramework))) return null;
    return {
      ...detail,
      framework: newFramework,
      fields: defaultFieldsForFramework(newFramework),
    };
  }
  return { ...detail, framework: newFramework };
}

// ── Autosave plumbing ────────────────────────────────────────────────────────
const AUTOSAVE_DEBOUNCE_MS = 1500;

type SaveStatus = "idle" | "unsaved" | "saving" | "saved" | "error";

const draftKey = (id: string) => `playbook_draft_${id}`;

/** The exact payload sent to PATCH /playbooks/{id}. Shared by manual + autosave.
 *
 * All nullable fields are sent as-is (null included). The backend uses
 * model_fields_set to distinguish "absent" (no change) from "null" (clear),
 * so we must not convert null → undefined here.
 */
function buildUpdatePayload(detail: PlaybookDetail): UpdatePlaybookInput {
  return {
    name: detail.name,
    description: detail.description,
    folder_id: detail.folder_id ?? null,
    framework: detail.framework,
    persona_name: detail.persona_name,
    agent_name: detail.agent_name,
    system_prompt: detail.system_prompt,
    opening_line: detail.opening_line,
    default_objective: detail.default_objective,
    voice_provider: detail.voice_provider,
    voice_id: detail.voice_id,
    voice_name: detail.voice_name,
    voice_gender: detail.voice_gender,
    voice_accent: detail.voice_accent,
    voice_language: detail.voice_language,
    company_name: detail.company_name,
    company_intro: detail.company_intro,
    company_description: detail.company_description,
    value_proposition: detail.value_proposition,
    fields: detail.fields.map((f) => ({
      key: f.key,
      display_name: f.display_name,
      description: f.description ?? undefined,
      weight: f.weight,
      required: f.required,
      cue_patterns: f.cue_patterns,
      position: f.position,
    })),
    branches: detail.branches ?? [],
    objections: detail.objections ?? [],
  };
}

/**
 * Stable signature of the editable content. Excludes server-managed fields
 * (version, updated_at, …) so a save response never looks like a fresh edit.
 */
function snapshotOf(detail: PlaybookDetail): string {
  return JSON.stringify(buildUpdatePayload(detail));
}

function isSaveable(detail: PlaybookDetail): boolean {
  return !validateAgentName(detail) && !validateCompanyFields(detail);
}

export default function Playbooks() {
  const me = useMe((s) => s.data);
  const canEdit = canManageMembers(me?.role);

  // A folder's detail view (or any other deep link) can open a specific
  // playbook directly via ?id=... — falls back to the usual "first in the
  // list" default in loadList() when absent.
  const [searchParams] = useSearchParams();
  const [playbooks, setPlaybooks] = useState<PlaybookSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(() => searchParams.get("id"));
  const [detail, setDetail] = useState<PlaybookDetail | null>(null);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [saveStatus, setSaveStatus] = useState<SaveStatus>("idle");

  // Signature of the last state known to be persisted on the server. Edits are
  // "dirty" whenever the current snapshot differs from this.
  const savedSnapshotRef = useRef<string>("");
  const autosaveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Latest values mirrored into refs so the unload/hide handler (registered
  // once) can flush the most recent edit without re-subscribing on every keystroke.
  const detailRef = useRef<PlaybookDetail | null>(null);
  const canEditRef = useRef(canEdit);
  useEffect(() => {
    detailRef.current = detail;
  }, [detail]);
  useEffect(() => {
    canEditRef.current = canEdit;
  }, [canEdit]);

  async function loadList() {
    setLoading(true);
    try {
      const rows = await listPlaybooks();
      setPlaybooks(rows);
      if (rows.length && !selectedId) setSelectedId(rows[0].id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load playbooks");
    } finally {
      setLoading(false);
    }
  }

  async function loadDetail(id: string) {
    try {
      const pb = await getPlaybook(id);
      const serverSnapshot = snapshotOf(pb);
      let next = pb;

      // Recover a locally-backed-up draft if it diverges from the server copy.
      try {
        const raw = sessionStorage.getItem(draftKey(id));
        if (raw) {
          const draft = JSON.parse(raw) as PlaybookDetail;
          if (snapshotOf(draft) !== serverSnapshot) {
            if (
              window.confirm(
                "You have unsaved changes to this playbook from a previous session. Restore them?"
              )
            ) {
              next = draft;
            } else {
              sessionStorage.removeItem(draftKey(id));
            }
          } else {
            // Draft matches the server — nothing to recover.
            sessionStorage.removeItem(draftKey(id));
          }
        }
      } catch {
        /* ignore malformed/inaccessible draft */
      }

      // Cancel any pending autosave from the previously-selected playbook.
      if (autosaveTimer.current) {
        clearTimeout(autosaveTimer.current);
        autosaveTimer.current = null;
      }
      savedSnapshotRef.current = serverSnapshot;
      setDetail(next);
      setSaveStatus(snapshotOf(next) === serverSnapshot ? "idle" : "unsaved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load playbook");
    }
  }

  useEffect(() => {
    loadList();
    listPersonas().then(setPersonas).catch(() => {});
    listFolders().then(setFolders).catch(() => setFolders([]));
  }, []);

  useEffect(() => {
    if (selectedId) loadDetail(selectedId);
  }, [selectedId]);

  // Back up edits locally (instant) and debounce a save to the server.
  useEffect(() => {
    if (!detail || !canEdit) return;

    // Always keep a local copy so a reload/tab-discard never loses work.
    try {
      sessionStorage.setItem(draftKey(detail.id), JSON.stringify(detail));
    } catch {
      /* ignore quota / privacy-mode errors */
    }

    const snapshot = snapshotOf(detail);
    if (snapshot === savedSnapshotRef.current) {
      // In sync with the server (e.g. right after a manual save).
      return;
    }
    setSaveStatus("unsaved");

    // Hold off the server push until the form is valid; the local backup above
    // still protects the in-progress edits.
    if (!isSaveable(detail)) return;

    const target = detail;
    if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
    autosaveTimer.current = setTimeout(async () => {
      setSaveStatus("saving");
      try {
        const autosaved = await updatePlaybook(target.id, buildUpdatePayload(target));
        savedSnapshotRef.current = snapshotOf(autosaved);
        // Sync local state with the server's canonical form only when the
        // user has not typed additional changes since this save was scheduled.
        // If they have, their in-progress edits take priority; the next
        // autosave cycle will send those changes.
        if (
          detailRef.current?.id === target.id &&
          snapshotOf(detailRef.current) === snapshotOf(target)
        ) {
          setDetail(autosaved);
        }
        setSaveStatus("saved");
        // Quietly refresh the sidebar (name/status pills) without the loading
        // spinner flicker that loadList() would cause on every autosave.
        listPlaybooks().then(setPlaybooks).catch(() => {});
      } catch {
        setSaveStatus("error");
      }
    }, AUTOSAVE_DEBOUNCE_MS);

    return () => {
      if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
    };
  }, [detail, canEdit]);

  // Warn before leaving with unsaved (or in-flight) changes.
  useEffect(() => {
    const dirty =
      saveStatus === "unsaved" ||
      saveStatus === "saving" ||
      saveStatus === "error";
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [saveStatus]);

  // Flush the pending edit to the server when the page is hidden or unloaded
  // (refresh / tab close / navigation). The debounced autosave above would
  // otherwise be cancelled mid-flight, dropping the most recent changes.
  // Registered once; reads the latest state from refs.
  useEffect(() => {
    const flush = () => {
      const d = detailRef.current;
      if (!d || !canEditRef.current) return;
      const snapshot = snapshotOf(d);
      if (snapshot === savedSnapshotRef.current) return; // already persisted
      if (!isSaveable(d)) return; // invalid — sessionStorage draft is the fallback
      if (autosaveTimer.current) {
        clearTimeout(autosaveTimer.current);
        autosaveTimer.current = null;
      }
      flushPlaybookUpdate(d.id, buildUpdatePayload(d));
      savedSnapshotRef.current = snapshot;
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") flush();
    };
    window.addEventListener("pagehide", flush);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("pagehide", flush);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  async function handleCreate() {
    setSaving(true);
    try {
      const pb = await createPlaybook({
        name: `New playbook ${playbooks.length + 1}`,
        framework: "BANT",
        persona_name: "outbound_sdr",
      });
      toast.success("Playbook created");
      await loadList();
      setSelectedId(pb.id);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Create failed");
    } finally {
      setSaving(false);
    }
  }

  async function handleSave() {
    if (!detail) return;
    const agentErr = validateAgentName(detail);
    if (agentErr) {
      toast.error(agentErr);
      return;
    }
    const companyErr = validateCompanyFields(detail);
    if (companyErr) {
      toast.error(companyErr);
      return;
    }
    // Cancel any pending autosave so it can't race the manual save.
    if (autosaveTimer.current) {
      clearTimeout(autosaveTimer.current);
      autosaveTimer.current = null;
    }
    setSaving(true);
    try {
      const updated = await updatePlaybook(detail.id, buildUpdatePayload(detail));
      savedSnapshotRef.current = snapshotOf(updated);
      try {
        sessionStorage.removeItem(draftKey(detail.id));
      } catch {
        /* ignore */
      }
      setDetail(updated);
      setSaveStatus("saved");
      toast.success("Saved");
      await loadList();
    } catch (err) {
      setSaveStatus("error");
      toast.error(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function handlePublish() {
    if (!detail) return;
    const agentErr = validateAgentName(detail);
    if (agentErr) {
      toast.error(agentErr);
      return;
    }
    const companyErr = validateCompanyFields(detail);
    if (companyErr) {
      toast.error(companyErr);
      return;
    }
    if (autosaveTimer.current) {
      clearTimeout(autosaveTimer.current);
      autosaveTimer.current = null;
    }
    setSaving(true);
    try {
      const updated = await publishPlaybook(detail.id);
      savedSnapshotRef.current = snapshotOf(updated);
      try {
        sessionStorage.removeItem(draftKey(detail.id));
      } catch {
        /* ignore */
      }
      setDetail(updated);
      setSaveStatus("saved");
      toast.success(`Published v${updated.version}`);
      await loadList();
    } catch (err) {
      setSaveStatus("error");
      toast.error(err instanceof Error ? err.message : "Publish failed");
    } finally {
      setSaving(false);
    }
  }

  async function handleArchive() {
    if (!detail) return;
    if (!window.confirm(`Archive "${detail.name}"? You can still see it under archived.`))
      return;
    try {
      const archived = await archivePlaybook(detail.id);
      setDetail(archived);
      await loadList();
      toast.success("Archived");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Archive failed");
    }
  }

  async function handleDuplicate() {
    if (!detail) return;
    try {
      const dup = await duplicatePlaybook(detail.id);
      setSelectedId(dup.id);
      toast.success("Duplicated");
      await loadList();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Duplicate failed");
    }
  }

  const selectedPersona = useMemo(
    () => personas.find((p) => p.name === detail?.persona_name),
    [personas, detail?.persona_name]
  );

  return (
    <AppLayout>
      <div className="max-w-6xl space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-[20px] sm:text-[22px] font-semibold text-white">
              Playbooks
            </h1>
            <p className="text-[13px] text-white/45 mt-0.5">
              Set up how the AI agent talks, qualifies, and adapts on a call.
              No code.
            </p>
          </div>
          <div className="flex gap-2 flex-wrap">
            <Button
              variant="outline"
              size="sm"
              onClick={loadList}
              disabled={loading}
            >
              <RefreshCw size={14} className="mr-1.5" />
              Refresh
            </Button>
            {canEdit && (
              <Button size="sm" onClick={handleCreate} disabled={saving}>
                <Plus size={14} className="mr-1.5" />
                New playbook
              </Button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)] xl:grid-cols-[280px_minmax(0,1fr)] gap-4 lg:gap-5 items-start">
          {/* SIDEBAR */}
          <div className="bg-white/[0.03] border border-white/[0.07] rounded-[12px] p-2 space-y-1 max-h-[260px] lg:max-h-none overflow-y-auto">
            {loading && (
              <div className="flex items-center gap-2 text-[12px] text-white/45 p-2">
                <Loader2 size={14} className="animate-spin" /> Loading…
              </div>
            )}
            {!loading && playbooks.length === 0 && (
              <div className="text-[12px] text-white/45 p-3 text-center">
                No playbooks yet.
              </div>
            )}
            {playbooks.map((pb) => (
              <button
                key={pb.id}
                type="button"
                onClick={() => setSelectedId(pb.id)}
                className={`w-full text-left rounded-[8px] px-3 py-2.5 transition-colors ${
                  selectedId === pb.id
                    ? "bg-violet-500/10 border border-violet-500/25"
                    : "hover:bg-white/[0.04] border border-transparent"
                }`}
              >
                <div className="text-[13px] text-white font-medium truncate">
                  {pb.name}
                </div>
                <div className="flex items-center gap-1.5 mt-1">
                  <span
                    className={`text-[10px] rounded-full border px-1.5 py-0.5 ${
                      FRAMEWORK_PILL_CLASS[pb.framework]
                    }`}
                  >
                    {FRAMEWORK_META[pb.framework].label}
                  </span>
                  <span
                    className={`text-[10px] rounded-full border px-1.5 py-0.5 ${
                      STATUS_META[pb.status].pill
                    }`}
                  >
                    {STATUS_META[pb.status].label}
                  </span>
                </div>
              </button>
            ))}
          </div>

          {/* DETAIL */}
          {detail ? (
            <div className="space-y-4">
              {/* Card: Identity */}
              <div className="bg-white/[0.03] border border-white/[0.07] rounded-[12px] p-5 space-y-4">
                <div className="flex items-start justify-between gap-3 flex-wrap">
                  <div className="flex-1 min-w-[260px]">
                    <Input
                      value={detail.name}
                      disabled={!canEdit}
                      onChange={(e) =>
                        setDetail({ ...detail, name: e.target.value })
                      }
                      className="text-[16px] font-semibold bg-transparent border-0 px-0 h-9 focus-visible:ring-0 shadow-none"
                      placeholder="Playbook name"
                    />
                    <Input
                      value={detail.description ?? ""}
                      disabled={!canEdit}
                      onChange={(e) =>
                        setDetail({
                          ...detail,
                          description: e.target.value || null,
                        })
                      }
                      className="text-[12px] text-white/55 bg-transparent border-0 px-0 h-7 focus-visible:ring-0 shadow-none"
                      placeholder="Add a short description…"
                    />
                  </div>
                  <div className="flex items-center gap-1.5 pt-1">
                    <select
                      value={detail.folder_id ?? "__none__"}
                      disabled={!canEdit}
                      onChange={(e) =>
                        setDetail({
                          ...detail,
                          folder_id: e.target.value === "__none__" ? null : e.target.value,
                        })
                      }
                      className="h-6 bg-white/[0.04] border border-white/[0.09] rounded-full px-2 text-[10px] text-white/60"
                    >
                      <option value="__none__">Unfiled</option>
                      {folders.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.name}
                        </option>
                      ))}
                    </select>
                    <span
                      title={STATUS_META[detail.status].description}
                      className={`text-[10px] rounded-full border px-2 py-0.5 ${
                        STATUS_META[detail.status].pill
                      }`}
                    >
                      {STATUS_META[detail.status].label}
                    </span>
                    <span className="text-[10px] text-white/40">
                      v{detail.version}
                    </span>
                  </div>
                </div>
              </div>

              {/* Card: How it sounds */}
              <Card
                icon={<MessageCircleHeart size={14} className="text-violet-600 dark:text-violet-300" />}
                title="How the agent sounds"
                subtitle="Pick the tone and what it says first."
              >
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <FieldLabel label="Agent style">
                    <select
                      value={detail.persona_name}
                      disabled={!canEdit}
                      onChange={(e) =>
                        setDetail({ ...detail, persona_name: e.target.value })
                      }
                      className="w-full h-9 bg-white/[0.04] border border-white/[0.09] rounded-[8px] px-3 text-[13px] text-white"
                    >
                      {(personas.length
                        ? personas
                        : [
                            {
                              name: "outbound_sdr",
                              description: "",
                              default_objective: "",
                            },
                          ]
                      ).map((p) => (
                        <option key={p.name} value={p.name}>
                          {personaLabel(p.name)}
                        </option>
                      ))}
                    </select>
                    {selectedPersona?.description && (
                      <p className="text-[11px] text-white/45 mt-1.5 leading-snug">
                        {selectedPersona.description}
                      </p>
                    )}
                  </FieldLabel>

                  <FieldLabel label="Goal of the call">
                    <Input
                      value={detail.default_objective ?? ""}
                      disabled={!canEdit}
                      onChange={(e) =>
                        setDetail({
                          ...detail,
                          default_objective: e.target.value || null,
                        })
                      }
                      placeholder={
                        selectedPersona?.default_objective ||
                        "e.g. book a 15-minute discovery call"
                      }
                    />
                    <p className="text-[10px] text-white/40 mt-1">
                      Leave blank to use the agent style&apos;s default.
                    </p>
                  </FieldLabel>
                </div>

              </Card>

              {/* Card: Company introduction */}
              <Card
                icon={<Building2 size={14} className="text-violet-600 dark:text-violet-300" />}
                title="Company Introduction"
                subtitle="Identity and background the agent uses on calls."
              >
                <CompanyIntroduction
                  detail={detail}
                  canEdit={canEdit}
                  onChange={(patch) => setDetail({ ...detail, ...patch })}
                />
              </Card>

              {/* Card: Voice settings */}
              <Card
                icon={<Volume2 size={14} className="text-violet-600 dark:text-violet-300" />}
                title="Voice Settings"
                subtitle="Choose the voice the agent speaks with on calls."
              >
                <VoiceSettings
                  detail={detail}
                  canEdit={canEdit}
                  onChange={(patch) => setDetail({ ...detail, ...patch })}
                />
              </Card>

              {/* Card: Qualification */}
              <Card
                icon={<Users size={14} className="text-violet-600 dark:text-violet-300" />}
                title="Qualification framework"
                subtitle="What the agent should learn during the call."
              >
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {FRAMEWORKS.map((fw) => {
                    const meta = FRAMEWORK_META[fw];
                    const selected = detail.framework === fw;
                    return (
                      <button
                        key={fw}
                        type="button"
                        disabled={!canEdit}
                        onClick={() => {
                          const next = applyFrameworkChange(detail, fw);
                          if (next) setDetail(next);
                        }}
                        className={`text-left rounded-[10px] border p-3 transition-colors ${
                          selected
                            ? "bg-violet-500/10 border-violet-500/30"
                            : "bg-white/[0.02] border-white/[0.07] hover:border-white/[0.15]"
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <div className="text-[13px] font-medium text-white">
                            {meta.label}
                          </div>
                          {selected && (
                            <CircleCheck
                              size={14}
                              className="text-violet-600 dark:text-violet-300"
                            />
                          )}
                        </div>
                        <div className="text-[11px] text-white/55 mt-0.5">
                          {meta.tagline}
                        </div>
                        <div className="text-[10px] text-white/40 mt-1.5 leading-snug">
                          {meta.subtitle}
                        </div>
                      </button>
                    );
                  })}
                </div>

                <PlaybookFieldEditor
                  framework={detail.framework}
                  fields={detail.fields}
                  canEdit={canEdit}
                  onChange={(fields) => setDetail({ ...detail, fields })}
                />
              </Card>

              {/* Card: Objection handling */}
              <Card
                icon={<ShieldAlert size={14} className="text-violet-600 dark:text-violet-300" />}
                title="Objection Handling"
                subtitle="How the AI responds when prospects push back."
              >
                <ObjectionHandling
                  objections={detail.objections ?? []}
                  canEdit={canEdit}
                  onChange={(objections) =>
                    setDetail({ ...detail, objections })
                  }
                />
              </Card>

              {/* Card: Branch rules */}
              {/* <Card
                icon={<Sparkles size={14} className="text-violet-300" />}
                title="Smart branching"
                subtitle="Adapt mid-call when conditions are met (e.g. switch persona once qualified)."
              >
                <PlaybookBranchEditor
                  branches={detail.branches ?? []}
                  fields={detail.fields}
                  personas={personas}
                  canEdit={canEdit}
                  onChange={(branches) => setDetail({ ...detail, branches })}
                />
              </Card> */}

              {/* Advanced (collapsed) */}
              <div className="rounded-[12px] border border-white/[0.07] bg-white/[0.02]">
                <button
                  type="button"
                  onClick={() => setShowAdvanced((v) => !v)}
                  className="w-full flex items-center gap-2 px-4 py-3 text-left hover:bg-white/[0.02] rounded-[12px]"
                >
                  {showAdvanced ? (
                    <ChevronDown size={14} className="text-white/40" />
                  ) : (
                    <ChevronRight size={14} className="text-white/40" />
                  )}
                  <span className="text-[12px] text-white/65">
                    Advanced: replace the system prompt entirely
                  </span>
                </button>
                {showAdvanced && (
                  <div className="px-4 pb-4 space-y-2">
                    <Textarea
                      rows={5}
                      disabled={!canEdit}
                      value={detail.system_prompt ?? ""}
                      onChange={(e) =>
                        setDetail({
                          ...detail,
                          system_prompt: e.target.value || null,
                        })
                      }
                      placeholder="Leave blank to use the agent style template. When set, this replaces the persona prompt entirely."
                    />
                    <p className="text-[11px] text-white/40">
                      Most users don&apos;t need this. The agent style template
                      already adapts to the persona, framework, and branches.
                    </p>
                  </div>
                )}
              </div>

              {/* Action bar */}
              {canEdit && (
                <div className="sticky bottom-2 sm:bottom-3 z-10 bg-black/60 backdrop-blur border border-white/[0.08] rounded-[12px] px-3 py-2 flex flex-col sm:flex-row sm:flex-wrap gap-2 sm:items-center sm:justify-between">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button size="sm" onClick={handleSave} disabled={saving}>
                      {saving ? (
                        <Loader2 size={14} className="mr-1.5 animate-spin" />
                      ) : null}
                      Save changes
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={handlePublish}
                      disabled={saving}
                    >
                      <Send size={13} className="mr-1.5" />
                      Publish
                    </Button>
                    <SaveStatusIndicator status={saveStatus} />
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={handleDuplicate}
                    >
                      <Copy size={13} className="mr-1.5" />
                      Duplicate
                    </Button>
                    {detail.status !== "archived" && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={handleArchive}
                        className="text-rose-200/80 hover:text-rose-100"
                      >
                        <Trash2 size={13} className="mr-1.5" />
                        Archive
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {/* Test card */}
              {/* <Card
                icon={<Sparkles size={14} className="text-violet-300" />}
                title="Try a sample line"
                subtitle="Paste what the lead might say. We'll show you what gets scored."
              >
                <Textarea
                  rows={3}
                  value={testText}
                  onChange={(e) => setTestText(e.target.value)}
                  placeholder='e.g. "Yes, we have $50k for Q3 and I am the VP of Sales."'
                />
                <Button
                  size="sm"
                  className="mt-3"
                  onClick={handleTest}
                  disabled={saving}
                >
                  Run test turn
                </Button>
                {testResult && <TestResult result={testResult} detail={detail} />}
              </Card> */}
            </div>
          ) : (
            <div className="bg-white/[0.03] border border-white/[0.07] rounded-[12px] p-10 text-center text-white/40">
              <BookOpen size={26} className="mx-auto mb-2 opacity-40" />
              <div className="text-[13px]">Select a playbook to edit</div>
              <p className="text-[11px] mt-1 text-white/35">
                Or create a new one from the top right.
              </p>
            </div>
          )}
        </div>
      </div>
    </AppLayout>
  );
}

function SaveStatusIndicator({ status }: { status: SaveStatus }) {
  if (status === "idle") return null;

  if (status === "saving") {
    return (
      <span className="flex items-center gap-1 text-[11px] text-white/50">
        <Loader2 size={12} className="animate-spin" />
        Saving…
      </span>
    );
  }
  if (status === "saved") {
    return (
      <span className="flex items-center gap-1 text-[11px] text-emerald-400/80">
        <CircleCheck size={12} />
        All changes saved
      </span>
    );
  }
  if (status === "error") {
    return (
      <span className="flex items-center gap-1 text-[11px] text-rose-400/80">
        <ShieldAlert size={12} />
        Couldn&apos;t autosave — use Save changes
      </span>
    );
  }
  return (
    <span className="flex items-center gap-1 text-[11px] text-amber-400/70">
      <span className="h-1.5 w-1.5 rounded-full bg-amber-400/70" />
      Unsaved changes
    </span>
  );
}

function FieldLabel({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <label className="block text-[10px] uppercase tracking-wide font-medium text-white/40 mb-1.5">
        {label}
      </label>
      {children}
    </div>
  );
}

function Card({
  icon,
  title,
  subtitle,
  children,
}: {
  icon?: React.ReactNode;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="bg-white/[0.03] border border-white/[0.07] rounded-[12px] p-5 space-y-4">
      <div>
        <div className="flex items-center gap-2 text-[13px] font-medium text-white/85">
          {icon}
          {title}
        </div>
        {subtitle && (
          <p className="text-[11px] text-white/45 mt-0.5">{subtitle}</p>
        )}
      </div>
      {children}
    </div>
  );
}

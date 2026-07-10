import type {
  BusinessHours,
  CampaignLanguage,
  CampaignVoiceFields,
} from "@/types/campaign";
import { DEFAULT_CAMPAIGN_LANGUAGE, emptyCampaignVoice } from "@/types/campaign";

export interface WizardDraft extends CampaignVoiceFields {
  // Step 1
  name: string;
  language: CampaignLanguage;
  timezone: string;
  email_account_id: string | null;

  // Step 1 (folder is set alongside name/timezone, not a dedicated step)
  folder_id: string | null;

  // Step 2
  lead_list_id: string | null;
  lead_list_name: string | null;
  lead_count: number | null;

  // Step 3
  workflow_nodes: unknown[];
  workflow_edges: unknown[];
  workflow_template_name: string | null;

  // Step 4 (Schedule) — voice fields (from CampaignVoiceFields) also live
  // here now, not Step 1, since the playbook isn't known until Step 3.
  start_immediately: boolean;
  scheduled_date: string | null;
  scheduled_time: string | null;
  business_hours: BusinessHours;
}

/**
 * Reads the playbook attached via the workflow's CALL node, if any. Shared
 * by CampaignWizard.tsx (submit payload) and ScheduleStep.tsx (to display
 * that playbook's default voice) — the wizard has no dedicated "pick a
 * playbook" field; it's inferred from the workflow graph.
 */
export function inferCampaignPlaybookId(nodes: unknown[]): string | null {
  for (const node of nodes) {
    if (!node || typeof node !== "object") continue;
    const record = node as Record<string, unknown>;
    if (record.type !== "CALL") continue;

    const config = record.config;
    if (config && typeof config === "object") {
      const playbookId = (config as Record<string, unknown>).playbook_id;
      if (typeof playbookId === "string" && playbookId.trim()) {
        return playbookId;
      }
    }

    const playbookId = record.playbook_id;
    if (typeof playbookId === "string" && playbookId.trim()) {
      return playbookId;
    }
  }
  return null;
}

export const DRAFT_STORAGE_KEY = "campaign_wizard_draft";

export function defaultDraft(): WizardDraft {
  const tz =
    typeof Intl !== "undefined"
      ? Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"
      : "UTC";
  return {
    name: "",
    language: DEFAULT_CAMPAIGN_LANGUAGE,
    ...emptyCampaignVoice(),
    timezone: tz,
    email_account_id: null,
    folder_id: null,
    lead_list_id: null,
    lead_list_name: null,
    lead_count: null,
    workflow_nodes: [],
    workflow_edges: [],
    workflow_template_name: null,
    start_immediately: true,
    scheduled_date: null,
    scheduled_time: null,
    business_hours: {
      days: ["mon", "tue", "wed", "thu", "fri"],
      start: "09:00",
      end: "18:00",
      skip_holidays: true,
    },
  };
}

export const WIZARD_STEPS = [
  { id: 1, label: "Details" },
  { id: 2, label: "Leads" },
  { id: 3, label: "Workflow" },
  { id: 4, label: "Schedule" },
  { id: 5, label: "Review" },
] as const;

export const COMMON_TIMEZONES = [
  "UTC",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/Anchorage",
  "Pacific/Honolulu",
  "Europe/London",
  "Europe/Paris",
  "Europe/Berlin",
  "Europe/Moscow",
  "Asia/Dubai",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Asia/Shanghai",
  "Australia/Sydney",
  "Pacific/Auckland",
];

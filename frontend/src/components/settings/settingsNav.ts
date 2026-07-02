import { canManageMembers } from "@/store/me";

export type SettingsSection = "personal" | "organization";

export type SettingsTabId =
  | "profile"
  | "security"
  | "appearance"
  | "members"
  | "organization"
  | "knowledge"
  | "integrations";

export type SettingsTabDef = {
  id: SettingsTabId;
  label: string;
  section: SettingsSection;
  adminOnly: boolean;
};

export const SETTINGS_SECTION_LABELS: Record<SettingsSection, string> = {
  personal: "Personal Settings",
  organization: "Organization Settings",
};

export const SETTINGS_TABS: SettingsTabDef[] = [
  { id: "profile", label: "Profile", section: "personal", adminOnly: false },
  { id: "security", label: "Security", section: "personal", adminOnly: false },
  { id: "appearance", label: "Appearance", section: "personal", adminOnly: false },
  { id: "members", label: "Members", section: "organization", adminOnly: true },
  { id: "organization", label: "Organization", section: "organization", adminOnly: true },
  { id: "knowledge", label: "Company Knowledge", section: "organization", adminOnly: false },
  { id: "integrations", label: "Integrations", section: "organization", adminOnly: true },
];

export function visibleSettingsTabs(role?: string | null): SettingsTabDef[] {
  const admin = canManageMembers(role);
  return SETTINGS_TABS.filter((tab) => admin || !tab.adminOnly);
}

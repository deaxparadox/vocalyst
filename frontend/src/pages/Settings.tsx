import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import AppLayout from "@/components/layout/AppLayout";

import { Tabs, TabsContent } from "@/components/ui/tabs";
import SettingsSidebar from "@/components/settings/SettingsSidebar";

import MembersCard from "@/components/settings/MembersCard";
import OrganizationCard from "@/components/settings/OrganizationCard";
import ProfileCard from "@/components/settings/ProfileCard";
import AppearanceCard from "@/components/settings/AppearanceCard";
import SecurityCard from "@/components/settings/SecurityCard";
import CalendarIntegrationCard from "@/components/settings/CalendarIntegrationCard";
import EmailSendingModeCard from "@/components/settings/EmailSendingModeCard";
import ConnectedAccountsCard from "@/components/settings/ConnectedAccountsCard";
import EmailSettingsCard from "@/components/settings/EmailSettingsCard";
import KnowledgeCard from "@/components/settings/KnowledgeCard";
import { canManageMembers, useMe } from "@/store/me";
import {
  visibleSettingsTabs,
  type SettingsTabId,
} from "@/components/settings/settingsNav";

const TAB_CONTENT: Record<SettingsTabId, ReactNode> = {
  members: <MembersCard />,
  organization: <OrganizationCard />,
  knowledge: <KnowledgeCard />,
  profile: <ProfileCard />,
  appearance: <AppearanceCard />,
  security: <SecurityCard />,
  integrations: (
    <div className="space-y-8">
      <CalendarIntegrationCard />
      <EmailSendingModeCard />
      <ConnectedAccountsCard />
      <EmailSettingsCard />
    </div>
  ),
};

export default function Settings() {
  const me = useMe((s) => s.data);
  const admin = canManageMembers(me?.role);
  const tabs = visibleSettingsTabs(me?.role);

  const [searchParams, setSearchParams] = useSearchParams();
  const defaultTab: SettingsTabId = admin ? "members" : "profile";
  const requestedTab = searchParams.get("tab");
  const activeTab = tabs.some((tab) => tab.id === requestedTab)
    ? (requestedTab as SettingsTabId)
    : defaultTab;

  function handleTabChange(value: string) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set("tab", value);
        return next;
      },
      { replace: true }
    );
  }

  return (
    <AppLayout>
      <div className="space-y-6 sm:space-y-8 max-w-6xl">
        <div>
          <h1 className="text-xl sm:text-2xl font-medium text-white">
            Settings
          </h1>
          <p className="text-[13px] text-white/40 mt-1">
            Manage your organization and account
          </p>
        </div>

        <Tabs
          orientation="vertical"
          value={activeTab}
          onValueChange={handleTabChange}
          className="flex-col sm:flex-row items-start gap-6 sm:gap-8"
        >
          <SettingsSidebar tabs={tabs} />

          {tabs.map((tab) => (
            <TabsContent key={tab.id} value={tab.id} className="mt-0 w-full">
              {TAB_CONTENT[tab.id]}
            </TabsContent>
          ))}
        </Tabs>
      </div>
    </AppLayout>
  );
}
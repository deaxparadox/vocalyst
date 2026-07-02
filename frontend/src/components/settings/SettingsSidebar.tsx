import type { ReactNode } from "react";

import { TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  SETTINGS_SECTION_LABELS,
  type SettingsSection,
  type SettingsTabDef,
} from "@/components/settings/settingsNav";

const NAV_ITEM_CLASSNAME =
  "w-full justify-start gap-2.5 h-8 px-3 rounded-[7px] text-[13px] font-normal transition-colors data-[state=active]:bg-white/[0.04] data-[state=active]:text-white data-[state=active]:shadow-none text-white/50 hover:text-white/85 hover:bg-white/[0.03]";

const SECTIONS: SettingsSection[] = ["personal", "organization"];

function SectionLabel({ children }: { children: ReactNode }) {
  return (
    <div
      className="px-3 text-[10px] font-medium text-white/25 uppercase"
      style={{ letterSpacing: "0.12em" }}
    >
      {children}
    </div>
  );
}

export default function SettingsSidebar({ tabs }: { tabs: SettingsTabDef[] }) {
  return (
    <TabsList className="bg-transparent p-0 h-auto w-full sm:w-[200px] shrink-0 items-stretch justify-start">
      {SECTIONS.map((section) => {
        const sectionTabs = tabs.filter((tab) => tab.section === section);
        if (sectionTabs.length === 0) return null;
        return (
          <div key={section} className="w-full mb-5 last:mb-0">
            <SectionLabel>{SETTINGS_SECTION_LABELS[section]}</SectionLabel>
            <div className="mt-2 space-y-0.5">
              {sectionTabs.map((tab) => (
                <TabsTrigger
                  key={tab.id}
                  value={tab.id}
                  className={NAV_ITEM_CLASSNAME}
                >
                  {tab.label}
                </TabsTrigger>
              ))}
            </div>
          </div>
        );
      })}
    </TabsList>
  );
}

import { useEffect, useState } from "react";
import { toast } from "sonner";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  listOrganizations,
  selectOrganization,
  type OrganizationSummary,
} from "@/services/auth";
import { useAuth } from "@/store/auth";
import { useMe } from "@/store/me";

function seenOrgsKey(userId: string) {
  return `seen_orgs:${userId}`;
}

/** Toast once for any org the user hasn't seen on this device before —
 * closes the "silent" part of being added to a new org without adding a
 * new accept/decline flow (see docs/INCIDENT_REPORT_2026-07-02.md). */
function notifyNewOrgs(userId: string, orgs: OrganizationSummary[]) {
  const key = seenOrgsKey(userId);
  const seen: string[] = JSON.parse(localStorage.getItem(key) ?? "[]");
  const seenSet = new Set(seen);
  const isFirstRun = seen.length === 0;

  const newOrgs = orgs.filter((org) => !seenSet.has(org.id));
  if (!isFirstRun) {
    for (const org of newOrgs) {
      toast.success(`You've been added to ${org.name}`);
    }
  }

  localStorage.setItem(key, JSON.stringify(orgs.map((org) => org.id)));
}

/**
 * Replaces the header's org-name text with an interactive switcher when
 * the user belongs to more than one organization. Renders identically to
 * the old plain text for everyone else (the common case), so this is a
 * no-op visually until someone actually has a second org.
 */
export default function OrgSwitcher() {
  const currentUserId = useMe((s) => s.data?.id);
  const currentOrgId = useMe((s) => s.data?.organization?.id);
  const currentOrgName = useMe((s) => s.data?.organization?.name);
  const refreshToken = useAuth((s) => s.refreshToken);
  const setAuth = useAuth((s) => s.setAuth);

  const [orgs, setOrgs] = useState<OrganizationSummary[] | null>(null);
  const [switching, setSwitching] = useState(false);

  useEffect(() => {
    if (!currentUserId) return;
    let cancelled = false;
    listOrganizations()
      .then((list) => {
        if (cancelled) return;
        setOrgs(list);
        notifyNewOrgs(currentUserId, list);
      })
      .catch(() => {
        if (!cancelled) setOrgs([]);
      });
    return () => {
      cancelled = true;
    };
    // Re-fetch after a switch so the trigger's selected value stays valid.
  }, [currentUserId, currentOrgId]);

  async function handleSwitch(organizationId: string) {
    if (!refreshToken || organizationId === currentOrgId) return;
    setSwitching(true);
    try {
      const tokens = await selectOrganization(organizationId, refreshToken);
      setAuth(tokens.access_token, tokens.refresh_token);
      // Full reload, not just updating auth/me in place: almost every page
      // in this app fetches its org-scoped data once on mount (e.g.
      // MembersCard's `load` has an empty dependency array) and never
      // refetches on its own. Without this, a page left open across a
      // switch keeps showing the PREVIOUS org's data indefinitely.
      window.location.reload();
    } catch {
      // Switch failed server-side (e.g. no longer an active member there)
      // — the old session is untouched, so there's nothing to roll back.
      setSwitching(false);
    }
  }

  if (!orgs || orgs.length < 2) {
    return (
      <span className="text-white/25 hidden sm:inline truncate max-w-[140px] md:max-w-none">
        {currentOrgName ?? "Tellaigent"}
      </span>
    );
  }

  return (
    <Select
      value={currentOrgId}
      onValueChange={handleSwitch}
      disabled={switching}
    >
      <SelectTrigger
        size="sm"
        className="h-auto border-none bg-transparent shadow-none px-0 py-0 gap-1 text-white/25 hover:text-white/50 text-[13px] hidden sm:flex focus-visible:ring-0 [&_svg]:size-3 [&_svg]:opacity-60"
      >
        <SelectValue className="truncate max-w-[140px] md:max-w-none" />
      </SelectTrigger>
      <SelectContent className="bg-[#111114] border-white/[0.08]">
        {orgs.map((org) => (
          <SelectItem key={org.id} value={org.id} className="text-[12px]">
            {org.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

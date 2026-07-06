import { api } from "./auth";
import { getApiOrigin } from "@/lib/apiOrigin";

export type EmailProvider = "gmail" | "microsoft";

export interface EmailAccount {
  id: string;
  organization_id: string;
  provider: EmailProvider;
  email: string;
  display_name: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export async function listEmailAccounts(): Promise<EmailAccount[]> {
  const { data } = await api.get<EmailAccount[]>("/email-accounts");
  return data;
}

async function startProviderConnect(
  authPath: string,
  orgId: string
): Promise<string> {
  // Routed through the shared `api` instance (absolute URL bypasses its
  // /api/v1 baseURL) so the auth-refresh interceptor covers this call too —
  // a raw fetch() here would 401 outright on an expired access token.
  const { data } = await api.get<{ auth_url: string }>(
    `${getApiOrigin()}${authPath}`,
    { params: { org_id: orgId } }
  );
  return data.auth_url;
}

export async function startGmailConnect(orgId: string): Promise<string> {
  return startProviderConnect("/auth/google/email", orgId);
}

export async function startMicrosoftConnect(orgId: string): Promise<string> {
  return startProviderConnect("/auth/microsoft/email", orgId);
}

export async function deleteEmailAccount(id: string): Promise<void> {
  await api.delete(`/email-accounts/${id}`);
}

export async function testEmailAccount(id: string): Promise<void> {
  await api.post(`/email-accounts/${id}/test`);
}

export async function setCampaignSender(
  campaignId: string,
  emailAccountId: string | null
): Promise<void> {
  await api.patch(`/campaigns/${campaignId}/sender`, {
    email_account_id: emailAccountId,
  });
}

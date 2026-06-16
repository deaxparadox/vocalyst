import { api } from "./auth";
import { getApiOrigin } from "@/lib/apiOrigin";

export type EmailProvider = "gmail";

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

export async function startGmailConnect(orgId: string): Promise<string> {
  const token = localStorage.getItem("token") ?? "";
  const res = await fetch(
    `${getApiOrigin()}/auth/google/email?org_id=${encodeURIComponent(orgId)}`,
    { headers: { Authorization: `Bearer ${token}` } }
  );
  if (!res.ok) throw new Error(`${res.status}`);
  const { auth_url } = await res.json();
  return auth_url;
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

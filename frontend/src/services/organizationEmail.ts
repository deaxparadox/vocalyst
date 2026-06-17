import { api } from "./auth";

export type VerificationStatus =
  | "not_verified"
  | "pending"
  | "verified"
  | "failed";

export interface OrganizationEmailSettings {
  id: string;
  organization_id: string;
  sender_name: string | null;
  sender_email: string | null;
  verification_status: VerificationStatus;
  verification_requested_at: string | null;
  last_verification_check_at: string | null;
  verification_error: string | null;
  verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface VerificationStatusResult {
  verification_status: VerificationStatus;
  verified: boolean;
  sender_email: string | null;
  verification_requested_at: string | null;
  last_verification_check_at: string | null;
  verification_error: string | null;
  verified_at: string | null;
}

/** Fetch the org's SES sender settings (null = never configured). */
export async function getEmailSettings(): Promise<OrganizationEmailSettings | null> {
  const { data } = await api.get<OrganizationEmailSettings | null>(
    "/organization/email-settings"
  );
  return data;
}

/** Save the sender name + email. */
export async function saveEmailSettings(
  senderName: string,
  senderEmail: string
): Promise<OrganizationEmailSettings> {
  const { data } = await api.put<OrganizationEmailSettings>(
    "/organization/email-settings",
    { sender_name: senderName, sender_email: senderEmail }
  );
  return data;
}

/** Trigger AWS SES verification for the configured sender email. */
export async function verifyEmail(): Promise<VerificationStatusResult> {
  const { data } = await api.post<VerificationStatusResult>(
    "/organization/email-settings/verify"
  );
  return data;
}

/** Poll AWS SES for the current verification status. */
export async function getVerificationStatus(): Promise<VerificationStatusResult> {
  const { data } = await api.get<VerificationStatusResult>(
    "/organization/email-settings/verification-status"
  );
  return data;
}

/** Send a test email using the verified org sender identity. */
export async function sendTestEmail(toEmail: string): Promise<{ sent: boolean }> {
  const { data } = await api.post<{ sent: boolean }>(
    "/organization/email-settings/test",
    { to_email: toEmail }
  );
  return data;
}

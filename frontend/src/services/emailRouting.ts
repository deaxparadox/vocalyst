import { api } from "./auth";

export type EmailSendingMode = "ses" | "mailbox" | null;

/** Fetch the org's current email sending mode (null = unset). */
export async function getSendingMode(): Promise<EmailSendingMode> {
  const { data } = await api.get<{ sending_mode: EmailSendingMode }>(
    "/email-routing/mode"
  );
  return data.sending_mode;
}

/** Set the org's email sending mode (AWS SES or Customer Mailbox). */
export async function setSendingMode(
  mode: "ses" | "mailbox"
): Promise<EmailSendingMode> {
  const { data } = await api.put<{ sending_mode: EmailSendingMode }>(
    "/email-routing/mode",
    { sending_mode: mode }
  );
  return data.sending_mode;
}

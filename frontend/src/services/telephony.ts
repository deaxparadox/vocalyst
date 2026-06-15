import { api } from "./auth";

// ---------------------------------------------------------------------------
// Types — mirror of backend/modules/telephony/schema.py
// ---------------------------------------------------------------------------

export type CallStatus =
  | "queued"
  | "initiated"
  | "ringing"
  | "in-progress"
  | "completed"
  | "failed"
  | "busy"
  | "no-answer"
  | "canceled";

export type CallDirection = "outbound" | "inbound";

/** AMD classification of who/what answered. */
export type AnswerType = "human" | "voicemail" | "unknown";

export type TelephonyCall = {
  id: string;
  call_sid: string | null;
  room_name: string;
  direction: CallDirection;
  status: CallStatus;
  from_number: string;
  to_number: string;
  lead_id: string | null;
  lead_name: string | null;
  lead_phone: string | null;
  campaign_id: string | null;
  queued_at: string;
  initiated_at: string | null;
  ringing_at: string | null;
  answered_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  price: number | null;
  price_unit: string | null;
  error_code: string | null;
  error_message: string | null;
  retry_count: number;
  // AMD / Voicemail drop.
  amd_result: AnswerType | null;
  amd_confidence: number | null;
  voicemail_detected_at: string | null;
  voicemail_dropped: boolean;
  voicemail_dropped_at: string | null;
  voicemail_recording_url: string | null;
  // Call recording stored in S3.
  recording_sid: string | null;
  recording_url: string | null;
  recording_duration_seconds: number | null;
  recording_uploaded_at: string | null;
  extra: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
};

export type CallEvent = {
  id: string;
  call_sid: string | null;
  event_type: string;
  source: string;
  payload: Record<string, unknown> | null;
  created_at: string;
};

// ---------------------------------------------------------------------------
// Requests
// ---------------------------------------------------------------------------

export type InitiateCallInput = {
  to_number: string;
  from_number?: string;
  lead_id?: string;
  lead_name?: string;
  lead_phone?: string;
  campaign_id?: string;
  playbook_id?: string;
  persona?: string;
  qualification_framework?: "BANT" | "MEDDICC" | "CUSTOM";
  opening_line?: string;
  extra_context?: Record<string, unknown>;
  record?: boolean;
  dial_timeout_seconds?: number;
  answering_machine_detection?: boolean;
  voicemail_enabled?: boolean;
  voicemail_message_url?: string;
  amd_unknown_fallback?: AnswerType;
  room_name?: string;
};

export async function initiateCall(
  input: InitiateCallInput
): Promise<TelephonyCall> {
  const res = await api.post<TelephonyCall>("/telephony/calls", input);
  return res.data;
}

export async function listCalls(
  params: {
    limit?: number;
    status?: CallStatus;
    /** Filter by AMD answer classification. */
    answered_by?: AnswerType;
  } = {}
): Promise<TelephonyCall[]> {
  const res = await api.get<{ calls: TelephonyCall[] }>("/telephony/calls", {
    params,
  });
  return res.data.calls;
}

export async function getCall(callId: string): Promise<TelephonyCall> {
  const res = await api.get<TelephonyCall>(
    `/telephony/calls/${encodeURIComponent(callId)}`
  );
  return res.data;
}

export async function getCallBySid(callSid: string): Promise<TelephonyCall> {
  const res = await api.get<TelephonyCall>(
    `/telephony/calls/by-sid/${encodeURIComponent(callSid)}`
  );
  return res.data;
}

export async function listCallEvents(callId: string): Promise<CallEvent[]> {
  const res = await api.get<{ events: CallEvent[] }>(
    `/telephony/calls/${encodeURIComponent(callId)}/events`
  );
  return res.data.events;
}

export type RetryResult = {
  original_call_id: string;
  new_call: TelephonyCall;
};

export async function retryCall(callId: string): Promise<RetryResult> {
  const res = await api.post<RetryResult>(
    `/telephony/calls/${encodeURIComponent(callId)}/retry`
  );
  return res.data;
}

export async function cancelCall(callId: string): Promise<TelephonyCall> {
  const res = await api.post<TelephonyCall>(
    `/telephony/calls/${encodeURIComponent(callId)}/cancel`
  );
  return res.data;
}

/** Permanently delete a call record + its event history. */
export async function deleteCall(callId: string): Promise<void> {
  await api.delete(`/telephony/calls/${encodeURIComponent(callId)}`);
}

// ---------------------------------------------------------------------------
// AMD / Voicemail diagnostics — mirror of GET /telephony/diagnostics
// ---------------------------------------------------------------------------

export type AmdDiagnostics = {
  twilio_path_active: boolean;
  livekit_path_active: boolean;
  campaign_telephony_dialing_enabled: boolean;
  amd_enabled_global: boolean;
  amd_mode: string;
  amd_timeout_seconds: number;
  twilio: {
    configured: boolean;
    dummy_credentials: boolean;
    auth_mode: string | null;
    public_base_url: string | null;
    signature_validation: boolean;
    can_validate_signatures: boolean;
    phone_number: string | null;
  };
  livekit_sip: {
    sip_uri: string | null;
    outbound_trunk_id: string | null;
  };
  voicemail: {
    require_public_url: boolean;
    url_network_check: boolean;
    public_route: string;
    allowed_formats: string;
    max_bytes: number;
  };
  voicemail_config_status: {
    campaigns_configured: number;
    campaigns_enabled: number;
    campaigns_with_recording: number;
    campaigns_retry_on_voicemail: number;
  };
  real_voicemail_call_ready: boolean;
  blockers: string[];
};

export async function getAmdDiagnostics(): Promise<AmdDiagnostics> {
  const res = await api.get<AmdDiagnostics>("/telephony/diagnostics");
  return res.data;
}

// ---------------------------------------------------------------------------
// Recordings
// ---------------------------------------------------------------------------

export type RecordingListResponse = {
  recordings: TelephonyCall[];
  total: number;
  limit: number;
  offset: number;
};

export async function listRecordings(params: {
  limit?: number;
  offset?: number;
} = {}): Promise<RecordingListResponse> {
  const res = await api.get<RecordingListResponse>("/telephony/recordings", { params });
  return res.data;
}

export type RecordingUrlResponse = {
  presigned_url: string | null;
  expires_in: number | null;
};

export async function getRecordingUrl(callId: string): Promise<RecordingUrlResponse> {
  const res = await api.get<RecordingUrlResponse>(
    `/telephony/calls/${encodeURIComponent(callId)}/recording`
  );
  return res.data;
}

/**
 * Fetch the recording audio as a Blob through the authenticated API proxy,
 * then return a local object URL.  This avoids S3 CORS issues entirely since
 * the browser only contacts our own backend.
 *
 * Caller must revoke the URL when done: URL.revokeObjectURL(url)
 */
export async function fetchRecordingBlob(callId: string): Promise<string> {
  const token = localStorage.getItem("token");
  const baseUrl =
    (import.meta.env.VITE_API_URL as string | undefined) ??
    "http://localhost:8001/api/v1";
  const url = `${baseUrl}/telephony/calls/${encodeURIComponent(callId)}/recording/stream`;

  const resp = await fetch(url, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });

  if (!resp.ok) {
    throw new Error(`Recording stream returned ${resp.status}`);
  }

  const blob = await resp.blob();
  return URL.createObjectURL(blob);
}

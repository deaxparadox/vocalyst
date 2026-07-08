export type Folder = {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  lead_list_count: number;
  campaign_count: number;
  playbook_count: number;
  transcript_count: number;
  created_at: string;
  updated_at: string;
};

export type FolderItemSummary = {
  id: string;
  name: string;
};

// Transcripts are keyed by call_id (the string used everywhere transcripts
// are read by), not a UUID id like the other content types.
export type FolderTranscriptSummary = {
  call_id: string;
  lead_name: string | null;
  campaign_id: string | null;
  created_at: string;
};

export type FolderContents = {
  folder: Folder;
  lead_lists: FolderItemSummary[];
  campaigns: FolderItemSummary[];
  playbooks: FolderItemSummary[];
  transcripts: FolderTranscriptSummary[];
};

export type DeleteFolderResult = {
  lead_list_count: number;
  campaign_count: number;
  playbook_count: number;
};

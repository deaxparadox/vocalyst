export type Folder = {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  lead_list_count: number;
  campaign_count: number;
  playbook_count: number;
  created_at: string;
  updated_at: string;
};

export type FolderItemSummary = {
  id: string;
  name: string;
};

export type FolderContents = {
  folder: Folder;
  lead_lists: FolderItemSummary[];
  campaigns: FolderItemSummary[];
  playbooks: FolderItemSummary[];
};

export type DeleteFolderResult = {
  lead_list_count: number;
  campaign_count: number;
  playbook_count: number;
};

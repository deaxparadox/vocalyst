import { api } from "./auth";

export type KnowledgeSourceStatus =
  | "active"
  | "archived"
  | "processing"
  | "completed"
  | "failed";

export type KnowledgeSourceType = "upload" | "url" | "manual";

export interface KnowledgeSource {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  source_type: KnowledgeSourceType;
  status: KnowledgeSourceStatus;
  extra_data: Record<string, unknown> | null;
  document_count: number;
  created_at: string;
  updated_at: string;
  error_message?: string | null;
}

export interface KnowledgeSourceListResponse {
  sources: KnowledgeSource[];
}

export interface KnowledgeJobResponse {
  source: KnowledgeSource;
  task_id: string | null;
}

export interface CreateWebsiteSourceInput {
  website_url: string;
  name?: string;
  description?: string;
  crawl_limit?: number;
}

export interface UploadKnowledgeFileInput {
  file: File;
  name?: string;
  description?: string;
  title?: string;
}

export async function listKnowledgeSources(): Promise<KnowledgeSource[]> {
  const { data } = await api.get<KnowledgeSourceListResponse>(
    "/knowledge/sources"
  );
  return data.sources;
}

export async function createWebsiteSource(
  input: CreateWebsiteSourceInput
): Promise<KnowledgeJobResponse> {
  const { data } = await api.post<KnowledgeJobResponse>(
    "/knowledge/websites",
    input
  );
  return data;
}

export async function uploadKnowledgeFile(
  input: UploadKnowledgeFileInput
): Promise<KnowledgeJobResponse> {
  const form = new FormData();
  form.append("file", input.file);
  if (input.name?.trim()) form.append("name", input.name.trim());
  if (input.description?.trim()) form.append("description", input.description.trim());
  if (input.title?.trim()) form.append("title", input.title.trim());

  const { data } = await api.post<KnowledgeJobResponse>(
    "/knowledge/files",
    form,
    { headers: { "Content-Type": "multipart/form-data" } }
  );
  return data;
}

export async function deleteKnowledgeSource(sourceId: string): Promise<void> {
  await api.delete(`/knowledge/${sourceId}`);
}

export async function reprocessKnowledgeSource(
  sourceId: string
): Promise<KnowledgeJobResponse> {
  const { data } = await api.post<KnowledgeJobResponse>(
    `/knowledge/${sourceId}/reprocess`
  );
  return data;
}

/**
 * API client for the Folders module — see
 * docs/specs/lead-list-campaign-folders-spec.md.
 */

import { api } from "@/services/auth";
import type { AxiosError } from "axios";
import type { DeleteFolderResult, Folder, FolderContents } from "@/types/folder";

export type CreateFolderInput = {
  name: string;
  description?: string;
};

export type UpdateFolderInput = {
  name?: string;
  description?: string;
};

export async function listFolders(): Promise<Folder[]> {
  const res = await api.get<{ folders: Folder[] }>("/folders");
  return res.data.folders;
}

export async function createFolder(input: CreateFolderInput): Promise<Folder> {
  const res = await api.post<Folder>("/folders", input);
  return res.data;
}

export async function updateFolder(
  folderId: string,
  input: UpdateFolderInput
): Promise<Folder> {
  const res = await api.patch<Folder>(`/folders/${folderId}`, input);
  return res.data;
}

export async function deleteFolder(folderId: string): Promise<DeleteFolderResult> {
  const res = await api.delete<DeleteFolderResult>(`/folders/${folderId}`);
  return res.data;
}

export async function getFolderContents(folderId: string): Promise<FolderContents> {
  const res = await api.get<FolderContents>(`/folders/${folderId}/contents`);
  return res.data;
}

export function formatFolderError(
  err: unknown,
  fallback = "Something went wrong"
): string {
  const axiosErr = err as AxiosError<{ detail?: string }>;
  return axiosErr?.response?.data?.detail ?? fallback;
}

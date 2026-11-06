/** Response contracts shared by the workspaces and project file browser. */
export type EquipmentColumnRate = {
  name?: string;
  filled?: number;
  total?: number;
  fill_rate?: number;
  required?: boolean;
};
export type EquipmentReport = {
  summary?: {
    processed_files?: number;
    source_files?: number;
    written_rows?: number;
    files_without_tag_or_pid?: number;
    failed_files?: number;
  };
  files_without_tag_or_pid?: string[];
  failed_files?: { source_file?: string; error?: string }[];
  column_fill_rates?: Record<string, EquipmentColumnRate>;
};
export type EquipmentListExport = {
  file_id: string;
  filename: string;
  download_url: string;
  json_filename?: string | null;
  json_download_url?: string | null;
  uploaded_files?: number;
  source_files?: number;
  written_rows?: number;
  report?: EquipmentReport;
};
export type SingleJsonExport = {
  file_id: string;
  filename: string;
  download_url: string;
  source_filename: string;
  summary?: {
    equipment_count?: number;
    total_files?: number;
    success_count?: number;
    missing_pid_count?: number;
  };
};
export type BatchJsonFile = {
  source_file?: string;
  status?: string;
  error?: string;
  reason?: string;
};
export type BatchJsonReport = {
  summary?: {
    total_files?: number;
    success_count?: number;
    parsed_count?: number;
    failed_count?: number;
    missing_pid_count?: number;
  };
  failures?: BatchJsonFile[];
  files?: BatchJsonFile[];
};
export type BatchJsonExport = {
  file_id?: string;
  filename?: string;
  download_url?: string;
  report?: BatchJsonReport;
};
export type ProjectPathEntry = { path: string; name: string; is_dir: boolean };
export type ProjectJsonReport = {
  summary?: {
    total_files?: number;
    unique_files?: number;
    duplicate_count?: number;
    parsed_count?: number;
    success_count?: number;
    failed_count?: number;
    missing_pid_count?: number;
    equipment_count?: number;
  };
  files?: {
    source_file?: string;
    status?: string;
    reason?: string;
    error?: string;
    duplicate_of?: string;
    equipment_count?: number;
  }[];
};
export type ProjectJsonExport = {
  project_id: string;
  file_id: string;
  filename: string;
  download_url: string;
  latest_url: string;
  equipment_list_filename?: string | null;
  equipment_list_download_url?: string | null;
  source_prefix?: string;
  source_files?: number;
  uploaded_files?: number;
  success_files?: number;
  failed_files?: number;
  missing_pid_files?: number;
  equipment_count?: number;
  storage_backend?: string;
  storage_prefix?: string;
  report?: ProjectJsonReport;
};
export type Mode = 'extract' | 'equipment' | 'projectJson' | 'batchJson';

export type Entry = {
  path: string;
  name: string;
  is_dir: boolean;
  size: number;
  etag: string | null;
  modified: string | null;
};
export type Listing = { items: Entry[]; next_cursor: string | null; storage_backend: string };
export type ProjectListing = { items: Entry[]; bucket: string | null; storage_backend: string };

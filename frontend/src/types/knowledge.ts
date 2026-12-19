export type DocumentAccessLevel =
  | "public"
  | "department"
  | "role"
  | "restricted";

export type DocumentStatus =
  | "pending"
  | "processing"
  | "ready"
  | "failed"
  | "archived";

export type DocumentMimeType = "application/pdf" | "text/plain";

export type PrincipalType = "user" | "role" | "department";

export type PolicyCategory =
  | "access"
  | "it"
  | "hr"
  | "security"
  | "finance"
  | "general";

export interface DocumentPermissionGrant {
  principal_type: PrincipalType;
  principal_id: string;
}

export interface DocumentPermissionResponse {
  id: string;
  principal_type: PrincipalType;
  user_id: string | null;
  role_id: string | null;
  department_id: string | null;
  created_at: string;
}

export interface DocumentSummaryResponse {
  id: string;
  title: string;
  description: string | null;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  access_level: DocumentAccessLevel;
  department_id: string | null;
  uploaded_by: string;
  status: DocumentStatus;
  version: number;
  version_group_id: string;
  previous_version_id: string | null;
  is_latest: boolean;
  page_count: number | null;
  chunk_count: number | null;
  embedding_model: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentDetailResponse extends DocumentSummaryResponse {
  permissions: DocumentPermissionResponse[];
}

export interface DocumentListResponse {
  items: DocumentSummaryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface UploadDocumentInput {
  file: File;
  title: string;
  access_level: DocumentAccessLevel;
  description?: string;
  department_id?: string;
  permissions?: DocumentPermissionGrant[];
  version_group_id?: string;
}

export interface ListDocumentsParams {
  limit?: number;
  offset?: number;
  access_level?: DocumentAccessLevel;
  department_id?: string;
  include_archived?: boolean;
}

export interface DocumentPermissionsUpdateRequest {
  access_level?: DocumentAccessLevel;
  department_id?: string | null;
  permissions: DocumentPermissionGrant[];
}

export interface DocumentPermissionsReadResponse {
  document_id: string;
  access_level: DocumentAccessLevel;
  department_id: string | null;
  permissions: DocumentPermissionResponse[];
}

export interface KnowledgeQueryRequest {
  query: string;
  top_k?: number;
  department_id?: string;
  access_level?: DocumentAccessLevel;
}

export interface RAGCitationResponse {
  chunk_id: string;
  document_id: string;
  document_title: string;
  version: number;
  page_number: number | null;
  score: number;
  snippet: string;
}

export interface RAGQueryResponse {
  query: string;
  answer: string;
  citations: RAGCitationResponse[];
  confidence: number;
  is_fallback: boolean;
  latency_ms: number;
}

export interface PolicyCreateRequest {
  code: string;
  title: string;
  category: PolicyCategory;
  body: string;
  effective_from?: string | null;
  document_id?: string | null;
}

export interface PolicyUpdateRequest {
  title?: string;
  category?: PolicyCategory;
  body?: string;
  is_active?: boolean;
  effective_from?: string | null;
  document_id?: string | null;
}

export interface PolicyResponse {
  id: string;
  code: string;
  title: string;
  category: PolicyCategory;
  body: string;
  version: number;
  is_active: boolean;
  effective_from: string | null;
  document_id: string | null;
  owner_id: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface PolicyListResponse {
  items: PolicyResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface ListPoliciesParams {
  active_only?: boolean;
  category?: PolicyCategory;
  limit?: number;
  offset?: number;
}

export interface DepartmentOption {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
}

export interface RoleOption {
  id: string;
  name: string;
  description: string | null;
}

export interface UserOption {
  id: string;
  employee_code: string;
  email: string;
  full_name: string;
  is_active: boolean;
}

export interface ListActiveUsersParams {
  q?: string;
  limit?: number;
  offset?: number;
}

export interface UserListPage {
  items: UserOption[];
  total: number;
  limit: number;
  offset: number;
}

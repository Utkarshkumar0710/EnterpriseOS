import { apiRequest } from "@/lib/apiClient";
import type {
  DepartmentOption,
  DocumentDetailResponse,
  DocumentListResponse,
  DocumentPermissionsReadResponse,
  DocumentPermissionsUpdateRequest,
  KnowledgeQueryRequest,
  ListActiveUsersParams,
  ListDocumentsParams,
  ListPoliciesParams,
  PolicyCreateRequest,
  PolicyListResponse,
  PolicyResponse,
  PolicyUpdateRequest,
  RAGQueryResponse,
  RoleOption,
  UploadDocumentInput,
  UserListPage,
} from "@/types/knowledge";

export interface KnowledgeApiOptions {
  signal?: AbortSignal;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

function buildDocumentsQuery(params?: ListDocumentsParams): string {
  if (!params) {
    return "";
  }
  const search = new URLSearchParams();
  if (params.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  if (params.offset !== undefined) {
    search.set("offset", String(params.offset));
  }
  if (params.access_level !== undefined) {
    search.set("access_level", params.access_level);
  }
  if (params.department_id !== undefined) {
    search.set("department_id", params.department_id);
  }
  if (params.include_archived !== undefined) {
    search.set("include_archived", String(params.include_archived));
  }
  const q = search.toString();
  return q ? `?${q}` : "";
}

function buildPoliciesQuery(params?: ListPoliciesParams): string {
  if (!params) {
    return "";
  }
  const search = new URLSearchParams();
  if (params.active_only !== undefined) {
    search.set("active_only", String(params.active_only));
  }
  if (params.category !== undefined) {
    search.set("category", params.category);
  }
  if (params.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  if (params.offset !== undefined) {
    search.set("offset", String(params.offset));
  }
  const q = search.toString();
  return q ? `?${q}` : "";
}

export async function uploadDocument(
  input: UploadDocumentInput,
  options?: KnowledgeApiOptions,
): Promise<DocumentDetailResponse> {
  const form = new FormData();
  form.append("file", input.file);
  form.append("title", input.title);
  form.append("access_level", input.access_level);
  if (input.description && input.description.trim().length > 0) {
    form.append("description", input.description.trim());
  }
  if (input.department_id) {
    form.append("department_id", input.department_id);
  }
  if (input.permissions && input.permissions.length > 0) {
    form.append("permissions_json", JSON.stringify(input.permissions));
  }
  if (input.version_group_id) {
    form.append("version_group_id", input.version_group_id);
  }

  return apiRequest<DocumentDetailResponse>("/documents", {
    method: "POST",
    body: form,
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function listDocuments(
  params?: ListDocumentsParams,
  options?: KnowledgeApiOptions,
): Promise<DocumentListResponse> {
  return apiRequest<DocumentListResponse>(
    `/documents${buildDocumentsQuery(params)}`,
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function getDocument(
  documentId: string,
  options?: KnowledgeApiOptions,
): Promise<DocumentDetailResponse> {
  return apiRequest<DocumentDetailResponse>(`/documents/${documentId}`, {
    method: "GET",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function getDocumentPermissions(
  documentId: string,
  options?: KnowledgeApiOptions,
): Promise<DocumentPermissionsReadResponse> {
  return apiRequest<DocumentPermissionsReadResponse>(
    `/documents/${documentId}/permissions`,
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function updateDocumentPermissions(
  documentId: string,
  payload: DocumentPermissionsUpdateRequest,
  options?: KnowledgeApiOptions,
): Promise<DocumentDetailResponse> {
  return apiRequest<DocumentDetailResponse>(
    `/documents/${documentId}/permissions`,
    {
      method: "PUT",
      body: payload,
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function archiveDocument(
  documentId: string,
  options?: KnowledgeApiOptions,
): Promise<DocumentDetailResponse> {
  return apiRequest<DocumentDetailResponse>(`/documents/${documentId}/archive`, {
    method: "POST",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function queryKnowledge(
  payload: KnowledgeQueryRequest,
  options?: KnowledgeApiOptions,
): Promise<RAGQueryResponse> {
  return apiRequest<RAGQueryResponse>("/knowledge/query", {
    method: "POST",
    body: payload,
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function listPolicies(
  params?: ListPoliciesParams,
  options?: KnowledgeApiOptions,
): Promise<PolicyListResponse> {
  return apiRequest<PolicyListResponse>(
    `/policies${buildPoliciesQuery(params)}`,
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function createPolicy(
  payload: PolicyCreateRequest,
  options?: KnowledgeApiOptions,
): Promise<PolicyResponse> {
  return apiRequest<PolicyResponse>("/policies", {
    method: "POST",
    body: payload,
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function updatePolicy(
  policyId: string,
  payload: PolicyUpdateRequest,
  options?: KnowledgeApiOptions,
): Promise<PolicyResponse> {
  return apiRequest<PolicyResponse>(`/policies/${policyId}`, {
    method: "PATCH",
    body: payload,
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function listActiveDepartments(
  options?: KnowledgeApiOptions,
): Promise<DepartmentOption[]> {
  return apiRequest<DepartmentOption[]>("/departments?is_active=true", {
    method: "GET",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function listRoles(
  options?: KnowledgeApiOptions,
): Promise<RoleOption[]> {
  return apiRequest<RoleOption[]>("/roles", {
    method: "GET",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function listActiveUsers(
  params?: ListActiveUsersParams,
  options?: KnowledgeApiOptions,
): Promise<UserListPage> {
  const search = new URLSearchParams();
  search.set("is_active", "true");
  search.set("limit", String(params?.limit ?? 25));
  search.set("offset", String(params?.offset ?? 0));
  const trimmedQ = params?.q?.trim();
  if (trimmedQ) {
    search.set("q", trimmedQ);
  }
  return apiRequest<UserListPage>(`/users?${search.toString()}`, {
    method: "GET",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

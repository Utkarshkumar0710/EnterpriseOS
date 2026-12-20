import { apiRequest } from "@/lib/apiClient";
import type {
  ResearchConditionId,
  ResearchRunListResponse,
  ResearchSuiteDetailResponse,
  ResearchSuiteListResponse,
} from "@/types/research";

export async function listResearchSuites(): Promise<ResearchSuiteListResponse> {
  return apiRequest<ResearchSuiteListResponse>("/research/suites");
}

export async function getResearchSuiteDetail(
  suiteId: string,
): Promise<ResearchSuiteDetailResponse> {
  return apiRequest<ResearchSuiteDetailResponse>(
    `/research/suites/${encodeURIComponent(suiteId)}`,
  );
}

export interface ListResearchRunsParams {
  condition?: ResearchConditionId;
  scenario_id?: string;
  execution_status?: string;
  limit?: number;
  offset?: number;
}

export async function listResearchSuiteRuns(
  suiteId: string,
  params: ListResearchRunsParams = {},
): Promise<ResearchRunListResponse> {
  const qs = new URLSearchParams();
  if (params.condition) qs.set("condition", params.condition);
  if (params.scenario_id) qs.set("scenario_id", params.scenario_id);
  if (params.execution_status) qs.set("execution_status", params.execution_status);
  if (typeof params.limit === "number") qs.set("limit", String(params.limit));
  if (typeof params.offset === "number") qs.set("offset", String(params.offset));
  const query = qs.toString();
  const suffix = query ? `?${query}` : "";
  return apiRequest<ResearchRunListResponse>(
    `/research/suites/${encodeURIComponent(suiteId)}/runs${suffix}`,
  );
}

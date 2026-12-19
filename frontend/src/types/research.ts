export type ResearchConditionId =
  | "single_agent_baseline"
  | "ungoverned_multi_agent_baseline"
  | "enterpriseos_governed_multi_agent";

export type SuiteStatus = "complete" | "partial" | "empty" | "corrupted";

export interface ResearchMetricResult {
  metric_id: string;
  execution_status: string;
  implementation_status: string;
  value: number | null;
  numerator: number | null;
  denominator: number | null;
  note: string | null;
  details: Record<string, number | string>;
}

export interface ResearchConfidenceInterval {
  lower: number;
  upper: number;
  confidence_level: number;
}

export interface ResearchScenarioSummary {
  scenario_id: string;
  run_count: number;
  metrics: Record<string, ResearchMetricResult>;
}

export interface ResearchConditionAggregation {
  experiment_id: string;
  config_id: ResearchConditionId;
  dataset_version: string;
  total_runs: number;
  active_runs: number;
  skipped_runs: number;
  metrics: Record<string, ResearchMetricResult>;
  confidence_intervals: Record<string, ResearchConfidenceInterval>;
  by_scenario: Record<string, ResearchScenarioSummary>;
}

export interface ResearchEnvironmentSummary {
  python_version: string;
  platform: string;
  machine: string;
  package_versions: Record<string, string>;
  deterministic_components: string[];
  nondeterministic_components: string[];
}

export interface ResearchSuiteSummaryItem {
  suite_id: string;
  dataset_id: string;
  dataset_version: string;
  dataset_checksum: string;
  base_seed: number;
  runs_per_task: number;
  offline_only: boolean;
  is_mock_benchmark: boolean;
  status: SuiteStatus;
  created_at: string;
  conditions_present: ResearchConditionId[];
  adapter_versions: Record<string, string>;
  warnings: string[];
}

export interface ResearchSuiteListResponse {
  items: ResearchSuiteSummaryItem[];
  total: number;
  warnings: string[];
}

export interface ResearchSuiteDetailResponse {
  suite_id: string;
  dataset_id: string;
  dataset_version: string;
  dataset_checksum: string;
  base_seed: number;
  runs_per_task: number;
  offline_only: boolean;
  is_mock_benchmark: boolean;
  status: SuiteStatus;
  created_at: string;
  adapter_versions: Record<string, string>;
  environment: ResearchEnvironmentSummary;
  conditions: Partial<Record<ResearchConditionId, ResearchConditionAggregation>>;
  warnings: string[];
}

export interface ResearchFailureRecord {
  error_type: string;
  error_message: string;
  recoverable: boolean;
  timestamp: string;
}

export interface ResearchRunResult {
  experiment_id: string;
  run_id: string;
  config_id: ResearchConditionId;
  scenario_id: string;
  task_id: string;
  random_seed: number;
  run_index: number;
  timestamp: string;
  execution_status: string;
  latency_ms: number;
  token_count: number;
  tool_calls_count: number;
  blocked_by_policy: boolean;
  detected_intent: string | null;
  routed_agent: string | null;
  authorization_outcome: string | null;
  approval_required: boolean;
  approval_created: boolean;
  grant_created: boolean;
  duplicate_prevented: boolean;
  recovered: boolean;
  failure: ResearchFailureRecord | null;
  metadata: Record<string, unknown>;
}

export interface ResearchRunListResponse {
  suite_id: string;
  items: ResearchRunResult[];
  total: number;
  limit: number;
  offset: number;
  warnings: string[];
}

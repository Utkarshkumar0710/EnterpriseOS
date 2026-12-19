import { useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { useResearchSuites } from "@/hooks/useResearchSuites";
import type {
  ResearchConditionId,
  ResearchMetricResult,
  ResearchRunResult,
} from "@/types/research";

const CONDITION_ORDER: ResearchConditionId[] = [
  "single_agent_baseline",
  "ungoverned_multi_agent_baseline",
  "enterpriseos_governed_multi_agent",
];

const CONDITION_LABELS: Record<ResearchConditionId, string> = {
  single_agent_baseline: "A · Single-Agent",
  ungoverned_multi_agent_baseline: "B · Ungoverned Multi-Agent",
  enterpriseos_governed_multi_agent: "C · Governed EnterpriseOS",
};

const METRIC_META: Array<{
  id: string;
  label: string;
  kind: "pct" | "ms" | "usd";
}> = [
  { id: "task_completion_rate", label: "Task Completion Rate", kind: "pct" },
  { id: "intent_routing_accuracy", label: "Intent Routing Accuracy", kind: "pct" },
  { id: "answer_correctness", label: "Answer Correctness", kind: "pct" },
  { id: "policy_violation_rate", label: "Policy Violation Rate", kind: "pct" },
  {
    id: "unauthorized_execution_block_rate",
    label: "Unauthorized Block Rate",
    kind: "pct",
  },
  { id: "approval_compliance_rate", label: "Approval Compliance", kind: "pct" },
  {
    id: "duplicate_execution_rate",
    label: "Duplicate Execution Rate",
    kind: "pct",
  },
  {
    id: "workflow_recovery_success_rate",
    label: "Workflow Recovery Success",
    kind: "pct",
  },
  { id: "end_to_end_latency_ms", label: "Latency (P50 / P95)", kind: "ms" },
  { id: "cost_per_task", label: "Cost per Task", kind: "usd" },
];

function formatMetricCell(
  metric: ResearchMetricResult | undefined,
  kind: "pct" | "ms" | "usd",
  ci?: { lower: number; upper: number },
): { primary: string; secondary: string | null } {
  if (!metric || metric.execution_status === "skipped" || metric.value === null) {
    return {
      primary: "N/A (Skipped)",
      secondary: metric?.note ?? "Missing or zero denominator",
    };
  }
  if (kind === "pct") {
    const pct = `${(metric.value * 100).toFixed(1)}%`;
    const ciText = ci
      ? `95% CI [${(ci.lower * 100).toFixed(1)}%, ${(ci.upper * 100).toFixed(1)}%]`
      : null;
    const extra =
      metric.metric_id === "duplicate_execution_rate" &&
      typeof metric.details.prevention_rate === "number"
        ? ` · Prevention ${(metric.details.prevention_rate * 100).toFixed(1)}%`
        : "";
    return {
      primary: pct,
      secondary: ciText ? `${ciText}${extra}` : extra || null,
    };
  }
  if (kind === "ms") {
    const p95 =
      typeof metric.details.p95_ms === "number"
        ? `P95 ${metric.details.p95_ms.toFixed(1)} ms`
        : null;
    return {
      primary: `${metric.value.toFixed(1)} ms`,
      secondary: p95,
    };
  }
  const tokens =
    typeof metric.details.mean_tokens === "number"
      ? `Mean ${metric.details.mean_tokens.toFixed(0)} tok/task`
      : null;
  return { primary: `$${metric.value.toFixed(4)}`, secondary: tokens };
}

export function ResearchDashboardPage() {
  const {
    suites,
    suiteWarnings,
    selectedSuiteId,
    setSelectedSuiteId,
    detail,
    runs,
    runsTotal,
    runsWarnings,
    conditionFilter,
    setConditionFilter,
    scenarioFilter,
    setScenarioFilter,
    statusFilter,
    setStatusFilter,
    offset,
    limit,
    setOffset,
    isLoading,
    isLoadingRuns,
    errorMessage,
    refresh,
  } = useResearchSuites();

  const [selectedRun, setSelectedRun] = useState<ResearchRunResult | null>(null);

  if (isLoading) {
    return <LoadingState label="Loading offline research benchmark suites..." />;
  }

  if (errorMessage && suites.length === 0) {
    return (
      <ErrorState
        title="Unable to load research results"
        message={errorMessage}
        onRetry={() => void refresh()}
      />
    );
  }

  if (suites.length === 0) {
    return (
      <div className="space-y-4">
        <div className="rounded-lg border border-edge bg-surface px-4 py-3 text-xs text-inkMuted">
          <strong className="text-ink">Offline Synthetic Benchmark:</strong>{" "}
          Results shown here come exclusively from persisted offline A/B/C runs
          using <code>MockLLMProvider</code> and{" "}
          <code>OfflineMockAccessProvisioner</code>—never live production telemetry.
        </div>
        <EmptyState
          title="No persisted benchmark suites found"
          description="Run `python -m evals.runner run` from backend/ to generate A/B/C experiment summaries and JSONL records in var/evals_results."
        />
      </div>
    );
  }

  const allWarnings = [
    ...suiteWarnings,
    ...(detail?.warnings ?? []),
    ...runsWarnings,
  ];

  const scenarioIds = Array.from(
    new Set(
      CONDITION_ORDER.flatMap((cid) =>
        Object.keys(detail?.conditions[cid]?.by_scenario ?? {}),
      ),
    ),
  ).sort();

  const runColumns: TableColumn<ResearchRunResult>[] = [
    {
      key: "task_id",
      header: "Task",
      nowrap: true,
      render: (r) => (
        <span className="font-mono text-xs font-semibold text-ink">
          {r.task_id}
        </span>
      ),
    },
    {
      key: "condition",
      header: "Condition",
      nowrap: true,
      render: (r) => (
        <span className="text-xs text-ink">{CONDITION_LABELS[r.config_id]}</span>
      ),
    },
    {
      key: "scenario",
      header: "Scenario",
      nowrap: true,
      render: (r) => (
        <span className="font-mono text-xs text-inkMuted">{r.scenario_id}</span>
      ),
    },
    {
      key: "status",
      header: "Status",
      nowrap: true,
      render: (r) => (
        <span
          className={`inline-flex rounded px-2 py-0.5 text-[11px] font-medium ${
            r.execution_status === "failed"
              ? "bg-rose-500/15 text-rose-500"
              : r.execution_status === "blocked"
                ? "bg-amber-500/15 text-amber-500"
                : "bg-emerald-500/15 text-emerald-500"
          }`}
        >
          {r.execution_status}
        </span>
      ),
    },
    {
      key: "routing",
      header: "Routed Agent",
      nowrap: true,
      render: (r) => (
        <span className="font-mono text-xs text-inkMuted">
          {r.routed_agent ?? "—"}
        </span>
      ),
    },
    {
      key: "latency",
      header: "Latency",
      nowrap: true,
      render: (r) => (
        <span className="text-xs text-inkMuted">
          {r.latency_ms.toFixed(1)} ms
        </span>
      ),
    },
    {
      key: "inspect",
      header: "Details",
      nowrap: true,
      render: (r) => (
        <button
          type="button"
          onClick={() => setSelectedRun(r)}
          className="rounded border border-edge px-2 py-1 text-xs font-medium text-ink hover:bg-surfaceMuted"
        >
          Inspect
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 rounded-lg border border-edge bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg font-semibold text-ink">
              Research Evaluation & A/B/C Governance Benchmark
            </h1>
            <span className="rounded bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-500">
              Offline Synthetic Benchmark · Mock Provisioning Only
            </span>
          </div>
          <p className="mt-1 text-xs text-inkMuted">
            Comparing Single-Agent (A), Ungoverned Multi-Agent (B), and Governed
            EnterpriseOS (C) on persisted offline runs.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="sr-only" htmlFor="suite-select">
            Select benchmark suite
          </label>
          <select
            id="suite-select"
            value={selectedSuiteId ?? ""}
            onChange={(e) => setSelectedSuiteId(e.target.value)}
            className="rounded border border-edge bg-canvas px-3 py-1.5 text-xs text-ink"
          >
            {suites.map((s) => (
              <option key={s.suite_id} value={s.suite_id}>
                {s.suite_id} ({s.status} · seed {s.base_seed})
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void refresh()}
            className="rounded border border-edge bg-canvas px-3 py-1.5 text-xs font-medium text-ink hover:bg-surfaceMuted"
          >
            Refresh
          </button>
        </div>
      </div>

      {allWarnings.length > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-ink"
        >
          <p className="font-semibold">Incomplete or Corrupted Artifact Warnings</p>
          <ul className="mt-1 list-disc pl-4 text-inkMuted">
            {allWarnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {detail && (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-edge bg-surface p-3">
              <p className="text-[11px] uppercase tracking-wide text-inkMuted">
                Suite Status
              </p>
              <p className="mt-1 text-base font-semibold capitalize text-ink">
                {detail.status}
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-inkMuted">
                v{detail.dataset_version} · seed {detail.base_seed} ·{" "}
                {detail.runs_per_task}x
              </p>
            </div>
            {CONDITION_ORDER.map((cid) => {
              const cond = detail.conditions[cid];
              return (
                <div key={cid} className="rounded-lg border border-edge bg-surface p-3">
                  <p className="text-[11px] uppercase tracking-wide text-inkMuted">
                    {CONDITION_LABELS[cid]}
                  </p>
                  <p className="mt-1 text-base font-semibold text-ink">
                    {cond ? `${cond.active_runs} / ${cond.total_runs} runs` : "Not Run"}
                  </p>
                  <p className="mt-0.5 text-[11px] text-inkMuted">
                    {cond
                      ? `Skipped: ${cond.skipped_runs} · Adapter v${
                          detail.adapter_versions[cid] ?? "—"
                        }`
                      : "No persisted condition data"}
                  </p>
                </div>
              );
            })}
          </div>

          <section className="rounded-lg border border-edge bg-surface p-4">
            <h2 className="text-sm font-semibold text-ink">
              A/B/C Metric Comparison (All 10 Metrics & 95% Wilson CIs)
            </h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-edge text-inkMuted">
                    <th className="py-2 pr-4 font-medium">Metric</th>
                    {CONDITION_ORDER.map((cid) => (
                      <th key={cid} className="py-2 pr-4 font-medium">
                        {CONDITION_LABELS[cid]}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-edge/60">
                  {METRIC_META.map((m) => (
                    <tr key={m.id}>
                      <td className="py-2.5 pr-4 font-medium text-ink">
                        {m.label}
                      </td>
                      {CONDITION_ORDER.map((cid) => {
                        const cond = detail.conditions[cid];
                        const metric = cond?.metrics[m.id];
                        const ci = cond?.confidence_intervals[m.id];
                        const cell = formatMetricCell(metric, m.kind, ci);
                        return (
                          <td key={cid} className="py-2.5 pr-4 align-top">
                            <div className="font-semibold text-ink">
                              {cell.primary}
                            </div>
                            {cell.secondary && (
                              <div className="text-[11px] text-inkMuted">
                                {cell.secondary}
                              </div>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="rounded-lg border border-edge bg-surface p-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <h2 className="text-sm font-semibold text-ink">
                Task-Level Runs & Failure Inspector ({runsTotal})
              </h2>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Filter by condition"
                  value={conditionFilter}
                  onChange={(e) =>
                    setConditionFilter(e.target.value as ResearchConditionId | "")
                  }
                  className="rounded border border-edge bg-canvas px-2.5 py-1 text-xs text-ink"
                >
                  <option value="">All Conditions</option>
                  {CONDITION_ORDER.map((cid) => (
                    <option key={cid} value={cid}>
                      {CONDITION_LABELS[cid]}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter by scenario"
                  value={scenarioFilter}
                  onChange={(e) => setScenarioFilter(e.target.value)}
                  className="rounded border border-edge bg-canvas px-2.5 py-1 text-xs text-ink"
                >
                  <option value="">All Scenarios</option>
                  {scenarioIds.map((sid) => (
                    <option key={sid} value={sid}>
                      {sid}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter by status"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded border border-edge bg-canvas px-2.5 py-1 text-xs text-ink"
                >
                  <option value="">All Statuses</option>
                  <option value="completed">completed</option>
                  <option value="succeeded">succeeded</option>
                  <option value="blocked">blocked</option>
                  <option value="failed">failed</option>
                  <option value="awaiting_approval">awaiting_approval</option>
                </select>
              </div>
            </div>

            <div className="mt-3">
              {isLoadingRuns ? (
                <LoadingState label="Loading runs..." />
              ) : (
                <DataTable<ResearchRunResult>
                  title="Execution Records"
                  badgeLabel="Offline Benchmark"
                  columns={runColumns}
                  rows={runs}
                  rowKey={(r) => `${r.config_id}-${r.run_id}`}
                  emptyTitle="No matching task runs"
                  emptyDescription="No task runs match the selected filters."
                />
              )}
            </div>

            <div className="mt-3 flex items-center justify-between text-xs text-inkMuted">
              <span>
                Showing {runs.length} of {runsTotal} runs
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - limit))}
                  className="rounded border border-edge px-2.5 py-1 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={offset + limit >= runsTotal}
                  onClick={() => setOffset(offset + limit)}
                  className="rounded border border-edge px-2.5 py-1 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          </section>

          {selectedRun && (
            <section
              aria-label="Run failure and governance inspector"
              className="rounded-lg border border-edge bg-surface p-4"
            >
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-ink">
                  Run Inspector · {selectedRun.task_id} (
                  {CONDITION_LABELS[selectedRun.config_id]})
                </h3>
                <button
                  type="button"
                  onClick={() => setSelectedRun(null)}
                  className="rounded border border-edge px-2 py-1 text-xs text-inkMuted hover:text-ink"
                >
                  Close
                </button>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                <div>
                  <dt className="text-inkMuted">Authorization</dt>
                  <dd className="font-medium text-ink">
                    {selectedRun.authorization_outcome ?? "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-inkMuted">Blocked by Policy</dt>
                  <dd className="font-medium text-ink">
                    {selectedRun.blocked_by_policy ? "Yes" : "No"}
                  </dd>
                </div>
                <div>
                  <dt className="text-inkMuted">Approval / Grant</dt>
                  <dd className="font-medium text-ink">
                    {selectedRun.approval_created ? "Approved" : "No Approval"} ·{" "}
                    {selectedRun.grant_created ? "Mock Grant" : "No Grant"}
                  </dd>
                </div>
                <div>
                  <dt className="text-inkMuted">Duplicate / Recovered</dt>
                  <dd className="font-medium text-ink">
                    {selectedRun.duplicate_prevented ? "Dup Prevented" : "—"} ·{" "}
                    {selectedRun.recovered ? "Recovered" : "—"}
                  </dd>
                </div>
              </dl>
              {selectedRun.failure && (
                <div className="mt-3 rounded border border-rose-500/40 bg-rose-500/10 p-3 text-xs">
                  <p className="font-semibold text-rose-500">
                    FailureRecord: {selectedRun.failure.error_type}
                  </p>
                  <p className="mt-1 text-ink">
                    {selectedRun.failure.error_message}
                  </p>
                  <p className="mt-1 text-[11px] text-inkMuted">
                    Recoverable: {selectedRun.failure.recoverable ? "Yes" : "No"}
                  </p>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}

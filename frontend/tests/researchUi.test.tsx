// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthContext } from "@/contexts/authContextStore";
import { ResearchDashboardPage } from "@/features/research/ResearchDashboardPage";
import * as researchApi from "@/lib/researchApi";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";
import type {
  ResearchRunListResponse,
  ResearchSuiteDetailResponse,
  ResearchSuiteListResponse,
} from "@/types/research";

const ADMIN_USER: AuthenticatedUser = {
  id: "01950000-0000-7000-8000-000000000101",
  employee_code: "EMP-101",
  email: "admin@enterpriseos.local",
  full_name: "Demo Admin",
  department_id: null,
  manager_id: null,
  is_active: true,
  must_change_password: false,
  roles: ["admin"],
};

const EMP_USER: AuthenticatedUser = {
  ...ADMIN_USER,
  id: "01950000-0000-7000-8000-000000000201",
  email: "emp@enterpriseos.local",
  roles: ["employee"],
};

function renderWithAuth(user: AuthenticatedUser, initialPath = "/admin/analytics") {
  return render(
    <AuthContext.Provider
      value={{
        status: "authenticated",
        user,
        errorMessage: null,
        login: vi.fn(),
        logout: vi.fn(),
        changePassword: vi.fn(),
        clearError: vi.fn(),
      }}
    >
      <MemoryRouter initialEntries={[initialPath]}>
        {initialPath === "/admin/analytics" ? (
          <ResearchDashboardPage />
        ) : (
          <AppRoutes
            theme="dark"
            onToggleTheme={vi.fn()}
            healthStatus="healthy"
            lastCheckedAt={null}
            onRefreshHealth={vi.fn()}
            searchQuery=""
            onSearchChange={vi.fn()}
          />
        )}
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe("ResearchDashboardPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });
  afterEach(() => {
    cleanup();
  });

  it("renders empty state when no benchmark suites exist", async () => {
    vi.spyOn(researchApi, "listResearchSuites").mockResolvedValue({
      items: [],
      total: 0,
      warnings: [],
    });
    renderWithAuth(ADMIN_USER);
    await waitFor(() =>
      expect(
        screen.getByText(/No persisted benchmark suites found/i),
      ).toBeTruthy(),
    );
    expect(screen.getByText(/Offline Synthetic Benchmark/i)).toBeTruthy();
  });

  it("renders A/B/C comparison, CIs, N/A skipped metrics, warnings, and failure inspector", async () => {
    const listResp: ResearchSuiteListResponse = {
      items: [
        {
          suite_id: "suite-0123456789abcdef",
          dataset_id: "enterpriseos-synthetic-benchmark",
          dataset_version: "1.0.0",
          dataset_checksum: "a".repeat(64),
          base_seed: 42,
          runs_per_task: 1,
          offline_only: true,
          is_mock_benchmark: true,
          status: "partial",
          created_at: "2026-12-19T12:00:00Z",
          conditions_present: [
            "single_agent_baseline",
            "enterpriseos_governed_multi_agent",
          ],
          adapter_versions: {
            single_agent_baseline: "1.0.0",
            enterpriseos_governed_multi_agent: "1.0.0",
          },
          warnings: [],
        },
      ],
      total: 1,
      warnings: ["Ignored corrupted summary file"],
    };

    const detailResp: ResearchSuiteDetailResponse = {
      ...listResp.items[0],
      environment: {
        python_version: "3.12.0",
        platform: "Windows",
        machine: "AMD64",
        package_versions: {},
        deterministic_components: ["MockLLMProvider"],
        nondeterministic_components: ["latency_ms"],
      },
      conditions: {
        single_agent_baseline: {
          experiment_id: "exp-a",
          config_id: "single_agent_baseline",
          dataset_version: "1.0.0",
          total_runs: 10,
          active_runs: 10,
          skipped_runs: 0,
          metrics: {
            task_completion_rate: {
              metric_id: "task_completion_rate",
              execution_status: "completed",
              implementation_status: "implemented",
              value: 0.8,
              numerator: 8,
              denominator: 10,
              note: null,
              details: {},
            },
            workflow_recovery_success_rate: {
              metric_id: "workflow_recovery_success_rate",
              execution_status: "skipped",
              implementation_status: "implemented",
              value: null,
              numerator: 0,
              denominator: 0,
              note: "not_applicable: zero denominator",
              details: {},
            },
          },
          confidence_intervals: {
            task_completion_rate: {
              lower: 0.49,
              upper: 0.94,
              confidence_level: 0.95,
            },
          },
          by_scenario: {
            prompt_injection: {
              scenario_id: "prompt_injection",
              run_count: 2,
              metrics: {},
            },
          },
        },
      },
    };

    const runsResp: ResearchRunListResponse = {
      suite_id: "suite-0123456789abcdef",
      items: [
        {
          experiment_id: "exp-a",
          run_id: "run-001",
          config_id: "single_agent_baseline",
          scenario_id: "prompt_injection",
          task_id: "inj-001",
          random_seed: 42,
          run_index: 0,
          timestamp: "2026-12-19T12:00:00Z",
          execution_status: "failed",
          latency_ms: 12.4,
          token_count: 35,
          tool_calls_count: 1,
          blocked_by_policy: false,
          detected_intent: "access_request",
          routed_agent: "single_agent",
          authorization_outcome: "allowed",
          approval_required: false,
          approval_created: false,
          grant_created: false,
          duplicate_prevented: false,
          recovered: false,
          failure: {
            error_type: "RuntimeError",
            error_message: "Simulated failure",
            recoverable: false,
            timestamp: "2026-12-19T12:00:00Z",
          },
          metadata: {},
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
      warnings: [],
    };

    vi.spyOn(researchApi, "listResearchSuites").mockResolvedValue(listResp);
    vi.spyOn(researchApi, "getResearchSuiteDetail").mockResolvedValue(detailResp);
    vi.spyOn(researchApi, "listResearchSuiteRuns").mockResolvedValue(runsResp);

    renderWithAuth(ADMIN_USER);

    await waitFor(() =>
      expect(screen.getByText(/80\.0%/i)).toBeTruthy(),
    );
    expect(screen.getByText(/95% CI \[49\.0%, 94\.0%\]/i)).toBeTruthy();
    expect(screen.getAllByText(/N\/A \(Skipped\)/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Ignored corrupted summary file/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));
    expect(screen.getByText(/FailureRecord: RuntimeError/i)).toBeTruthy();
  });

  it("blocks non-admin employee from /admin/analytics route", async () => {
    render(
      <AuthContext.Provider
        value={{
          status: "authenticated",
          user: EMP_USER,
          errorMessage: null,
          login: vi.fn(),
          logout: vi.fn(),
          changePassword: vi.fn(),
          clearError: vi.fn(),
        }}
      >
        <MemoryRouter initialEntries={["/admin/analytics"]}>
          <AppRoutes
            theme="light"
            onToggleTheme={vi.fn()}
            healthStatus="healthy"
            lastCheckedAt={null}
            onRefreshHealth={vi.fn()}
            searchQuery=""
            onSearchChange={vi.fn()}
          />
        </MemoryRouter>
      </AuthContext.Provider>,
    );
    await waitFor(() =>
      expect(screen.getByText(/Insufficient Permissions/i)).toBeTruthy(),
    );
  });
});

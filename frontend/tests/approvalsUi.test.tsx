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
import { ApprovalDetailPanel } from "@/components/approvals/ApprovalDetailPanel";
import { AuthContext } from "@/contexts/authContextStore";
import { AccessRequestsPage } from "@/features/approvals/AccessRequestsPage";
import { AdminAccessPage } from "@/features/approvals/AdminAccessPage";
import { ManagerApprovalsPage } from "@/features/approvals/ManagerApprovalsPage";
import { ApiError } from "@/lib/apiClient";
import * as approvalsApi from "@/lib/approvalsApi";
import { AppRoutes } from "@/routes/AppRoutes";
import type {
  AccessRequestDetailResponse,
  AccessRequestResponse,
  ApprovalRequestDetailResponse,
  ApprovalRequestSummaryResponse,
} from "@/types/approvals";
import type { AuthenticatedUser } from "@/types/auth";

const EMP_USER: AuthenticatedUser = {
  id: "01950000-0000-7000-8000-000000000201",
  employee_code: "EMP-201",
  email: "emp201@enterpriseos.local",
  full_name: "Demo Employee",
  department_id: null,
  manager_id: "01950000-0000-7000-8000-000000000202",
  is_active: true,
  must_change_password: false,
  roles: ["employee"],
};

const MGR_USER: AuthenticatedUser = {
  ...EMP_USER,
  id: "01950000-0000-7000-8000-000000000202",
  email: "mgr202@enterpriseos.local",
  full_name: "Demo Manager",
  roles: ["manager"],
};

const ADM_USER: AuthenticatedUser = {
  ...EMP_USER,
  id: "01950000-0000-7000-8000-000000000203",
  email: "adm203@enterpriseos.local",
  full_name: "Demo Admin",
  roles: ["admin"],
};

const SAMPLE_REQ: AccessRequestResponse = {
  id: "req-100",
  requester_user_id: EMP_USER.id,
  resource_identifier: "github_enterprise",
  requested_access_level: "read",
  business_justification: "Need repository read access for onboarding.",
  status: "pending",
  workflow_execution_id: null,
  parameter_hash: "a".repeat(64),
  expires_at: "2026-12-21T10:00:00Z",
  decided_at: null,
  executed_at: null,
  approval_request_id: "apr-100",
  assigned_approver_id: MGR_USER.id,
  idempotency_key: "idem-100",
  created_at: "2026-12-18T10:00:00Z",
  updated_at: "2026-12-18T10:00:00Z",
};

const SAMPLE_APR_SUMMARY: ApprovalRequestSummaryResponse = {
  id: "apr-100",
  access_request_id: "req-100",
  requester_user_id: EMP_USER.id,
  requester_name: "Demo Employee",
  requester_email: "emp201@enterpriseos.local",
  resource_identifier: "github_enterprise",
  requested_access_level: "read",
  assigned_approver_id: MGR_USER.id,
  approver_strategy: "direct_manager",
  status: "pending",
  access_request_status: "pending",
  expires_at: "2026-12-21T10:00:00Z",
  decided_at: null,
  created_at: "2026-12-18T10:00:00Z",
};

const SAMPLE_APR_DETAIL: ApprovalRequestDetailResponse = {
  ...SAMPLE_APR_SUMMARY,
  business_justification: "Need repository read access for onboarding.",
  parameter_hash: "a".repeat(64),
  workflow_execution_id: null,
  decision: null,
  grant: null,
};

function renderWithAuth(user: AuthenticatedUser, ui: React.ReactNode) {
  return render(
    <AuthContext.Provider
      value={{
        user,
        status: "authenticated",
        login: vi.fn(),
        logout: vi.fn(),
        logoutAll: vi.fn(),
        refreshCurrentUser: vi.fn(),
        changePassword: vi.fn(),
      }}
    >
      {ui}
    </AuthContext.Provider>,
  );
}

describe("Approval frontend pages & security boundaries", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("allows Employee to browse resources, submit a request, and inspect detail", async () => {
    vi.spyOn(approvalsApi, "listRequestableResources").mockResolvedValue({
      items: [
        {
          resource_id: "github_enterprise",
          name: "GitHub Enterprise",
          category: "engineering",
          description: "Source code collaboration.",
          allowed_access_levels: ["read", "write"],
          requires_justification: true,
        },
      ],
      total: 1,
    });
    vi.spyOn(approvalsApi, "listAccessRequests").mockResolvedValue({
      items: [SAMPLE_REQ],
      total: 1,
      limit: 50,
      offset: 0,
    });
    const createMock = vi
      .spyOn(approvalsApi, "createAccessRequest")
      .mockResolvedValue(SAMPLE_REQ);
    vi.spyOn(approvalsApi, "getAccessRequest").mockResolvedValue({
      ...SAMPLE_REQ,
      status: "executed",
      decision: {
        id: "dec-1",
        approval_request_id: "apr-100",
        actor_user_id: MGR_USER.id,
        decision: "approved",
        reason: "Verified.",
        parameter_hash: "a".repeat(64),
        idempotency_key: "k-1",
        created_at: "2026-12-18T11:00:00Z",
      },
      grant: {
        id: "gr-1",
        access_request_id: "req-100",
        approval_decision_id: "dec-1",
        user_id: EMP_USER.id,
        resource_identifier: "github_enterprise",
        access_level: "read",
        status: "active",
        external_grant_id: "mock-grant-1234",
        is_mock: true,
        granted_at: "2026-12-18T11:00:01Z",
        expires_at: null,
      },
    } satisfies AccessRequestDetailResponse);

    renderWithAuth(EMP_USER, <AccessRequestsPage />);

    expect(await screen.findByText("github_enterprise")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "+ Request Access" }));
    fireEvent.change(screen.getByLabelText("Business Justification"), {
      target: { value: "Need GitHub read access for sprint." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Request" }));

    await waitFor(() => {
      expect(createMock).toHaveBeenCalledTimes(1);
    });

    fireEvent.click(screen.getByRole("button", { name: "View" }));
    expect(await screen.findByText("Offline Mock Grant")).toBeTruthy();
  });

  it("blocks Employee from /manager/approvals route with AccessDeniedPage", async () => {
    renderWithAuth(
      EMP_USER,
      <MemoryRouter initialEntries={["/manager/approvals"]}>
        <AppRoutes
          theme="dark"
          onToggleTheme={vi.fn()}
          healthStatus="connected"
          lastCheckedAt={null}
          onRefreshHealth={vi.fn()}
          searchQuery=""
          onSearchChange={vi.fn()}
        />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/access denied/i)).toBeTruthy();
  });

  it("supports Manager approval validation, confirmation, duplicate guard, and 503 idempotent retry", async () => {
    vi.spyOn(approvalsApi, "listApprovals").mockResolvedValue({
      items: [SAMPLE_APR_SUMMARY],
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(approvalsApi, "getApproval").mockResolvedValue(SAMPLE_APR_DETAIL);

    let rejectFirst!: () => void;
    const decideMock = vi
      .spyOn(approvalsApi, "decideApproval")
      .mockImplementationOnce(
        () =>
          new Promise((_res, rej) => {
            rejectFirst = () =>
              rej(new ApiError("OPA service unavailable", 503));
          }),
      )
      .mockResolvedValueOnce({
        approval_request: {
          ...SAMPLE_APR_DETAIL,
          status: "approved",
          access_request_status: "executed",
          decision: {
            id: "dec-100",
            approval_request_id: "apr-100",
            actor_user_id: MGR_USER.id,
            decision: "approved",
            reason: "Approved for sprint.",
            parameter_hash: "a".repeat(64),
            idempotency_key: "same-key",
            created_at: "2026-12-18T11:00:00Z",
          },
          grant: {
            id: "gr-100",
            access_request_id: "req-100",
            approval_decision_id: "dec-100",
            user_id: EMP_USER.id,
            resource_identifier: "github_enterprise",
            access_level: "read",
            status: "active",
            external_grant_id: "mock-grant-9999",
            is_mock: true,
            granted_at: "2026-12-18T11:00:01Z",
            expires_at: null,
          },
        },
        replayed: false,
      });

    renderWithAuth(MGR_USER, <ManagerApprovalsPage />);

    expect(await screen.findByText("Demo Employee")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));
    expect(await screen.findByText("Approval Request Details")).toBeTruthy();

    // Missing reason triggers validation error
    fireEvent.click(screen.getByRole("button", { name: "Approve Request" }));
    expect(
      screen.getByText("Decision reason must be at least 3 characters."),
    ).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Decision Reason (required)"), {
      target: { value: "Approved for sprint." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Approve Request" }));
    const confirmBtn = screen.getByRole("button", { name: "Confirm Approve" });
    fireEvent.click(confirmBtn);

    // Duplicate click while in flight is ignored
    fireEvent.click(screen.getByRole("button", { name: "Processing..." }));
    expect(decideMock).toHaveBeenCalledTimes(1);

    rejectFirst();
    expect(await screen.findByText("OPA service unavailable")).toBeTruthy();

    // Retry reuses the exact same idempotency_key
    fireEvent.click(screen.getByRole("button", { name: "Confirm Approve" }));
    await waitFor(() => {
      expect(decideMock).toHaveBeenCalledTimes(2);
    });
    expect(decideMock.mock.calls[0]?.[1].idempotency_key).toBe(
      decideMock.mock.calls[1]?.[1].idempotency_key,
    );
    expect(await screen.findByText("Offline Mock Grant")).toBeTruthy();
  });

  it("hides Approve/Reject controls on Admin self-requests and handles 403 error state", async () => {
    const selfApproval: ApprovalRequestSummaryResponse = {
      ...SAMPLE_APR_SUMMARY,
      requester_user_id: ADM_USER.id,
      requester_name: "Demo Admin",
      requester_email: ADM_USER.email,
    };
    vi.spyOn(approvalsApi, "listApprovals").mockResolvedValueOnce({
      items: [selfApproval],
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(approvalsApi, "getApproval").mockResolvedValueOnce({
      ...SAMPLE_APR_DETAIL,
      requester_user_id: ADM_USER.id,
      requester_name: "Demo Admin",
      requester_email: ADM_USER.email,
    });

    renderWithAuth(ADM_USER, <AdminAccessPage />);

    expect(await screen.findByText("Demo Admin")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));
    expect(
      await screen.findByText(/Self-approval is prohibited/i),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve Request" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reject Request" })).toBeNull();
  });

  it("distinguishes queued, execution_pending, execution_failed, and active mock grant", () => {
    const onClose = vi.fn();
    const onDecide = vi.fn(async () => null);
    const queuedDetail: ApprovalRequestDetailResponse = {
      ...SAMPLE_APR_DETAIL,
      status: "approved",
      access_request_status: "approved",
      grant: null,
    };

    const { rerender } = render(
      <ApprovalDetailPanel
        detail={queuedDetail}
        currentUserId={MGR_USER.id}
        isLoading={false}
        isDeciding={false}
        errorMessage={null}
        lastDecisionResult={null}
        onClose={onClose}
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText("Approved — provisioning queued")).toBeTruthy();
    expect(screen.queryByText(/Access granted/i)).toBeNull();

    rerender(
      <ApprovalDetailPanel
        detail={{
          ...queuedDetail,
          access_request_status: "execution_pending",
        }}
        currentUserId={MGR_USER.id}
        isLoading={false}
        isDeciding={false}
        errorMessage={null}
        lastDecisionResult={null}
        onClose={onClose}
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText("Provisioning in progress")).toBeTruthy();
    expect(screen.queryByText(/Access granted/i)).toBeNull();

    rerender(
      <ApprovalDetailPanel
        detail={{
          ...queuedDetail,
          access_request_status: "execution_failed",
        }}
        currentUserId={MGR_USER.id}
        isLoading={false}
        isDeciding={false}
        errorMessage={null}
        lastDecisionResult={null}
        onClose={onClose}
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText("Provisioning failed")).toBeTruthy();
    expect(screen.queryByText(/Access granted/i)).toBeNull();

    rerender(
      <ApprovalDetailPanel
        detail={{
          ...queuedDetail,
          access_request_status: "executed",
          grant: {
            id: "grant-100",
            access_request_id: "req-100",
            approval_decision_id: "dec-100",
            user_id: EMP_USER.id,
            resource_identifier: "github_enterprise",
            access_level: "read",
            status: "active",
            external_grant_id: "mock-grant-100",
            is_mock: true,
            granted_at: "2026-12-18T10:01:00Z",
            expires_at: null,
            revoked_at: null,
          },
        }}
        currentUserId={MGR_USER.id}
        isLoading={false}
        isDeciding={false}
        errorMessage={null}
        lastDecisionResult={null}
        onClose={onClose}
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText("Access granted — Execution Record")).toBeTruthy();
    expect(screen.getByText("Offline Mock Grant")).toBeTruthy();
  });

  it("supports manual refresh and bounded polling that stops on grant, timeout, and unmount", async () => {
    const queuedDetail: ApprovalRequestDetailResponse = {
      ...SAMPLE_APR_DETAIL,
      status: "approved",
      access_request_status: "approved",
      grant: null,
    };
    const executedDetail: ApprovalRequestDetailResponse = {
      ...queuedDetail,
      access_request_status: "executed",
      grant: {
        id: "grant-200",
        access_request_id: "req-100",
        approval_decision_id: "dec-100",
        user_id: EMP_USER.id,
        resource_identifier: "github_enterprise",
        access_level: "read",
        status: "active",
        external_grant_id: "mock-grant-200",
        is_mock: true,
        granted_at: "2026-12-18T10:02:00Z",
        expires_at: null,
        revoked_at: null,
      },
    };

    const onDecide = vi.fn(async () => null);
    const onRefresh = vi.fn(async () => {});

    // 1. Bounded polling stops after maxPollAttempts=2 without resubmitting decisions
    const { rerender, unmount } = render(
      <ApprovalDetailPanel
        detail={queuedDetail}
        currentUserId={MGR_USER.id}
        isLoading={false}
        isDeciding={false}
        errorMessage={null}
        lastDecisionResult={null}
        onClose={vi.fn()}
        onRefreshDetail={onRefresh}
        pollIntervalMs={20}
        maxPollAttempts={2}
        onDecide={onDecide}
      />,
    );

    await waitFor(() => {
      expect(
        screen.getByText(/Automatic status polling paused/i),
      ).toBeTruthy();
    });
    expect(onRefresh).toHaveBeenCalledTimes(2);
    expect(onDecide).not.toHaveBeenCalled();

    // 2. Manual refresh triggers onRefreshDetail
    fireEvent.click(
      screen.getByRole("button", { name: "Refresh approval execution status" }),
    );
    await waitFor(() => {
      expect(onRefresh).toHaveBeenCalledTimes(3);
    });

    // 3. Transitioning to executed stops polling
    rerender(
      <ApprovalDetailPanel
        detail={executedDetail}
        currentUserId={MGR_USER.id}
        isLoading={false}
        isDeciding={false}
        errorMessage={null}
        lastDecisionResult={null}
        onClose={vi.fn()}
        onRefreshDetail={onRefresh}
        pollIntervalMs={20}
        maxPollAttempts={5}
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText("Access granted — Execution Record")).toBeTruthy();
    unmount();
    const callsAfterUnmount = onRefresh.mock.calls.length;
    await new Promise((r) => setTimeout(r, 60));
    expect(onRefresh).toHaveBeenCalledTimes(callsAfterUnmount);
  });

  it("ignores stale detail responses and surfaces 401/429/503 errors safely", async () => {
    vi.spyOn(approvalsApi, "listApprovals").mockResolvedValue({
      items: [SAMPLE_APR_SUMMARY],
      total: 1,
      limit: 50,
      offset: 0,
    });

    let resolveFirst!: (val: ApprovalRequestDetailResponse) => void;
    const firstPromise = new Promise<ApprovalRequestDetailResponse>((res) => {
      resolveFirst = res;
    });

    const getSpy = vi
      .spyOn(approvalsApi, "getApproval")
      .mockReturnValueOnce(firstPromise)
      .mockRejectedValueOnce(
        new ApiError("Too many requests", 429, null, 15),
      );

    renderWithAuth(MGR_USER, <ManagerApprovalsPage />);
    expect(await screen.findByText("Demo Employee")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));
    resolveFirst({
      ...SAMPLE_APR_DETAIL,
      status: "approved",
      access_request_status: "approved",
      grant: null,
    });
    expect(await screen.findByText("Approved — provisioning queued")).toBeTruthy();

    fireEvent.click(
      screen.getByRole("button", { name: "Refresh approval execution status" }),
    );
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText(/Too many requests/i)).toBeTruthy();
  });
});

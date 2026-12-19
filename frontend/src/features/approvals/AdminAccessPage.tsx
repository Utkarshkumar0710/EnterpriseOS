import { useState } from "react";
import { AccessRequestsPage } from "@/features/approvals/AccessRequestsPage";
import { ManagerApprovalsPage } from "@/features/approvals/ManagerApprovalsPage";

export function AdminAccessPage() {
  const [activeTab, setActiveTab] = useState<"approvals" | "requests">(
    "approvals",
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-3">
        <div>
          <h1 className="text-xl font-semibold text-ink">Access Management</h1>
          <p className="mt-0.5 text-xs text-inkMuted">
            Organization-wide access requests, non-self approval decisions, and
            mock execution status.
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-borderSubtle bg-surface p-1">
          <button
            type="button"
            onClick={() => setActiveTab("approvals")}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === "approvals"
                ? "bg-accent text-white"
                : "text-inkMuted hover:text-ink"
            }`}
          >
            Approval Inbox
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("requests")}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === "requests"
                ? "bg-accent text-white"
                : "text-inkMuted hover:text-ink"
            }`}
          >
            All Access Requests
          </button>
        </div>
      </div>

      {activeTab === "approvals" ? (
        <ManagerApprovalsPage
          defaultStatus=""
          title="Organization Approvals"
          subtitle="Administrators may decide non-self pending requests subject to OPA authorization. Executions use OfflineMockAccessProvisioner."
        />
      ) : (
        <AccessRequestsPage
          title="Organization Access Requests"
          subtitle="Inspect all submitted enterprise access requests and mock execution outcomes."
        />
      )}
    </div>
  );
}

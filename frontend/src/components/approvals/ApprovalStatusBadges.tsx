import { StatusBadge } from "@/components/StatusBadge";
import type {
  AccessRequestStatus,
  ApprovalRequestStatus,
} from "@/types/approvals";
import type { StatusTone } from "@/types/operations";

const ACCESS_REQUEST_STATUS_META: Record<
  AccessRequestStatus,
  { label: string; tone: StatusTone }
> = {
  pending: { label: "Pending Review", tone: "warning" },
  approved: { label: "Approved", tone: "info" },
  rejected: { label: "Rejected", tone: "danger" },
  expired: { label: "Expired", tone: "neutral" },
  execution_pending: { label: "Execution Pending", tone: "info" },
  executed: { label: "Executed", tone: "success" },
  execution_failed: { label: "Execution Failed", tone: "danger" },
};

const APPROVAL_STATUS_META: Record<
  ApprovalRequestStatus,
  { label: string; tone: StatusTone }
> = {
  pending: { label: "Pending", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  expired: { label: "Expired", tone: "neutral" },
};

export function AccessRequestStatusBadge({
  status,
}: {
  status: AccessRequestStatus;
}) {
  const meta = ACCESS_REQUEST_STATUS_META[status] ?? {
    label: status,
    tone: "neutral" as StatusTone,
  };
  return <StatusBadge label={meta.label} tone={meta.tone} />;
}

export function ApprovalStatusBadge({
  status,
}: {
  status: ApprovalRequestStatus;
}) {
  const meta = APPROVAL_STATUS_META[status] ?? {
    label: status,
    tone: "neutral" as StatusTone,
  };
  return <StatusBadge label={meta.label} tone={meta.tone} />;
}

export function AccessLevelBadge({ level }: { level: string }) {
  return <StatusBadge label={level.toUpperCase()} tone="info" withDot={false} />;
}

export function MockGrantBadge({ isMock }: { isMock: boolean }) {
  return (
    <StatusBadge
      label={isMock ? "Offline Mock Grant" : "External Grant"}
      tone={isMock ? "neutral" : "success"}
      withDot={false}
    />
  );
}

import { StatusBadge } from "@/components/StatusBadge";
import type {
  DocumentAccessLevel,
  DocumentStatus,
  PolicyCategory,
} from "@/types/knowledge";
import type { StatusTone } from "@/types/operations";

const DOC_STATUS_META: Record<DocumentStatus, { label: string; tone: StatusTone }> = {
  pending: { label: "Pending", tone: "neutral" },
  processing: { label: "Processing", tone: "info" },
  ready: { label: "Ready", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  archived: { label: "Archived", tone: "warning" },
};

const ACCESS_LEVEL_META: Record<
  DocumentAccessLevel,
  { label: string; tone: StatusTone }
> = {
  public: { label: "Public", tone: "success" },
  department: { label: "Department", tone: "info" },
  role: { label: "Role", tone: "warning" },
  restricted: { label: "Restricted", tone: "danger" },
};

const POLICY_CATEGORY_META: Record<
  PolicyCategory,
  { label: string; tone: StatusTone }
> = {
  access: { label: "Access", tone: "info" },
  it: { label: "IT", tone: "info" },
  hr: { label: "HR", tone: "neutral" },
  security: { label: "Security", tone: "danger" },
  finance: { label: "Finance", tone: "warning" },
  general: { label: "General", tone: "neutral" },
};

export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const meta = DOC_STATUS_META[status];
  return <StatusBadge label={meta.label} tone={meta.tone} />;
}

export function AccessLevelBadge({ level }: { level: DocumentAccessLevel }) {
  const meta = ACCESS_LEVEL_META[level];
  return <StatusBadge label={meta.label} tone={meta.tone} withDot={false} />;
}

export function PolicyCategoryBadge({ category }: { category: PolicyCategory }) {
  const meta = POLICY_CATEGORY_META[category];
  return <StatusBadge label={meta.label} tone={meta.tone} withDot={false} />;
}

export function PolicyStatusBadge({ isActive }: { isActive: boolean }) {
  return (
    <StatusBadge
      label={isActive ? "Active" : "Inactive"}
      tone={isActive ? "success" : "neutral"}
    />
  );
}

import type { WorkflowRequestRow } from "@/types/operations";

export function filterWorkflowRequests(
  rows: WorkflowRequestRow[],
  searchQuery: string,
  statusFilter = "All",
): WorkflowRequestRow[] {
  const q = searchQuery.trim().toLowerCase();
  return rows.filter((row) => {
    const matchesStatus = statusFilter === "All" || row.status === statusFilter;
    if (!matchesStatus) {
      return false;
    }
    if (!q) {
      return true;
    }
    return (
      row.id.toLowerCase().includes(q) ||
      row.requester.toLowerCase().includes(q) ||
      row.department.toLowerCase().includes(q) ||
      row.category.toLowerCase().includes(q) ||
      row.summary.toLowerCase().includes(q) ||
      row.agent.toLowerCase().includes(q) ||
      row.status.toLowerCase().includes(q)
    );
  });
}

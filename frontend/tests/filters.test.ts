import { describe, expect, it } from "vitest";
import { ADMIN_REQUESTS } from "@/features/dashboard/mockData";
import { filterWorkflowRequests } from "@/lib/filters";

describe("Workflow request search & status filtering", () => {
  it("returns all rows when search query is empty and status is All", () => {
    expect(filterWorkflowRequests(ADMIN_REQUESTS, "", "All")).toHaveLength(
      ADMIN_REQUESTS.length,
    );
  });

  it("filters case-insensitively across ID, requester, summary, and department", () => {
    expect(filterWorkflowRequests(ADMIN_REQUESTS, "ar-0087")).toHaveLength(1);
    expect(filterWorkflowRequests(ADMIN_REQUESTS, "finance")).toHaveLength(1);
    expect(
      filterWorkflowRequests(ADMIN_REQUESTS, "nonexistent-query"),
    ).toHaveLength(0);
  });

  it("combines status filter and search query", () => {
    const res = filterWorkflowRequests(
      ADMIN_REQUESTS,
      "github",
      "Pending Approval",
    );
    expect(res).toHaveLength(1);
    expect(res[0]?.id).toBe("AR-0087");
  });
});

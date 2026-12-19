import { describe, expect, it } from "vitest";
import {
  getGroupedNavItemsForRole,
  getNavItemsForRole,
} from "@/lib/navigation";

describe("Role-based navigation", () => {
  it("groups Administrator navigation into Operations, AI & Governance, and Platform", () => {
    const groups = getGroupedNavItemsForRole("administrator").map(
      (g) => g.group,
    );
    expect(groups).toEqual(["Operations", "AI & Governance", "Platform"]);
  });
  it("returns Administrator navigation items", () => {
    const items = getNavItemsForRole("administrator");
    const labels = items.map((i) => i.label);
    expect(labels).toContain("System Overview");
    expect(labels).toContain("AI Agents");
    expect(labels).toContain("AI Assistant");
    expect(labels).toContain("Knowledge Documents");
    expect(labels).toContain("Knowledge Base");
    expect(labels).toContain("Audit Logs");
    expect(labels).not.toContain("Pending Approvals");
  });

  it("returns Manager navigation items", () => {
    const items = getNavItemsForRole("manager");
    const labels = items.map((i) => i.label);
    expect(labels).toEqual([
      "Overview",
      "Pending Approvals",
      "Team Requests",
      "Team Tickets",
      "Approval History",
      "Department Activity",
      "AI Assistant",
      "Knowledge Base",
    ]);
  });

  it("returns Employee navigation items", () => {
    const items = getNavItemsForRole("employee");
    const labels = items.map((i) => i.label);
    expect(labels).toEqual([
      "Overview",
      "AI Assistant",
      "My Tickets",
      "Access Requests",
      "Knowledge Base",
      "Notifications",
      "Profile",
    ]);
  });
});

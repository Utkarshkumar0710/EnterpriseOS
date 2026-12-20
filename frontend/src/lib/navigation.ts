import type { NavItem, PreviewRole } from "@/types/operations";

export const ROLE_LABELS: Record<PreviewRole, string> = {
  administrator: "Administrator",
  manager: "Manager",
  employee: "Employee",
};

export const ROLE_DEMO_EMAILS: Record<PreviewRole, string> = {
  administrator: "admin@enterpriseos.example",
  manager: "manager@enterpriseos.example",
  employee: "employee@enterpriseos.example",
};

export const ROLE_NAV_ITEMS: Record<PreviewRole, NavItem[]> = {
  administrator: [
    {
      id: "overview",
      label: "System Overview",
      path: "/",
      icon: "overview",
      group: "Operations",
    },
    {
      id: "service-desk",
      label: "IT Service Desk",
      path: "/admin/tickets",
      icon: "tickets",
      group: "Operations",
    },
    {
      id: "access-mgmt",
      label: "Access Management",
      path: "/admin/access",
      icon: "access",
      group: "Operations",
    },
    {
      id: "agents",
      label: "AI Agents",
      path: "/admin/agents",
      icon: "agents",
      group: "AI & Governance",
    },
    {
      id: "assistant",
      label: "AI Assistant",
      path: "/assistant",
      icon: "assistant",
      group: "AI & Governance",
    },
    {
      id: "workflows",
      label: "Workflow Monitoring",
      path: "/admin/workflows",
      icon: "workflows",
      group: "AI & Governance",
    },
    {
      id: "policies",
      label: "Policy Management",
      path: "/admin/policies",
      icon: "policies",
      group: "AI & Governance",
    },
    {
      id: "admin-knowledge",
      label: "Knowledge Documents",
      path: "/admin/knowledge",
      icon: "knowledge",
      group: "AI & Governance",
    },
    {
      id: "knowledge",
      label: "Knowledge Base",
      path: "/knowledge",
      icon: "knowledge",
      group: "AI & Governance",
    },
    {
      id: "audit",
      label: "Audit Logs",
      path: "/admin/audit",
      icon: "audit",
      group: "AI & Governance",
    },
    {
      id: "employees",
      label: "Employee Management",
      path: "/admin/employees",
      icon: "users",
      group: "Platform",
    },
    {
      id: "departments",
      label: "Departments",
      path: "/admin/departments",
      icon: "departments",
      group: "Platform",
    },
    {
      id: "analytics",
      label: "Analytics",
      path: "/admin/analytics",
      icon: "analytics",
      group: "Platform",
    },
    {
      id: "settings",
      label: "System Settings",
      path: "/admin/settings",
      icon: "settings",
      group: "Platform",
    },
  ],
  manager: [
    {
      id: "overview",
      label: "Overview",
      path: "/",
      icon: "overview",
      group: "Workspace",
    },
    {
      id: "approvals",
      label: "Pending Approvals",
      path: "/manager/approvals",
      icon: "approvals",
      group: "Approvals & Team",
    },
    {
      id: "team-requests",
      label: "Team Requests",
      path: "/manager/requests",
      icon: "access",
      group: "Approvals & Team",
    },
    {
      id: "team-tickets",
      label: "Team Tickets",
      path: "/manager/tickets",
      icon: "tickets",
      group: "Approvals & Team",
    },
    {
      id: "history",
      label: "Approval History",
      path: "/manager/history",
      icon: "audit",
      group: "Approvals & Team",
    },
    {
      id: "dept-activity",
      label: "Department Activity",
      path: "/manager/activity",
      icon: "activity",
      group: "Workspace",
    },
    {
      id: "assistant",
      label: "AI Assistant",
      path: "/assistant",
      icon: "assistant",
      group: "Workspace",
    },
    {
      id: "knowledge",
      label: "Knowledge Base",
      path: "/knowledge",
      icon: "knowledge",
      group: "Workspace",
    },
  ],
  employee: [
    {
      id: "overview",
      label: "Overview",
      path: "/",
      icon: "overview",
      group: "Workspace",
    },
    {
      id: "assistant",
      label: "AI Assistant",
      path: "/assistant",
      icon: "assistant",
      group: "Workspace",
    },
    {
      id: "my-tickets",
      label: "My Tickets",
      path: "/tickets",
      icon: "tickets",
      group: "Requests & Knowledge",
    },
    {
      id: "access-requests",
      label: "Access Requests",
      path: "/access-requests",
      icon: "access",
      group: "Requests & Knowledge",
    },
    {
      id: "knowledge",
      label: "Knowledge Base",
      path: "/knowledge",
      icon: "knowledge",
      group: "Requests & Knowledge",
    },
    {
      id: "notifications",
      label: "Notifications",
      path: "/notifications",
      icon: "notifications",
      group: "Account",
    },
    {
      id: "profile",
      label: "Profile",
      path: "/profile",
      icon: "profile",
      group: "Account",
    },
  ],
};

export function getNavItemsForRole(role: PreviewRole): NavItem[] {
  return ROLE_NAV_ITEMS[role];
}

export function getGroupedNavItemsForRole(
  role: PreviewRole,
): Array<{ group: string; items: NavItem[] }> {
  const groups = new Map<string, NavItem[]>();
  for (const item of ROLE_NAV_ITEMS[role]) {
    const list = groups.get(item.group) ?? [];
    list.push(item);
    groups.set(item.group, list);
  }
  return Array.from(groups.entries()).map(([group, items]) => ({
    group,
    items,
  }));
}

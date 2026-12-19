import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PolicyDecisionChart, WorkflowVolumeChart } from "@/components/Charts";
import { GovernancePipeline } from "@/components/GovernancePipeline";
import {
  ADMIN_GOVERNANCE_PIPELINE,
  ADMIN_OPA_SEGMENTS,
  ADMIN_WORKFLOW_VOLUME_7D,
} from "@/features/dashboard/mockData";

describe("Charts and Governance visualization components", () => {
  it("renders 7-day workflow volume chart with accessible day labels", () => {
    const html = renderToStaticMarkup(
      createElement(WorkflowVolumeChart, {
        title: "Workflow Volume",
        subtitle: "Synthetic",
        data: ADMIN_WORKFLOW_VOLUME_7D,
      }),
    );
    expect(html).toContain("7-day workflow volume bar chart");
    expect(html).toContain("Mon");
    expect(html).toContain("Sun");
  });

  it("renders OPA policy decision distribution with total evals", () => {
    const html = renderToStaticMarkup(
      createElement(PolicyDecisionChart, {
        title: "OPA Policy Decision Overview",
        segments: ADMIN_OPA_SEGMENTS,
      }),
    );
    expect(html).toContain("148 evals");
    expect(html).toContain("Allowed (Direct Tool)");
    expect(html).toContain("Policy Denied (Fail-Closed)");
  });

  it("renders governance pipeline stages with ordered steps", () => {
    const html = renderToStaticMarkup(
      createElement(GovernancePipeline, {
        title: "Governance Pipeline",
        subtitle: "Preview",
        stages: ADMIN_GOVERNANCE_PIPELINE,
      }),
    );
    expect(html).toContain("Orchestrator");
    expect(html).toContain("OPA Policy Engine");
    expect(html).toContain("Human Approval");
  });
});

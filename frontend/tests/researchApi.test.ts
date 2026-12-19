import { afterEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "@/lib/apiClient";
import {
  getResearchSuiteDetail,
  listResearchSuiteRuns,
  listResearchSuites,
} from "@/lib/researchApi";

describe("researchApi", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls listResearchSuites, getResearchSuiteDetail, and listResearchSuiteRuns with query params", async () => {
    const spy = vi
      .spyOn(apiClient, "apiRequest")
      .mockResolvedValue({ items: [], total: 0, warnings: [] });

    await listResearchSuites();
    expect(spy).toHaveBeenCalledWith("/research/suites");

    await getResearchSuiteDetail("suite-0123456789abcdef");
    expect(spy).toHaveBeenCalledWith("/research/suites/suite-0123456789abcdef");

    await listResearchSuiteRuns("suite-0123456789abcdef", {
      condition: "enterpriseos_governed_multi_agent",
      scenario_id: "prompt_injection",
      execution_status: "blocked",
      limit: 20,
      offset: 40,
    });
    expect(spy).toHaveBeenCalledWith(
      "/research/suites/suite-0123456789abcdef/runs?condition=enterpriseos_governed_multi_agent&scenario_id=prompt_injection&execution_status=blocked&limit=20&offset=40",
    );
  });
});

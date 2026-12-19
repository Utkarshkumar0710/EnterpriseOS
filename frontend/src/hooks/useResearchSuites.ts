import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { ApiError } from "@/lib/apiClient";
import {
  getResearchSuiteDetail,
  listResearchSuiteRuns,
  listResearchSuites,
} from "@/lib/researchApi";
import type {
  ResearchConditionId,
  ResearchRunResult,
  ResearchSuiteDetailResponse,
  ResearchSuiteSummaryItem,
} from "@/types/research";

export function useResearchSuites() {
  const { user } = useAuth();
  const userId = user?.id ?? null;

  const [suites, setSuites] = useState<ResearchSuiteSummaryItem[]>([]);
  const [suiteWarnings, setSuiteWarnings] = useState<string[]>([]);
  const [selectedSuiteId, setSelectedSuiteId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ResearchSuiteDetailResponse | null>(null);

  const [runs, setRuns] = useState<ResearchRunResult[]>([]);
  const [runsTotal, setRunsTotal] = useState(0);
  const [runsWarnings, setRunsWarnings] = useState<string[]>([]);
  const [conditionFilter, setConditionFilter] = useState<ResearchConditionId | "">("");
  const [scenarioFilter, setScenarioFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 20;

  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingRuns, setIsLoadingRuns] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadSuites = useCallback(async () => {
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const resp = await listResearchSuites();
      setSuites(resp.items);
      setSuiteWarnings(resp.warnings);
      if (resp.items.length > 0) {
        setSelectedSuiteId((prev) =>
          prev && resp.items.some((s) => s.suite_id === prev)
            ? prev
            : resp.items[0].suite_id,
        );
      } else {
        setSelectedSuiteId(null);
        setDetail(null);
        setRuns([]);
        setRunsTotal(0);
      }
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Failed to load research suites.",
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (userId) {
      void Promise.resolve().then(() => loadSuites());
    }
  }, [userId, loadSuites]);

  useEffect(() => {
    if (!selectedSuiteId) {
      return;
    }
    let active = true;
    getResearchSuiteDetail(selectedSuiteId)
      .then((res) => {
        if (active) setDetail(res);
      })
      .catch((err) => {
        if (active) {
          setErrorMessage(
            err instanceof ApiError ? err.message : "Failed to load suite detail.",
          );
        }
      });
    return () => {
      active = false;
    };
  }, [selectedSuiteId]);

  useEffect(() => {
    if (!selectedSuiteId) {
      return;
    }
    let active = true;
    Promise.resolve()
      .then(() => {
        if (active) setIsLoadingRuns(true);
        return listResearchSuiteRuns(selectedSuiteId, {
          condition: conditionFilter || undefined,
          scenario_id: scenarioFilter || undefined,
          execution_status: statusFilter || undefined,
          limit,
          offset,
        });
      })
      .then((res) => {
        if (active) {
          setRuns(res.items);
          setRunsTotal(res.total);
          setRunsWarnings(res.warnings);
        }
      })
      .catch((err) => {
        if (active) {
          setErrorMessage(
            err instanceof ApiError ? err.message : "Failed to load task runs.",
          );
        }
      })
      .finally(() => {
        if (active) setIsLoadingRuns(false);
      });
    return () => {
      active = false;
    };
  }, [selectedSuiteId, conditionFilter, scenarioFilter, statusFilter, offset]);

  const effectiveSuites = userId ? suites : [];
  const effectiveDetail = userId && selectedSuiteId ? detail : null;
  const effectiveRuns = userId && selectedSuiteId ? runs : [];
  const effectiveRunsTotal = userId && selectedSuiteId ? runsTotal : 0;

  return {
    suites: effectiveSuites,
    suiteWarnings,
    selectedSuiteId,
    setSelectedSuiteId: (id: string) => {
      setOffset(0);
      setSelectedSuiteId(id);
    },
    detail: effectiveDetail,
    runs: effectiveRuns,
    runsTotal: effectiveRunsTotal,
    runsWarnings,
    conditionFilter,
    setConditionFilter: (c: ResearchConditionId | "") => {
      setOffset(0);
      setConditionFilter(c);
    },
    scenarioFilter,
    setScenarioFilter: (s: string) => {
      setOffset(0);
      setScenarioFilter(s);
    },
    statusFilter,
    setStatusFilter: (s: string) => {
      setOffset(0);
      setStatusFilter(s);
    },
    offset,
    limit,
    setOffset,
    isLoading,
    isLoadingRuns,
    errorMessage,
    refresh: loadSuites,
  };
}

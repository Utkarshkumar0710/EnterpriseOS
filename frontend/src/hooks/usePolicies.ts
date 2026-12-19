import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  createPolicy as apiCreatePolicy,
  listPolicies as apiListPolicies,
  updatePolicy as apiUpdatePolicy,
} from "@/lib/knowledgeApi";
import type {
  ListPoliciesParams,
  PolicyCreateRequest,
  PolicyResponse,
  PolicyUpdateRequest,
} from "@/types/knowledge";

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    return err.message;
  }
  if (err instanceof Error && err.message.trim().length > 0) {
    return err.message;
  }
  return fallback;
}

export function usePolicies(initialParams?: ListPoliciesParams) {
  const [items, setItems] = useState<PolicyResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [params, setParams] = useState<ListPoliciesParams>({
    active_only: true,
    limit: 20,
    offset: 0,
    ...initialParams,
  });
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isMutating, setIsMutating] = useState(false);
  const guardRef = useRef(false);

  const loadPolicies = useCallback(
    async (override?: ListPoliciesParams) => {
      const effective = override ?? params;
      setIsLoading(true);
      setError(null);
      try {
        const res = await apiListPolicies(effective);
        setItems(res.items);
        setTotal(res.total);
      } catch (err) {
        setError(extractErrorMessage(err, "Unable to load company policies."));
      } finally {
        setIsLoading(false);
      }
    },
    [params],
  );

  useEffect(() => {
    let active = true;
    apiListPolicies(params)
      .then((res) => {
        if (!active) {
          return;
        }
        setItems(res.items);
        setTotal(res.total);
        setError(null);
      })
      .catch((err) => {
        if (!active) {
          return;
        }
        setError(extractErrorMessage(err, "Unable to load company policies."));
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [params]);

  const updateParams = useCallback((next: Partial<ListPoliciesParams>) => {
    setParams((prev) => ({
      ...prev,
      ...next,
      offset: next.offset !== undefined ? next.offset : 0,
    }));
  }, []);

  const createPolicy = useCallback(
    async (payload: PolicyCreateRequest): Promise<PolicyResponse> => {
      if (guardRef.current) {
        throw new Error("Another policy save is already in progress.");
      }
      guardRef.current = true;
      setIsMutating(true);
      try {
        const created = await apiCreatePolicy(payload);
        await loadPolicies();
        return created;
      } finally {
        guardRef.current = false;
        setIsMutating(false);
      }
    },
    [loadPolicies],
  );

  const updatePolicy = useCallback(
    async (
      policyId: string,
      payload: PolicyUpdateRequest,
    ): Promise<PolicyResponse> => {
      if (guardRef.current) {
        throw new Error("Another policy save is already in progress.");
      }
      guardRef.current = true;
      setIsMutating(true);
      try {
        const updated = await apiUpdatePolicy(policyId, payload);
        await loadPolicies();
        return updated;
      } finally {
        guardRef.current = false;
        setIsMutating(false);
      }
    },
    [loadPolicies],
  );

  return {
    items,
    total,
    params,
    isLoading,
    error,
    isMutating,
    updateParams,
    reload: loadPolicies,
    createPolicy,
    updatePolicy,
  };
}

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  addTicketComment,
  assignTicket,
  createTicket,
  getTicket,
  getTicketEvents,
  listTickets,
  updateTicketPriority,
  updateTicketStatus,
  type TicketApiOptions,
} from "@/lib/ticketsApi";
import type {
  TicketAssignRequest,
  TicketCommentCreateRequest,
  TicketCommentResponse,
  TicketCreateRequest,
  TicketDetailResponse,
  TicketEventResponse,
  TicketListParams,
  TicketPriorityUpdateRequest,
  TicketStatusUpdateRequest,
  TicketSummaryResponse,
} from "@/types/tickets";

export interface UseTicketsOptions {
  initialParams?: TicketListParams;
  autoFetch?: boolean;
  apiOptions?: Omit<TicketApiOptions, "signal">;
}

function toErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error && error.message.trim().length > 0) {
    return error.message;
  }
  return fallback;
}

export function useTickets(options: UseTicketsOptions = {}) {
  const { initialParams, autoFetch = true, apiOptions } = options;

  const [params, setParams] = useState<TicketListParams>(() => ({
    limit: 20,
    offset: 0,
    ...initialParams,
  }));
  const [items, setItems] = useState<TicketSummaryResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [listLoading, setListLoading] = useState(autoFetch);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedTicket, setSelectedTicket] =
    useState<TicketDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [events, setEvents] = useState<TicketEventResponse[]>([]);
  const [mutating, setMutating] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);

  const [refreshTick, setRefreshTick] = useState(0);
  const listAbortRef = useRef<AbortController | null>(null);
  const detailAbortRef = useRef<AbortController | null>(null);

  const refreshList = useCallback(() => {
    setListLoading(true);
    setListError(null);
    setRefreshTick((t) => t + 1);
  }, []);

  useEffect(() => {
    if (!autoFetch && refreshTick === 0) {
      return;
    }

    listAbortRef.current?.abort();
    const controller = new AbortController();
    listAbortRef.current = controller;

    listTickets(params, {
      ...apiOptions,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        setItems(res.items);
        setTotal(res.total);
        setListError(null);
        setListLoading(false);
      })
      .catch((err: unknown) => {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        setListError(toErrorMessage(err, "Unable to load tickets."));
        setListLoading(false);
      });

    return () => {
      controller.abort();
    };
  }, [autoFetch, params, refreshTick, apiOptions]);

  const loadTicketDetail = useCallback(
    async (ticketId: string): Promise<TicketDetailResponse | null> => {
      detailAbortRef.current?.abort();
      const controller = new AbortController();
      detailAbortRef.current = controller;

      setDetailLoading(true);
      setDetailError(null);

      try {
        const detail = await getTicket(ticketId, {
          ...apiOptions,
          signal: controller.signal,
        });
        if (controller.signal.aborted) {
          return null;
        }
        setSelectedTicket(detail);
        setEvents(detail.events);
        setDetailLoading(false);
        return detail;
      } catch (err: unknown) {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return null;
        }
        setDetailError(toErrorMessage(err, "Unable to load ticket details."));
        setDetailLoading(false);
        return null;
      }
    },
    [apiOptions],
  );

  const loadTicketEvents = useCallback(
    async (ticketId: string): Promise<TicketEventResponse[]> => {
      const loaded = await getTicketEvents(ticketId, apiOptions);
      setEvents(loaded);
      return loaded;
    },
    [apiOptions],
  );

  const runMutation = useCallback(
    async <T,>(fn: () => Promise<T>, fallbackError: string): Promise<T> => {
      setMutating(true);
      setMutationError(null);
      try {
        return await fn();
      } catch (err: unknown) {
        setMutationError(toErrorMessage(err, fallbackError));
        throw err;
      } finally {
        setMutating(false);
      }
    },
    [],
  );

  const submitCreateTicket = useCallback(
    async (payload: TicketCreateRequest): Promise<TicketDetailResponse> => {
      return runMutation(async () => {
        const created = await createTicket(payload, apiOptions);
        setSelectedTicket(created);
        setEvents(created.events);
        refreshList();
        return created;
      }, "Unable to create ticket.");
    },
    [apiOptions, refreshList, runMutation],
  );

  const submitAssignTicket = useCallback(
    async (
      ticketId: string,
      payload: TicketAssignRequest,
    ): Promise<TicketDetailResponse> => {
      return runMutation(async () => {
        const updated = await assignTicket(ticketId, payload, apiOptions);
        setSelectedTicket(updated);
        setEvents(updated.events);
        refreshList();
        return updated;
      }, "Unable to assign ticket.");
    },
    [apiOptions, refreshList, runMutation],
  );

  const submitPriorityUpdate = useCallback(
    async (
      ticketId: string,
      payload: TicketPriorityUpdateRequest,
    ): Promise<TicketDetailResponse> => {
      return runMutation(async () => {
        const updated = await updateTicketPriority(
          ticketId,
          payload,
          apiOptions,
        );
        setSelectedTicket(updated);
        setEvents(updated.events);
        refreshList();
        return updated;
      }, "Unable to update ticket priority.");
    },
    [apiOptions, refreshList, runMutation],
  );

  const submitStatusUpdate = useCallback(
    async (
      ticketId: string,
      payload: TicketStatusUpdateRequest,
    ): Promise<TicketDetailResponse> => {
      return runMutation(async () => {
        const updated = await updateTicketStatus(ticketId, payload, apiOptions);
        setSelectedTicket(updated);
        setEvents(updated.events);
        refreshList();
        return updated;
      }, "Unable to update ticket status.");
    },
    [apiOptions, refreshList, runMutation],
  );

  const submitComment = useCallback(
    async (
      ticketId: string,
      payload: TicketCommentCreateRequest,
    ): Promise<TicketCommentResponse> => {
      return runMutation(async () => {
        const comment = await addTicketComment(ticketId, payload, apiOptions);
        const refreshed = await getTicket(ticketId, apiOptions);
        setSelectedTicket(refreshed);
        setEvents(refreshed.events);
        return comment;
      }, "Unable to add comment.");
    },
    [apiOptions, runMutation],
  );

  return {
    params,
    setParams,
    items,
    total,
    listLoading,
    listError,
    refreshList,
    selectedTicket,
    setSelectedTicket,
    detailLoading,
    detailError,
    loadTicketDetail,
    events,
    loadTicketEvents,
    mutating,
    mutationError,
    createTicket: submitCreateTicket,
    assignTicket: submitAssignTicket,
    updatePriority: submitPriorityUpdate,
    updateStatus: submitStatusUpdate,
    addComment: submitComment,
  };
}

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  archiveDocument as apiArchiveDocument,
  getDocument as apiGetDocument,
  listDocuments as apiListDocuments,
  queryKnowledge as apiQueryKnowledge,
  updateDocumentPermissions as apiUpdateDocumentPermissions,
  uploadDocument as apiUploadDocument,
} from "@/lib/knowledgeApi";
import type {
  DocumentDetailResponse,
  DocumentPermissionsUpdateRequest,
  DocumentSummaryResponse,
  KnowledgeQueryRequest,
  ListDocumentsParams,
  RAGQueryResponse,
  UploadDocumentInput,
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

export function useKnowledgeDocuments(initialParams?: ListDocumentsParams) {
  const [items, setItems] = useState<DocumentSummaryResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [params, setParams] = useState<ListDocumentsParams>({
    limit: 20,
    offset: 0,
    ...initialParams,
  });
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isMutating, setIsMutating] = useState(false);
  const mutationGuardRef = useRef(false);

  const loadDocuments = useCallback(
    async (override?: ListDocumentsParams) => {
      const effective = override ?? params;
      setIsLoading(true);
      setError(null);
      try {
        const res = await apiListDocuments(effective);
        setItems(res.items);
        setTotal(res.total);
      } catch (err) {
        setError(extractErrorMessage(err, "Unable to load knowledge documents."));
      } finally {
        setIsLoading(false);
      }
    },
    [params],
  );

  useEffect(() => {
    let active = true;
    apiListDocuments(params)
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
        setError(
          extractErrorMessage(err, "Unable to load knowledge documents."),
        );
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

  const updateParams = useCallback((next: Partial<ListDocumentsParams>) => {
    setParams((prev) => ({
      ...prev,
      ...next,
      offset: next.offset !== undefined ? next.offset : 0,
    }));
  }, []);

  const uploadDocument = useCallback(
    async (input: UploadDocumentInput): Promise<DocumentDetailResponse> => {
      if (mutationGuardRef.current) {
        throw new Error("Another document operation is already in progress.");
      }
      mutationGuardRef.current = true;
      setIsMutating(true);
      try {
        const created = await apiUploadDocument(input);
        await loadDocuments();
        return created;
      } finally {
        mutationGuardRef.current = false;
        setIsMutating(false);
      }
    },
    [loadDocuments],
  );

  const updatePermissions = useCallback(
    async (
      documentId: string,
      payload: DocumentPermissionsUpdateRequest,
    ): Promise<DocumentDetailResponse> => {
      if (mutationGuardRef.current) {
        throw new Error("Another document operation is already in progress.");
      }
      mutationGuardRef.current = true;
      setIsMutating(true);
      try {
        const updated = await apiUpdateDocumentPermissions(documentId, payload);
        await loadDocuments();
        return updated;
      } finally {
        mutationGuardRef.current = false;
        setIsMutating(false);
      }
    },
    [loadDocuments],
  );

  const archiveDocument = useCallback(
    async (documentId: string): Promise<DocumentDetailResponse> => {
      if (mutationGuardRef.current) {
        throw new Error("Another document operation is already in progress.");
      }
      mutationGuardRef.current = true;
      setIsMutating(true);
      try {
        const archived = await apiArchiveDocument(documentId);
        await loadDocuments();
        return archived;
      } finally {
        mutationGuardRef.current = false;
        setIsMutating(false);
      }
    },
    [loadDocuments],
  );

  const fetchDocumentDetail = useCallback(
    async (documentId: string): Promise<DocumentDetailResponse> => {
      return apiGetDocument(documentId);
    },
    [],
  );

  return {
    items,
    total,
    params,
    isLoading,
    error,
    isMutating,
    updateParams,
    reload: loadDocuments,
    uploadDocument,
    updatePermissions,
    archiveDocument,
    fetchDocumentDetail,
  };
}

export function useKnowledgeQuery() {
  const [result, setResult] = useState<RAGQueryResponse | null>(null);
  const [isQuerying, setIsQuerying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const activeRef = useRef(false);

  const ask = useCallback(
    async (payload: KnowledgeQueryRequest): Promise<RAGQueryResponse | null> => {
      if (activeRef.current) {
        return null;
      }
      activeRef.current = true;
      setIsQuerying(true);
      setError(null);
      try {
        const res = await apiQueryKnowledge(payload);
        setResult(res);
        return res;
      } catch (err) {
        setError(extractErrorMessage(err, "Unable to query the Knowledge Base."));
        return null;
      } finally {
        activeRef.current = false;
        setIsQuerying(false);
      }
    },
    [],
  );

  const clear = useCallback(() => {
    setResult(null);
    setError(null);
  }, []);

  return {
    result,
    isQuerying,
    error,
    ask,
    clear,
  };
}

import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { listDocuments, listMessages, listNotes, listProjects, listSessions } from "./api";
import { lastProjectStorageKey, queryKeys } from "./query";

export function useProjects() {
  return useQuery({ queryKey: queryKeys.projects, queryFn: listProjects });
}

export function useDocuments(projectId: string) {
  return useQuery({
    queryKey: queryKeys.documents(projectId),
    queryFn: () => listDocuments(projectId),
    enabled: Boolean(projectId),
    refetchInterval: (query) => {
      const items = query.state.data;
      return items?.some((item) => item.active_job || ["uploaded", "processing"].includes(item.processing_status))
        ? 2200
        : false;
    },
  });
}

export function useSessions(projectId: string) {
  return useQuery({
    queryKey: queryKeys.sessions(projectId),
    queryFn: () => listSessions(projectId),
    enabled: Boolean(projectId),
  });
}

export function useMessages(projectId: string, sessionId: string) {
  return useQuery({
    queryKey: queryKeys.messages(projectId, sessionId),
    queryFn: () => listMessages(projectId, sessionId),
    enabled: Boolean(projectId && sessionId),
  });
}

export function useNotes(projectId: string, search = "") {
  return useQuery({
    queryKey: queryKeys.notes(projectId, search),
    queryFn: () => listNotes(projectId, search),
    enabled: Boolean(projectId),
  });
}

export function usePersistLastProject(projectId: string) {
  useEffect(() => {
    if (projectId) localStorage.setItem(lastProjectStorageKey, projectId);
  }, [projectId]);
}

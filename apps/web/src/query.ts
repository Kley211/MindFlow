export const queryKeys = {
  projects: ["projects"] as const,
  documents: (projectId: string) => ["projects", projectId, "documents"] as const,
  sessions: (projectId: string) => ["projects", projectId, "sessions"] as const,
  messages: (projectId: string, sessionId: string) =>
    ["projects", projectId, "sessions", sessionId, "messages"] as const,
  notes: (projectId: string, search = "") =>
    ["projects", projectId, "notes", search] as const,
};

export const lastProjectStorageKey = "mindflow.last-project-id.v1.1";

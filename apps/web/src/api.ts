export const apiBase = import.meta.env.VITE_API_BASE_URL || "";

export type CurrentUser = { id: string; email: string; is_admin: boolean; is_active: boolean };
export type Invitation = { id: string; email: string; token: string; expires_at: string };

export type Project = {
  id: string;
  name: string;
  description: string | null;
  status: "active" | "deleting";
  created_at: string;
  updated_at: string;
};

export type Job = {
  id: string;
  status: "Pending" | "Processing" | "Completed" | "Failed";
  current_stage: string;
  progress: {
    total_units: number;
    processed_units: number;
    succeeded_units: number;
    failed_units: number;
    failed_pages: number[];
  };
  error: { code: string; message: string; retryable: boolean } | null;
};

export type Document = {
  id: string;
  project_id: string;
  original_filename: string;
  mime_type: string;
  document_type: "pdf" | "markdown" | "text";
  file_size_bytes: number;
  page_count: number | null;
  processing_status: "uploaded" | "processing" | "completed" | "partial" | "failed";
  created_at: string;
  updated_at: string;
  active_job: Job | null;
};

export type Citation = {
  source_token: string;
  document_id: string;
  chunk_id?: string;
  document_filename: string;
  page_number: number | null;
  char_start?: number;
  char_end?: number;
};

export type Session = {
  id: string;
  project_id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type Message = {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  answer_mode: "knowledge_base" | "general_knowledge" | null;
  retrieval_status: string | null;
  citations: Citation[];
  created_at: string;
};

export type Note = {
  id: string;
  project_id: string;
  source_message_id: string | null;
  question: string;
  answer: string;
  addition: string | null;
  answer_mode: "knowledge_base" | "general_knowledge";
  citations: Citation[];
  created_at: string;
  updated_at: string;
};

export type AgentStep = {
  id: string;
  tool: string;
  purpose: string;
  requires_evidence: boolean;
  depends_on: string[];
};

export type AgentStepResult = {
  step_id: string;
  status: "pending" | "running" | "succeeded" | "failed" | "skipped";
  output: unknown;
  error: string | null;
};

export type AgentRun = {
  status: "planned" | "completed" | "failed";
  plan: {
    goal: string;
    intent: string;
    max_steps: number;
    requires_user_confirmation: boolean;
    steps: AgentStep[];
  };
  results: AgentStepResult[];
};

type ApiErrorPayload = { error?: { message?: string; code?: string } };

export class ApiError extends Error {
  constructor(public code: string, message: string, public status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || "GET").toUpperCase();
  const headers = new Headers(init?.headers);
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = document.cookie.split("; ").find((item) => item.startsWith("mindflow_csrf="))?.split("=").slice(1).join("=");
    if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
  }
  const response = await fetch(`${apiBase}${path}`, { ...init, headers, credentials: "include" });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as ApiErrorPayload | null;
    const error = new ApiError(
      payload?.error?.code || "REQUEST_FAILED",
      payload?.error?.message || `请求失败 (${response.status})`,
      response.status,
    );
    if (response.status === 401 && !path.endsWith("/login")) window.dispatchEvent(new CustomEvent("mindflow:session-expired"));
    throw error;
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function getCurrentUser(): Promise<CurrentUser> { return request("/api/v1/auth/me"); }
export async function login(email: string, password: string): Promise<CurrentUser> { return (await request<{ user: CurrentUser }>("/api/v1/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) })).user; }
export async function register(invitationToken: string, email: string, password: string): Promise<CurrentUser> { return (await request<{ user: CurrentUser }>("/api/v1/auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ invitation_token: invitationToken, email, password }) })).user; }
export async function logout(): Promise<void> { await request("/api/v1/auth/logout", { method: "POST" }); }
export async function listUsers(): Promise<CurrentUser[]> { return (await request<{ items: CurrentUser[] }>("/api/v1/admin/users")).items; }
export async function createInvitation(email: string): Promise<Invitation> { return request("/api/v1/admin/invitations", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email }) }); }
export async function setUserActive(userId: string, isActive: boolean): Promise<CurrentUser> { return request(`/api/v1/admin/users/${userId}/status`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ is_active: isActive }) }); }

const projectPath = (projectId: string) => `/api/v1/projects/${projectId}`;

export async function checkApi(): Promise<boolean> {
  try {
    const response = await fetch(`${apiBase}/health`, { credentials: "include" });
    return response.ok;
  } catch {
    return false;
  }
}

export async function listProjects(): Promise<Project[]> {
  return (await request<{ items: Project[] }>("/api/v1/projects")).items;
}

export async function createProject(name: string, description?: string): Promise<Project> {
  return request("/api/v1/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, description: description || null }),
  });
}

export async function updateProject(projectId: string, name: string, description?: string): Promise<Project> {
  return request(`/api/v1/projects/${projectId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, description: description || null }),
  });
}

export async function deleteProject(projectId: string): Promise<void> {
  await request(`/api/v1/projects/${projectId}`, { method: "DELETE" });
}

export async function listDocuments(projectId: string): Promise<Document[]> {
  return (await request<{ items: Document[] }>(`${projectPath(projectId)}/documents`)).items;
}

export async function uploadDocument(projectId: string, file: File): Promise<void> {
  const body = new FormData();
  body.append("file", file);
  await request(`${projectPath(projectId)}/documents`, { method: "POST", body });
}

export async function deleteDocument(projectId: string, documentId: string): Promise<void> {
  await request(`${projectPath(projectId)}/documents/${documentId}`, { method: "DELETE" });
}

export async function rebuildDocument(projectId: string, documentId: string): Promise<void> {
  await request(`${projectPath(projectId)}/documents/${documentId}/rebuild`, { method: "POST" });
}

export function documentContentUrl(projectId: string, documentId: string, page?: number | null): string {
  const suffix = page ? `#page=${page}` : "";
  return `${apiBase}${projectPath(projectId)}/documents/${documentId}/content${suffix}`;
}

export async function listSessions(projectId: string): Promise<Session[]> {
  return (await request<{ items: Session[] }>(`${projectPath(projectId)}/chat/sessions`)).items;
}

export async function createSession(projectId: string, title?: string): Promise<Session> {
  return request(`${projectPath(projectId)}/chat/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: title || undefined }),
  });
}

export async function listMessages(projectId: string, sessionId: string): Promise<Message[]> {
  return (await request<{ items: Message[] }>(`${projectPath(projectId)}/chat/sessions/${sessionId}/messages`)).items;
}

export async function sendMessage(
  projectId: string,
  sessionId: string,
  question: string,
  documentIds?: string[],
  answerMode: "knowledge_base" | "general_knowledge" = "knowledge_base",
): Promise<{ message_id: string; session_id: string; content: string; retrieval_status: string; citations: Citation[] }> {
  return request(`${projectPath(projectId)}/chat/sessions/${sessionId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question,
      answer_mode: answerMode,
      document_ids: documentIds?.length ? documentIds : undefined,
    }),
  });
}

export async function runAgent(
  projectId: string,
  goal: string,
  sessionId?: string,
  documentIds?: string[],
): Promise<AgentRun> {
  return request(`${projectPath(projectId)}/agent/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      goal,
      session_id: sessionId || undefined,
      document_ids: documentIds?.length ? documentIds : undefined,
    }),
  });
}

export async function listNotes(projectId: string, query = ""): Promise<Note[]> {
  const search = query ? `?q=${encodeURIComponent(query)}` : "";
  return (await request<{ items: Note[] }>(`${projectPath(projectId)}/chat/notes${search}`)).items;
}

export async function saveNote(projectId: string, messageId: string): Promise<Note> {
  return request(`${projectPath(projectId)}/chat/notes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_message_id: messageId }),
  });
}

export async function updateNote(projectId: string, noteId: string, addition: string): Promise<Note> {
  return request(`${projectPath(projectId)}/chat/notes/${noteId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ addition }),
  });
}

export async function deleteNote(projectId: string, noteId: string): Promise<void> {
  await request(`${projectPath(projectId)}/chat/notes/${noteId}`, { method: "DELETE" });
}

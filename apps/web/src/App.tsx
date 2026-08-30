import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Check, FolderPlus, X } from "lucide-react";
import {
  createProject, createSession, deleteDocument, deleteNote, deleteProject,
  documentContentUrl, rebuildDocument, saveNote, sendMessage, updateNote,
  updateProject, uploadDocument, type Citation, type Document, type Message, type Note,
} from "./api";
import { useDocuments, useMessages, useNotes, usePersistLastProject, useProjects, useSessions } from "./hooks";
import { lastProjectStorageKey, queryKeys } from "./query";
import { ChatPage, CitationDrawer } from "./features/chat/ChatPage";
import { LibraryPage } from "./features/library/LibraryPage";
import { NotesPage } from "./features/notes/NotesPage";
import { MobileHeader, ProjectSidebar, type WorkspaceView } from "./features/projects/ProjectSidebar";

export default function App() {
  const queryClient = useQueryClient();
  const projectsQuery = useProjects();
  const [projectId, setProjectId] = useState("");
  const [view, setView] = useState<WorkspaceView>("library");
  const [sessionId, setSessionId] = useState("");
  const [question, setQuestion] = useState("");
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
  const [citation, setCitation] = useState<Citation | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [dialog, setDialog] = useState<"create" | "rename" | null>(null);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const projects = projectsQuery.data || [];
  const project = projects.find((item) => item.id === projectId);
  const documentsQuery = useDocuments(projectId);
  const sessionsQuery = useSessions(projectId);
  const messagesQuery = useMessages(projectId, sessionId);
  const notesQuery = useNotes(projectId, search);
  usePersistLastProject(projectId);

  useEffect(() => {
    if (!projectsQuery.data) return;
    const stored = localStorage.getItem(lastProjectStorageKey);
    const next = projectsQuery.data.find((item) => item.id === projectId)?.id || projectsQuery.data.find((item) => item.id === stored)?.id || projectsQuery.data[0]?.id || "";
    if (next !== projectId) setProjectId(next);
    if (stored && !projectsQuery.data.some((item) => item.id === stored)) localStorage.removeItem(lastProjectStorageKey);
  }, [projectId, projectsQuery.data]);

  useEffect(() => {
    const sessions = sessionsQuery.data || [];
    if (!sessions.some((item) => item.id === sessionId)) setSessionId(sessions[0]?.id || "");
  }, [sessionId, sessionsQuery.data]);
  useEffect(() => { setSelectedIds(new Set()); setCitation(null); setSearch(""); }, [projectId]);
  useEffect(() => { if (!toast) return; const timer = setTimeout(() => setToast(""), 2400); return () => clearTimeout(timer); }, [toast]);

  function showError(cause: unknown) { setError(cause instanceof Error ? cause.message : "操作失败"); }
  const projectMutation = useMutation({ mutationFn: ({ mode, name }: { mode: "create" | "rename"; name: string }) => mode === "create" ? createProject(name) : updateProject(projectId, name, project?.description || undefined), onSuccess: async (saved, values) => { await queryClient.invalidateQueries({ queryKey: queryKeys.projects }); setProjectId(saved.id); setDialog(null); setToast(values.mode === "create" ? "项目已创建" : "项目已重命名"); }, onError: showError });
  const removeProject = useMutation({ mutationFn: () => deleteProject(projectId), onSuccess: async () => { localStorage.removeItem(lastProjectStorageKey); setProjectId(""); await queryClient.invalidateQueries({ queryKey: queryKeys.projects }); setToast("项目已删除"); }, onError: showError });
  const upload = useMutation({ mutationFn: (file: File) => uploadDocument(projectId, file), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: queryKeys.documents(projectId) }); setToast("上传成功，已进入处理队列"); }, onError: showError });
  const removeDocument = useMutation({ mutationFn: (document: Document) => deleteDocument(projectId, document.id), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: queryKeys.documents(projectId) }); setToast("资料已删除"); }, onError: showError });
  const rebuild = useMutation({ mutationFn: (document: Document) => rebuildDocument(projectId, document.id), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: queryKeys.documents(projectId) }); setToast("已重新提交构建"); }, onError: showError });
  const send = useMutation({ mutationFn: async ({ mode = "knowledge_base", text }: { mode?: "knowledge_base" | "general_knowledge"; text: string }) => { let targetSession = sessionId; if (!targetSession) targetSession = (await createSession(projectId, text.slice(0, 80))).id; const result = await sendMessage(projectId, targetSession, text, mode === "knowledge_base" ? Array.from(selectedIds) : undefined, mode); return { result, targetSession }; }, onSuccess: async ({ targetSession }) => { setSessionId(targetSession); setQuestion(""); await Promise.all([queryClient.invalidateQueries({ queryKey: queryKeys.sessions(projectId) }), queryClient.invalidateQueries({ queryKey: queryKeys.messages(projectId, targetSession) })]); }, onError: showError });
  const save = useMutation({ mutationFn: (message: Message) => saveNote(projectId, message.id), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["projects", projectId, "notes"] }); setToast("已保存到笔记"); }, onError: showError });
  const editNote = useMutation({ mutationFn: ({ note, addition }: { note: Note; addition: string }) => updateNote(projectId, note.id, addition), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["projects", projectId, "notes"] }); setToast("补充已保存"); }, onError: showError });
  const removeNoteMutation = useMutation({ mutationFn: (note: Note) => deleteNote(projectId, note.id), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["projects", projectId, "notes"] }); setToast("笔记已删除"); }, onError: showError });

  function chooseProject(id: string) { setProjectId(id); setView("library"); setSessionId(""); }
  function toggleDocument(id: string) { setSelectedIds((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; }); }
  function handleSend(mode: "knowledge_base" | "general_knowledge" = "knowledge_base", text = question.trim()) { if (text && !send.isPending) send.mutate({ mode, text }); }

  if (projectsQuery.isLoading) return <div className="boot-state"><span className="brand-symbol">M</span><p>正在连接 MindFlow...</p></div>;
  if (projectsQuery.isError) return <div className="boot-state error"><AlertCircle /><h1>无法加载项目</h1><p>{projectsQuery.error.message}</p><button className="primary-button" onClick={() => void projectsQuery.refetch()}>重试</button></div>;
  if (!projects.length) return <div className="boot-state"><span className="brand-symbol">M</span><h1>创建第一个项目</h1><p>项目用于隔离资料、会话和笔记。</p><button className="primary-button" onClick={() => setDialog("create")}><FolderPlus />新建项目</button>{dialog && <ProjectDialog mode="create" pending={projectMutation.isPending} onClose={() => setDialog(null)} onSubmit={(name) => projectMutation.mutate({ mode: "create", name })} />}</div>;

  return <div className="app-shell"><ProjectSidebar projects={projects} projectId={projectId} view={view} mobileOpen={mobileNav} onProject={chooseProject} onView={setView} onCreate={() => setDialog("create")} onRename={() => setDialog("rename")} onDelete={() => { if (project && confirm(`确定删除“${project.name}”及其全部资料、会话和笔记吗？`)) removeProject.mutate(); }} onClose={() => setMobileNav(false)} /><main className="main-area"><MobileHeader projectName={project?.name || ""} onMenu={() => setMobileNav(true)} />{error && <div className="error-banner"><AlertCircle /><span>{error}</span><button className="icon-button" onClick={() => setError("")} aria-label="关闭错误"><X /></button></div>}{view === "library" && <LibraryPage documents={documentsQuery.data || []} loading={documentsQuery.isLoading} uploading={upload.isPending} onUpload={() => fileInput.current?.click()} onDelete={(document) => { if (confirm(`确定删除“${document.original_filename}”吗？`)) removeDocument.mutate(document); }} onRebuild={(document) => rebuild.mutate(document)} />}{view === "chat" && <ChatPage documents={documentsQuery.data || []} sessions={sessionsQuery.data || []} sessionId={sessionId} messages={messagesQuery.data || []} question={question} selectedIds={selectedIds} thinking={send.isPending} onQuestion={setQuestion} onToggleDocument={toggleDocument} onSession={setSessionId} onNewSession={() => setSessionId("")} onSend={handleSend} onSave={(message) => save.mutate(message)} onCitation={setCitation} />}{view === "notes" && <NotesPage notes={notesQuery.data || []} loading={notesQuery.isLoading} search={search} onSearch={setSearch} onUpdate={(note, addition) => editNote.mutate({ note, addition })} onDelete={(note) => { if (confirm("确定删除这条笔记吗？")) removeNoteMutation.mutate(note); }} />}</main><input className="visually-hidden" ref={fileInput} type="file" accept=".pdf,.md,.markdown,.txt" onChange={(event) => { const file = event.target.files?.[0]; if (file) upload.mutate(file); event.currentTarget.value = ""; }} />{citation && <CitationDrawer citation={citation} url={documentContentUrl(projectId, citation.document_id, citation.page_number)} onClose={() => setCitation(null)} />}{dialog && <ProjectDialog mode={dialog} initialName={dialog === "rename" ? project?.name : ""} pending={projectMutation.isPending} onClose={() => setDialog(null)} onSubmit={(name) => projectMutation.mutate({ mode: dialog, name })} />}{toast && <div className="toast"><Check />{toast}</div>}</div>;
}

function ProjectDialog(props: { mode: "create" | "rename"; initialName?: string; pending: boolean; onClose: () => void; onSubmit: (name: string) => void }) {
  const [name, setName] = useState(props.initialName || "");
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) props.onClose(); }}><form className="modal" onSubmit={(event) => { event.preventDefault(); if (name.trim()) props.onSubmit(name.trim()); }}><header><h2>{props.mode === "create" ? "新建项目" : "重命名项目"}</h2><button type="button" className="icon-button" onClick={props.onClose}><X /></button></header><label>项目名称<input autoFocus value={name} maxLength={200} onChange={(event) => setName(event.target.value)} placeholder="例如：机器学习课程" /></label><footer><button type="button" className="secondary-button" onClick={props.onClose}>取消</button><button className="primary-button" disabled={!name.trim() || props.pending}>{props.mode === "create" ? "创建" : "保存"}</button></footer></form></div>;
}

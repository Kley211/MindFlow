import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  AlertCircle, BookOpen, Bookmark, Check, ChevronRight, FileText,
  FolderOpen, Grid3X3, Home, Library, List, LoaderCircle, Menu,
  LogOut, MessageSquareText, Paperclip, Pencil, Plus, RefreshCw,
  Search, Send, Shield, Sparkles, Trash2, Upload, WifiOff, X, ListChecks,
} from "lucide-react";
import {
  Citation, Document, Message, Note, Project as ApiProject, Session,
  createProject as createProjectApi, createSession, deleteDocument, deleteNote,
  deleteProject, documentContentUrl, listDocuments, listMessages, listNotes,
  listProjects, listSessions, rebuildDocument, saveNote, sendMessage,
  runAgent,
  createInvitation, getCurrentUser, listUsers, login, logout, register, setUserActive, updateNote, updateProject, uploadDocument,
  type AgentRun, type CurrentUser,
} from "./api";
import landscape from "./assets/knowledge-landscape.png";
import "./styles.css";

type View = "home" | "study" | "library" | "cards";
type Project = ApiProject & { color: string };
type KnowledgeCard = { id: string; title: string; body: string; source: string; tag: string; createdAt: string; addition: string; citations: Citation[]; answerMode: Note["answer_mode"] };
type DeleteTarget = { kind: "project"; project: Project } | { kind: "document"; document: Document } | { kind: "card"; card: KnowledgeCard };
type StudyMode = "question" | "summary" | "practice";

const activeProjectStorageKey = "mindflow.last-project-id.v1.1";
const maxUploadBytes = 500 * 1024 * 1024;
const projectColors = ["#7668f7", "#4f8df7", "#28b4e8", "#b456cc", "#ff941a"];
function colorProjects(items: ApiProject[]): Project[] {
  return items.map((item, index) => ({ ...item, color: projectColors[index % projectColors.length] }));
}

function App(props: { user: CurrentUser; onLogout: () => void }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState(() => localStorage.getItem(activeProjectStorageKey) || "");
  const [view, setView] = useState<View>("cards");
  const [documents, setDocuments] = useState<Document[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [messages, setMessages] = useState<Message[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [question, setQuestion] = useState("");
  const [studyMode, setStudyMode] = useState<StudyMode>("question");
  const [agentRun, setAgentRun] = useState<AgentRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [showNewTopic, setShowNewTopic] = useState(false);
  const [projectMutationPending, setProjectMutationPending] = useState(false);
  const [toast, setToast] = useState("");
  const [error, setError] = useState("");
  const [adminOpen, setAdminOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<DeleteTarget | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [openCard, setOpenCard] = useState<KnowledgeCard | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const project = projects.find((item) => item.id === projectId);

  useEffect(() => {
    if (projectId) localStorage.setItem(activeProjectStorageKey, projectId);
  }, [projectId]);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 2400);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const loadProjectList = useCallback(async (preferredId?: string) => {
    setProjectsLoading(true); setError("");
    try {
      const items = colorProjects(await listProjects());
      setProjects(items);
      const stored = preferredId || localStorage.getItem(activeProjectStorageKey) || "";
      const nextId = items.find((item) => item.id === stored)?.id || items[0]?.id || "";
      setProjectId(nextId);
      if (!nextId) localStorage.removeItem(activeProjectStorageKey);
      setApiOnline(true);
    } catch (cause) {
      setApiOnline(false);
      setError(cause instanceof Error ? cause.message : "项目加载失败");
    } finally { setProjectsLoading(false); }
  }, []);
  useEffect(() => { void loadProjectList(); }, [loadProjectList]);

  const applyDocuments = useCallback((items: Document[]) => {
    setDocuments(items);
    setSelectedIds((current) => {
      const available = new Set(items.filter((item) => item.processing_status === "completed").map((item) => item.id));
      return new Set(Array.from(current).filter((id) => available.has(id)));
    });
  }, []);
  const loadDocumentList = useCallback(async () => {
    const items = await listDocuments(projectId);
    applyDocuments(items);
    return items;
  }, [applyDocuments, projectId]);
  const loadWorkspace = useCallback(async () => {
    if (!projectId) {
      setDocuments([]); setNotes([]); setSessions([]); setMessages([]); setSessionId("");
      setLoading(false); return;
    }
    setLoading(true); setError("");
    try {
      const results = await Promise.all([listDocuments(projectId), listNotes(projectId), listSessions(projectId)]);
      applyDocuments(results[0]); setNotes(results[1]); setSessions(results[2]);
      const latest = results[2][0];
      setSessionId(latest ? latest.id : "");
      setMessages(latest ? await listMessages(projectId, latest.id) : []);
      setApiOnline(true);
    } catch (cause) {
      setApiOnline(false); setError(cause instanceof Error ? cause.message : "工作区加载失败");
      setDocuments([]); setNotes([]); setSessions([]); setMessages([]); setSessionId("");
    } finally { setLoading(false); }
  }, [applyDocuments, projectId]);
  useEffect(() => { void loadWorkspace(); }, [loadWorkspace]);
  useEffect(() => {
    if (!documents.some((item) => item.active_job || ["uploaded", "processing"].includes(item.processing_status))) return;
    const timer = window.setInterval(() => void loadDocumentList().catch(() => undefined), 2200);
    return () => window.clearInterval(timer);
  }, [documents, loadDocumentList]);

  const realCards = useMemo<KnowledgeCard[]>(() => notes.map((note, index) => ({
    id: note.id,
    title: note.question,
    body: note.answer,
    source: note.citations[0] ? note.citations[0].document_filename + (note.citations[0].page_number ? " · P." + note.citations[0].page_number : "") : "AI 研读",
    tag: ["核心概念", "对比理解", "公式卡片", "方法与技巧"][index % 4],
    createdAt: new Date(note.created_at).toLocaleDateString("zh-CN"),
    addition: note.addition || "",
    citations: note.citations,
    answerMode: note.answer_mode,
  })), [notes]);

  function navigate(next: View) { setView(next); setMobileNav(false); setCitation(null); }
  function selectProject(nextId: string) {
    if (nextId === projectId) return;
    setProjectId(nextId); setSelectedIds(new Set()); setView("cards"); setMobileNav(false);
  }
  async function handleUpload(file: File) {
    setUploading(true); setError("");
    try {
      await uploadDocument(projectId, file); await loadDocumentList();
      setApiOnline(true); setToast("文件已上传，解析任务已开始"); setView("library");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "上传失败"); }
    finally { setUploading(false); }
  }
  async function handleDelete(document: Document) {
    setDeleteTarget({ kind: "document", document });
  }
  async function handleRebuild(document: Document) {
    try { await rebuildDocument(projectId, document.id); await loadDocumentList(); setToast("已重新提交解析任务"); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "重试失败"); }
  }
  async function handleSend(event?: React.FormEvent, answerMode: "knowledge_base" | "general_knowledge" = "knowledge_base", repeatedQuestion?: string) {
    event?.preventDefault();
    const value = (repeatedQuestion || question).trim();
    if (!value || thinking) return;
    const selected = documents.filter((item) => selectedIds.has(item.id) && item.processing_status === "completed");
    if (answerMode === "knowledge_base" && !documents.some((item) => item.processing_status === "completed")) {
      setError("当前项目没有已完成解析的资料。"); setView("library"); return;
    }
    setQuestion(""); setThinking(true); setError("");
    const localUser: Message = { id: "local-" + Date.now(), session_id: sessionId, role: "user", content: value, answer_mode: null, retrieval_status: null, citations: [], created_at: new Date().toISOString() };
    setMessages((items) => items.concat(localUser));
    try {
      let currentSession = sessionId;
      if (!currentSession) {
        const created = await createSession(projectId, value.slice(0, 80));
        currentSession = created.id; setSessionId(created.id);
      }
      const result = await sendMessage(projectId, currentSession, value, answerMode === "knowledge_base" && selected.length ? selected.map((item) => item.id) : undefined, answerMode);
      setMessages((items) => items.concat({ id: result.message_id, session_id: result.session_id, role: "assistant", content: result.content, answer_mode: answerMode, retrieval_status: result.retrieval_status, citations: result.citations, created_at: new Date().toISOString() }));
      setSessions(await listSessions(projectId));
    } catch (cause) {
      setMessages((items) => items.filter((item) => item.id !== localUser.id));
      setError(cause instanceof Error ? cause.message : "提问失败");
    } finally { setThinking(false); }
  }
  async function handleAgent(event: React.FormEvent) {
    event.preventDefault();
    const value = question.trim();
    if (!value || thinking) return;
    if (!documents.some((item) => item.processing_status === "completed")) {
      setError("当前项目没有已完成解析的资料。"); setView("library"); return;
    }
    const selected = documents.filter((item) => selectedIds.has(item.id) && item.processing_status === "completed");
    const goal = studyMode === "summary" ? `总结：${value}` : `生成练习题：${value}`;
    setQuestion(""); setThinking(true); setError(""); setAgentRun(null);
    try {
      const run = await runAgent(projectId, goal, sessionId || undefined, selected.length ? selected.map((item) => item.id) : undefined);
      setAgentRun(run);
      const output = [...run.results].reverse().map((item) => item.output).find((item): item is Record<string, unknown> => Boolean(item && typeof item === "object" && "session_id" in item));
      const nextSession = typeof output?.session_id === "string" ? output.session_id : sessionId;
      setSessions(await listSessions(projectId));
      if (nextSession) {
        setSessionId(nextSession);
        setMessages(await listMessages(projectId, nextSession));
      }
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Agent 执行失败"); }
    finally { setThinking(false); }
  }
  async function handleSave(message: Message) {
    if (message.id.startsWith("local-")) return;
    try {
      const note = await saveNote(projectId, message.id);
      setNotes((items) => [note].concat(items.filter((item) => item.id !== note.id)));
      setToast("已保存到知识卡片");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "保存失败"); }
  }
  async function handleSession(nextId: string) {
    setSessionId(nextId); setMessages(nextId ? await listMessages(projectId, nextId) : []);
  }
  async function handleEditCard(card: KnowledgeCard) {
    const addition = window.prompt("补充这张知识卡片", card.addition);
    if (addition === null) return;
    try {
      const saved = await updateNote(projectId, card.id, addition);
      setNotes((items) => items.map((item) => item.id === saved.id ? saved : item));
      if (openCard?.id === card.id) setOpenCard({ ...card, addition: saved.addition || "" });
      setToast("卡片补充已保存");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "卡片更新失败"); }
  }
  async function handleDeleteCard(card: KnowledgeCard) {
    setDeleteTarget({ kind: "card", card });
  }
  async function createProject(name: string) {
    setProjectMutationPending(true); setError("");
    try {
      const saved = await createProjectApi(name);
      await loadProjectList(saved.id); setShowNewTopic(false); setView("cards");
      setToast("专题“" + name + "”已创建");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "项目创建失败"); }
    finally { setProjectMutationPending(false); }
  }
  async function renameCurrentProject() {
    if (!project) return;
    const name = window.prompt("重命名学习专题", project.name)?.trim();
    if (!name || name === project.name) return;
    try { await updateProject(project.id, name, project.description || undefined); await loadProjectList(project.id); setToast("项目已重命名"); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "项目重命名失败"); }
  }
  async function deleteCurrentProject() {
    if (project) setDeleteTarget({ kind: "project", project });
  }
  async function confirmDelete() {
    if (!deleteTarget || deleting) return;
    setDeleting(true); setError("");
    try {
      if (deleteTarget.kind === "project") {
        await deleteProject(deleteTarget.project.id);
        localStorage.removeItem(activeProjectStorageKey);
        await loadProjectList();
        setToast("项目已删除");
      } else if (deleteTarget.kind === "document") {
        await deleteDocument(projectId, deleteTarget.document.id);
        applyDocuments(documents.filter((item) => item.id !== deleteTarget.document.id));
        setToast("资料已删除");
      } else {
        await deleteNote(projectId, deleteTarget.card.id);
        setNotes((items) => items.filter((item) => item.id !== deleteTarget.card.id));
        if (openCard?.id === deleteTarget.card.id) setOpenCard(null);
        setToast("知识卡片已删除");
      }
      setDeleteTarget(null);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "删除失败"); }
    finally { setDeleting(false); }
  }

  if (projectsLoading) return <div className="boot-state"><div className="brand-symbol">M</div><LoaderCircle className="spin" /><p>正在连接 MindFlow...</p></div>;
  if (!projects.length || !project) return <div className="boot-state"><div className="brand-symbol">M</div><h1>创建第一个学习专题</h1><p>专题用于隔离资料、会话和知识卡片。</p><button className="solid-button" onClick={() => setShowNewTopic(true)}><Plus size={18} />新建学习专题</button>{error && <div className="empty-error">{error}</div>}{showNewTopic && <NewTopicModal pending={projectMutationPending} onClose={() => setShowNewTopic(false)} onCreate={createProject} />}</div>;

  return <div className="app-shell">
    <Sidebar user={props.user} onAdmin={() => setAdminOpen(true)} onLogout={props.onLogout} view={view} projects={projects} projectId={projectId} cardCount={realCards.length} onNavigate={navigate} onProject={selectProject} mobileOpen={mobileNav} onClose={() => setMobileNav(false)} onNewTopic={() => setShowNewTopic(true)} onRename={() => void renameCurrentProject()} onDelete={() => void deleteCurrentProject()} />
    <main className="main-area">
      <Topbar view={view} projectName={project.name} onMenu={() => setMobileNav(true)} onSearch={() => navigate("library")} />
      {error && <div className="error-banner"><AlertCircle size={17} /><span>{error}</span><button onClick={() => setError("")} aria-label="关闭错误"><X size={16} /></button></div>}
      {apiOnline === false && <div className="offline-banner"><WifiOff size={16} />当前后端不可用。<button onClick={() => void loadWorkspace()}>重新连接</button></div>}
      {view === "cards" && <CardsView cards={realCards} realCardCount={realCards.length} documents={documents} sessions={sessions} onStudy={() => navigate("study")} onUpload={() => fileInput.current?.click()} onLibrary={() => navigate("library")} onOpen={setOpenCard} onEdit={handleEditCard} onDelete={handleDeleteCard} />}
      {view === "home" && <DashboardView documents={documents} cards={realCards} sessions={sessions} projectName={project.name} onNavigate={navigate} onUpload={() => fileInput.current?.click()} onOpenCard={setOpenCard} />}
      {view === "study" && <StudyView documents={documents} selectedIds={selectedIds} setSelectedIds={setSelectedIds} sessions={sessions} sessionId={sessionId} messages={messages} notes={notes} question={question} setQuestion={setQuestion} thinking={thinking} mode={studyMode} onMode={(mode) => { setStudyMode(mode); setAgentRun(null); }} agentRun={agentRun} onSession={(id) => void handleSession(id)} onNewSession={() => void handleSession("")} onSend={studyMode === "question" ? handleSend : handleAgent} onGeneral={(value) => void handleSend(undefined, "general_knowledge", value)} onCitation={setCitation} onSave={handleSave} onUpload={() => fileInput.current?.click()} />}
      {view === "library" && <LibraryView documents={documents} selectedIds={selectedIds} setSelectedIds={setSelectedIds} loading={loading} uploading={uploading} onUpload={() => fileInput.current?.click()} onStudy={() => navigate("study")} onDelete={handleDelete} onRebuild={handleRebuild} />}
    </main>
    {citation && <CitationDrawer projectId={projectId} citation={citation} onClose={() => setCitation(null)} />}
    <input ref={fileInput} className="visually-hidden" type="file" accept=".pdf,.md,.markdown,.txt" disabled={uploading} onChange={(event) => { const file = event.target.files?.[0]; if (file && file.size > maxUploadBytes) setError("文件超过 500 MB 单文件上限，请压缩或拆分后再上传。"); else if (file) void handleUpload(file); event.currentTarget.value = ""; }} />
    {toast && <div className="toast"><Check size={16} />{toast}</div>}
    {showNewTopic && <NewTopicModal pending={projectMutationPending} onClose={() => setShowNewTopic(false)} onCreate={createProject} />}
    {adminOpen && <AdminModal onClose={() => setAdminOpen(false)} />}
    {openCard && <CardDetailModal card={openCard} onClose={() => setOpenCard(null)} onCitation={(item) => { setOpenCard(null); setCitation(item); }} onEdit={() => void handleEditCard(openCard)} />}
    {deleteTarget && <ConfirmDialog target={deleteTarget} pending={deleting} onClose={() => !deleting && setDeleteTarget(null)} onConfirm={() => void confirmDelete()} />}
  </div>;
}

function Sidebar(props: { user: CurrentUser; onAdmin: () => void; onLogout: () => void; view: View; projects: Project[]; projectId: string; cardCount: number; onNavigate: (view: View) => void; onProject: (id: string) => void; mobileOpen: boolean; onClose: () => void; onNewTopic: () => void; onRename: () => void; onDelete: () => void }) {
  const main = [
    { label: "今日工作台", icon: Home, view: "home" as View },
    { label: "AI 对话", icon: MessageSquareText, view: "study" as View },
    { label: "知识卡片", icon: Bookmark, view: "cards" as View, count: props.cardCount },
    { label: "资料库", icon: Library, view: "library" as View },
  ];
  return <>
    <button className={"nav-scrim " + (props.mobileOpen ? "visible" : "")} aria-label="关闭菜单" onClick={props.onClose} />
    <aside className={"sidebar " + (props.mobileOpen ? "mobile-open" : "")}>
      <div className="brand-row"><div className="brand-symbol">M</div><strong>MindFlow</strong><button className="mobile-close icon-button" onClick={props.onClose}><X size={19} /></button></div>
      <button className="topic-button" onClick={props.onNewTopic}><Plus size={19} />新建学习内容</button>
      <p className="nav-caption">学习空间</p>
      <nav className="primary-nav">{main.map((item) => <button key={item.label} className={item.view === props.view ? "active" : ""} onClick={() => props.onNavigate(item.view)}><item.icon size={18} /><span>{item.label}</span>{item.count !== undefined && <em>{item.count}</em>}</button>)}</nav>
      <div className="sidebar-divider" />
      <div className="sidebar-section"><div className="section-title"><span>我的学习</span><button onClick={props.onNewTopic} aria-label="新建学习专题"><Plus size={16} /></button></div>{props.projects.map((item) => <div className={"project-row " + (item.id === props.projectId ? "active" : "")} key={item.id}><button className={"project-link " + (item.id === props.projectId ? "active" : "")} onClick={() => props.onProject(item.id)}><span className="project-color" style={{ background: item.color }} />{item.name}</button>{item.id === props.projectId && <div className="project-actions"><button title="重命名项目" aria-label="重命名项目" onClick={props.onRename}><Pencil size={13} /></button><button title="删除项目" aria-label="删除项目" onClick={props.onDelete}><Trash2 size={13} /></button></div>}</div>)}</div>
      <div className="sidebar-footer"><div className="local-profile"><span>{props.user.email.slice(0, 1).toUpperCase()}</span><div><strong>{props.user.email}</strong><small>{props.user.is_admin ? "管理员账号" : "私人工作区"}</small></div>{props.user.is_admin && <button className="profile-logout" title="用户与邀请" aria-label="用户与邀请" onClick={props.onAdmin}><Shield size={15} /></button>}<button className="profile-logout" title="退出登录" aria-label="退出登录" onClick={props.onLogout}><LogOut size={15} /></button></div></div>
    </aside>
  </>;
}

function Topbar(props: { view: View; projectName: string; onMenu: () => void; onSearch: () => void }) {
  const titles: Record<View, string> = { home: "今日工作台", study: "AI 对话", library: "资料库", cards: "知识卡片" };
  return <header className="topbar"><button className="menu-button icon-button" aria-label="打开导航" onClick={props.onMenu}><Menu size={20} /></button><div className="crumb"><span>{props.projectName}</span><ChevronRight size={15} /><strong>{titles[props.view]}</strong></div><div className="top-actions"><button className="search-button" onClick={props.onSearch}><Search size={18} /><span>搜索卡片和资料...</span></button></div></header>;
}

function CardsView(props: { cards: KnowledgeCard[]; realCardCount: number; documents: Document[]; sessions: Session[]; onStudy: () => void; onUpload: () => void; onLibrary: () => void; onOpen: (card: KnowledgeCard) => void; onEdit: (card: KnowledgeCard) => void; onDelete: (card: KnowledgeCard) => void }) {
  const [activeTag, setActiveTag] = useState("全部");
  const [grid, setGrid] = useState(true);
  const [search, setSearch] = useState("");
  const tags = ["全部", "核心概念", "对比理解", "公式卡片", "方法与技巧", "待整理"];
  const visible = props.cards.filter((card) => (activeTag === "全部" || card.tag === activeTag) && (card.title + card.body + card.addition).toLowerCase().includes(search.toLowerCase()));
  const recent = props.documents.slice(0, 5);
  return <div className="cards-workspace">
    <section className="cards-main">
      <div className="cards-hero"><div className="hero-copy"><p><Bookmark size={16} />个人知识沉淀</p><h1>知识卡片</h1><span>把重要回答变成可复习、可连接的长期记忆。</span></div><img src={landscape} alt="淡紫色山水" /><button className="new-card-button" onClick={props.onStudy}><Plus size={19} />新建卡片</button></div>
      <div className="cards-toolbar"><div className="tag-filter">{tags.map((tag) => <button key={tag} className={activeTag === tag ? "active" : ""} onClick={() => setActiveTag(tag)}>{tag}</button>)}</div><div className="view-options"><label className="card-search"><Search size={15} /><input aria-label="搜索知识卡片" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索卡片" /></label><button className={grid ? "active" : ""} onClick={() => setGrid(true)} title="网格视图"><Grid3X3 size={19} /></button><button className={!grid ? "active" : ""} onClick={() => setGrid(false)} title="列表视图"><List size={19} /></button></div></div>
      <div className={grid ? "cards-grid" : "cards-list"}>{visible.map((card, index) => <article className="knowledge-card" key={card.id} role="button" tabIndex={0} aria-label={"查看知识卡片：" + card.title} onClick={() => props.onOpen(card)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); props.onOpen(card); } }}><div className="card-top"><span className={"card-index index-" + index % 3}>{String(index + 1).padStart(2, "0")}</span><div className="card-actions"><button onClick={(event) => { event.stopPropagation(); void props.onEdit(card); }} aria-label="补充卡片" title="补充卡片"><Pencil size={17} /></button><button onClick={(event) => { event.stopPropagation(); void props.onDelete(card); }} aria-label="删除卡片" title="删除卡片"><Trash2 size={17} /></button></div></div><span className="card-tag">{card.tag}</span><h2>{card.title}</h2><p>{card.body}</p>{card.addition && <p className="card-addition">{card.addition}</p>}<footer><span><FileText size={15} />{card.source}</span><time>{card.createdAt}</time></footer></article>)}</div>
      {!visible.length && <div className="cards-empty"><Bookmark size={30} /><h2>这个分类还没有卡片</h2><p>在 AI 对话中保存回答后会出现在这里。</p><button onClick={props.onStudy}>开始研读</button></div>}
      <section className="quick-start"><h3>快速开始</h3><div><button onClick={props.onUpload}><span><Upload size={19} /></span><strong>上传资料</strong><small>支持 PDF、MD、TXT</small></button><button onClick={props.onStudy}><span><MessageSquareText size={19} /></span><strong>AI 问答</strong><small>基于资料智能问答</small></button><button onClick={props.onStudy}><span><Bookmark size={19} /></span><strong>生成卡片</strong><small>从 AI 回答保存卡片</small></button></div></section>
    </section>
    <aside className="insight-rail">
      <section><header><h3>学习概览</h3></header><div className="overview-grid"><Stat icon={Bookmark} value={props.realCardCount} label="知识卡片" /><Stat icon={MessageSquareText} value={props.sessions.length} label="AI 会话" /><Stat icon={Check} value={props.documents.filter((item) => item.processing_status === "completed").length} label="可研读资料" /><Stat icon={FileText} value={props.documents.length} label="资料数量" /></div></section>
      <section><header><h3>最近资料</h3></header><div className="recent-learning">{recent.length ? recent.map((document) => <button key={document.id} onClick={props.onLibrary}><FileText size={16} /><span>{document.original_filename}</span><time>{formatRelative(document.updated_at)}</time></button>) : <p className="rail-empty">还没有资料</p>}</div>{recent.length > 0 && <button className="rail-more" onClick={props.onLibrary}>查看全部<ChevronRight size={14} /></button>}</section>
    </aside>
  </div>;
}

function Stat(props: { icon: React.ElementType; value: string | number; label: string }) {
  const Icon = props.icon;
  return <div className="overview-stat"><span><Icon size={19} /></span><div><strong>{props.value}</strong><small>{props.label}</small></div></div>;
}
function DashboardView(props: { documents: Document[]; cards: KnowledgeCard[]; sessions: Session[]; projectName: string; onNavigate: (view: View) => void; onUpload: () => void; onOpenCard: (card: KnowledgeCard) => void }) {
  const completed = props.documents.filter((item) => item.processing_status === "completed");
  const processing = props.documents.filter((item) => ["uploaded", "processing"].includes(item.processing_status));
  const readiness = props.documents.length ? Math.round(completed.length / props.documents.length * 100) : 0;
  return <div className="page dashboard-page"><div className="page-title-row"><div><p className="eyebrow">今日工作台</p><h1>{props.projectName}</h1><p>从最近资料继续研读，或把重要回答沉淀成知识卡片。</p></div><button className="solid-button" onClick={props.onUpload}><Upload size={17} />添加资料</button></div><div className="dashboard-grid"><button onClick={() => props.onNavigate("library")}><Library size={22} /><strong>{props.documents.length}</strong><span>资料总数</span></button><button onClick={() => props.onNavigate("cards")}><Bookmark size={22} /><strong>{props.cards.length}</strong><span>知识卡片</span></button><button onClick={() => props.onNavigate("study")}><MessageSquareText size={22} /><strong>{props.sessions.length}</strong><span>AI 会话</span></button><button onClick={() => props.onNavigate("library")}><Check size={22} /><strong>{readiness}%</strong><span>资料就绪率</span></button></div><div className="dashboard-content"><section className="dashboard-panel"><header><div><h2>继续学习</h2><p>{completed.length ? "选择一个入口继续当前专题" : "上传资料后即可开始有出处的问答"}</p></div></header><div className="dashboard-actions"><button onClick={() => props.onNavigate("study")}><span><MessageSquareText size={19} /></span><div><strong>继续 AI 对话</strong><small>{props.sessions.length ? props.sessions[0].title : "开启第一次资料研读"}</small></div><ChevronRight size={16} /></button><button onClick={() => props.onNavigate("cards")}><span><Bookmark size={19} /></span><div><strong>复习知识卡片</strong><small>{props.cards.length ? `已有 ${props.cards.length} 张卡片` : "从 AI 回答中保存卡片"}</small></div><ChevronRight size={16} /></button></div></section><section className="dashboard-panel"><header><div><h2>资料状态</h2><p>{processing.length ? `${processing.length} 份资料正在处理` : "当前没有等待处理的资料"}</p></div><button onClick={() => props.onNavigate("library")}>查看资料库<ChevronRight size={14} /></button></header><div className="readiness-row"><div><span style={{ width: readiness + "%" }} /></div><strong>{completed.length}/{props.documents.length || 0} 可研读</strong></div><div className="dashboard-recent">{props.documents.slice(0, 3).map((item) => <button key={item.id} onClick={() => props.onNavigate("library")}><FileText size={16} /><span>{item.original_filename}</span><small>{statusText(item)}</small></button>)}{!props.documents.length && <button onClick={props.onUpload}><Upload size={16} /><span>添加第一份资料</span><small>PDF、MD、TXT</small></button>}</div></section><section className="dashboard-panel dashboard-cards"><header><div><h2>最近卡片</h2><p>快速回顾最近沉淀的知识</p></div><button onClick={() => props.onNavigate("cards")}>查看全部<ChevronRight size={14} /></button></header><div>{props.cards.slice(0, 3).map((card) => <button key={card.id} onClick={() => props.onOpenCard(card)}><span>{card.tag}</span><strong>{card.title}</strong><small>{card.createdAt}</small></button>)}{!props.cards.length && <p className="dashboard-empty">在 AI 对话中保存回答后，卡片会出现在这里。</p>}</div></section></div></div>;
}

function StudyView(props: { documents: Document[]; selectedIds: Set<string>; setSelectedIds: React.Dispatch<React.SetStateAction<Set<string>>>; sessions: Session[]; sessionId: string; messages: Message[]; notes: Note[]; question: string; setQuestion: (value: string) => void; thinking: boolean; mode: StudyMode; onMode: (mode: StudyMode) => void; agentRun: AgentRun | null; onSession: (id: string) => void; onNewSession: () => void; onSend: (event: React.FormEvent) => void; onGeneral: (question: string) => void; onCitation: (citation: Citation) => void; onSave: (message: Message) => void; onUpload: () => void }) {
  const completed = props.documents.filter((item) => item.processing_status === "completed");
  const [sourcePickerOpen, setSourcePickerOpen] = useState(false);
  return <div className="study-layout">
    <aside className="session-rail"><button className="new-session-button" onClick={props.onNewSession}><Plus size={16} />新会话</button><div className="session-rail-heading"><strong>历史会话</strong><span>{props.sessions.length}</span></div><div className="session-list">{props.sessions.map((session) => <button key={session.id} className={session.id === props.sessionId ? "active" : ""} onClick={() => props.onSession(session.id)}><MessageSquareText size={15} /><span><strong>{session.title}</strong><small>{formatRelative(session.updated_at)}</small></span></button>)}{!props.sessions.length && <p>还没有历史会话</p>}</div></aside>
    <section className="chat-workspace"><div className="chat-heading"><div><span className="live-dot" />{props.selectedIds.size ? "仅限 " + props.selectedIds.size + " 份已选资料" : "全部项目资料"}</div><div className="study-mode" aria-label="研读模式">{(["question", "summary", "practice"] as StudyMode[]).map((mode) => <button key={mode} className={props.mode === mode ? "active" : ""} onClick={() => props.onMode(mode)}>{mode === "question" ? "问答" : mode === "summary" ? "总结" : "练习"}</button>)}</div></div><div className="message-list">
      {!props.messages.length && <div className="chat-empty"><Sparkles size={25} /><h2>开始一次有出处的研读</h2><p>{completed.length ? "默认检索项目内全部资料，也可以勾选资料缩小范围。" : "当前没有解析完成的资料，请先前往资料库上传。"}</p></div>}
      {props.messages.map((message, messageIndex) => {
        const originalQuestion = [...props.messages.slice(0, messageIndex)].reverse().find((item) => item.role === "user")?.content || "";
        const saved = props.notes.some((note) => note.source_message_id === message.id);
        return <article key={message.id} className={"chat-message " + message.role}><div className="message-avatar">{message.role === "user" ? "你" : <Sparkles size={16} />}</div><div><div className="message-name">{message.role === "user" ? "你" : "MindFlow"}<span>{message.role === "assistant" ? retrievalLabel(message.retrieval_status) : formatTime(message.created_at)}</span></div><div className="message-text">{message.content.split("\n").map((line, index) => line ? <p key={index}>{line}</p> : <br key={index} />)}</div>{message.answer_mode === "general_knowledge" && <p className="general-disclaimer">以下内容来自模型通用知识，未引用项目资料，请自行核验。</p>}{message.citations.length > 0 && <div className="citation-row">{message.citations.map((item) => <button key={message.id + "-" + item.source_token} onClick={() => props.onCitation(item)}><span>{item.source_token.replace("S", "")}</span>{item.document_filename}{item.page_number ? " · P." + item.page_number : ""}</button>)}</div>}{message.role === "assistant" && <div className="message-tools">{message.retrieval_status === "insufficient" && originalQuestion && <button onClick={() => props.onGeneral(originalQuestion)}><Sparkles size={14} />使用通用知识回答</button>}<button className={saved ? "saved" : ""} disabled={saved} onClick={() => void props.onSave(message)}><Bookmark size={14} />{saved ? "已保存" : "存为卡片"}</button></div>}</div></article>;
      })}
      {props.thinking && <div className="thinking"><span /><span /><span />正在检索资料并生成回答</div>}
      {props.agentRun && <AgentTracePanel run={props.agentRun} />}
    </div><form className="composer" onSubmit={props.onSend}><div className="composer-box"><textarea aria-label="输入问题" placeholder={completed.length ? (props.mode === "question" ? "输入关于项目资料的问题..." : props.mode === "summary" ? "输入需要总结的主题..." : "输入需要练习的主题...") : "请先上传并完成资料解析"} disabled={!completed.length} value={props.question} onChange={(event) => props.setQuestion(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} /><div className="composer-actions"><div><button type="button" className="icon-button" onClick={props.onUpload} title="上传资料"><Paperclip size={18} /></button><button type="button" className="scope-button" onClick={() => setSourcePickerOpen(true)}><BookOpen size={15} />{props.selectedIds.size ? `已选 ${props.selectedIds.size} 份资料` : "全部项目资料"}</button></div><button className="send-button" aria-label="发送" disabled={!props.question.trim() || props.thinking || !completed.length}><Send size={17} /></button></div></div></form></section>
    {sourcePickerOpen && <SourcePicker documents={props.documents} selectedIds={props.selectedIds} setSelectedIds={props.setSelectedIds} onUpload={props.onUpload} onClose={() => setSourcePickerOpen(false)} />}
  </div>;
}

function AgentTracePanel(props: { run: AgentRun }) {
  return <section className="agent-trace"><header><ListChecks size={16} /><strong>Agent 执行</strong><span className={props.run.status}>{props.run.status === "completed" ? "已完成" : "未完成"}</span></header><div>{props.run.plan.steps.map((step) => {
    const result = props.run.results.find((item) => item.step_id === step.id);
    return <div key={step.id} className={result?.status || "pending"}><span>{result?.status === "succeeded" ? <Check size={13} /> : result?.status === "failed" ? <X size={13} /> : <LoaderCircle size={13} />}</span><strong>{agentToolLabel(step.tool)}</strong><small>{result?.error || step.purpose}</small></div>;
  })}</div></section>;
}

function agentToolLabel(tool: string) {
  return ({ retrieve_knowledge: "检索资料", answer_question: "生成回答", summarize_knowledge: "整理总结", draft_practice: "生成练习", check_grounding: "校验证据" } as Record<string, string>)[tool] || tool;
}

function LibraryView(props: { documents: Document[]; selectedIds: Set<string>; setSelectedIds: React.Dispatch<React.SetStateAction<Set<string>>>; loading: boolean; uploading: boolean; onUpload: () => void; onStudy: () => void; onDelete: (document: Document) => void; onRebuild: (document: Document) => void }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "pdf" | "note">("all");
  const filtered = props.documents.filter((item) => item.original_filename.toLowerCase().includes(search.toLowerCase()) && (filter === "all" || (filter === "pdf" ? item.document_type === "pdf" : item.document_type !== "pdf")));
  return <div className="page library-page"><div className="page-title-row"><div><p className="eyebrow">真实知识来源</p><h1>资料库</h1><p>上传后的资料会自动解析、切分并建立检索索引。</p></div><button className="solid-button" disabled={props.uploading} onClick={props.onUpload}>{props.uploading ? <LoaderCircle className="spin" size={17} /> : <Upload size={17} />}{props.uploading ? "上传中" : "添加资料"}</button></div><div className="library-toolbar"><div className="filter-tabs"><button className={filter === "all" ? "active" : ""} onClick={() => setFilter("all")}>全部 <span>{props.documents.length}</span></button><button className={filter === "pdf" ? "active" : ""} onClick={() => setFilter("pdf")}>PDF</button><button className={filter === "note" ? "active" : ""} onClick={() => setFilter("note")}>笔记</button></div><label className="inline-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索资料" /></label></div><div className="document-table"><div className="table-row table-head"><span>资料名称</span><span>状态</span><span>研读范围</span><span>最近更新</span><span>操作</span></div>{props.loading ? <LoadingRow /> : filtered.map((document) => <div className="table-row" key={document.id}><div className="document-name"><FileBadge document={document} /><div><strong>{document.original_filename}</strong><small>{formatBytes(document.file_size_bytes)}{document.page_count ? " · " + document.page_count + " 页" : ""}</small></div></div><StatusLabel document={document} /><label className="range-toggle"><input type="checkbox" disabled={document.processing_status !== "completed"} checked={props.selectedIds.has(document.id)} onChange={() => toggleSelection(document.id, props.setSelectedIds)} /><span>{props.selectedIds.has(document.id) ? "已选择" : "未选择"}</span></label><span>{formatRelative(document.updated_at)}</span><div className="document-actions">{["failed", "partial"].includes(document.processing_status) && <button className="icon-button" title="重新解析" onClick={() => void props.onRebuild(document)}><RefreshCw size={16} /></button>}<button className="icon-button danger" title="删除资料" onClick={() => void props.onDelete(document)}><Trash2 size={16} /></button></div></div>)}{!props.loading && !filtered.length && <div className="library-empty"><FolderOpen size={28} /><strong>{props.documents.length ? "没有匹配的资料" : "资料库还是空的"}</strong><p>{props.documents.length ? "尝试更换筛选条件。" : "上传 PDF、Markdown 或 TXT，系统会自动开始解析。"}</p>{!props.documents.length && <button onClick={props.onUpload}>上传第一份资料</button>}</div>}</div><div className="library-footer"><span>已选择 {props.selectedIds.size} 份已完成解析的资料</span><button disabled={!props.selectedIds.size} onClick={props.onStudy}>带着这些资料去研读<ChevronRight size={16} /></button></div></div>;
}

function CitationDrawer(props: { projectId: string; citation: Citation; onClose: () => void }) {
  const url = documentContentUrl(props.projectId, props.citation.document_id, props.citation.page_number);
  return <aside className="citation-drawer"><header><div><span>引用原文 · {props.citation.source_token}</span><strong>{props.citation.document_filename}</strong></div><button className="icon-button" onClick={props.onClose}><X size={19} /></button></header><div className="pdf-toolbar">{props.citation.page_number ? "定位到第 " + props.citation.page_number + " 页" : "原始资料"}</div><iframe className="source-preview" title={props.citation.document_filename} src={url} /><footer><div><strong>已验证引用来源</strong><p>如果浏览器无法内嵌预览，可以在新窗口打开原文。</p></div><div className="citation-actions"><a href={url} target="_blank" rel="noreferrer">新窗口打开</a><button onClick={props.onClose}>关闭预览</button></div></footer></aside>;
}
function SourcePicker(props: { documents: Document[]; selectedIds: Set<string>; setSelectedIds: React.Dispatch<React.SetStateAction<Set<string>>>; onUpload: () => void; onClose: () => void }) {
  const completed = props.documents.filter((item) => item.processing_status === "completed");
  return <div className="modal-backdrop source-picker-backdrop" onMouseDown={props.onClose}><section className="modal source-picker-modal" onMouseDown={(event) => event.stopPropagation()}><button className="modal-close icon-button" onClick={props.onClose} aria-label="关闭资料选择"><X size={19} /></button><div className="modal-icon"><BookOpen size={21} /></div><h2>选择参考资料</h2><p>不单独选择时，AI 会检索当前专题内全部已就绪资料。</p><button className={"all-sources-option " + (!props.selectedIds.size ? "active" : "")} onClick={() => props.setSelectedIds(new Set())}><span className="check-box"><Check size={11} /></span><div><strong>全部项目资料</strong><small>{completed.length} 份可研读资料</small></div></button><div className="source-picker-list">{props.documents.map((document) => {
    const available = document.processing_status === "completed";
    return <label key={document.id} className={"source-item " + (props.selectedIds.has(document.id) ? "selected " : "") + (available ? "" : "disabled")}><input type="checkbox" disabled={!available} checked={props.selectedIds.has(document.id)} onChange={() => toggleSelection(document.id, props.setSelectedIds)} /><span className="check-box"><Check size={11} /></span><FileBadge document={document} compact /><div><strong>{document.original_filename}</strong><small>{statusText(document)}</small></div></label>;
  })}</div><div className="source-picker-footer"><button onClick={props.onUpload}><Upload size={15} />添加资料</button><button className="solid-button" onClick={props.onClose}>完成</button></div></section></div>;
}
function CardDetailModal(props: { card: KnowledgeCard; onClose: () => void; onCitation: (citation: Citation) => void; onEdit: () => void }) {
  return <div className="modal-backdrop" onMouseDown={props.onClose}><article className="modal card-detail-modal" onMouseDown={(event) => event.stopPropagation()}><button className="modal-close icon-button" onClick={props.onClose} aria-label="关闭卡片详情"><X size={19} /></button><div className="card-detail-meta"><span>{props.card.tag}</span><time>{props.card.createdAt}</time></div><h2>{props.card.title}</h2><div className="card-detail-answer">{props.card.body.split("\n").map((line, index) => line ? <p key={index}>{line}</p> : <br key={index} />)}</div>{props.card.addition && <section className="card-detail-addition"><strong>我的补充</strong><p>{props.card.addition}</p></section>}<section className="card-detail-sources"><strong>参考来源</strong>{props.card.citations.length ? <div>{props.card.citations.map((item) => <button key={item.source_token + item.document_id} onClick={() => props.onCitation(item)}><FileText size={14} /><span>{item.document_filename}{item.page_number ? " · P." + item.page_number : ""}</span><ChevronRight size={14} /></button>)}</div> : <p>{props.card.answerMode === "general_knowledge" ? "这张卡片来自模型通用知识，没有项目资料引用。" : "这张卡片没有可定位的引用。"}</p>}</section><div className="card-detail-actions"><button onClick={props.onEdit}><Pencil size={15} />补充内容</button><button className="solid-button" onClick={props.onClose}>关闭</button></div></article></div>;
}
function ConfirmDialog(props: { target: DeleteTarget; pending: boolean; onClose: () => void; onConfirm: () => void }) {
  const content = props.target.kind === "project"
    ? { title: "删除学习专题？", description: `“${props.target.project.name}”中的资料、会话和知识卡片都会被永久删除。` }
    : props.target.kind === "document"
      ? { title: "删除这份资料？", description: `“${props.target.document.original_filename}”及其检索索引都会被永久删除。` }
      : { title: "删除这张知识卡片？", description: `“${props.target.card.title}”删除后无法恢复。` };
  return <div className="modal-backdrop" onMouseDown={props.onClose}><section className="modal confirm-modal" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" onMouseDown={(event) => event.stopPropagation()}><div className="confirm-icon"><Trash2 size={21} /></div><h2 id="confirm-title">{content.title}</h2><p>{content.description}</p><div className="modal-actions"><button disabled={props.pending} onClick={props.onClose}>取消</button><button className="danger-button" disabled={props.pending} onClick={props.onConfirm}>{props.pending ? "删除中..." : "确认删除"}</button></div></section></div>;
}
function NewTopicModal(props: { pending: boolean; onClose: () => void; onCreate: (name: string) => void | Promise<void> }) {
  const [name, setName] = useState("");
  return <div className="modal-backdrop" onMouseDown={props.onClose}><form className="modal" onMouseDown={(event) => event.stopPropagation()} onSubmit={(event) => { event.preventDefault(); if (name.trim() && !props.pending) void props.onCreate(name.trim()); }}><div className="modal-icon"><FolderOpen size={22} /></div><button type="button" className="modal-close icon-button" onClick={props.onClose}><X size={19} /></button><h2>新建学习专题</h2><p>每个专题拥有独立的资料、对话和知识卡片。</p><label>专题名称<input autoFocus value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：生成式 AI 入门" /></label><div className="modal-actions"><button type="button" onClick={props.onClose}>取消</button><button className="solid-button" disabled={!name.trim() || props.pending}>{props.pending ? "创建中..." : "创建专题"}</button></div></form></div>;
}
function AdminModal(props: { onClose: () => void }) {
  const [users, setUsers] = useState<CurrentUser[]>([]);
  const [email, setEmail] = useState("");
  const [inviteUrl, setInviteUrl] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const refresh = useCallback(() => { void listUsers().then(setUsers).catch((cause) => setError(cause instanceof Error ? cause.message : "用户加载失败")); }, []);
  useEffect(refresh, [refresh]);
  async function invite(event: React.FormEvent) {
    event.preventDefault(); setPending(true); setError("");
    try { const saved = await createInvitation(email); setInviteUrl(`${window.location.origin}/?invite=${encodeURIComponent(saved.token)}`); setEmail(""); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "邀请创建失败"); }
    finally { setPending(false); }
  }
  return <div className="modal-backdrop" onMouseDown={props.onClose}><section className="modal admin-modal" onMouseDown={(event) => event.stopPropagation()}><button className="modal-close icon-button" onClick={props.onClose}><X size={19} /></button><h2>用户与邀请</h2><p>邀请链接仅显示一次，请通过可信渠道发送。</p><form className="admin-invite" onSubmit={invite}><input type="email" required placeholder="friend@example.com" value={email} onChange={(event) => setEmail(event.target.value)} /><button className="solid-button" disabled={pending}>{pending ? "创建中" : "创建邀请"}</button></form>{inviteUrl && <div className="invite-result"><input readOnly value={inviteUrl} /><button onClick={() => void navigator.clipboard.writeText(inviteUrl)}>复制</button></div>}{error && <div className="auth-error">{error}</div>}<div className="admin-users">{users.map((user) => <div key={user.id}><span>{user.email}</span><small>{user.is_admin ? "管理员" : user.is_active ? "正常" : "已停用"}</small>{!user.is_admin && <button onClick={() => void setUserActive(user.id, !user.is_active).then(refresh)}>{user.is_active ? "停用" : "启用"}</button>}</div>)}</div></section></div>;
}
function toggleSelection(id: string, setter: React.Dispatch<React.SetStateAction<Set<string>>>) { setter((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; }); }
function FileBadge(props: { document: Document; compact?: boolean }) {
  const kind = props.document.document_type === "pdf" ? "PDF" : props.document.document_type === "markdown" ? "MD" : "TXT";
  const color = props.document.document_type === "pdf" ? "red" : props.document.document_type === "markdown" ? "green" : "amber";
  return <span className={"file-badge " + color + (props.compact ? " compact" : "")}><FileText size={props.compact ? 15 : 18} /><small>{kind}</small></span>;
}
function StatusLabel(props: { document: Document }) {
  const active = props.document.active_job; const total = active?.progress.total_units || 0; const processed = active?.progress.processed_units || 0;
  const progress = total ? Math.round(processed / total * 100) : null;
  return <span className={"document-status " + props.document.processing_status}>{["uploaded", "processing"].includes(props.document.processing_status) && <LoaderCircle className="spin" size={13} />}{statusText(props.document)}{progress !== null && props.document.processing_status === "processing" ? " " + progress + "%" : ""}</span>;
}
function statusText(document: Document) { return ({ uploaded: "等待处理", processing: stageText(document.active_job?.current_stage), completed: "可研读", partial: "部分失败", failed: "解析失败" } as Record<string, string>)[document.processing_status] || document.processing_status; }
function stageText(stage?: string) { return ({ queued: "排队中", extracting: "提取文本", ocr: "OCR 识别", finalizing: "整理内容", chunking: "切分文本", embedding: "生成向量", indexing: "建立索引" } as Record<string, string>)[stage || ""] || "处理中"; }
function retrievalLabel(status: string | null) { return status === "sufficient" ? "基于资料回答" : status === "insufficient" ? "资料证据不足" : "AI 回答"; }
function formatBytes(bytes: number) { return bytes < 1024 * 1024 ? Math.max(1, Math.round(bytes / 1024)) + " KB" : (bytes / 1024 / 1024).toFixed(1) + " MB"; }
function formatRelative(value: string) { const minutes = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 60000)); return minutes < 1 ? "刚刚" : minutes < 60 ? minutes + " 分钟前" : minutes < 1440 ? Math.floor(minutes / 60) + " 小时前" : Math.floor(minutes / 1440) + " 天前"; }
function formatTime(value: string) { return new Date(value).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }); }
function LoadingRow() { return <div className="loading-row"><LoaderCircle className="spin" size={18} />正在加载...</div>; }

function AuthGate() {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [checking, setChecking] = useState(true);
  const [expired, setExpired] = useState(false);
  useEffect(() => {
    void getCurrentUser().then(setUser).catch(() => setUser(null)).finally(() => setChecking(false));
    const handler = () => { setUser(null); setExpired(true); localStorage.removeItem(activeProjectStorageKey); };
    window.addEventListener("mindflow:session-expired", handler);
    return () => window.removeEventListener("mindflow:session-expired", handler);
  }, []);
  if (checking) return <div className="boot-state"><div className="brand-symbol">M</div><LoaderCircle className="spin" /><p>正在检查登录状态...</p></div>;
  if (!user) return <LoginScreen expired={expired} onAuthenticated={(next) => { setExpired(false); setUser(next); }} />;
  return <App user={user} onLogout={() => { void logout().finally(() => { localStorage.removeItem(activeProjectStorageKey); setUser(null); }); }} />;
}

function LoginScreen(props: { expired: boolean; onAuthenticated: (user: CurrentUser) => void }) {
  const invitationToken = new URLSearchParams(window.location.search).get("invite") || "";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const registering = Boolean(invitationToken);
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setPending(true); setError("");
    try { props.onAuthenticated(registering ? await register(invitationToken, email, password) : await login(email, password)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "登录失败"); }
    finally { setPending(false); }
  }
  return <div className="auth-screen"><form className="auth-panel" onSubmit={submit}><div className="brand-symbol">M</div><div><h1>{registering ? "接受邀请" : "登录 MindFlow"}</h1><p>{registering ? "创建你的私人知识工作区。" : "继续访问你的项目、资料和知识卡片。"}</p></div>{props.expired && <div className="auth-notice">登录状态已过期，请重新登录。</div>}{error && <div className="auth-error">{error}</div>}<label>邮箱<input type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} /></label><label>密码<input type="password" autoComplete={registering ? "new-password" : "current-password"} minLength={registering ? 10 : 1} required value={password} onChange={(event) => setPassword(event.target.value)} /></label><button className="solid-button" disabled={pending}>{pending ? "请稍候..." : registering ? "创建账号" : "登录"}</button></form></div>;
}

createRoot(document.getElementById("root")!).render(<React.StrictMode><AuthGate /></React.StrictMode>);

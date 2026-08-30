import { FileText, Menu, MessageSquareText, NotebookPen, Pencil, Plus, Trash2, X } from "lucide-react";
import type { Project } from "../../api";

export type WorkspaceView = "library" | "chat" | "notes";

export function ProjectSidebar(props: {
  projects: Project[];
  projectId: string;
  view: WorkspaceView;
  mobileOpen: boolean;
  onProject: (id: string) => void;
  onView: (view: WorkspaceView) => void;
  onCreate: () => void;
  onRename: () => void;
  onDelete: () => void;
  onClose: () => void;
}) {
  const nav = [
    ["library", FileText, "资料库"],
    ["chat", MessageSquareText, "AI 问答"],
    ["notes", NotebookPen, "笔记"],
  ] as const;
  return <>
    <button className={`nav-scrim ${props.mobileOpen ? "visible" : ""}`} onClick={props.onClose} aria-label="关闭导航" />
    <aside className={`sidebar ${props.mobileOpen ? "mobile-open" : ""}`}>
      <header className="brand-row"><span className="brand-symbol">M</span><strong>MindFlow</strong><button className="icon-button mobile-close" onClick={props.onClose} aria-label="关闭导航"><X /></button></header>
      <button className="primary-button full" onClick={props.onCreate}><Plus />新建项目</button>
      <p className="nav-caption">项目</p>
      <div className="project-list">
        {props.projects.map((project) => <button key={project.id} className={project.id === props.projectId ? "active" : ""} onClick={() => props.onProject(project.id)}><span>{project.name.slice(0, 1).toUpperCase()}</span><strong>{project.name}</strong></button>)}
      </div>
      {props.projectId && <div className="project-actions"><button onClick={props.onRename} title="重命名项目"><Pencil />重命名</button><button onClick={props.onDelete} title="删除项目"><Trash2 />删除</button></div>}
      <p className="nav-caption">工作区</p>
      <nav className="workspace-nav">{nav.map(([view, Icon, label]) => <button key={view} className={props.view === view ? "active" : ""} onClick={() => { props.onView(view); props.onClose(); }}><Icon />{label}</button>)}</nav>
    </aside>
  </>;
}

export function MobileHeader(props: { projectName: string; onMenu: () => void }) {
  return <header className="mobile-header"><button className="icon-button" onClick={props.onMenu} aria-label="打开导航"><Menu /></button><strong>{props.projectName || "MindFlow"}</strong></header>;
}

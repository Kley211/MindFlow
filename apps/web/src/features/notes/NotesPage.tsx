import { NotebookPen, Search, Trash2 } from "lucide-react";
import type { Note } from "../../api";

export function NotesPage(props: {
  notes: Note[];
  loading: boolean;
  search: string;
  onSearch: (value: string) => void;
  onUpdate: (note: Note, addition: string) => void;
  onDelete: (note: Note) => void;
}) {
  return <section className="page notes-page"><header className="page-heading"><div><span>学习沉淀</span><h1>笔记</h1><p>保存有价值的回答，并补充自己的理解。</p></div><label className="search-field"><Search /><input value={props.search} onChange={(event) => props.onSearch(event.target.value)} maxLength={200} placeholder="搜索问题、回答或补充" /></label></header>
    {!props.loading && !props.notes.length ? <div className="empty-state"><NotebookPen /><h2>{props.search ? "没有匹配的笔记" : "还没有笔记"}</h2><p>在 AI 回答下点击“保存笔记”后会出现在这里。</p></div> : <div className="note-grid">{props.notes.map((note) => <NoteCard key={note.id} note={note} onUpdate={props.onUpdate} onDelete={props.onDelete} />)}</div>}
  </section>;
}

function NoteCard(props: { note: Note; onUpdate: (note: Note, addition: string) => void; onDelete: (note: Note) => void }) {
  return <article className="note-card"><header><span>{props.note.answer_mode === "general_knowledge" ? "通用知识" : props.note.citations[0]?.document_filename || "项目资料"}</span><button className="icon-button danger" onClick={() => props.onDelete(props.note)} aria-label="删除笔记"><Trash2 /></button></header><h2>{props.note.question}</h2><p>{props.note.answer}</p><label>我的补充<textarea defaultValue={props.note.addition || ""} maxLength={4000} onBlur={(event) => { if (event.currentTarget.value !== (props.note.addition || "")) props.onUpdate(props.note, event.currentTarget.value); }} /></label></article>;
}

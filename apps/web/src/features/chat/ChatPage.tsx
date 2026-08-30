import { BookOpen, Bookmark, Check, ExternalLink, FileText, LoaderCircle, MessageSquarePlus, Send, X } from "lucide-react";
import type { Citation, Document, Message, Session } from "../../api";

export function ChatPage(props: {
  documents: Document[];
  sessions: Session[];
  sessionId: string;
  messages: Message[];
  question: string;
  selectedIds: Set<string>;
  thinking: boolean;
  onQuestion: (value: string) => void;
  onToggleDocument: (id: string) => void;
  onSession: (id: string) => void;
  onNewSession: () => void;
  onSend: (mode?: "knowledge_base" | "general_knowledge", question?: string) => void;
  onSave: (message: Message) => void;
  onCitation: (citation: Citation) => void;
}) {
  const completed = props.documents.filter((item) => item.processing_status === "completed");
  return <section className="chat-layout">
    <aside className="chat-rail"><button className="secondary-button full" onClick={props.onNewSession}><MessageSquarePlus />新会话</button><p className="nav-caption">历史会话</p><div className="session-list">{props.sessions.map((session) => <button className={session.id === props.sessionId ? "active" : ""} key={session.id} onClick={() => props.onSession(session.id)}><strong>{session.title}</strong><span>{new Date(session.updated_at).toLocaleDateString("zh-CN")}</span></button>)}</div><p className="nav-caption">检索范围</p><div className="scope-list"><button className={!props.selectedIds.size ? "active" : ""} onClick={() => Array.from(props.selectedIds).forEach(props.onToggleDocument)}><BookOpen /><span><strong>全部项目资料</strong><small>{completed.length} 份可用资料</small></span></button>{completed.map((document) => <button className={props.selectedIds.has(document.id) ? "active" : ""} key={document.id} onClick={() => props.onToggleDocument(document.id)}><span className="scope-check">{props.selectedIds.has(document.id) && <Check />}</span><span><strong title={document.original_filename}>{document.original_filename}</strong><small>仅限已选资料</small></span></button>)}</div></aside>
    <div className="conversation"><header><div><h1>AI 问答</h1><span>{props.selectedIds.size ? `仅限 ${props.selectedIds.size} 份已选资料` : "全部项目资料"}</span></div></header><div className="message-list">{!props.messages.length && !props.thinking ? <div className="empty-state compact"><MessageSquarePlus /><h2>开始一次资料问答</h2><p>无需选择文件，默认检索当前项目全部已完成资料。</p></div> : props.messages.map((message) => <MessageBubble key={message.id} message={message} onSave={props.onSave} onCitation={props.onCitation} onGeneral={() => props.onSend("general_knowledge", findQuestion(props.messages, message))} />)}{props.thinking && <div className="thinking"><LoaderCircle className="spin" />正在生成回答...</div>}</div><form className="composer" onSubmit={(event) => { event.preventDefault(); props.onSend(); }}><textarea value={props.question} onChange={(event) => props.onQuestion(event.target.value)} placeholder={completed.length ? "输入关于项目资料的问题" : "请先在资料库上传并完成解析"} disabled={!completed.length || props.thinking} maxLength={10000} /><footer><span>{props.selectedIds.size ? "仅检索已选资料" : "检索全部项目资料"}</span><button className="send-button" disabled={!props.question.trim() || props.thinking || !completed.length} aria-label="发送"><Send /></button></footer></form></div>
  </section>;
}

function MessageBubble(props: { message: Message; onSave: (message: Message) => void; onCitation: (citation: Citation) => void; onGeneral: () => void }) {
  const assistant = props.message.role === "assistant";
  return <article className={`message ${props.message.role}`}><div className="message-avatar">{assistant ? "AI" : "你"}</div><div><header><strong>{assistant ? "MindFlow" : "你"}</strong><time>{new Date(props.message.created_at).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}</time></header>{assistant && props.message.answer_mode === "general_knowledge" && <div className="knowledge-disclaimer">以下内容来自模型通用知识，未引用项目资料，请自行核验。</div>}<p>{props.message.content}</p>{assistant && props.message.retrieval_status === "insufficient" && <button className="secondary-button" onClick={props.onGeneral}>使用通用知识回答</button>}{props.message.citations.length > 0 && <div className="citation-list">{props.message.citations.map((citation, index) => <button key={`${citation.document_id}-${index}`} onClick={() => props.onCitation(citation)}><FileText />{citation.document_filename}{citation.page_number ? ` · P${citation.page_number}` : ""}</button>)}</div>}{assistant && props.message.retrieval_status !== "insufficient" && <button className="message-action" onClick={() => props.onSave(props.message)}><Bookmark />保存笔记</button>}</div></article>;
}

function findQuestion(messages: Message[], answer: Message) {
  const index = messages.findIndex((message) => message.id === answer.id);
  for (let cursor = index - 1; cursor >= 0; cursor -= 1) if (messages[cursor].role === "user") return messages[cursor].content;
  return "";
}

export function CitationDrawer(props: { citation: Citation; url: string; onClose: () => void }) {
  return <aside className="citation-drawer"><header><div><span>引用来源</span><strong>{props.citation.document_filename}{props.citation.page_number ? ` · P${props.citation.page_number}` : ""}</strong></div><button className="icon-button" onClick={props.onClose} aria-label="关闭引用"><X /></button></header><iframe title="引用原文" src={props.url} /><footer><span>若浏览器无法预览，请在新窗口打开原文。</span><a className="secondary-button" href={props.url} target="_blank" rel="noreferrer"><ExternalLink />打开原文</a></footer></aside>;
}

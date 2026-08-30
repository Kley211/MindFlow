import { FileText, LoaderCircle, RefreshCw, Trash2, Upload } from "lucide-react";
import type { Document } from "../../api";

export function LibraryPage(props: {
  documents: Document[];
  loading: boolean;
  uploading: boolean;
  onUpload: () => void;
  onDelete: (document: Document) => void;
  onRebuild: (document: Document) => void;
}) {
  return <section className="page library-page">
    <header className="page-heading"><div><span>项目资料</span><h1>资料库</h1><p>上传 PDF、Markdown 或 TXT，解析完成后即可在问答中检索。</p></div><button className="primary-button" onClick={props.onUpload} disabled={props.uploading}>{props.uploading ? <LoaderCircle className="spin" /> : <Upload />}上传资料</button></header>
    {props.loading ? <State icon={<LoaderCircle className="spin" />} title="正在加载资料" /> : !props.documents.length ? <State icon={<FileText />} title="还没有资料" body="上传第一份资料来构建这个项目的知识库。" action={<button className="text-button" onClick={props.onUpload}>上传资料</button>} /> : <div className="document-list">
      {props.documents.map((document) => {
        const job = document.active_job;
        const failedPages = job?.progress.failed_pages || [];
        return <article className="document-row" key={document.id}>
          <span className={`file-icon ${document.document_type}`}><FileText /></span>
          <div className="document-copy"><strong title={document.original_filename}>{document.original_filename}</strong><span>{document.page_count ? `${document.page_count} 页` : formatBytes(document.file_size_bytes)} · {new Date(document.updated_at).toLocaleString("zh-CN")}</span>{job && <div className="job-report"><span>{job.current_stage} · {job.progress.processed_units}/{job.progress.total_units || "?"}</span>{failedPages.length > 0 && <span className="danger-text">失败页：{failedPages.join("、")}</span>}</div>}</div>
          <span className={`status ${document.processing_status}`}>{statusLabel(document.processing_status)}</span>
          <div className="row-actions">{["partial", "failed"].includes(document.processing_status) && <button className="icon-button" onClick={() => props.onRebuild(document)} title="重新构建"><RefreshCw /></button>}<button className="icon-button danger" onClick={() => props.onDelete(document)} title="删除资料"><Trash2 /></button></div>
        </article>;
      })}
    </div>}
  </section>;
}

function State(props: { icon: React.ReactNode; title: string; body?: string; action?: React.ReactNode }) {
  return <div className="empty-state">{props.icon}<h2>{props.title}</h2>{props.body && <p>{props.body}</p>}{props.action}</div>;
}

function statusLabel(value: string) {
  return ({ uploaded: "等待处理", processing: "处理中", completed: "已完成", partial: "部分完成", failed: "失败" } as Record<string, string>)[value] || value;
}

function formatBytes(value: number) {
  return value < 1024 * 1024 ? `${Math.max(1, Math.round(value / 1024))} KB` : `${(value / 1024 / 1024).toFixed(1)} MB`;
}

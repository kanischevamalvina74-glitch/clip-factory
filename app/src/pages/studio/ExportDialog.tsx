import { useEffect, useState } from "react";
import {
  editorApi,
  type ExportInfo,
  type StudioProject,
} from "../../editorApi";
import { I } from "./shared";

// ======================================================================
export function ExportDialog({
  id,
  project,
  onClose,
  onRender,
}: {
  id: string;
  project: StudioProject;
  onClose: () => void;
  onRender: () => Promise<void>;
}) {
  const [info, setInfo] = useState<ExportInfo | null>(null);
  const [copied, setCopied] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const job = project.job;
  const rendering = job?.status === "queued" || job?.status === "rendering";
  const fresh = project.has_video && job?.status === "done";

  useEffect(() => {
    editorApi
      .exportInfo(id)
      .then(setInfo)
      .catch((e: Error) => setErr(e.message));
  }, [id, project.has_video]);

  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  return (
    <div className="st-modal" role="dialog" aria-modal="true" aria-label="Экспорт" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="st-dialog st-col st-g12">
        <div className="st-row">
          <span className="st-b st-f1">Экспорт MP4 · 1080×1920</span>
          <button className="st-btn sq gh s" aria-label="Закрыть" onClick={onClose}>
            <I n="close" size={14} />
          </button>
        </div>
        {err && <div className="st-banner">{err}</div>}
        {rendering ? (
          <div className="st-col st-g8">
            <span className="st-sm">
              {job?.status === "queued" ? "В очереди…" : `Рендер ${Math.round((job?.progress ?? 0) * 100)}%`}
              {job?.stage ? ` · ${job.stage}` : ""}
            </span>
            <div className="st-scrub">
              <i style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }} />
            </div>
          </div>
        ) : (
          <div className="st-row st-g8">
            <button className="st-btn pr" onClick={() => onRender().catch((e: Error) => setErr(e.message))}>
              <I n="film" />
              {project.has_video ? "Пересобрать видео" : "Собрать видео"}
            </button>
            {project.has_video && (
              <a className="st-btn" href={editorApi.videoUrl(id, "full", project.video_mtime ?? project.updated)} download={info?.file}>
                <I n="dl" />
                Скачать MP4
              </a>
            )}
          </div>
        )}
        {job?.status === "error" && <span className="st-xs" style={{ color: "#E5534B" }}>{job.error}</span>}
        {job?.notice && <span className="st-xs st-mu">{job.notice}</span>}
        {project.has_video && !fresh && !rendering && (
          <span className="st-xs st-mu">После последних правок видео стоит пересобрать.</span>
        )}
        <div className="st-col st-g4">
          <span className="st-h">Описание для публикации</span>
          <textarea className="st-input" rows={5} readOnly value={info?.description ?? ""} />
          <div className="st-row st-g8">
            <button
              className="st-btn s"
              disabled={!info}
              onClick={() => {
                if (!info) return;
                void navigator.clipboard?.writeText(info.description).then(() => setCopied(true));
              }}
            >
              {copied ? "Скопировано" : "Скопировать"}
            </button>
            <span className="st-xs st-mu st-f1">
              {info?.attribution.length
                ? "Атрибуция музыки уже в описании — лицензия CC BY требует указать автора."
                : "Атрибуция не нужна."}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

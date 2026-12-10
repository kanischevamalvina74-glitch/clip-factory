import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { modelBadge, modelName } from "../lib/modelLabel";
import type { Job, Project, RenderWorker, Series, Settings, WorkersInfo } from "../types";
import { ConfirmDialog, MoreMenu, RegenerateDialog, StatusPill } from "../ui";
import { Icon } from "../icons";
import { editorApi } from "../editorApi";

type Dialog =
  | { kind: "regen"; p: Project }
  | { kind: "delete"; p: Project }
  | { kind: "delete-series"; s: Series }
  | null;

export default function SeriesPage({
  settings,
  onOpen,
  onCreate,
}: {
  settings: Settings | null;
  onOpen: (id: string) => void;
  onCreate?: () => void;
}) {
  const [dialog, setDialog] = useState<Dialog>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [series, setSeries] = useState<Series[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [workers, setWorkers] = useState<WorkersInfo | null>(null);
  // ролики, что закончили рендер, пока экран открыт, — для праздника «Готово»
  const seen = useRef<Map<string, Job["status"]>>(new Map());
  const [justDone, setJustDone] = useState<Job | null>(null);
  const load = useCallback(() => {
    api.series().then(setSeries).catch(() => undefined);
    api
      .jobs()
      .then((list) => {
        const before = seen.current;
        const fresh = list.find((j) => j.status === "done" && (before.get(j.id) === "rendering" || before.get(j.id) === "queued"));
        if (fresh) setJustDone(fresh);
        seen.current = new Map(list.map((j) => [j.id, j.status]));
        setJobs(list);
      })
      .catch(() => undefined);
    api.workers().then(setWorkers).catch(() => setWorkers(null));
  }, []);

  useEffect(() => {
    load();
    const t = window.setInterval(load, 1500);
    return () => window.clearInterval(t);
  }, [load]);

  async function regenerate(p: Project, hint = "") {
    setActionErr(null);
    await api.regenerate(p.id, hint || undefined);
    load();
  }

  const projects: Project[] = series.flatMap((s) => s.projects);
  const active = jobs.filter((j) => j.status === "queued" || j.status === "rendering");
  const recent = jobs.filter((j) => j.status === "done" || j.status === "error").slice(0, 6);

  return (
    <div className="page with-right">
      <section className="content">
        <header className="page-head">
          <h1>Ролики</h1>
          <span className="badge" title={modelName(settings)}>
            <span className="dot" /> {modelBadge(settings)}
          </span>
        </header>
        <div className="hero">
          <div className="grow">
            <h2>Новый ролик за три шага</h2>
            <p>Тема → шаблон → голос. Остальное сделает Clip Factory.</p>
          </div>
          <button className="btn big" onClick={onCreate}>
            <Icon name="plus" />
            Новый ролик
          </button>
        </div>
        {justDone && (
          <DoneCard
            job={justDone}
            project={projects.find((p) => p.id === justDone.project_id)}
            onOpen={onOpen}
            onMore={onCreate}
            onClose={() => setJustDone(null)}
          />
        )}
        {projects
          .filter((p) => p.status === "generating")
          .slice(0, 3)
          .map((p) => (
            <section key={p.id} className="now" aria-label={`Пишу сценарий «${p.theme ?? p.title}»`}>
              <div className="now-head">
                <div className="grow">
                  <div className="now-title">{p.title || p.theme}</div>
                  <span className="now-stage">ИИ пишет сценарий и подбирает сцены</span>
                </div>
              </div>
              <div className="bar indeterminate">
                <div />
              </div>
            </section>
          ))}
        {active.map((j) => (
          <NowRendering key={j.id} job={j} project={projects.find((p) => p.id === j.project_id)} onOpen={onOpen} />
        ))}

        {projects.length === 0 ? (
          <div className="empty friendly">
            <div className="empty-art" aria-hidden>
              <Icon name="videos" size={40} />
            </div>
            <b>Здесь появятся ваши ролики</b>
            <span>Нажмите «Новый ролик», напишите тему — ИИ сделает сценарий, сцены и озвучку.</span>
          </div>
        ) : (
          series.map((s) => (
            <div key={s.id} className="series-block">
              <div className="series-head">
                <div className="series-title">
                  <span className="theme" title={s.theme}>
                    {s.theme}
                  </span>
                  <span className="faint small">
                    {s.projects.length} видео · {s.length_s} сек
                  </span>
                </div>
                <SeriesBatch s={s} onDone={load} onError={setActionErr} />
                <SeriesTranslate s={s} onDone={load} onError={setActionErr} />
                <MoreMenu
                  label="Действия с серией"
                  items={[
                    {
                      label: "Удалить серию",
                      icon: "trash",
                      danger: true,
                      onSelect: () => setDialog({ kind: "delete-series", s }),
                    },
                  ]}
                />
              </div>
              <div className="grid">
                {s.projects.map((p) => (
                  <Card
                    key={p.id}
                    p={p}
                    onOpen={onOpen}
                    onRegenerate={() => setDialog({ kind: "regen", p })}
                    onRetry={() => void regenerate(p).catch((e: Error) => setActionErr(e.message))}
                    onDelete={() => setDialog({ kind: "delete", p })}
                  />
                ))}
              </div>
            </div>
          ))
        )}
        {actionErr && <div className="form-error">{actionErr}</div>}
      </section>
      <aside className="right">
        <h3>Очередь</h3>
        {active.length === 0 && <div className="muted small">Сейчас ничего не собирается</div>}
        {active.map((j) => (
          <QueueRow key={j.id} j={j} onOpen={onOpen} />
        ))}
        {recent.length > 0 && <h4>Недавние</h4>}
        {recent.map((j) => (
          <QueueRow key={j.id} j={j} onOpen={onOpen} />
        ))}
        {workers && (
          <details className="more">
            <summary>Для опытных: кто рендерит</summary>
            <div className="more-body">
              <WorkersBlock info={workers} jobs={jobs} />
            </div>
          </details>
        )}
      </aside>
      {dialog?.kind === "regen" && (
        <RegenerateDialog title={dialog.p.title} onRun={(hint) => regenerate(dialog.p, hint)} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title="Удалить видео?"
          text={<>Ролик «{dialog.p.title}» будет удалён вместе со сценарием, готовым MP4, записями голоса и загруженной музыкой. Отменить нельзя.</>}
          confirm="Удалить видео"
          onConfirm={async () => {
            await api.deleteProject(dialog.p.id);
            load();
          }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "delete-series" && (
        <ConfirmDialog
          title="Удалить серию?"
          text={<>Серия «{dialog.s.theme}» и все её ролики ({dialog.s.projects.length}) будут удалены вместе с готовыми видео и записями. Отменить нельзя.</>}
          confirm="Удалить серию"
          onConfirm={async () => {
            await api.deleteSeries(dialog.s.id);
            load();
          }}
          onClose={() => setDialog(null)}
        />
      )}
    </div>
  );
}

/** Пакетные действия серии: отрендерить все ролики и скачать архив (MP4 + обложки + описания). */
export function SeriesBatch({
  s,
  onDone,
  onError,
}: {
  s: Series & { projects: Project[] };
  onDone: () => void;
  onError: (msg: string | null) => void;
}) {
  const [busy, setBusy] = useState(false);
  const ready = s.projects.filter((p) => p.has_video).length;
  const left = s.projects.filter((p) => p.script && !p.has_video && p.status !== "queued" && p.status !== "rendering").length;
  const renderAll = async () => {
    setBusy(true);
    onError(null);
    try {
      await editorApi.renderSeries(s.id);
      onDone();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="row" style={{ gap: 8 }}>
      {left > 0 && (
        <button className="btn small" disabled={busy} onClick={() => void renderAll()}>
          {busy ? "Ставлю в очередь…" : `Отрендерить ${left === s.projects.length ? "все" : `оставшиеся (${left})`}`}
        </button>
      )}
      {ready > 0 && (
        <a
          className="btn small"
          href={editorApi.seriesZipUrl(s.id)}
          download
          title="MP4, обложки JPG и описания к публикации одним архивом"
        >
          Скачать архив · {ready} из {s.projects.length}
        </a>
      )}
    </div>
  );
}

/** Перевод серии: новая серия на выбранном языке, сценарии переводит та же модель, что их пишет. */
export function SeriesTranslate({
  s,
  onDone,
  onError,
}: {
  s: Series & { projects: Project[] };
  onDone: () => void;
  onError: (msg: string | null) => void;
}) {
  const [langs, setLangs] = useState<{ id: string; name: string; voice: string }[]>([]);
  const [lang, setLang] = useState("en");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    editorApi
      .translateLangs()
      .then((r) => setLangs(r.langs))
      .catch(() => setLangs([]));
  }, []);
  if (!langs.length || !s.projects.some((p) => p.script)) return null;
  const go = async () => {
    setBusy(true);
    onError(null);
    setNote(null);
    try {
      const r = await editorApi.translateSeries(s.id, lang);
      if (!r.voice_installed) {
        const name = langs.find((l) => l.id === lang)?.name ?? lang;
        setNote(`Перевод идёт. Для озвучки скачайте голос языка «${name}» в «Настройках» → «Голоса».`);
      }
      onDone();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="row" style={{ gap: 6 }}>
      <select aria-label="Язык перевода" value={lang} onChange={(e) => setLang(e.target.value)} disabled={busy}>
        {langs.map((l) => (
          <option key={l.id} value={l.id}>
            {l.name}
          </option>
        ))}
      </select>
      <button className="btn small" disabled={busy} onClick={() => void go()} title="Новая серия с переводом всех роликов">
        {busy ? "Перевожу…" : "Перевести"}
      </button>
      {note && <span className="faint small">{note}</span>}
    </div>
  );
}

function Card({
  p,
  onOpen,
  onRegenerate,
  onRetry,
  onDelete,
}: {
  p: Project;
  onOpen: (id: string) => void;
  onRegenerate: () => void;
  onRetry: () => void;
  onDelete: () => void;
}) {
  const canPreview = !!p.script && p.script.scenes.length > 0;
  const generating = p.status === "generating";
  const rendering = p.status === "rendering";
  const failed = p.status === "error";
  return (
    <div className="card">
      <div className="thumb">
        {canPreview ? (
          <img src={api.previewUrl(p.id, 0, Math.round(p.updated))} alt="" loading="lazy" />
        ) : failed ? (
          <div className="thumb-empty err">Не получилось</div>
        ) : (
          <div className="thumb-empty">Пишу сценарий…</div>
        )}
        <StatusPill status={p.status} progress={p.progress} />
      </div>
      <div className="card-body">
        <div className="card-title-row">
          <div className="card-title" title={p.title}>
            {p.title}
          </div>
          <MoreMenu
            label="Действия с видео"
            items={[
              { label: "Открыть в редакторе", icon: "cursor", disabled: !p.script, onSelect: () => onOpen(p.id) },
              { label: "Перегенерировать", icon: "regenerate", disabled: generating || rendering, onSelect: onRegenerate },
              { label: "Удалить видео", icon: "trash", danger: true, sep: true, onSelect: onDelete },
            ]}
          />
        </div>
        <div className="card-meta">
          {p.script && !failed
            ? `${p.script.scenes.length} сцен · ${Math.round(p.script.scenes.reduce((a, s) => a + s.duration_s, 0))} с`
            : ""}
        </div>
        {failed && p.error && (
          <div className="card-error" title={p.error}>
            {p.error}
          </div>
        )}
        {failed ? (
          <div className="card-actions">
            <button className="btn primary small" disabled={generating} onClick={onRetry}>
              <Icon name="regenerate" />
              Перегенерировать
            </button>
          </div>
        ) : (
          <button className="btn ghost full" disabled={!p.script} onClick={() => onOpen(p.id)}>
            Открыть
          </button>
        )}
      </div>
    </div>
  );
}

/** Кто рендерит очередь: встроенный воркер ядра и отдельные `python -m clipfactory worker`. */
export function WorkersBlock({ info, jobs, now = Date.now() / 1000 }: { info: WorkersInfo; jobs: Job[]; now?: number }) {
  const title = (jid: string | null) => (jid ? (jobs.find((j) => j.id === jid)?.title ?? "ролик") : null);
  const stuck = info.queued > 0 && info.alive === 0;
  return (
    <section className="workers" aria-label="Воркеры рендера">
      <h4>Воркеры · {info.alive} из {info.workers.length}</h4>
      {stuck && (
        <div className="form-error small">
          {info.queued} в очереди, но ни один воркер не отвечает. Запустите ядро без CLIPFACTORY_EXTERNAL_WORKERS или отдельный
          воркер: python -m clipfactory worker
        </div>
      )}
      {info.workers.length === 0 && !stuck && <div className="muted small">Воркеры ещё не отмечались</div>}
      {info.workers.map((w) => (
        <WorkerRow key={w.id} w={w} job={title(w.job)} now={now} />
      ))}
    </section>
  );
}

function ago(s: number): string {
  if (s < 60) return "только что";
  if (s < 3600) return `${Math.round(s / 60)} мин назад`;
  return `${Math.round(s / 3600)} ч назад`;
}

function WorkerRow({ w, job, now }: { w: RenderWorker; job: string | null; now: number }) {
  const name = w.id.startsWith("local-") ? "Встроенный в ядро" : w.host || w.id;
  return (
    <div className="worker-row" title={`${w.id} · pid ${w.pid}`}>
      <div className="row gap-s">
        <span className={"status-dot" + (w.alive ? "" : " off")} />
        <span className="queue-title">{name}</span>
      </div>
      <div className="faint small">
        {w.alive ? (job ? `рендерит «${job}»` : "свободен") : `не отвечает · ${ago(now - w.seen)}`} · потоков {w.threads} · готово{" "}
        {w.jobs_done}
      </div>
    </div>
  );
}

function QueueRow({ j, onOpen }: { j: Job; onOpen: (id: string) => void }) {
  return (
    <button className="queue-row" onClick={() => onOpen(j.project_id)}>
      <div className="queue-title">{j.title}</div>
      <StatusPill status={j.status} progress={j.progress} inline />
      {j.status === "rendering" && (
        <div className="bar">
          <div style={{ width: `${Math.round(j.progress * 100)}%` }} />
        </div>
      )}
    </button>
  );
}

const STAGE_FALLBACK: Record<string, string> = { queued: "Жду своей очереди", rendering: "Рисую кадры и собираю видео" };

function eta(s: number): string {
  if (s < 60) return "меньше минуты";
  return `≈${Math.round(s / 60)} мин`;
}

/** «Сейчас делаю»: этап от ядра (если сообщает), прогресс и кадры сцен — текущая подсвечена примерно по прогрессу. */
export function NowRendering({ job, project, onOpen }: { job: Job; project?: Project; onOpen: (id: string) => void }) {
  const scenes = project?.script?.scenes.length ?? 0;
  const cur = Math.min(scenes - 1, Math.floor(job.progress * scenes));
  const pct = Math.round(job.progress * 100);
  return (
    <section className="now" aria-label={`Собираю «${job.title ?? project?.title ?? "ролик"}»`}>
      <div className="now-head">
        <div className="grow">
          <div className="now-title">{job.title ?? project?.title ?? "Ролик"}</div>
          <span className="now-stage">
            {job.stage || STAGE_FALLBACK[job.status] || "Собираю"}
            {job.eta_s != null ? ` · осталось ${eta(job.eta_s)}` : ""}
          </span>
        </div>
        <b className="now-pct">{job.status === "rendering" ? `${pct}%` : ""}</b>
        <button className="btn small" onClick={() => onOpen(job.project_id)}>
          Открыть
        </button>
      </div>
      <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
        <div style={{ width: `${Math.max(3, pct)}%` }} />
      </div>
      {project && scenes > 0 && (
        <div className="now-frames">
          {project.script!.scenes.map((_, i) => (
            <img
              key={i}
              className={i < cur ? "done" : i === cur && job.status === "rendering" ? "cur" : ""}
              src={api.previewUrl(project.id, i, Math.round(project.updated))}
              alt={`Сцена ${i + 1}`}
              loading="lazy"
            />
          ))}
        </div>
      )}
    </section>
  );
}

const CONFETTI = ["#a78bfa", "#e879f9", "#22d3ee", "#facc15", "#34d399", "#f472b6"];

/** Ролик готов: конфетти (если система не просит меньше движения) и три главных действия. */
export function DoneCard({
  job,
  project,
  onOpen,
  onMore,
  onClose,
}: {
  job: Job;
  project?: Project;
  onOpen: (id: string) => void;
  onMore?: () => void;
  onClose: () => void;
}) {
  const [note, setNote] = useState<string | null>(null);
  const url = api.videoUrl(job.project_id, Math.round(project?.updated ?? Date.now() / 1000));
  const title = job.title ?? project?.title ?? "ролик";
  async function share() {
    setNote(null);
    try {
      if (navigator.share) {
        const blob = await fetch(url).then((r) => r.blob());
        const file = new File([blob], `${title}.mp4`, { type: "video/mp4" });
        if (navigator.canShare?.({ files: [file] })) await navigator.share({ files: [file], title });
        else await navigator.share({ title, url });
      } else {
        await navigator.clipboard.writeText(url);
        setNote("Ссылка на видео скопирована");
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") setNote("Не получилось поделиться — скачайте файл и отправьте его");
    }
  }
  return (
    <section className="done-card" aria-label="Ролик готов">
      <div className="confetti" aria-hidden>
        {Array.from({ length: 24 }, (_, i) => (
          <i
            key={i}
            style={{
              left: `${(i * 41) % 100}%`,
              background: CONFETTI[i % CONFETTI.length],
              animationDelay: `${(i % 8) * 0.08}s`,
            }}
          />
        ))}
      </div>
      {project?.script?.scenes.length ? <img className="done-thumb" src={api.previewUrl(project.id, 0, Math.round(project.updated))} alt="" /> : null}
      <div className="grow" style={{ minWidth: 200 }}>
        <h3 className="row gap">
          <Icon name="sparkle" size={20} />
          Готово!
        </h3>
        <div className="muted">«{title}» собран и ждёт вас.</div>
        {note && <div className="faint small">{note}</div>}
      </div>
      <div className="done-actions">
        <a className="btn primary" href={url} download={`${title}.mp4`}>
          <Icon name="download" />
          Скачать
        </a>
        <button className="btn" onClick={() => void share()}>
          <Icon name="share" />
          Поделиться
        </button>
        <button className="btn" onClick={() => onOpen(job.project_id)}>
          Открыть
        </button>
        {onMore && (
          <button className="btn ghost" onClick={onMore}>
            <Icon name="plus" />
            Сделать ещё
          </button>
        )}
        <button className="icon-btn" aria-label="Закрыть" onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
    </section>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { voiceLang } from "../lib/langs";
import { modelBadge, modelName } from "../lib/modelLabel";
import type { Job, Project, RenderWorker, Series, Settings, WorkersInfo } from "../types";
import { ConfirmDialog, MoreMenu, RegenerateDialog, StatusPill } from "../ui";
import { useVoices } from "../audio";
import { Icon } from "../icons";
import { editorApi } from "../editorApi";
import type { Character } from "../types";
import { StoryboardDialog } from "./StoryboardImport";

const COUNTS = [1, 3, 5, 10];
const LENGTHS = [15, 30, 45, 60];

// последний выбор «сколько видео» и длительности запоминается, чтобы чип совпадал с тем, что вы создавали
function stored(key: string, list: number[], dflt: number): number {
  const v = Number(window.localStorage.getItem(key));
  return list.includes(v) ? v : dflt;
}

type Dialog =
  | { kind: "regen"; p: Project }
  | { kind: "delete"; p: Project }
  | { kind: "delete-series"; s: Series }
  | null;

export default function SeriesPage({ settings, onOpen }: { settings: Settings | null; onOpen: (id: string) => void }) {
  const [theme, setTheme] = useState("");
  const [count, setCountRaw] = useState(() => stored("cf.series.count", COUNTS, 3));
  const [length, setLengthRaw] = useState(() => stored("cf.series.length", LENGTHS, 30));
  const setCount = (n: number) => {
    setCountRaw(n);
    window.localStorage.setItem("cf.series.count", String(n));
  };
  const setLength = (n: number) => {
    setLengthRaw(n);
    window.localStorage.setItem("cf.series.length", String(n));
  };
  const [dialog, setDialog] = useState<Dialog>(null);
  const [storyboard, setStoryboard] = useState(false);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const submitting = useRef(false);
  const [voice, setVoice] = useState<string>("");
  const { info: voicesInfo } = useVoices(false);
  const voiceOptions: { id: string; label: string }[] = [
    { id: "", label: "Голос: по умолчанию" },
    ...(voicesInfo?.catalog ?? []).filter((v) => v.installed && voiceLang(v) === "ru").map((v) => ({ id: v.id, label: `Голос: ${v.name}` })),
    { id: "none", label: "Без голоса" },
  ];
  const voiceLabel = voiceOptions.find((o) => o.id === voice)?.label ?? "Голос: по умолчанию";
  const [charId, setCharId] = useState<string>("");
  const [chars, setChars] = useState<Character[]>([]);
  useEffect(() => {
    api.characters().then(setChars).catch(() => undefined);
  }, []);
  const charLabel = chars.find((c) => c.id === charId)?.name;
  const [series, setSeries] = useState<Series[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const [workers, setWorkers] = useState<WorkersInfo | null>(null);
  const load = useCallback(() => {
    api.series().then(setSeries).catch(() => undefined);
    api.jobs().then(setJobs).catch(() => undefined);
    api.workers().then(setWorkers).catch(() => setWorkers(null));
  }, []);

  useEffect(() => {
    load();
    const t = window.setInterval(load, 1500);
    return () => window.clearInterval(t);
  }, [load]);

  async function create() {
    if (theme.trim().length < 2 || submitting.current) return; // защита от двойного запуска (Ctrl+↵ и кнопка)
    submitting.current = true;
    setBusy(true);
    setErr(null);
    try {
      await api.createSeries({
        theme: theme.trim(),
        count,
        length_s: length,
        voice: voice || undefined,
        character: charId ? { character_id: charId } : undefined,
      });
      setTheme("");
      load();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  async function regenerate(p: Project, hint = "") {
    setActionErr(null);
    await api.regenerate(p.id, hint || undefined);
    load();
  }

  const cycle = <T,>(list: T[], v: T) => list[(list.indexOf(v) + 1) % list.length];
  const projects: Project[] = series.flatMap((s) => s.projects);
  const active = jobs.filter((j) => j.status === "queued" || j.status === "rendering");
  const recent = jobs.filter((j) => j.status === "done" || j.status === "error").slice(0, 6);

  return (
    <div className="page with-right">
      <section className="content">
        <header className="page-head">
          <h1>Серии</h1>
          <span className="badge" title={modelName(settings)}>
            <span className="dot" /> {modelBadge(settings)}
          </span>
        </header>
        <div className="prompt-box">
          <textarea
            value={theme}
            placeholder="Опишите тему серии: например, «5 привычек, которые помогают учить Python каждый день»"
            onChange={(e) => setTheme(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void create();
            }}
          />
          <div className="prompt-row">
            <div className="chips">
              <button className="chip" title="Сколько видео будет в новой серии" onClick={() => setCount(cycle(COUNTS, count))}>
                <Icon name="series" size={14} />
                {count} видео
              </button>
              <button className="chip" onClick={() => setLength(cycle(LENGTHS, length))}>
                {length} сек
              </button>
              <label className={"chip chip-select" + (voice && voice !== "none" ? " on" : "")} title="Голос для серии">
                {voiceLabel}
                <select value={voice} onChange={(e) => setVoice(e.target.value)} aria-label="Голос">
                  {voiceOptions.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className={"chip chip-select" + (charId ? " on" : "")} title="Персонаж для всех роликов серии">
                <Icon name="character" size={14} />
                {charLabel ? `Персонаж: ${charLabel}` : "Без персонажа"}
                <select value={charId} onChange={(e) => setCharId(e.target.value)} aria-label="Персонаж">
                  <option value="">Без персонажа</option>
                  {chars.map((c) => (
                    <option key={c.id} value={c.id ?? ""}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <span className="row gap">
              <button
                className="btn ghost"
                title="Ролик по готовой таблице «секунды | визуал | действие | озвучка | титр»"
                onClick={() => setStoryboard(true)}
              >
                <Icon name="storyboard" size={14} />
                Вставить раскадровку
              </button>
              <kbd>Ctrl ↵</kbd>
              <button className="btn primary" disabled={busy || theme.trim().length < 2} onClick={() => void create()}>
                <Icon name="sparkle" />
                {busy ? "Создаю…" : "Сгенерировать серию"}
              </button>
            </span>
          </div>
          {err && <div className="form-error">{err}</div>}
        </div>

        {projects.length === 0 ? (
          <div className="empty">Пока пусто. Опишите тему — ИИ напишет сценарии, а вы откроете любой ролик в редакторе.</div>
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
        <h3>Очередь рендера</h3>
        {active.length === 0 && <div className="muted small">Очередь пуста</div>}
        {active.map((j) => (
          <QueueRow key={j.id} j={j} onOpen={onOpen} />
        ))}
        {recent.length > 0 && <h4>Недавние</h4>}
        {recent.map((j) => (
          <QueueRow key={j.id} j={j} onOpen={onOpen} />
        ))}
        {workers && <WorkersBlock info={workers} jobs={jobs} />}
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
      {storyboard && (
        <StoryboardDialog
          onClose={() => {
            setStoryboard(false);
            load();
          }}
          onCreated={(p) => onOpen(p.id)}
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

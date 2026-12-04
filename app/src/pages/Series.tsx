import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { modelBadge, modelName } from "../App";
import type { Job, Project, Series, Settings } from "../types";
import { StatusPill } from "../ui";
import { useVoices } from "../audio";
import { Icon } from "../icons";
import type { Character } from "../types";

const COUNTS = [1, 3, 5, 10];
const LENGTHS = [15, 30, 45, 60];

export default function SeriesPage({ settings, onOpen }: { settings: Settings | null; onOpen: (id: string) => void }) {
  const [theme, setTheme] = useState("");
  const [count, setCount] = useState(3);
  const [length, setLength] = useState(30);
  const [voice, setVoice] = useState<string>("");
  const { info: voicesInfo } = useVoices(false);
  const voiceOptions: { id: string; label: string }[] = [
    { id: "", label: "Голос: по умолчанию" },
    ...(voicesInfo?.catalog ?? []).filter((v) => v.installed).map((v) => ({ id: v.id, label: `Голос: ${v.name}` })),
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

  const load = useCallback(() => {
    api.series().then(setSeries).catch(() => undefined);
    api.jobs().then(setJobs).catch(() => undefined);
  }, []);

  useEffect(() => {
    load();
    const t = window.setInterval(load, 1500);
    return () => window.clearInterval(t);
  }, [load]);

  async function create() {
    if (theme.trim().length < 2) return;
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
      setBusy(false);
    }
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
              <button className="chip" onClick={() => setCount(cycle(COUNTS, count))}>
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
              <div className="series-title">
                {s.theme} <span className="faint small">{s.projects.length} видео · {s.length_s} сек</span>
              </div>
              <div className="grid">
                {s.projects.map((p) => (
                  <Card key={p.id} p={p} onOpen={onOpen} />
                ))}
              </div>
            </div>
          ))
        )}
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
      </aside>
    </div>
  );
}

function Card({ p, onOpen }: { p: Project; onOpen: (id: string) => void }) {
  const canPreview = !!p.script && p.script.scenes.length > 0;
  return (
    <div className="card">
      <div className="thumb">
        {canPreview ? (
          <img src={api.previewUrl(p.id, 0, Math.round(p.updated))} alt="" loading="lazy" />
        ) : (
          <div className="thumb-empty">{p.status === "error" ? "Ошибка" : "Пишу сценарий…"}</div>
        )}
        <StatusPill status={p.status} progress={p.progress} />
      </div>
      <div className="card-body">
        <div className="card-title" title={p.title}>
          {p.title}
        </div>
        <div className="card-meta">
          {p.script ? `${p.script.scenes.length} сцен · ${Math.round(p.script.scenes.reduce((a, s) => a + s.duration_s, 0))} с` : ""}
        </div>
        {p.status === "error" && p.error && <div className="form-error small">{p.error}</div>}
        <button className="btn ghost full" disabled={!p.script} onClick={() => onOpen(p.id)}>
          Открыть
        </button>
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

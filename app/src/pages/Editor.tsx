import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { modelBadge } from "../App";
import { ANIMATION_LABELS, TEMPLATE_LABELS } from "../types";
import type { Animation, Project, Scene, Script, Settings, TemplateId } from "../types";
import { Field, StatusPill } from "../ui";

const STEPS = ["Сценарий", "Сцены", "Озвучка", "Рендер"];
const ICONS = ["circle", "square", "triangle", "star", "ring", "bolt"];

interface ChatMsg {
  role: "user" | "ai";
  text: string;
}

export default function EditorPage({
  id,
  settings,
  onBack,
  onSettings,
}: {
  id: string;
  settings: Settings | null;
  onBack: () => void;
  onSettings: (s: Settings) => void;
}) {
  const [project, setProject] = useState<Project | null>(null);
  const [script, setScript] = useState<Script | null>(null);
  const [step, setStep] = useState(1);
  const [sel, setSelRaw] = useState(0);
  const [tab, setTab] = useState<"chat" | "inspector">("chat");
  const [bust, setBust] = useState(Date.now());
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [showVideo, setShowVideo] = useState(false);
  const dirty = useRef(false);
  const setSel = (i: number) => {
    setSelRaw(i);
    setShowVideo(false);
  };
  const saveTimer = useRef<number | undefined>(undefined);

  const refresh = useCallback(
    (withScript: boolean) =>
      api
        .project(id)
        .then((p) => {
          setProject(p);
          if (withScript && p.script) setScript(p.script);
          return p;
        })
        .catch((e: Error) => {
          setErr(e.message);
          return null;
        }),
    [id],
  );

  useEffect(() => {
    void refresh(true).then((p) => {
      if (p?.has_video) {
        setStep(4);
        setShowVideo(true);
      } else if (p?.script) setStep(2);
    });
  }, [refresh]);

  // опрос статуса рендера
  useEffect(() => {
    if (!project || !["queued", "rendering", "generating"].includes(project.status)) return;
    const t = window.setInterval(() => {
      void refresh(project.status === "generating").then((p) => {
        if (p?.status === "done") {
          setBust(Date.now());
          setShowVideo(true);
        }
      });
    }, 1000);
    return () => window.clearInterval(t);
  }, [project, refresh]);

  const save = useCallback(
    async (s: Script) => {
      setSaving(true);
      try {
        const p = await api.saveProject(id, { script: s, title: s.title });
        setProject(p);
        setBust(Date.now());
        dirty.current = false;
        setErr(null);
      } catch (e) {
        setErr((e as Error).message);
      } finally {
        setSaving(false);
      }
    },
    [id],
  );

  function update(next: Script) {
    setScript(next);
    dirty.current = true;
    setShowVideo(false);
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => void save(next), 700);
  }

  function updateScene(i: number, patch: Partial<Scene>) {
    if (!script) return;
    update({ ...script, scenes: script.scenes.map((s, k) => (k === i ? { ...s, ...patch } : s)) });
  }

  function moveScene(i: number, d: number) {
    if (!script) return;
    const j = i + d;
    if (j < 0 || j >= script.scenes.length) return;
    const scenes = [...script.scenes];
    [scenes[i], scenes[j]] = [scenes[j], scenes[i]];
    update({ ...script, scenes });
    setSel(j);
  }

  function removeScene(i: number) {
    if (!script || script.scenes.length <= 1) return;
    update({ ...script, scenes: script.scenes.filter((_, k) => k !== i) });
    setSel(Math.max(0, i - 1));
  }

  function addScene() {
    if (!script) return;
    const s: Scene = { template: "icon_text", duration_s: 3, text: "Новая сцена", animation: "auto" };
    update({ ...script, scenes: [...script.scenes, s] });
    setSel(script.scenes.length);
  }

  async function render() {
    if (!script) return;
    window.clearTimeout(saveTimer.current);
    if (dirty.current) await save(script);
    try {
      await api.render(id);
      setStep(4);
      void refresh(false);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  if (!project) return <div className="page pad">{err ?? "Загрузка…"}</div>;
  if (!script)
    return (
      <div className="page pad">
        <button className="btn ghost" onClick={onBack}>
          ← Серии
        </button>
        <p>{project.status === "error" ? project.error : "ИИ пишет сценарий…"}</p>
      </div>
    );

  const total = script.scenes.reduce((a, s) => a + s.duration_s, 0);
  const cur = script.scenes[Math.min(sel, script.scenes.length - 1)];
  const busy = project.status === "queued" || project.status === "rendering";

  return (
    <div className="editor">
      <header className="editor-head">
        <button className="btn ghost" onClick={onBack}>
          ← Серии
        </button>
        <input
          className="title-input"
          value={script.title}
          onChange={(e) => update({ ...script, title: e.target.value })}
        />
        <div className="steps">
          {STEPS.map((s, i) => (
            <button key={s} className={"step" + (step === i + 1 ? " active" : "")} onClick={() => setStep(i + 1)}>
              <span className="step-n">{i + 1}</span> {s}
            </button>
          ))}
        </div>
        <span className="save-state">{saving ? "Сохраняю…" : dirty.current ? "Изменено" : "Сохранено"}</span>
        <button className="btn primary" disabled={busy} onClick={() => void render()}>
          {busy ? (project.status === "queued" ? "В очереди…" : `Рендер ${Math.round(project.progress * 100)}%`) : "Рендер MP4"}
        </button>
      </header>
      {err && <div className="banner error">{err}</div>}

      <div className="editor-body">
        <div className="preview-col">
          <div className="phone">
            {showVideo && project.has_video ? (
              <video key={bust} src={api.videoUrl(id, bust)} controls autoPlay loop playsInline />
            ) : (
              <img src={api.previewUrl(id, Math.min(sel, script.scenes.length - 1), bust)} alt="Превью сцены" />
            )}
          </div>
          <div className="preview-meta">
            {project.has_video && (
              <button className="btn ghost small" onClick={() => setShowVideo(!showVideo)}>
                {showVideo ? "Кадр сцены" : "Видео"}
              </button>
            )}
            <span className="muted small">
              1080×1920 · 30 fps · {total.toFixed(1)} с
            </span>
          </div>
        </div>

        <div className="center-col">
          {step === 1 && (
            <div className="stack">
              <h3>Сценарий</h3>
              {script.scenes.map((s, i) => (
                <div key={i} className={"script-row" + (i === sel ? " sel" : "")} onClick={() => setSel(i)}>
                  <div className="scene-num">{i + 1}</div>
                  <div className="stack grow">
                    <input value={s.text} onChange={(e) => updateScene(i, { text: e.target.value })} />
                    <input
                      value={s.subtext ?? ""}
                      placeholder="Подпись (необязательно)"
                      onChange={(e) => updateScene(i, { subtext: e.target.value || null })}
                    />
                    {(s.template === "bullets" || s.template === "bar_chart") && (
                      <textarea
                        rows={3}
                        value={(s.items ?? []).join("\n")}
                        placeholder={s.template === "bar_chart" ? "Подпись: число — по строке" : "Пункт — по строке"}
                        onChange={(e) => updateScene(i, { items: e.target.value.split("\n") })}
                      />
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {step === 2 && (
            <div className="stack">
              <div className="row between">
                <h3>Сцены</h3>
                <button className="btn ghost small" onClick={addScene}>
                  + Сцена
                </button>
              </div>
              {script.scenes.map((s, i) => (
                <div key={i} className={"scene-card" + (i === sel ? " sel" : "")} onClick={() => setSel(i)}>
                  <img className="scene-thumb" src={api.previewUrl(id, i, bust)} alt="" loading="lazy" />
                  <div className="stack grow">
                    <div className="row between">
                      <span className="scene-title">
                        {i + 1}. {s.text}
                      </span>
                      <span className="row gap-s">
                        <button className="icon-btn" title="Выше" onClick={() => moveScene(i, -1)}>
                          ↑
                        </button>
                        <button className="icon-btn" title="Ниже" onClick={() => moveScene(i, 1)}>
                          ↓
                        </button>
                        <button className="icon-btn" title="Удалить" onClick={() => removeScene(i)}>
                          ✕
                        </button>
                      </span>
                    </div>
                    <div className="row gap wrap">
                      <Field label="Шаблон">
                        <select
                          value={s.template}
                          onChange={(e) => updateScene(i, { template: e.target.value as TemplateId })}
                        >
                          {Object.entries(TEMPLATE_LABELS).map(([k, v]) => (
                            <option key={k} value={k}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <Field label="Анимация">
                        <select
                          value={s.animation ?? "auto"}
                          onChange={(e) => updateScene(i, { animation: e.target.value as Animation })}
                        >
                          {Object.entries(ANIMATION_LABELS).map(([k, v]) => (
                            <option key={k} value={k}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <Field label="Длительность, с">
                        <input
                          type="number"
                          min={1.5}
                          max={15}
                          step={0.5}
                          value={s.duration_s}
                          onChange={(e) =>
                            updateScene(i, { duration_s: Math.min(15, Math.max(1.5, Number(e.target.value) || 3)) })
                          }
                        />
                      </Field>
                      {s.template === "icon_text" && (
                        <Field label="Иконка">
                          <select value={s.icon ?? ""} onChange={(e) => updateScene(i, { icon: e.target.value || null })}>
                            <option value="">Авто</option>
                            {ICONS.map((x) => (
                              <option key={x} value={x}>
                                {x}
                              </option>
                            ))}
                          </select>
                        </Field>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {step === 3 && (
            <VoiceStep
              project={project}
              script={script}
              settings={settings}
              onScene={updateScene}
              onProject={setProject}
            />
          )}

          {step === 4 && (
            <div className="stack">
              <h3>Рендер</h3>
              <div className="render-box">
                <StatusPill status={project.status} progress={project.progress} inline />
                {project.status === "rendering" && (
                  <div className="bar big">
                    <div style={{ width: `${Math.round(project.progress * 100)}%` }} />
                  </div>
                )}
                {project.job?.status === "error" && <div className="form-error">{project.job.error}</div>}
                <p className="muted small">
                  MP4 H.264, 1080×1920, 30 кадров/с. Рендер идёт локально на этом компьютере.
                </p>
                <div className="row gap">
                  <button className="btn primary" disabled={busy} onClick={() => void render()}>
                    {project.has_video ? "Перерендерить" : "Рендер MP4"}
                  </button>
                  {project.has_video && (
                    <a className="btn ghost" href={api.videoUrl(id, bust)} download={`${script.title}.mp4`}>
                      Скачать MP4
                    </a>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        <aside className="right-panel">
          <div className="tabs">
            <button className={"tab" + (tab === "chat" ? " active" : "")} onClick={() => setTab("chat")}>
              Чат
            </button>
            <button className={"tab" + (tab === "inspector" ? " active" : "")} onClick={() => setTab("inspector")}>
              Инспектор
            </button>
          </div>
          {tab === "chat" ? (
            <ChatPanel
              id={id}
              settings={settings}
              onScript={(p) => {
                setProject(p);
                if (p.script) setScript(p.script);
                setBust(Date.now());
                setShowVideo(false);
              }}
            />
          ) : (
            <Inspector
              settings={settings}
              onSaved={(s) => {
                onSettings(s);
                setBust(Date.now());
              }}
            />
          )}
        </aside>
      </div>

      <Timeline script={script} sel={sel} onSel={setSel} hasMusic={!!project.music_path} total={total} />
      {cur && <span className="sr-only">{cur.text}</span>}
    </div>
  );
}

function Timeline({
  script,
  sel,
  onSel,
  hasMusic,
  total,
}: {
  script: Script;
  sel: number;
  onSel: (i: number) => void;
  hasMusic: boolean;
  total: number;
}) {
  return (
    <div className="timeline">
      <div className="track">
        <span className="track-label">Сцены</span>
        <div className="track-lane">
          {script.scenes.map((s, i) => (
            <button
              key={i}
              className={"clip" + (i === sel ? " sel" : "")}
              style={{ flexGrow: s.duration_s }}
              onClick={() => onSel(i)}
              title={`${TEMPLATE_LABELS[s.template]} · ${s.duration_s} с`}
            >
              {i + 1}. {TEMPLATE_LABELS[s.template]}
            </button>
          ))}
        </div>
      </div>
      <div className="track">
        <span className="track-label">Голос</span>
        <div className="track-lane">
          {script.scenes.map((s, i) => (
            <div key={i} className={"clip vo" + (s.voiceover ? "" : " off")} style={{ flexGrow: s.duration_s }} />
          ))}
        </div>
      </div>
      <div className="track">
        <span className="track-label">Музыка</span>
        <div className="track-lane">
          <div className={"clip music" + (hasMusic ? "" : " off")} style={{ flexGrow: 1 }}>
            {hasMusic ? "Музыка" : "нет"}
          </div>
        </div>
      </div>
      <div className="ruler">
        {Array.from({ length: Math.floor(total / 5) + 1 }, (_, k) => (
          <span key={k} style={{ left: `${((k * 5) / total) * 100}%` }}>
            {k * 5}с
          </span>
        ))}
      </div>
    </div>
  );
}

function VoiceStep({
  project,
  script,
  settings,
  onScene,
  onProject,
}: {
  project: Project;
  script: Script;
  settings: Settings | null;
  onScene: (i: number, p: Partial<Scene>) => void;
  onProject: (p: Project) => void;
}) {
  const [msg, setMsg] = useState<string | null>(null);
  const engine = settings?.tts.engine ?? "none";
  return (
    <div className="stack">
      <h3>Озвучка</h3>
      <div className="muted small">
        Движок: {engine === "piper" ? "Piper (локально)" : "без озвучки"} — меняется в разделе «Голоса». Если поле
        пустое, диктор прочитает текст сцены.
      </div>
      {script.scenes.map((s, i) => (
        <Field key={i} label={`${i + 1}. ${s.text}`}>
          <textarea
            rows={2}
            value={s.voiceover ?? ""}
            placeholder="Текст закадрового голоса"
            onChange={(e) => onScene(i, { voiceover: e.target.value || null })}
          />
        </Field>
      ))}
      <h3>Музыка</h3>
      <div className="row gap">
        <label className="btn ghost">
          {project.music_path ? "Заменить файл" : "Загрузить музыку"}
          <input
            type="file"
            accept="audio/*"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f)
                api
                  .uploadMusic(project.id, f)
                  .then((p) => {
                    onProject(p);
                    setMsg(`Загружено: ${f.name}`);
                  })
                  .catch((er: Error) => setMsg(er.message));
            }}
          />
        </label>
        {project.music_path && (
          <button className="btn ghost" onClick={() => void api.removeMusic(project.id).then(onProject)}>
            Убрать музыку
          </button>
        )}
      </div>
      {msg && <div className="muted small">{msg}</div>}
      <div className="muted small">Используйте только музыку, на которую у вас есть права.</div>
    </div>
  );
}

function ChatPanel({ id, settings, onScript }: { id: string; settings: Settings | null; onScript: (p: Project) => void }) {
  const [msgs, setMsgs] = useState<ChatMsg[]>([
    { role: "ai", text: "Напишите, что поменять в сценарии: «сделай хук острее», «добавь сцену с цифрами», «короче на 10 секунд»." },
  ]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  async function send() {
    const m = text.trim();
    if (!m || busy) return;
    setMsgs((x) => [...x, { role: "user", text: m }]);
    setText("");
    setBusy(true);
    try {
      const r = await api.chat(id, m);
      onScript(r.project);
      setMsgs((x) => [...x, { role: "ai", text: r.reply }]);
    } catch (e) {
      setMsgs((x) => [...x, { role: "ai", text: "Не получилось: " + (e as Error).message }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="chat">
      <div className="chat-model muted small">{modelBadge(settings)}</div>
      <div className="chat-log">
        {msgs.map((m, i) => (
          <div key={i} className={"msg " + m.role}>
            {m.text}
          </div>
        ))}
        {busy && <div className="msg ai muted">Думаю…</div>}
      </div>
      <div className="chat-input">
        <textarea
          rows={2}
          value={text}
          placeholder="Попросите ИИ изменить сценарий"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <button className="btn primary" disabled={busy || !text.trim()} onClick={() => void send()}>
          ➤
        </button>
      </div>
    </div>
  );
}

export function Inspector({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const [err, setErr] = useState<string | null>(null);
  if (!settings) return <div className="muted pad">Нет связи с ядром</div>;
  const b = settings.brand;
  const set = (patch: Partial<typeof b>) =>
    api
      .saveSettings({ brand: patch })
      .then(onSaved)
      .catch((e: Error) => setErr(e.message));
  const colors: [keyof typeof b, string][] = [
    ["background", "Фон"],
    ["background2", "Фон (низ градиента)"],
    ["accent", "Акцент"],
    ["text", "Текст"],
    ["muted", "Подписи"],
  ];
  return (
    <div className="stack pad">
      <h4>Бренд</h4>
      {colors.map(([k, label]) => (
        <label key={k} className="color-row">
          <input type="color" value={String(b[k] ?? "#000000")} onChange={(e) => void set({ [k]: e.target.value })} />
          <span>{label}</span>
          <code>{String(b[k])}</code>
        </label>
      ))}
      <Field label="Шрифт">
        <select value={b.font} onChange={(e) => void set({ font: e.target.value })}>
          <option value="Montserrat">Montserrat (встроенный, OFL)</option>
        </select>
      </Field>
      <Field label="Логотип">
        <div className="row gap">
          <label className="btn ghost small">
            {b.logo_path ? "Заменить" : "Загрузить"}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) api.uploadLogo(f).then(onSaved).catch((er: Error) => setErr(er.message));
              }}
            />
          </label>
          {b.logo_path && (
            <button className="btn ghost small" onClick={() => void api.removeLogo().then(onSaved)}>
              Убрать
            </button>
          )}
        </div>
      </Field>
      <h4>Голос</h4>
      <Field label="Озвучка">
        <select
          value={settings.tts.engine}
          onChange={(e) =>
            api
              .saveSettings({ tts: { engine: e.target.value } })
              .then(onSaved)
              .catch((er: Error) => setErr(er.message))
          }
        >
          <option value="none">Без озвучки</option>
          <option value="piper">Piper (локально)</option>
        </select>
      </Field>
      {err && <div className="form-error">{err}</div>}
    </div>
  );
}

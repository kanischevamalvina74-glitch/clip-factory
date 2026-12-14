import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { modelBadge } from "../lib/modelLabel";
import { AI_TEMPLATES, ANIMATION_LABELS, TEMPLATE_LABELS } from "../types";
import type { Animation, Project, Scene, Script, Settings, TemplateId } from "../types";
import { TranslateDialog } from "./TranslateDialog";
import { ConfirmDialog, Field, MoreMenu, RegenerateDialog, StatusPill } from "../ui";
import { MusicPicker, musicLabel, useMusic, VoicePicker } from "../audio";
import { Icon } from "../icons";
import type { Character, CharacterUse } from "../types";
import { RecordingEditor } from "../myvoice";
import { LiveSection, RenderProgress } from "../live";
import { CardsEditor, StepsEditor, withTemplate } from "./sceneLayouts";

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
  onMontage,
}: {
  id: string;
  settings: Settings | null;
  onBack: () => void;
  onSettings: (s: Settings) => void;
  onMontage?: () => void;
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
  const [dialog, setDialog] = useState<"regen" | "delete" | "translate" | null>(null);
  const dirty = useRef(false);
  const { tracks } = useMusic();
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

  function setScene(i: number, next: Scene) {
    if (!script) return;
    update({ ...script, scenes: script.scenes.map((s, k) => (k === i ? next : s)) });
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

  async function regenerate(hint: string) {
    window.clearTimeout(saveTimer.current);
    dirty.current = false;
    const p = await api.regenerate(id, hint || undefined);
    setProject(p);
    setShowVideo(false);
    setStep(2);
    setErr(null);
  }

  const dialogs = project && (
    <>
      {dialog === "regen" && (
        <RegenerateDialog title={project.title} onRun={regenerate} onClose={() => setDialog(null)} />
      )}
      {dialog === "translate" && project && (
        <TranslateDialog id={project.id} title={project.title} onDone={onBack} onClose={() => setDialog(null)} />
      )}
      {dialog === "delete" && (
        <ConfirmDialog
          title="Удалить видео?"
          text={<>Ролик «{project.title}» будет удалён вместе со сценарием, готовым MP4, записями голоса и загруженной музыкой. Отменить нельзя.</>}
          confirm="Удалить видео"
          onConfirm={async () => {
            window.clearTimeout(saveTimer.current);
            dirty.current = false;
            await api.deleteProject(id);
            onBack();
          }}
          onClose={() => setDialog(null)}
        />
      )}
    </>
  );
  const generating = project?.status === "generating";
  const menu = (
    <MoreMenu
      label="Действия с видео"
      items={[
        {
          label: "Перегенерировать",
          icon: "regenerate",
          disabled: generating || project?.status === "rendering",
          onSelect: () => setDialog("regen"),
        },
        {
          label: "Перевести на другой язык",
          icon: "duplicate",
          disabled: generating || !script,
          onSelect: () => setDialog("translate"),
        },
        { label: "Удалить видео", icon: "trash", danger: true, sep: true, onSelect: () => setDialog("delete") },
      ]}
    />
  );

  if (!project) return <div className="page pad">{err ?? "Загрузка…"}</div>;
  if (!script)
    return (
      <div className="page pad">
        <div className="row gap">
          <button className="btn ghost" onClick={onBack}>
            <Icon name="back" /> Ролики
          </button>
          <span className="grow" />
          {menu}
        </div>
        <div className="stack" style={{ marginTop: 16, maxWidth: 560 }}>
          <p className={project.status === "error" ? "form-error" : "muted"}>
            {project.status === "error" ? project.error : "ИИ пишет сценарий…"}
          </p>
          {project.status === "error" && (
            <span>
              <button className="btn primary" onClick={() => void regenerate("").catch((e: Error) => setErr(e.message))}>
                <Icon name="regenerate" />
                Перегенерировать
              </button>
            </span>
          )}
          {err && <div className="form-error">{err}</div>}
        </div>
        {dialogs}
      </div>
    );

  const total = script.scenes.reduce((a, s) => a + s.duration_s, 0);
  const cur = script.scenes[Math.min(sel, script.scenes.length - 1)];
  const busy = project.status === "queued" || project.status === "rendering";

  return (
    <div className="editor">
      <header className="editor-head">
        <button className="btn ghost" onClick={onBack}>
          <Icon name="back" /> Ролики
        </button>
        <div className="head-sep" />
        <input
          className="title-input"
          value={script.title}
          onChange={(e) => update({ ...script, title: e.target.value })}
        />
        <div className="steps">
          {STEPS.map((s, i) => (
            <button key={s} className={"step" + (step === i + 1 ? " active" : "")} onClick={() => setStep(i + 1)}>
              <span className="step-n">{i + 1}</span>
              {s}
            </button>
          ))}
        </div>
        <span className="save-state">
          {generating ? "Пишу сценарий…" : saving ? "Сохраняю…" : dirty.current ? "Изменено" : "Сохранено"}
        </span>
        {onMontage && (
          <button className="btn" disabled={generating} onClick={onMontage} title="Таймлайн, формат, субтитры, музыка">
            <Icon name="music" />
            Монтаж
          </button>
        )}
        <button className="btn primary" disabled={busy || generating} onClick={() => void render()}>
          <Icon name="render" />
          {busy ? (project.status === "queued" ? "В очереди…" : `Рендер ${Math.round(project.progress * 100)}%`) : "Рендер MP4"}
        </button>
        {menu}
      </header>
      {err && <div className="banner error">{err}</div>}
      {project.status === "error" && project.error && (
        <div className="banner error row gap">
          <span className="grow">{project.error}</span>
          {project.job?.status !== "error" && (
            <button className="btn small" onClick={() => setDialog("regen")}>
              <Icon name="regenerate" />
              Перегенерировать
            </button>
          )}
        </div>
      )}
      {dialogs}

      <div className="editor-body">
        <div className="center-col">
          {step === 1 && (
            <>
              <div className="panel-head">
                Сценарий <span className="faint small">{script.scenes.length} сцен</span>
              </div>
              <div className="panel-body">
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
                    {s.template === "step_map" && (
                      <StepsEditor steps={s.steps ?? []} onChange={(steps) => updateScene(i, { steps })} />
                    )}
                    {s.template === "card_grid" && (
                      <CardsEditor projectId={id} cards={s.cards ?? []} onChange={(cards) => updateScene(i, { cards })} />
                    )}
                  </div>
                </div>
              ))}
              </div>
            </>
          )}

          {step === 2 && (
            <>
              <div className="panel-head">
                Сцены
                <button className="btn ghost small" onClick={addScene}>
                  <Icon name="plus" size={14} /> Сцена
                </button>
              </div>
              <div className="panel-body">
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
                          <Icon name="up" size={14} />
                        </button>
                        <button className="icon-btn" title="Ниже" onClick={() => moveScene(i, 1)}>
                          <Icon name="down" size={14} />
                        </button>
                        <button className="icon-btn" title="Удалить" onClick={() => removeScene(i)}>
                          <Icon name="close" size={14} />
                        </button>
                      </span>
                    </div>
                    <div className="row gap wrap">
                      <Field label="Шаблон">
                        <select
                          value={s.template}
                          onChange={(e) => setScene(i, withTemplate(s, e.target.value as TemplateId))}
                        >
                          <optgroup label="ИИ выбирает сам">
                            {AI_TEMPLATES.map((k) => (
                              <option key={k} value={k}>
                                {TEMPLATE_LABELS[k]}
                              </option>
                            ))}
                          </optgroup>
                          <optgroup label="Из шаблонов роликов">
                            {(Object.keys(TEMPLATE_LABELS) as TemplateId[])
                              .filter((k) => !AI_TEMPLATES.includes(k))
                              .map((k) => (
                                <option key={k} value={k}>
                                  {TEMPLATE_LABELS[k]}
                                </option>
                              ))}
                          </optgroup>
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
            </>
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
            <>
              <div className="panel-head">Рендер</div>
              <div className="panel-body">
              <div className="render-box">
                <StatusPill status={project.status} progress={project.progress} inline />
                {project.status === "rendering" && (
                  <div className="bar big">
                    <div style={{ width: `${Math.round(project.progress * 100)}%` }} />
                  </div>
                )}
                {project.job?.status === "error" && <div className="form-error">{project.job.error}</div>}
                <RenderProgress project={project} onChange={() => void refresh(false)} />
                <p className="muted small">
                  MP4 H.264, 1080×1920, 30 кадров/с. Рендер идёт локально на этом компьютере.
                </p>
                <div className="row gap">
                  <button className="btn primary" disabled={busy} onClick={() => void render()}>
                    {project.has_video ? "Перерендерить" : "Рендер MP4"}
                  </button>
                  {project.has_video && (
                    <a className="btn" href={api.videoUrl(id, bust)} download={`${script.title}.mp4`}>
                      <Icon name="download" /> Скачать MP4
                    </a>
                  )}
                </div>
              </div>
              </div>
            </>
          )}
        </div>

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
              <div className="segmented">
                <button className={!showVideo ? "on" : ""} onClick={() => setShowVideo(false)}>
                  Кадр сцены
                </button>
                <button className={showVideo ? "on" : ""} onClick={() => setShowVideo(true)}>
                  <Icon name="play" size={12} /> Видео
                </button>
              </div>
            )}
            <span className="faint small">
              9:16 · 1080×1920 · 30 fps · {total.toFixed(1)} с
            </span>
          </div>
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
              project={project}
              onProject={setProject}
              settings={settings}
              onSaved={(s) => {
                onSettings(s);
                setBust(Date.now());
              }}
            />
          )}
        </aside>
      </div>

      <Timeline
        script={script}
        sel={sel}
        onSel={setSel}
        music={musicLabel(project, tracks)}
        character={project.character?.character_id ? "Персонаж" : null}
        total={total}
      />
      {cur && <span className="sr-only">{cur.text}</span>}
    </div>
  );
}

function Timeline({
  script,
  sel,
  onSel,
  music,
  character,
  total,
}: {
  script: Script;
  sel: number;
  onSel: (i: number) => void;
  music: string | null;
  character: string | null;
  total: number;
}) {
  const startOf = (i: number) => script.scenes.slice(0, i).reduce((a, s) => a + s.duration_s, 0);
  const step = total > 40 ? 10 : 5;
  return (
    <div className="timeline">
      <div className="tl-head">
        Таймлайн <span className="faint small">{total.toFixed(1)} с</span>
      </div>
      <div className="tl-grid">
        <div className="tl-labels">
          <div />
          <div>Сцены</div>
          <div>Голос</div>
          <div>Персонаж</div>
          <div>Музыка</div>
        </div>
        <div className="tl-lanes">
          <div className="ruler">
            {Array.from({ length: Math.floor(total / step) + 1 }, (_, k) => (
              <span key={k} style={{ left: `${((k * step) / total) * 100}%` }}>
                {k * step} с
              </span>
            ))}
          </div>
          <div className="track">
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
            <div className="track-lane">
              {script.scenes.map((s, i) => (
                <div key={i} className={"clip vo" + (s.voiceover ? "" : " off")} style={{ flexGrow: s.duration_s }} />
              ))}
            </div>
          </div>
          <div className="track">
            <div className="track-lane">
              <div className={"clip char" + (character ? "" : " off")} style={{ flexGrow: 1 }}>
                {character ? "Персонаж · рот под голос, жесты по сценам" : "нет"}
              </div>
            </div>
          </div>
          <div className="track">
            <div className="track-lane">
              <div className={"clip music" + (music ? "" : " off")} style={{ flexGrow: 1 }} title={music ?? ""}>
                {music ?? "нет"}
              </div>
            </div>
          </div>
          <div className="playhead" style={{ left: `calc(${(startOf(sel) / (total || 1)) * 100}% + 8px)` }} />
        </div>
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
  return (
    <>
    <div className="panel-head">Озвучка</div>
    <div className="panel-body" style={{ gap: 8 }}>
      <VoicePicker project={project} onProject={onProject} />
      {project.audio?.voice_id === "recorded" && (
        <RecordingEditor project={project} script={script} onProject={onProject} />
      )}
      <div className="muted small">Если поле пустое, диктор прочитает текст сцены.</div>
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
      <h4>Музыка</h4>
      <MusicPicker project={project} onProject={onProject} defaultVolume={settings?.tts.music_volume ?? 0.18} />
    </div>
    </>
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
      <div className="chat-model faint small">
        <span className="dot" /> {modelBadge(settings)}
      </div>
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
        <button className="btn primary" title="Отправить" disabled={busy || !text.trim()} onClick={() => void send()}>
          <Icon name="send" />
        </button>
      </div>
    </div>
  );
}

export function Inspector({
  project,
  onProject,
  settings,
  onSaved,
}: {
  project?: Project;
  onProject?: (p: Project) => void;
  settings: Settings | null;
  onSaved: (s: Settings) => void;
}) {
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
    <div className="scroll">
      {project && onProject && <CharacterSection project={project} onProject={onProject} />}
      {project && onProject && <LiveSection project={project} onProject={onProject} />}
      <div className="section">
      <div className="section-title">Бренд</div>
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
      {err && <div className="form-error">{err}</div>}
      </div>
      {project && onProject && (
        <>
          <div className="section">
            <div className="section-title">Голос</div>
            <VoicePicker project={project} onProject={onProject} />
          </div>
          <div className="section">
            <div className="section-title">Музыка</div>
            <MusicPicker project={project} onProject={onProject} defaultVolume={settings.tts.music_volume} />
          </div>
        </>
      )}
    </div>
  );
}

const PLACEMENTS: [CharacterUse["placement"], string][] = [
  ["left", "Слева"],
  ["bottom", "Снизу"],
  ["right", "Справа"],
];
const SIZES: [CharacterUse["size"], string][] = [
  ["s", "S"],
  ["m", "M"],
  ["l", "L"],
];

function CharacterSection({ project, onProject }: { project: Project; onProject: (p: Project) => void }) {
  const [list, setList] = useState<Character[]>([]);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.characters().then(setList).catch(() => undefined);
  }, []);
  const use: CharacterUse = {
    character_id: null,
    placement: "right",
    size: "m",
    framing: "full",
    gestures: true,
    ...(project.character ?? {}),
  };
  const save = (patch: Partial<CharacterUse>) =>
    api
      .saveProjectCharacter(project.id, { ...use, ...patch })
      .then(onProject)
      .catch((e: Error) => setErr(e.message));
  const on = !!use.character_id;
  return (
    <div className="section">
      <div className="section-title">Персонаж</div>
      <select value={use.character_id ?? ""} onChange={(e) => void save({ character_id: e.target.value || null })}>
        <option value="">Без персонажа</option>
        {list.map((c) => (
          <option key={c.id} value={c.id ?? ""}>
            {c.name}
          </option>
        ))}
      </select>
      {list.length === 0 && <div className="faint small">Соберите персонажа в разделе «Персонаж».</div>}
      {on && (
        <>
          <div className="prop-row">
            <span>Место</span>
            <div className="segmented">
              {PLACEMENTS.map(([k, v]) => (
                <button key={k} className={use.placement === k ? "on" : ""} onClick={() => void save({ placement: k })}>
                  {v}
                </button>
              ))}
            </div>
          </div>
          <div className="prop-row">
            <span>Размер</span>
            <div className="segmented">
              {SIZES.map(([k, v]) => (
                <button key={k} className={use.size === k ? "on" : ""} onClick={() => void save({ size: k })}>
                  {v}
                </button>
              ))}
            </div>
          </div>
          <div className="prop-row">
            <span>Кадр</span>
            <div className="segmented">
              <button className={use.framing === "full" ? "on" : ""} onClick={() => void save({ framing: "full" })}>
                В рост
              </button>
              <button className={use.framing === "half" ? "on" : ""} onClick={() => void save({ framing: "half" })}>
                По пояс
              </button>
            </div>
          </div>
          <label className="check-row">
            <input type="checkbox" checked={use.gestures} onChange={(e) => void save({ gestures: e.target.checked })} />
            Жесты: привет в начале, показ на текст, кивки
          </label>
        </>
      )}
      {err && <div className="form-error">{err}</div>}
    </div>
  );
}

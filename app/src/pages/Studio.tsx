// Монтаж ролика — макет E2: слева панели (Формат, Шаблоны, Текст, Музыка, Персонаж, Стикеры, Переходы, Эффекты)
// и ИИ-режиссёр, в центре плеер, справа свойства субтитров/выбранного элемента, снизу многодорожечный таймлайн.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Character, Settings } from "../types";
import {
  editorApi,
  type CaptionStyle,
  type EditorMeta,
  type ProjectEdit,
  type Sticker,
  type StudioProject,
  type StudioSettings,
  type TLWord,
  type Timeline,
} from "../editorApi";
import { I, Toggle, Seg, RAIL, MAX_SCENES, clamp, sameJSON, speechOf, normEdit, type PanelId, type Sel, type Doc, type TrackId } from "./studio/shared";
import { FormatPanel, TemplatesPanel, TextPanel, MusicPanel, CharacterPanel, StickersPanel } from "./studio/panels";
import { Player } from "./studio/Player";
import { RightPanel } from "./studio/RightPanel";
import { TimelineView } from "./studio/Timeline";
import { ExportDialog } from "./studio/ExportDialog";
import { TranslateDialog } from "./TranslateDialog";
import { HookPanel } from "./studio/HookPanel";
import { PlatformPanel } from "./studio/safezones";
import { CoverPanel } from "./studio/CoverPanel";
import { BrollPanel } from "./studio/BrollPanel";
import { MotionPanel } from "./studio/MotionPanel";
import "../studio.css";


// ======================================================================
export default function StudioPage({
  id,
  settings,
  coreError,
  onBack,
  onScript,
  onCharacter,
}: {
  id: string;
  settings: Settings | null;
  coreError: string | null;
  onBack: () => void;
  onScript: () => void;
  onCharacter: () => void;
}) {
  const [project, setProject] = useState<StudioProject | null>(null);
  const [meta, setMeta] = useState<EditorMeta | null>(null);
  const [tl, setTl] = useState<Timeline | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const undo = useRef<Doc[]>([]);
  const redo = useRef<Doc[]>([]);
  const [, force] = useState(0);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "error">("saved");
  const [err, setErr] = useState<string | null>(null);
  const [panel, setPanel] = useState<PanelId>("format");
  const [sel, setSel] = useState<Sel>({ kind: "none" });
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const [volume, setVolume] = useState(0.8);
  const [snap, setSnap] = useState(true);
  const [tool, setTool] = useState<"select" | "cut">("select");
  const [pps, setPps] = useState(0); // пикселей на секунду; 0 — вписать
  const [hidden, setHidden] = useState<Record<TrackId, boolean>>({} as Record<TrackId, boolean>);
  const [locked, setLocked] = useState<Record<TrackId, boolean>>({} as Record<TrackId, boolean>);
  const [muted, setMuted] = useState<Record<string, boolean>>({});
  const [exportOpen, setExportOpen] = useState(false);
  const [translateOpen, setTranslateOpen] = useState(false);
  const [showSafe, setShowSafe] = useState(true);
  const [fmtOpen, setFmtOpen] = useState(false);
  const [aiReply, setAiReply] = useState<string | null>(null);
  const [aiBusy, setAiBusy] = useState<string | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const syncTimer = useRef<number | null>(null);
  const synced = useRef<Doc | null>(null);
  const pending = useRef<Doc | null>(null);

  // ---------- загрузка ----------
  const loadTimeline = useCallback(async () => {
    try {
      setTl(await editorApi.timeline(id));
    } catch (e) {
      setErr((e as Error).message);
    }
  }, [id]);

  const adopt = useCallback((p: StudioProject, words: TLWord[] | null | undefined, keepHistory = true) => {
    setProject(p);
    if (!p.script) return;
    const edit = normEdit(p.edit);
    const d: Doc = { edit, script: p.script, words: words === undefined ? null : words };
    synced.current = d;
    setDoc(d);
    if (!keepHistory) {
      undo.current = [];
      redo.current = [];
    }
  }, []);

  useEffect(() => {
    let off = false;
    Promise.all([editorApi.project(id), editorApi.meta()])
      .then(async ([p, m]) => {
        if (off) return;
        setMeta(m);
        let words: TLWord[] | null = null;
        if (p.script) {
          const tline = await editorApi.timeline(id);
          if (off) return;
          setTl(tline);
          if (tline.words_custom) words = tline.words;
        }
        adopt(p, words, false);
      })
      .catch((e: Error) => setErr(e.message));
    api
      .characters()
      .then((c) => !off && setChars(c))
      .catch(() => undefined);
    return () => {
      off = true;
    };
  }, [id, adopt]);

  // опрос рендера (полного и предпросмотра)
  const busyJob =
    project &&
    ([project.job?.status, project.preview_job?.status].some((s) => s === "queued" || s === "rendering") ||
      project.status === "generating");
  useEffect(() => {
    if (!busyJob) return;
    const h = window.setInterval(async () => {
      try {
        const p = await editorApi.project(id);
        setProject(p);
        if (p.preview_job?.status === "done" || p.job?.status === "done") void loadTimeline();
        if (p.script && !doc) adopt(p, null, false);
      } catch {
        /* ядро перезапускается */
      }
    }, 1000);
    return () => window.clearInterval(h);
  }, [busyJob, id, loadTimeline, adopt, doc]);

  // ---------- синхронизация документа с ядром ----------
  const flush = useCallback(async () => {
    const next = pending.current;
    const prev = synced.current;
    if (!next || !prev) return;
    pending.current = null;
    setSaveState("saving");
    try {
      let p: StudioProject | null = null;
      if (!sameJSON(next.script, prev.script)) p = await editorApi.saveScript(id, next.script);
      const { words: _w, ...editNoWords } = next.edit;
      const { words: _pw, ...prevNoWords } = prev.edit;
      void _w;
      void _pw;
      if (!sameJSON(editNoWords, prevNoWords)) p = await editorApi.saveEdit(id, editNoWords);
      if (!sameJSON(next.words, prev.words)) {
        p = next.words ? await editorApi.saveWords(id, next.words) : await editorApi.resetWords(id);
      }
      synced.current = next;
      if (p) setProject(p);
      setSaveState(pending.current ? "saving" : "saved");
      await loadTimeline();
    } catch (e) {
      setSaveState("error");
      setErr((e as Error).message);
    }
  }, [id, loadTimeline]);

  const schedule = useCallback(
    (d: Doc) => {
      pending.current = d;
      setSaveState("saving");
      if (syncTimer.current) window.clearTimeout(syncTimer.current);
      syncTimer.current = window.setTimeout(() => void flush(), 350);
    },
    [flush],
  );

  const commit = useCallback(
    (fn: (d: Doc) => Doc) => {
      setDoc((cur) => {
        if (!cur) return cur;
        const next = fn(cur);
        if (sameJSON(next, cur)) return cur;
        undo.current.push(cur);
        if (undo.current.length > 100) undo.current.shift();
        redo.current = [];
        schedule(next);
        return next;
      });
    },
    [schedule],
  );

  const setEdit = useCallback(
    (patch: Partial<ProjectEdit>) => commit((d) => ({ ...d, edit: { ...d.edit, ...patch } })),
    [commit],
  );
  const setCaps = useCallback(
    (patch: Partial<CaptionStyle>) => commit((d) => ({ ...d, edit: { ...d.edit, captions: { ...d.edit.captions, ...patch } } })),
    [commit],
  );

  const doUndo = useCallback(() => {
    setDoc((cur) => {
      const prev = undo.current.pop();
      if (!cur || !prev) return cur;
      redo.current.push(cur);
      schedule(prev);
      return prev;
    });
    force((x) => x + 1);
  }, [schedule]);
  const doRedo = useCallback(() => {
    setDoc((cur) => {
      const nx = redo.current.pop();
      if (!cur || !nx) return cur;
      undo.current.push(cur);
      schedule(nx);
      return nx;
    });
    force((x) => x + 1);
  }, [schedule]);

  // ответы ИИ-режиссёра и шаблонов приходят с сервера целиком — кладём в историю как один шаг
  const adoptServer = useCallback(
    (p: StudioProject) => {
      setDoc((cur) => {
        if (cur) {
          undo.current.push(cur);
          redo.current = [];
        }
        const d: Doc = { edit: normEdit(p.edit), script: p.script ?? cur!.script, words: null };
        synced.current = d;
        return d;
      });
      setProject(p);
      void loadTimeline();
    },
    [loadTimeline],
  );

  // ---------- длительность и плеер ----------
  const total = tl?.total ?? doc?.script.scenes.reduce((a, s) => a + s.duration_s, 0) ?? 0;
  const tClamped = clamp(t, 0, Math.max(0, total - 0.01));
  // сцена для панели вставок: выбранная на таймлайне, иначе та, что под плеером
  const curScene =
    sel.kind === "scene"
      ? sel.i
      : (tl?.scenes.find((s) => tClamped >= s.start && tClamped < s.start + s.duration)?.index ??
        Math.max(0, (tl?.scenes.length ?? 1) - 1));

  const previewFresh =
    !!project?.preview_mtime &&
    project.preview_job?.status === "done" &&
    (project.preview_job as unknown as { updated?: number }).updated !== undefined &&
    ((project.preview_job as unknown as { updated: number }).updated ?? 0) + 0.5 >= (project.updated ?? 0) &&
    saveState === "saved";

  // ---------- клавиатура ----------
  const deleteSel = useCallback(() => {
    if (sel.kind === "sticker") {
      commit((d) => ({ ...d, edit: { ...d.edit, stickers: d.edit.stickers.filter((s) => s.id !== sel.id) } }));
      setSel({ kind: "none" });
    } else if (sel.kind === "word" && tl) {
      commit((d) => {
        const ws = (d.words ?? tl.words).filter((_, i) => i !== sel.i);
        return { ...d, words: ws };
      });
      setSel({ kind: "none" });
    } else if (sel.kind === "scene" && doc && doc.script.scenes.length > 1) {
      commit((d) => ({ ...d, script: { ...d.script, scenes: d.script.scenes.filter((_, i) => i !== sel.i) }, words: null }));
      setSel({ kind: "none" });
    }
  }, [sel, commit, tl, doc]);

  const cutAt = useCallback(
    (time: number) => {
      if (!tl || !doc) return;
      const sc = tl.scenes.find((s) => time > s.start + 0.4 && time < s.start + s.duration - 0.4);
      if (!sc || doc.script.scenes.length >= MAX_SCENES) return;
      const local = time - sc.start;
      commit((d) => {
        const s = d.script.scenes[sc.index];
        const words = speechOf(s).split(/\s+/).filter(Boolean);
        const k = clamp(Math.round((words.length * local) / sc.duration), 1, Math.max(1, words.length - 1));
        const a = { ...s, duration_s: clamp(local, 1.5, 15), voiceover: words.slice(0, k).join(" ") || s.voiceover };
        const b = {
          ...s,
          duration_s: clamp(sc.duration - local, 1.5, 15),
          voiceover: words.slice(k).join(" ") || s.voiceover,
        };
        const scenes = [...d.script.scenes];
        scenes.splice(sc.index, 1, a, b);
        return { ...d, script: { ...d.script, scenes }, words: null };
      });
    },
    [tl, doc, commit],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) doRedo();
        else doUndo();
      } else if (mod && e.key.toLowerCase() === "y") {
        e.preventDefault();
        doRedo();
      } else if (e.key === " ") {
        e.preventDefault();
        setPlaying((p) => !p);
      } else if (e.key === "ArrowLeft") {
        setPlaying(false);
        setT((x) => Math.max(0, x - (e.shiftKey ? 1 : 1 / 30)));
      } else if (e.key === "ArrowRight") {
        setPlaying(false);
        setT((x) => Math.min(total, x + (e.shiftKey ? 1 : 1 / 30)));
      } else if (e.key === "Delete" || e.key === "Backspace") {
        deleteSel();
      } else if (e.key.toLowerCase() === "s" && !mod) {
        cutAt(tClamped);
      } else if (e.key.toLowerCase() === "v" && !mod) {
        setTool("select");
      } else if (e.key.toLowerCase() === "c" && !mod) {
        setTool("cut");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [doUndo, doRedo, deleteSel, cutAt, tClamped, total]);

  // ---------- действия ----------
  const runDirector = async (action: string, extra = "") => {
    setAiBusy(action);
    setErr(null);
    try {
      await flush();
      const r = await editorApi.director(id, action, extra);
      setAiReply(r.reply);
      adoptServer(r.project);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setAiBusy(null);
    }
  };

  const applyTemplate = async (tid: string, rewrite: boolean) => {
    setAiBusy("tpl:" + tid);
    setErr(null);
    try {
      await flush();
      const r = await editorApi.applyTemplate(id, tid, rewrite);
      setAiReply(r.reply);
      adoptServer(r.project);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setAiBusy(null);
    }
  };

  const buildPreview = async () => {
    try {
      await flush();
      await editorApi.render(id, "preview");
      setProject(await editorApi.project(id));
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  // хук: меняется только первая сцена; правленые слова её субтитров больше не совпадают с текстом
  const applyHook = (text: string, voiceover: string) =>
    commit((d) => {
      const [s0, ...rest] = d.script.scenes;
      if (!s0) return d;
      const words = d.words ? d.words.filter((w) => w.scene !== 0) : null;
      return {
        ...d,
        script: { ...d.script, scenes: [{ ...s0, text, voiceover, role: "hook" }, ...rest] },
        words: words && words.length ? words : null,
      };
    });

  const afterAudio = async (p: StudioProject) => {
    setProject(p);
    await loadTimeline();
  };

  // ---------- экран ----------
  if (!project || !meta) {
    return (
      <div className="st-root st-center">
        {err || coreError ? <div className="st-banner">{err || coreError}</div> : <span className="st-mu">Загрузка…</span>}
      </div>
    );
  }
  if (!project.script || !doc) {
    return (
      <div className="st-root st-center">
        <div className="st-empty">
          <b>{project.status === "generating" ? "Пишу сценарий…" : "Сценария пока нет"}</b>
          <span className="st-mu">Монтаж откроется, когда сценарий будет готов.</span>
          <div className="st-row st-g8">
            <button className="st-btn" onClick={onBack}>
              <I n="back" /> Ролики
            </button>
            <button className="st-btn pr" onClick={onScript}>
              <I n="doc" /> Сценарий
            </button>
          </div>
        </div>
      </div>
    );
  }

  const edit = doc.edit;
  const fmtName = edit.format ? meta.formats.find((f) => f.id === edit.format)?.name : null;
  const words = doc.words ?? tl?.words ?? [];

  return (
    <div className="st-root">
      {/* ---------- верхняя панель ---------- */}
      <header className="st-tb">
        <div className="st-logo">
          <I n="film" />
        </div>
        <b>Clip Factory</b>
        <nav className="st-row st-g8 st-mu st-crumbs" aria-label="Навигация">
          <button className="st-link" onClick={onBack}>
            <I n="back" />
            Ролики
          </button>
          <span className="st-mu2">/</span>
          <span className="st-title" title={doc.script.title}>
            {doc.script.title}
          </span>
        </nav>
        <div className="st-row st-g4" style={{ marginLeft: 16 }}>
          <button className="st-btn sq gh" title="Отменить (Ctrl+Z)" disabled={!undo.current.length} onClick={doUndo}>
            <I n="undo" />
          </button>
          <button className="st-btn sq gh" title="Повторить (Ctrl+Shift+Z)" disabled={!redo.current.length} onClick={doRedo}>
            <I n="redo" />
          </button>
        </div>
        <div className="st-f1" />
        <button className="st-btn gh" onClick={onScript} title="Тексты сцен, озвучка, персонаж, «Живые сцены»">
          <I n="doc" />
          Сценарий и озвучка
        </button>
        <div className="st-pop-wrap">
          <button className="st-btn" onClick={() => setFmtOpen((o) => !o)} aria-expanded={fmtOpen}>
            <I n="split" />
            Формат: {fmtName ?? "Обычный"}
            <I n="down" className="st-mu" />
          </button>
          {fmtOpen && (
            <div className="st-pop" onMouseLeave={() => setFmtOpen(false)}>
              <button
                className={!edit.format ? "on" : ""}
                onClick={() => {
                  setEdit({ format: null });
                  setFmtOpen(false);
                }}
              >
                Обычный (сцены-шаблоны)
              </button>
              {meta.formats.map((f) => (
                <button
                  key={f.id}
                  className={edit.format === f.id ? "on" : ""}
                  onClick={() => {
                    setEdit({ format: f.id });
                    setFmtOpen(false);
                  }}
                >
                  {f.name}
                </button>
              ))}
            </div>
          )}
        </div>
        <span className="st-sm st-mu st-row st-g4 st-save" aria-live="polite">
          {saveState === "saving" ? (
            "Сохранение…"
          ) : saveState === "error" ? (
            <span style={{ color: "#E5534B" }}>Не сохранено</span>
          ) : (
            <>
              <I n="check" />
              Сохранено
            </>
          )}
        </span>
        <button
          className="st-btn"
          title="Копия ролика на другом языке появится в той же серии"
          onClick={() =>
            // перевод берёт сценарий из ядра — сначала сохраняем несохранённые правки
            void flush()
              .then(() => setTranslateOpen(true))
              .catch((e: Error) => setErr(e.message))
          }
        >
          <I n="type" />
          Перевести
        </button>
        <button className="st-btn pr" onClick={() => setExportOpen(true)}>
          <I n="dl" />
          Экспорт
        </button>
      </header>
      {(err || coreError) && (
        <div className="st-banner" role="alert">
          <span className="st-f1">{err || coreError}</span>
          <button className="st-btn sq gh s" onClick={() => setErr(null)} aria-label="Закрыть">
            <I n="close" />
          </button>
        </div>
      )}

      <div className="st-main">
        {/* ---------- левая колонка ---------- */}
        <div className="st-left">
          <div className="st-rail" role="tablist" aria-label="Панели">
            {RAIL.map(([pid, label, icon]) => (
              <button
                key={pid}
                role="tab"
                aria-selected={panel === pid}
                className={panel === pid ? "on" : ""}
                onClick={() => setPanel(pid)}
              >
                <I n={icon} size={18} />
                {label}
              </button>
            ))}
          </div>
          <div className="st-panel">
            {panel === "format" && (
              <FormatPanel
                meta={meta}
                value={edit.format}
                onChange={(f) => setEdit({ format: f })}
                settings={settings}
                aiReply={aiReply}
                aiBusy={aiBusy}
                onDirector={runDirector}
              />
            )}
            {panel === "format" && (meta.platforms?.length ?? 0) > 0 && (
              <PlatformPanel
                zones={meta.platforms ?? []}
                value={edit.platform ?? null}
                show={showSafe}
                stickers={edit.stickers}
                captionsBottom={edit.captions.enabled && edit.captions.position === "bottom"}
                onChange={(p) => setEdit({ platform: p })}
                onShow={setShowSafe}
                onStickers={(st) => setEdit({ stickers: st })}
              />
            )}
            {panel === "broll" && doc && (
              <BrollPanel
                id={id}
                scene={curScene}
                sceneText={doc.script.scenes[curScene]?.text ?? ""}
                scenes={doc.script.scenes.length}
                clips={edit.broll ?? []}
                beforeChange={flush}
                onServer={adoptServer}
                onClips={(c) => setEdit({ broll: c })}
              />
            )}
            {panel === "cover" && doc && (
              <CoverPanel
                id={id}
                cover={edit.cover}
                defaultTitle={doc.script.title}
                t={tClamped}
                bust={`${project.updated}-${saveState}`}
                onCover={(cv) => setEdit({ cover: cv })}
              />
            )}
            {panel === "hook" && doc && (
              <HookPanel
                id={id}
                text={doc.script.scenes[0]?.text ?? ""}
                voiceover={doc.script.scenes[0]?.voiceover ?? ""}
                lang={edit.lang ?? "ru"}
                punch={!!edit.effects.hook_punch}
                onPunch={(v) => setEdit({ effects: { ...edit.effects, hook_punch: v } })}
                beforeSuggest={flush}
                onApply={applyHook}
              />
            )}
            {panel === "motion" && doc && (
              <MotionPanel
                value={edit.motion}
                firstText={doc.script.scenes[0]?.text ?? ""}
                lastText={doc.script.scenes[doc.script.scenes.length - 1]?.text ?? ""}
                onChange={(m) => setEdit({ motion: m })}
              />
            )}
            {panel === "templates" && (
              <TemplatesPanel meta={meta} current={edit.template_id} busy={aiBusy} onApply={applyTemplate} />
            )}
            {panel === "text" && <TextPanel caps={edit.captions} onCaps={setCaps} />}
            {panel === "music" && (
              <MusicPanel
                id={id}
                project={project}
                settings={settings as StudioSettings | null}
                timeline={tl}
                onProject={afterAudio}
                onError={setErr}
              />
            )}
            {panel === "character" && (
              <CharacterPanel
                project={project}
                edit={edit}
                chars={chars}
                onEdit={setEdit}
                onUse={async (patch) => {
                  try {
                    await flush();
                    setProject((await api.saveProjectCharacter(id, patch)) as unknown as StudioProject);
                    await loadTimeline();
                  } catch (e) {
                    setErr((e as Error).message);
                  }
                }}
                onCharacter={onCharacter}
                onScript={onScript}
              />
            )}
            {panel === "stickers" && (
              <StickersPanel
                meta={meta}
                stickers={edit.stickers}
                onAdd={(p) => {
                  const st: Sticker = {
                    id: Math.random().toString(16).slice(2, 10),
                    text: p.text,
                    color: p.color,
                    fg: p.fg,
                    start: Math.round(tClamped * 100) / 100,
                    end: Math.round(Math.min(total, tClamped + 1.2) * 100) / 100,
                    x: 0.7,
                    y: edit.format === "split" ? 0.62 : 0.3,
                    rot: -6,
                  };
                  commit((d) => ({ ...d, edit: { ...d.edit, stickers: [...d.edit.stickers, st] } }));
                  setSel({ kind: "sticker", id: st.id });
                }}
                onAuto={async () => {
                  try {
                    await flush();
                    adoptServer(await editorApi.autoStickers(id));
                  } catch (e) {
                    setErr((e as Error).message);
                  }
                }}
                onSelect={(sid) => setSel({ kind: "sticker", id: sid })}
              />
            )}
            {panel === "transitions" && (
              <div className="st-col st-g12">
                <div className="st-row">
                  <span className="st-b st-f1">Переходы между сценами</span>
                </div>
                <Seg
                  value={edit.effects.transition}
                  options={[
                    ["wipe", "Шторка"],
                    ["fade", "Растворение"],
                    ["cut", "Склейка"],
                  ]}
                  onChange={(v) => setEdit({ effects: { ...edit.effects, transition: v } })}
                />
                <span className="st-xs st-mu">Переход применяется ко всем склейкам. С «Синхронизацией с битом» склейки встают на доли музыки.</span>
              </div>
            )}
            {panel === "effects" && (
              <div className="st-col st-g12">
                <span className="st-b">Эффекты</span>
                <label className="st-row st-g8">
                  <span className="st-sm st-f1">Полоса прогресса снизу</span>
                  <Toggle
                    label="Полоса прогресса"
                    on={edit.effects.progress_bar}
                    onChange={(v) => setEdit({ effects: { ...edit.effects, progress_bar: v } })}
                  />
                </label>
                <label className="st-row st-g8">
                  <span className="st-sm st-f1">Толчок кадра на долях музыки</span>
                  <Toggle
                    label="Толчок на долях"
                    on={edit.effects.beat_pulse}
                    onChange={(v) => setEdit({ effects: { ...edit.effects, beat_pulse: v } })}
                  />
                </label>
                <span className="st-xs st-mu">Толчок работает, когда у ролика есть музыка с распознанным темпом.</span>
              </div>
            )}
          </div>
        </div>

        {/* ---------- центр: плеер ---------- */}
        <Player
          id={id}
          t={tClamped}
          total={total}
          playing={playing}
          rate={rate}
          volume={volume}
          captionsOn={edit.captions.enabled}
          previewFresh={previewFresh}
          project={project}
          bust={`${project.updated}-${saveState}`}
          onToggleCaptions={() => setCaps({ enabled: !edit.captions.enabled })}
          onT={setT}
          onPlaying={setPlaying}
          onRate={setRate}
          onVolume={setVolume}
          onBuildPreview={buildPreview}
          safeZone={showSafe ? (meta.platforms?.find((z) => z.id === edit.platform) ?? null) : null}
        />

        {/* ---------- справа: свойства ---------- */}
        <aside className="st-right">
          <RightPanel
            sel={sel}
            doc={doc}
            tl={tl}
            words={words}
            meta={meta}
            commit={commit}
            setCaps={setCaps}
            setEdit={setEdit}
            onDeselect={() => setSel({ kind: "none" })}
          />
        </aside>
      </div>

      {/* ---------- таймлайн ---------- */}
      <TimelineView
        tl={tl}
        doc={doc}
        meta={meta}
        project={project}
        chars={chars}
        words={words}
        t={tClamped}
        total={total}
        pps={pps}
        snap={snap}
        tool={tool}
        sel={sel}
        hidden={hidden}
        locked={locked}
        muted={muted}
        aiBusy={aiBusy}
        onPps={setPps}
        onSnap={setSnap}
        onTool={setTool}
        onT={(x) => {
          setPlaying(false);
          setT(x);
        }}
        onSel={setSel}
        onDelete={deleteSel}
        onCut={cutAt}
        onHidden={(k) => setHidden((h) => ({ ...h, [k]: !h[k] }))}
        onLocked={(k) => setLocked((h) => ({ ...h, [k]: !h[k] }))}
        onMuted={(k) => setMuted((h) => ({ ...h, [k]: !h[k] }))}
        onDirector={runDirector}
        commit={commit}
        onMusicStart={async (s) => {
          try {
            const p = await editorApi.saveAudio(id, { ...(project.audio ?? {}), music_start_s: s });
            await afterAudio(p);
          } catch (e) {
            setErr((e as Error).message);
          }
        }}
      />

      {translateOpen && (
        <TranslateDialog id={id} title={project.title} onDone={onBack} onClose={() => setTranslateOpen(false)} />
      )}
      {exportOpen && (
        <ExportDialog
          id={id}
          project={project}
          onClose={() => setExportOpen(false)}
          onRender={async () => {
            await flush();
            await editorApi.render(id, "full");
            setProject(await editorApi.project(id));
          }}
        />
      )}
    </div>
  );
}

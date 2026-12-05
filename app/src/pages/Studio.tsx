// Монтаж ролика — макет E2: слева панели (Формат, Шаблоны, Текст, Музыка, Персонаж, Стикеры, Переходы, Эффекты)
// и ИИ-режиссёр, в центре плеер, справа свойства субтитров/выбранного элемента, снизу многодорожечный таймлайн.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import type { Character, CharacterUse, MusicTrack, Script, Settings, VoicesInfo } from "../types";
import {
  ROLE_COLOR,
  editorApi,
  fmtTime,
  loadFavorites,
  saveFavorites,
  type CaptionStyle,
  type EditorMeta,
  type ExportInfo,
  type FormatId,
  type ProjectEdit,
  type RoleId,
  type Sticker,
  type StudioProject,
  type StudioSettings,
  type TLWord,
  type Timeline,
  type WebTrack,
} from "../editorApi";
import "../studio.css";

// ---------- иконки экрана (свои, чтобы не трогать общий icons.tsx) ----------
const IP: Record<string, JSX.Element> = {
  film: <path d="M2.5 3.5h11v9h-11zM5 3.5v9M11 3.5v9M2.5 6h2.5M2.5 10h2.5M11 6h2.5M11 10h2.5" />,
  back: <path d="M9.5 3.5 5 8l4.5 4.5" />,
  chev: <path d="M6.5 3.5 11 8l-4.5 4.5" />,
  down: <path d="M4 6.5 8 10.5l4-4" />,
  undo: <path d="M5.5 6.5H10a3 3 0 0 1 0 6H7M5.5 6.5 8 4M5.5 6.5 8 9" />,
  redo: <path d="M10.5 6.5H6a3 3 0 0 0 0 6h3M10.5 6.5 8 4M10.5 6.5 8 9" />,
  check: <path d="M3.5 8.5 6.5 11.5 12.5 4.5" />,
  dl: <path d="M8 2.5v8M4.5 7 8 10.5 11.5 7M2.5 13.5h11" />,
  layers: <path d="M8 2.5 14 5.5 8 8.5 2 5.5zM2 8.5l6 3 6-3M2 11.2l6 3 6-3" />,
  tpl: <path d="M2.5 2.5h4.5v4.5H2.5zM9 2.5h4.5v4.5H9zM2.5 9h4.5v4.5H2.5zM9 9h4.5v4.5H9z" />,
  type: <path d="M3 4V2.8h10V4M8 2.8v10.4M6 13.2h4" />,
  music: <path d="M6 12V3.5l7-1.5v8.5M6 12a2 2 0 1 1-2-2 2 2 0 0 1 2 2zM13 10.5a2 2 0 1 1-2-2 2 2 0 0 1 2 2z" />,
  user: <path d="M8 8a2.8 2.8 0 1 0 0-5.6A2.8 2.8 0 0 0 8 8zM2.8 14c.6-2.9 2.6-4.4 5.2-4.4s4.6 1.5 5.2 4.4" />,
  sticker: <path d="M3 3h10v6l-4 4H3zM9 13V9h4" />,
  trans: <path d="M2.5 3.5h5v9h-5zM8.5 3.5h5v9h-5zM6 6l2 2-2 2" />,
  fx: <path d="M8 2v3M8 11v3M2 8h3M11 8h3M4 4l1.8 1.8M10.2 10.2 12 12M12 4l-1.8 1.8M5.8 10.2 4 12" />,
  spark: <path d="M8 2.5c.5 2.6 1.9 4 4.5 4.5-2.6.5-4 1.9-4.5 4.5-.5-2.6-1.9-4-4.5-4.5 2.6-.5 4-1.9 4.5-4.5zM12.5 11v3M11 12.5h3" />,
  cap: <path d="M2.5 3.5h11v9h-11zM5 8.5h2M8.5 8.5h2.5M5 10.5h4.5" />,
  max: <path d="M3 6V3h3M10 3h3v3M13 10v3h-3M6 13H3v-3" />,
  play: <path d="M5 3.5v9l7-4.5z" fill="currentColor" />,
  pause: <path d="M5.5 3.5v9M10.5 3.5v9" />,
  sb: <path d="M4.5 4v8M12 4 7 8l5 4z" />,
  sf: <path d="M11.5 4v8M4 4l5 4-5 4z" />,
  vol: <path d="M2.5 6h2.5L8.5 3v10L5 10H2.5zM11 5.5a3.5 3.5 0 0 1 0 5M12.8 3.8a6 6 0 0 1 0 8.4" />,
  cursor: <path d="M3.5 2.5 12.5 7l-4 1.5L7 12.5z" />,
  cut: <path d="M5 5.5a2 2 0 1 1 0-4 2 2 0 0 1 0 4zM5 14.5a2 2 0 1 1 0-4 2 2 0 0 1 0 4zM6.5 4.8 13.5 12M6.5 11.2 13.5 4" />,
  trash: <path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 9h5.8l.6-9" />,
  mag: <path d="M4 3v5a4 4 0 0 0 8 0V3M4 3h2.5v5a1.5 1.5 0 0 0 3 0V3H12" />,
  zin: <path d="M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM14 14l-3.5-3.5M5 7h4M7 5v4" />,
  zout: <path d="M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM14 14l-3.5-3.5M5 7h4" />,
  eye: <path d="M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8zM8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4z" />,
  eyeoff: <path d="M2 2l12 12M6.5 4C7 3.7 7.5 3.5 8 3.5c4 0 6.5 4.5 6.5 4.5s-.6 1.1-1.8 2.3M10 11.9c-.6.4-1.3.6-2 .6-4 0-6.5-4.5-6.5-4.5s.8-1.5 2.3-2.8" />,
  lock: <path d="M4 7.5h8v6H4zM5.5 7.5V5.5a2.5 2.5 0 0 1 5 0v2" />,
  unlock: <path d="M4 7.5h8v6H4zM5.5 7.5V5.5a2.5 2.5 0 0 1 4.9-.7" />,
  mic: <path d="M8 10a2.5 2.5 0 0 0 2.5-2.5V4a2.5 2.5 0 0 0-5 0v3.5A2.5 2.5 0 0 0 8 10zM3.8 7.5a4.2 4.2 0 0 0 8.4 0M8 11.7V14" />,
  beat: <path d="M1.5 8h2.5l1.5-4 3 8 1.5-4h4.5" />,
  star: <path d="M8 2.3l1.7 3.6 3.9.5-2.9 2.7.8 3.9L8 11.1 4.5 13l.8-3.9-2.9-2.7 3.9-.5z" />,
  search: <path d="M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM14 14l-3.5-3.5" />,
  upload: <path d="M8 10.5v-8M4.5 6 8 2.5 11.5 6M2.5 13.5h11" />,
  ext: <path d="M9 2.5h4.5V7M13.5 2.5 7.5 8.5M11.5 9.5v4h-9v-9h4" />,
  plus: <path d="M8 3v10M3 8h10" />,
  close: <path d="M4 4l8 8M12 4l-8 8" />,
  doc: <path d="M4 2.5h5.5l2.5 2.5v8.5H4zM9.5 2.5V5H12M6 8h4M6 10.5h4" />,
  split: <path d="M2.5 2.5h11v11h-11zM2.5 8h11" />,
};

function I({ n, size = 16, style, className }: { n: string; size?: number; style?: React.CSSProperties; className?: string }) {
  return (
    <svg
      className={"st-ic" + (className ? " " + className : "")}
      width={size}
      height={size}
      viewBox="0 0 16 16"
      style={style}
      aria-hidden="true"
    >
      {IP[n] ?? IP.doc}
    </svg>
  );
}

// ---------- мелкие элементы ----------
function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      className={"st-tg" + (on ? " on" : "")}
      onClick={() => onChange(!on)}
    />
  );
}

function Seg<T extends string>({
  value,
  options,
  onChange,
  width,
}: {
  value: T;
  options: [T, string][];
  onChange: (v: T) => void;
  width?: number;
}) {
  return (
    <div className="st-seg" style={width ? { width } : undefined}>
      {options.map(([v, l]) => (
        <button key={v} type="button" className={v === value ? "on" : ""} onClick={() => onChange(v)}>
          {l}
        </button>
      ))}
    </div>
  );
}

function wave(seed: number, n: number): number[] {
  // декоративная огибающая: настоящей формы волны ядро не отдаёт
  let x = seed * 9301 + 49297;
  const out: number[] = [];
  for (let i = 0; i < n; i++) {
    x = (x * 9301 + 49297) % 233280;
    out.push(0.25 + 0.75 * Math.abs(Math.sin(i * 0.37 + seed)) * (0.5 + (x / 233280) * 0.5));
  }
  return out;
}

const FORMAT_PV: Record<FormatId, JSX.Element> = {
  talking: (
    <>
      <i style={{ left: 5, right: 5, top: 8, height: 5, background: "#ddd" }} />
      <i style={{ left: 5, right: 14, top: 16, height: 4, background: "#666" }} />
      <i style={{ right: 4, bottom: 0, width: 14, height: 30, background: "#D9A87C", borderRadius: "7px 7px 0 0" }} />
    </>
  ),
  split: (
    <>
      <i style={{ left: 0, right: 0, top: 0, height: 32, background: "#1B2340" }} />
      <i style={{ left: 6, right: 6, top: 6, height: 4, background: "#FFD43B" }} />
      <i style={{ left: 8, right: 8, top: 14, height: 12, background: "#3B4A7A", borderRadius: 3 }} />
      <i style={{ left: 0, right: 0, top: 32, bottom: 0, background: "#14203F" }} />
      <i style={{ left: 5, bottom: 8, width: 11, height: 16, background: "#D9B48C", borderRadius: "5px 5px 2px 2px" }} />
      <i style={{ right: 5, bottom: 8, width: 12, height: 12, background: "#F28C28" }} />
      <i style={{ left: 0, right: 0, bottom: 0, height: 8, background: "#6B4A2E" }} />
    </>
  ),
  list: (
    <>
      <i style={{ left: 5, right: 5, top: 7, height: 4, background: "#ddd" }} />
      {[17, 28, 39].map((y) => (
        <span key={y}>
          <i style={{ left: 5, top: y, width: 6, height: 6, background: "#FFD43B", borderRadius: "50%" }} />
          <i style={{ left: 14, right: 5, top: y + 1, height: 4, background: "#777" }} />
        </span>
      ))}
    </>
  ),
  dialog: (
    <>
      <i style={{ left: 3, top: 10, width: 20, height: 9, background: "#ddd", borderRadius: 4 }} />
      <i style={{ right: 3, top: 22, width: 20, height: 9, background: "#4C7DFF", borderRadius: 4 }} />
      <i style={{ left: 3, bottom: 0, width: 13, height: 22, background: "#D9B48C", borderRadius: "6px 6px 0 0" }} />
      <i style={{ right: 3, bottom: 0, width: 13, height: 20, background: "#E07A3C", borderRadius: "6px 6px 0 0" }} />
    </>
  ),
  tutorial: (
    <>
      <i style={{ left: 4, top: 6, width: 9, height: 9, background: "#4C7DFF", borderRadius: "50%" }} />
      <i style={{ left: 16, right: 4, top: 9, height: 4, background: "#ddd" }} />
      <i style={{ left: 4, right: 4, top: 20, height: 28, background: "#2A2F3E", borderRadius: 3 }} />
      <i style={{ left: 8, top: 26, width: 16, height: 3, background: "#7FD1A0" }} />
      <i style={{ left: 8, top: 33, width: 20, height: 3, background: "#888" }} />
    </>
  ),
};

const POSITION_LABEL: [CaptionStyle["position"], string][] = [
  ["auto", "Авто (по формату)"],
  ["seam", "На стыке сплита"],
  ["top", "Сверху"],
  ["center", "По центру"],
  ["bottom", "Снизу"],
];

type PanelId = "format" | "templates" | "text" | "music" | "character" | "stickers" | "transitions" | "effects";
const RAIL: [PanelId, string, string][] = [
  ["format", "Формат", "layers"],
  ["templates", "Шаблоны", "tpl"],
  ["text", "Текст", "type"],
  ["music", "Музыка", "music"],
  ["character", "Персонаж", "user"],
  ["stickers", "Стикеры", "sticker"],
  ["transitions", "Переходы", "trans"],
  ["effects", "Эффекты", "fx"],
];

type Sel =
  | { kind: "none" }
  | { kind: "scene"; i: number }
  | { kind: "word"; i: number }
  | { kind: "sticker"; id: string };

interface Doc {
  edit: ProjectEdit;
  script: Script;
  words: TLWord[] | null; // null — авто из озвучки
}

type TrackId = "scenes" | "subs" | "voice" | "char" | "music" | "stickers";

const HEAD_W = 160;
const MAX_SCENES = 12;

function clamp(v: number, a: number, b: number) {
  return Math.max(a, Math.min(b, v));
}

function sameJSON(a: unknown, b: unknown) {
  return JSON.stringify(a) === JSON.stringify(b);
}

function speechOf(s: Script["scenes"][number]): string {
  return (s.voiceover || [s.text, ...(s.items ?? [])].join(" ")).trim();
}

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
              <I n="back" /> Серии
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
            Серии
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

function normEdit(e: Partial<ProjectEdit> | undefined): ProjectEdit {
  const caps: CaptionStyle = {
    enabled: true,
    style: "word",
    case: "upper",
    position: "auto",
    font: "montserrat",
    size: 1,
    color: "#FFFFFF",
    highlight: "#FFD43B",
    outline: 6,
    shadow: true,
    animation: "pop",
    keywords_auto: true,
    keywords: [],
    ...(e?.captions ?? {}),
  };
  return {
    format: e?.format ?? null,
    template_id: e?.template_id ?? null,
    captions: caps,
    words: e?.words ?? null,
    stickers: e?.stickers ?? [],
    beat: { enabled: false, strength: 0.6, unit: "beat", ...(e?.beat ?? {}) },
    effects: { transition: "wipe", progress_bar: true, beat_pulse: false, ...(e?.effects ?? {}) },
    character2_id: e?.character2_id ?? null,
    voice2_id: e?.voice2_id ?? null,
  };
}

// ======================================================================
// Левые панели
function FormatPanel({
  meta,
  value,
  onChange,
  settings,
  aiReply,
  aiBusy,
  onDirector,
}: {
  meta: EditorMeta;
  value: FormatId | null;
  onChange: (f: FormatId | null) => void;
  settings: Settings | null;
  aiReply: string | null;
  aiBusy: string | null;
  onDirector: (action: string, extra?: string) => void;
}) {
  const [ask, setAsk] = useState("");
  const local = settings?.llm.provider === "ollama";
  const llmLabel = !settings
    ? "—"
    : local
      ? "Ollama · локально"
      : settings.llm.provider === "groq"
        ? "Groq · облако"
        : settings.llm.provider === "nvidia"
          ? "NVIDIA · облако"
          : "API";
  const [more, setMore] = useState(false);
  const main = ["hook", "numbers", "minus10"];
  const quick = meta.director.filter((d) => (more ? d.id !== "variant" : main.includes(d.id)));
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Формат ролика</span>
        <span className="st-xs st-mu">меняет раскладку всех сцен</span>
      </div>
      <div className="st-col st-g8" role="radiogroup" aria-label="Формат ролика">
        {meta.formats.map((f) => (
          <button
            key={f.id}
            role="radio"
            aria-checked={value === f.id}
            className={"st-fm" + (value === f.id ? " on" : "")}
            onClick={() => onChange(value === f.id ? null : f.id)}
          >
            <div className="st-fm-pv">{FORMAT_PV[f.id]}</div>
            <div className="st-col st-f1">
              <span className="st-m">{f.name}</span>
              <span className="st-xs st-mu">{f.short}</span>
            </div>
            {value === f.id && <I n="check" style={{ color: "var(--st-ac)" }} />}
          </button>
        ))}
      </div>
      <div className="st-card st-col st-g8">
        <div className="st-row st-g8">
          <I n="spark" style={{ color: "var(--st-ac)" }} />
          <span className="st-m st-f1">ИИ-режиссёр</span>
          <span className="st-xs st-mu st-row st-g4">
            <span className="st-dot" style={{ background: settings ? "#5BD08A" : "#6E7077" }} />
            {llmLabel}
          </span>
        </div>
        <span className="st-xs st-mu">
          {aiBusy && !aiBusy.startsWith("tpl:")
            ? "Переписываю сценарий…"
            : aiReply ?? "Быстрые правки сценария: сцены идут как Хук → Проблема → Демонстрация → Поворот → Призыв."}
        </span>
        <div className="st-row st-g8 st-wrap">
          {quick.map((d) => (
            <button key={d.id} className="st-chip" disabled={!!aiBusy} onClick={() => onDirector(d.id)}>
              {aiBusy === d.id ? "…" : d.label}
            </button>
          ))}
          <button className="st-chip" onClick={() => setMore((m) => !m)} aria-expanded={more}>
            {more ? "Меньше" : "Ещё…"}
          </button>
        </div>
        <form
          className="st-row st-g8"
          onSubmit={(e) => {
            e.preventDefault();
            if (ask.trim()) {
              onDirector("custom", ask.trim());
              setAsk("");
            }
          }}
        >
          <input
            className="st-input st-f1"
            placeholder="Своя просьба: «добавь шутку в конец»"
            value={ask}
            maxLength={800}
            onChange={(e) => setAsk(e.target.value)}
          />
          <button className="st-btn s" disabled={!ask.trim() || !!aiBusy}>
            Применить
          </button>
        </form>
      </div>
    </div>
  );
}

function TemplatesPanel({
  meta,
  current,
  busy,
  onApply,
}: {
  meta: EditorMeta;
  current: string | null;
  busy: string | null;
  onApply: (tid: string, rewrite: boolean) => void;
}) {
  const [cat, setCat] = useState<string>("all");
  const [rewrite, setRewrite] = useState(false);
  const list = meta.templates.filter((g) => cat === "all" || g.category === cat);
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Шаблоны</span>
        <span className="st-xs st-mu">{meta.templates.length} основ ролика</span>
      </div>
      <div className="st-row st-g4 st-wrap">
        <button className={"st-chip" + (cat === "all" ? " on" : "")} onClick={() => setCat("all")}>
          Все
        </button>
        {Object.entries(meta.categories).map(([k, v]) => (
          <button key={k} className={"st-chip" + (cat === k ? " on" : "")} onClick={() => setCat(k)}>
            {v}
          </button>
        ))}
      </div>
      <label className="st-row st-g8 st-sm">
        <input type="checkbox" checked={rewrite} onChange={(e) => setRewrite(e.target.checked)} />
        Переписать тексты под шаблон (ИИ-режиссёр)
      </label>
      <div className="st-tgrid">
        {list.map((g) => (
          <button
            key={g.id}
            className={"st-tcard" + (current === g.id ? " on" : "")}
            disabled={!!busy}
            onClick={() => onApply(g.id, rewrite)}
            title={`Применить «${g.name}»`}
          >
            <div className="st-tthumb">
              <img src={editorApi.templatePreviewUrl(g.id)} alt="" loading="lazy" />
              {g.new && <span className="st-new">NEW</span>}
              {busy === "tpl:" + g.id && <span className="st-tbusy">Применяю…</span>}
            </div>
            <span className="st-m st-sm st-ellip">{g.name}</span>
            <span className="st-xs st-mu st-ellip">{g.short}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function TextPanel({ caps, onCaps }: { caps: CaptionStyle; onCaps: (p: Partial<CaptionStyle>) => void }) {
  return (
    <div className="st-col st-g12">
      <span className="st-b">Текст субтитров</span>
      <div className="st-prop">
        <span>Шрифт</span>
        <select className="st-input" value={caps.font} onChange={(e) => onCaps({ font: e.target.value as CaptionStyle["font"] })}>
          <option value="montserrat">Montserrat Bold</option>
          <option value="montserrat_black">Montserrat Black</option>
          <option value="system">Системный</option>
        </select>
      </div>
      <div className="st-prop">
        <span>Размер</span>
        <input
          type="range"
          min={0.6}
          max={1.6}
          step={0.05}
          value={caps.size}
          onChange={(e) => onCaps({ size: Number(e.target.value) })}
        />
        <span className="st-num">{Math.round(caps.size * 100)}%</span>
      </div>
      <div className="st-prop">
        <span>Цвет</span>
        <input type="color" value={caps.color} onChange={(e) => onCaps({ color: e.target.value.toUpperCase() })} />
        <span className="st-num">{caps.color}</span>
      </div>
      <div className="st-prop">
        <span>Подсветка</span>
        <input type="color" value={caps.highlight} onChange={(e) => onCaps({ highlight: e.target.value.toUpperCase() })} />
        <span className="st-num">{caps.highlight}</span>
      </div>
      <div className="st-prop">
        <span>Обводка</span>
        <input type="range" min={0} max={16} step={1} value={caps.outline} onChange={(e) => onCaps({ outline: Number(e.target.value) })} />
        <span className="st-num">{caps.outline}</span>
      </div>
      <label className="st-row st-g8">
        <span className="st-sm st-f1">Тень</span>
        <Toggle label="Тень" on={caps.shadow} onChange={(v) => onCaps({ shadow: v })} />
      </label>
      <div className="st-row st-g8">
        <span className="st-sm st-f1">Появление</span>
        <Seg
          width={200}
          value={caps.animation}
          options={[
            ["pop", "Поп"],
            ["bounce", "Прыжок"],
            ["fade", "Плавно"],
            ["none", "Нет"],
          ]}
          onChange={(v) => onCaps({ animation: v })}
        />
      </div>
      <span className="st-xs st-mu">Сами слова правятся на дорожке «Субтитры»: двойной щелчок — текст, края — время.</span>
    </div>
  );
}

function MusicPanel({
  id,
  project,
  settings,
  timeline,
  onProject,
  onError,
}: {
  id: string;
  project: StudioProject;
  settings: StudioSettings | null;
  timeline: Timeline | null;
  onProject: (p: StudioProject) => Promise<void>;
  onError: (e: string) => void;
}) {
  const [tab, setTab] = useState<"lib" | "web" | "fav">("lib");
  const [lib, setLib] = useState<MusicTrack[] | null>(null);
  const [q, setQ] = useState("");
  const [src, setSrc] = useState<"openverse" | "jamendo">("openverse");
  const [res, setRes] = useState<WebTrack[] | null>(null);
  const [query, setQuery] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [fav, setFav] = useState<WebTrack[]>(loadFavorites);
  const [playingUrl, setPlayingUrl] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const audio = project.audio ?? {};

  useEffect(() => {
    api
      .music()
      .then(setLib)
      .catch((e: Error) => onError(e.message));
  }, [onError]);

  useEffect(() => () => audioRef.current?.pause(), []);

  const listen = (url: string) => {
    if (playingUrl === url) {
      audioRef.current?.pause();
      setPlayingUrl(null);
      return;
    }
    audioRef.current?.pause();
    const a = new Audio(url);
    a.volume = 0.7;
    void a.play().catch(() => undefined);
    a.onended = () => setPlayingUrl(null);
    audioRef.current = a;
    setPlayingUrl(url);
  };

  const search = async () => {
    if (!q.trim()) return;
    setBusy("search");
    try {
      const r = await editorApi.webSearch(q.trim(), src);
      setRes(r.results);
      setQuery(r.query);
    } catch (e) {
      onError((e as Error).message);
      setRes([]);
    } finally {
      setBusy(null);
    }
  };

  const useWeb = async (t: WebTrack) => {
    setBusy(t.id);
    try {
      await onProject(await editorApi.webImport(id, t));
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const useLib = async (t: MusicTrack) => {
    setBusy(t.id);
    try {
      if (!t.installed) {
        await api.downloadTrack(t.id);
        for (let i = 0; i < 120; i++) {
          const l = await api.music();
          setLib(l);
          const x = l.find((m) => m.id === t.id);
          if (x?.installed) break;
          if (x?.download.status === "error") throw new Error(x.download.error || "Трек не скачался");
          await new Promise((r) => setTimeout(r, 1000));
        }
      }
      await onProject(await editorApi.saveAudio(id, { ...audio, music_source: "library", music_id: t.id }));
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const toggleFav = (t: WebTrack) => {
    const has = fav.some((f) => f.id === t.id);
    const next = has ? fav.filter((f) => f.id !== t.id) : [t, ...fav];
    setFav(next);
    saveFavorites(next);
  };

  const webRow = (t: WebTrack) => (
    <div key={t.id} className="st-mrow">
      <button className="st-btn sq gh s" aria-label="Послушать" onClick={() => listen(t.audio_url)}>
        <I n={playingUrl === t.audio_url ? "pause" : "play"} size={14} />
      </button>
      <div className="st-col st-f1">
        <span className="st-sm st-m st-ellip" title={t.title}>
          {t.title}
        </span>
        <span className="st-xs st-mu st-ellip">
          {t.creator || "Автор не указан"} · {Math.round(t.duration_s)} с
        </span>
        <span className="st-xs st-row st-g4">
          <a className={"st-lic" + (t.personal_only ? " nc" : "")} href={t.license_url || undefined} target="_blank" rel="noreferrer">
            {t.license_name}
          </a>
          {t.personal_only && <span className="st-xs" style={{ color: "#D6A03A" }}>только личное</span>}
          {t.page && (
            <a className="st-xs st-mu" href={t.page} target="_blank" rel="noreferrer">
              источник
            </a>
          )}
        </span>
      </div>
      <button
        className={"st-btn sq gh s" + (fav.some((f) => f.id === t.id) ? " fav" : "")}
        aria-label="В избранное"
        onClick={() => toggleFav(t)}
      >
        <I n="star" size={14} />
      </button>
      <button className="st-btn s" disabled={!!busy} onClick={() => void useWeb(t)}>
        {busy === t.id ? "…" : "В ролик"}
      </button>
    </div>
  );

  const cur = timeline?.music;
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Музыка</span>
        <button className="st-btn s" onClick={() => fileRef.current?.click()}>
          <I n="upload" size={14} />
          Свой файл
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".mp3,.wav,.ogg,.m4a,.aac,.flac,audio/*"
          hidden
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            setBusy("upload");
            try {
              await onProject((await api.uploadMusic(id, f)) as unknown as StudioProject);
            } catch (er) {
              onError((er as Error).message);
            } finally {
              setBusy(null);
            }
          }}
        />
      </div>
      {cur ? (
        <div className="st-card st-col st-g4">
          <div className="st-row st-g8">
            <I n="music" style={{ color: "#8FB3E8" }} />
            <span className="st-sm st-m st-f1 st-ellip">{cur.name}</span>
            <button
              className="st-btn sq gh s"
              aria-label="Убрать музыку"
              onClick={async () => {
                try {
                  await onProject((await api.removeMusic(id)) as unknown as StudioProject);
                } catch (e) {
                  onError((e as Error).message);
                }
              }}
            >
              <I n="close" size={14} />
            </button>
          </div>
          <span className="st-xs st-mu">
            {cur.license ? `Лицензия: ${cur.license}` : "Свой файл — права на музыку за вами"}
            {cur.bpm ? ` · ${Math.round(cur.bpm)} BPM` : ""}
          </span>
          {cur.attribution && <span className="st-xs st-mu st-attr">{cur.attribution}</span>}
          <div className="st-prop">
            <span>Громкость</span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.02}
              value={audio.music_volume ?? 0.18}
              onChange={async (e) => {
                try {
                  await onProject(await editorApi.saveAudio(id, { ...audio, music_volume: Number(e.target.value) }));
                } catch (er) {
                  onError((er as Error).message);
                }
              }}
            />
            <span className="st-num">{Math.round((audio.music_volume ?? 0.18) * 100)}%</span>
          </div>
        </div>
      ) : (
        <span className="st-xs st-mu">Музыки пока нет — выберите трек ниже или загрузите свой файл.</span>
      )}
      <Seg
        value={tab}
        options={[
          ["lib", "Библиотека"],
          ["web", "Из интернета"],
          ["fav", `Избранное${fav.length ? ` · ${fav.length}` : ""}`],
        ]}
        onChange={setTab}
      />
      {tab === "lib" && (
        <div className="st-col st-g4">
          {!lib && <span className="st-xs st-mu">Загрузка…</span>}
          {lib?.map((t) => (
            <div key={t.id} className="st-mrow">
              <button className="st-btn sq gh s" aria-label="Послушать" onClick={() => listen(api.trackPreviewUrl(t.id))}>
                <I n={playingUrl === api.trackPreviewUrl(t.id) ? "pause" : "play"} size={14} />
              </button>
              <div className="st-col st-f1">
                <span className="st-sm st-m st-ellip">{t.title}</span>
                <span className="st-xs st-mu st-ellip">
                  {t.author} · {t.mood} · <span className="st-lic">{t.license}</span>
                </span>
              </div>
              <button
                className={"st-btn s" + (audio.music_source === "library" && audio.music_id === t.id ? " on" : "")}
                disabled={!!busy}
                onClick={() => void useLib(t)}
              >
                {busy === t.id ? (t.installed ? "…" : "Скачиваю…") : audio.music_source === "library" && audio.music_id === t.id ? "В ролике" : "В ролик"}
              </button>
            </div>
          ))}
        </div>
      )}
      {tab === "web" && (
        <div className="st-col st-g8">
          <form
            className="st-row st-g8"
            onSubmit={(e) => {
              e.preventDefault();
              void search();
            }}
          >
            <div className="st-input st-row st-g8 st-f1">
              <I n="search" size={14} className="st-mu" />
              <input
                className="st-bare"
                placeholder="Настроение или жанр: «спокойное пианино»"
                value={q}
                maxLength={100}
                onChange={(e) => setQ(e.target.value)}
              />
            </div>
            <button className="st-btn s" disabled={busy === "search" || !q.trim()}>
              {busy === "search" ? "…" : "Найти"}
            </button>
          </form>
          <Seg
            value={src}
            options={[
              ["openverse", "Openverse"],
              ["jamendo", "Jamendo"],
            ]}
            onChange={setSrc}
          />
          {src === "jamendo" && !settings?.music_web?.jamendo_client_id && (
            <span className="st-xs" style={{ color: "#D6A03A" }}>
              Для Jamendo нужен бесплатный client_id (developer.jamendo.com) — поле в «Настройках».
            </span>
          )}
          <span className="st-xs st-mu">
            Только треки под свободными лицензиями (CC0, CC BY, CC BY-SA). Атрибуция попадёт в описание при экспорте.
            {query && query !== q.trim() ? ` Ищу по тегам: «${query}».` : ""}
          </span>
          {res && res.length === 0 && <span className="st-xs st-mu">Ничего не нашлось — попробуйте другое настроение.</span>}
          <div className="st-col st-g4">{res?.map(webRow)}</div>
        </div>
      )}
      {tab === "fav" && (
        <div className="st-col st-g4">
          {!fav.length && <span className="st-xs st-mu">Звёздочка у трека «Из интернета» добавит его сюда.</span>}
          {fav.map(webRow)}
        </div>
      )}
    </div>
  );
}

function CharacterPanel({
  project,
  edit,
  chars,
  onEdit,
  onUse,
  onCharacter,
  onScript,
}: {
  project: StudioProject;
  edit: ProjectEdit;
  chars: Character[];
  onEdit: (p: Partial<ProjectEdit>) => void;
  onUse: (p: Partial<CharacterUse>) => void;
  onCharacter: () => void;
  onScript: () => void;
}) {
  const [voices, setVoices] = useState<VoicesInfo | null>(null);
  useEffect(() => {
    api
      .voices()
      .then(setVoices)
      .catch(() => undefined);
  }, []);
  const main = chars.find((c) => c.id === project.character?.character_id);
  const two = edit.format === "split" || edit.format === "dialog";
  const partnerId = project.character?.partner_id ?? edit.character2_id ?? "";
  const first = project.character?.first_speaker ?? "main";
  return (
    <div className="st-col st-g12">
      <span className="st-b">Персонаж</span>
      <div className="st-card st-col st-g4">
        <span className="st-xs st-mu">Главный персонаж</span>
        <span className="st-m">{main ? main.name : "Встроенный ведущий"}</span>
        <div className="st-row st-g8">
          <button className="st-btn s" onClick={onScript}>
            Выбрать в «Сценарии»
          </button>
          <button className="st-btn s gh" onClick={onCharacter}>
            Редактор персонажа
            <I n="ext" size={12} />
          </button>
        </div>
      </div>
      <div className="st-card st-col st-g8" style={two ? undefined : { opacity: 0.6 }}>
        <span className="st-xs st-mu">Второй персонаж — для «Сплит-экрана» и «Диалога»</span>
        <select
          className="st-input"
          value={partnerId}
          onChange={(e) => {
            // единый источник правды — персонаж проекта (partner_id); старое поле монтажа очищаем
            onUse({ partner_id: e.target.value || null });
            if (edit.character2_id) onEdit({ character2_id: null });
          }}
        >
          <option value="">Встроенный (Куб)</option>
          {chars.filter((c) => !!c.id).map((c) => (
            <option key={c.id} value={c.id ?? ""}>
              {c.name}
            </option>
          ))}
        </select>
        {edit.format === "dialog" && (
          <>
            <span className="st-xs st-mu">Кто начинает диалог</span>
            <select
              className="st-input"
              value={first}
              onChange={(e) => onUse({ first_speaker: e.target.value as "main" | "partner" })}
            >
              <option value="main">Главный персонаж</option>
              <option value="partner">Второй персонаж</option>
            </select>
          </>
        )}
        <span className="st-xs st-mu">Второй голос — реплики второго персонажа в «Диалоге»</span>
        <select className="st-input" value={edit.voice2_id ?? ""} onChange={(e) => onEdit({ voice2_id: e.target.value || null })}>
          <option value="">Тот же голос</option>
          {voices?.catalog
            .filter((v) => v.installed)
            .map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
                {v.personal_only ? " (только личное)" : ""}
              </option>
            ))}
        </select>
        {voices && !voices.catalog.some((v) => v.installed) && (
          <span className="st-xs st-mu">Скачайте голоса в разделе «Голоса».</span>
        )}
      </div>
    </div>
  );
}

function StickersPanel({
  meta,
  stickers,
  onAdd,
  onAuto,
  onSelect,
}: {
  meta: EditorMeta;
  stickers: Sticker[];
  onAdd: (p: { text: string; color: string; fg: string }) => void;
  onAuto: () => void;
  onSelect: (id: string) => void;
}) {
  const [text, setText] = useState("");
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Стикеры</span>
        <button className="st-btn s" onClick={onAuto}>
          <I n="spark" size={14} />
          Авто по сценарию
        </button>
      </div>
      <span className="st-xs st-mu">Щелчок добавляет стикер под плейхед. Время и место — на дорожке и справа.</span>
      <div className="st-sgrid">
        {meta.stickers.map((p) => (
          <button key={p.text} className="st-sbtn" onClick={() => onAdd(p)}>
            <span className="st-stk" style={{ background: p.color, color: p.fg }}>
              {p.text}
            </span>
          </button>
        ))}
      </div>
      <form
        className="st-row st-g8"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) {
            onAdd({ text: text.trim().toUpperCase().slice(0, 24), color: "#FFD43B", fg: "#111111" });
            setText("");
          }
        }}
      >
        <input className="st-input st-f1" placeholder="Свой текст стикера" value={text} maxLength={24} onChange={(e) => setText(e.target.value)} />
        <button className="st-btn s" disabled={!text.trim()}>
          Добавить
        </button>
      </form>
      {stickers.length > 0 && (
        <div className="st-col st-g4">
          <span className="st-h">В ролике</span>
          {stickers.map((s) => (
            <button key={s.id} className="st-mrow st-click" onClick={() => onSelect(s.id)}>
              <span className="st-stk" style={{ background: s.color, color: s.fg }}>
                {s.text}
              </span>
              <span className="st-xs st-mu st-f1" style={{ textAlign: "right" }}>
                {fmtTime(s.start)} – {fmtTime(s.end)}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// ======================================================================
// Плеер: кадр с сервера по времени (сразу после правки) или собранный предпросмотр со звуком
function Player({
  id,
  t,
  total,
  playing,
  rate,
  volume,
  captionsOn,
  previewFresh,
  project,
  bust,
  onToggleCaptions,
  onT,
  onPlaying,
  onRate,
  onVolume,
  onBuildPreview,
}: {
  id: string;
  t: number;
  total: number;
  playing: boolean;
  rate: number;
  volume: number;
  captionsOn: boolean;
  previewFresh: boolean;
  project: StudioProject;
  bust: string;
  onToggleCaptions: () => void;
  onT: (t: number) => void;
  onPlaying: (p: boolean) => void;
  onRate: (r: number) => void;
  onVolume: (v: number) => void;
  onBuildPreview: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [frameSrc, setFrameSrc] = useState<string | null>(null);
  const loadingFrame = useRef(false);
  const wantT = useRef(t);
  const [fit, setFit] = useState<"fit" | "100">("fit");
  const [size, setSize] = useState({ w: 250, h: 444 });
  const useVideo = previewFresh && !!project.preview_mtime;
  const pj = project.preview_job;
  const building = pj?.status === "queued" || pj?.status === "rendering";

  // размер кадра под окно
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect();
      if (fit === "100") {
        setSize({ w: 360, h: 640 });
        return;
      }
      const h = Math.max(200, r.height - 24);
      const w = Math.min(r.width - 24, (h * 9) / 16);
      setSize({ w: Math.round(w), h: Math.round((w * 16) / 9) });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [fit]);

  // кадр по времени: следующий запрашиваем, когда пришёл предыдущий
  const requestFrame = useCallback(
    (time: number) => {
      wantT.current = time;
      if (loadingFrame.current) return;
      loadingFrame.current = true;
      const url = editorApi.frameUrl(id, time, size.h > 600 ? 0.6 : 0.4, bust);
      const img = new Image();
      img.onload = img.onerror = () => {
        loadingFrame.current = false;
        setFrameSrc(url);
        if (Math.abs(wantT.current - time) > 0.02) requestFrame(wantT.current);
      };
      img.src = url;
    },
    [id, bust, size.h],
  );

  useEffect(() => {
    if (!useVideo) requestFrame(t);
  }, [t, useVideo, requestFrame]);

  // воспроизведение
  useEffect(() => {
    const v = videoRef.current;
    if (useVideo && v) {
      v.playbackRate = rate;
      v.volume = volume;
      if (playing) {
        if (Math.abs(v.currentTime - t) > 0.2) v.currentTime = t;
        void v.play().catch(() => onPlaying(false));
      } else v.pause();
      return;
    }
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    let cur = t >= total - 0.05 ? 0 : t;
    const step = (now: number) => {
      cur += ((now - last) / 1000) * rate;
      last = now;
      if (cur >= total) {
        onT(total);
        onPlaying(false);
        return;
      }
      onT(cur);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
    // t намеренно не в зависимостях: таймер ведёт время сам
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, useVideo, rate, total]);

  useEffect(() => {
    const v = videoRef.current;
    if (v) v.volume = volume;
  }, [volume]);

  // перемотка, когда видео на паузе
  useEffect(() => {
    const v = videoRef.current;
    if (useVideo && v && !playing && Math.abs(v.currentTime - t) > 0.04) v.currentTime = t;
  }, [t, useVideo, playing]);

  const scrubRef = useRef<HTMLDivElement>(null);
  const scrubTo = (clientX: number) => {
    const r = scrubRef.current!.getBoundingClientRect();
    onT(clamp(((clientX - r.left) / r.width) * total, 0, total));
  };

  return (
    <section className="st-ctr" aria-label="Предпросмотр">
      <div className="st-row st-ctr-head">
        <span className="st-sm st-mu">Предпросмотр</span>
        <button className={"st-chip sm" + (captionsOn ? " on" : "")} onClick={onToggleCaptions} aria-pressed={captionsOn}>
          <I n="cap" size={14} />
          Авто-субтитры
        </button>
        <span className="st-f1" />
        {useVideo ? (
          <span className="st-xs st-mu">Видео со звуком</span>
        ) : building ? (
          <span className="st-xs st-mu">Собираю предпросмотр {Math.round((pj?.progress ?? 0) * 100)}%</span>
        ) : (
          <button className="st-chip" onClick={onBuildPreview} title="Быстрый рендер в малом разрешении — со звуком и точными длинами">
            <I n="play" size={12} />
            {project.preview_mtime ? "Обновить предпросмотр" : "Собрать предпросмотр"}
          </button>
        )}
        {pj?.status === "error" && !building && (
          <span className="st-xs" style={{ color: "#E5534B" }} title={pj.error ?? ""}>
            ошибка
          </span>
        )}
        <span className="st-chip">9:16</span>
        <button className="st-chip" onClick={() => setFit((f) => (f === "fit" ? "100" : "fit"))}>
          {fit === "fit" ? "Вписать" : "360 px"}
          <I n="down" size={12} />
        </button>
        <button
          className="st-btn sq gh s"
          aria-label="Во весь экран"
          onClick={() => stageRef.current?.querySelector<HTMLElement>(".st-frame")?.requestFullscreen?.()}
        >
          <I n="max" size={14} />
        </button>
      </div>
      <div className="st-stage" ref={stageRef}>
        <div className="st-frame" style={{ width: size.w, height: size.h }}>
          {useVideo ? (
            <video
              ref={videoRef}
              src={editorApi.videoUrl(id, "preview", project.preview_mtime ?? 0)}
              playsInline
              preload="auto"
              onTimeUpdate={(e) => playing && onT(e.currentTarget.currentTime)}
              onEnded={() => onPlaying(false)}
            />
          ) : frameSrc ? (
            <img src={frameSrc} alt="Кадр ролика" draggable={false} />
          ) : (
            <div className="st-center st-mu st-sm" style={{ height: "100%" }}>
              Рисую кадр…
            </div>
          )}
        </div>
      </div>
      <div className="st-ctl">
        <span className="st-tc">{fmtTime(t)}</span>
        <span className="st-tc st-mu2">/ {fmtTime(total)}</span>
        <div
          className="st-scrub st-f1"
          ref={scrubRef}
          role="slider"
          aria-label="Перемотка"
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={t}
          tabIndex={0}
          onPointerDown={(e) => {
            onPlaying(false);
            (e.target as HTMLElement).setPointerCapture(e.pointerId);
            scrubTo(e.clientX);
          }}
          onPointerMove={(e) => e.buttons && scrubTo(e.clientX)}
        >
          <i style={{ width: `${total ? (t / total) * 100 : 0}%` }} />
          <b style={{ left: `${total ? (t / total) * 100 : 0}%` }} />
        </div>
        <button className="st-btn sq gh" aria-label="Кадр назад" onClick={() => onT(Math.max(0, t - 1 / 30))}>
          <I n="sb" />
        </button>
        <button className="st-play" aria-label={playing ? "Пауза" : "Играть"} onClick={() => onPlaying(!playing)}>
          <I n={playing ? "pause" : "play"} />
        </button>
        <button className="st-btn sq gh" aria-label="Кадр вперёд" onClick={() => onT(Math.min(total, t + 1 / 30))}>
          <I n="sf" />
        </button>
        <div className="st-f1" />
        <button className="st-xs st-mu st-link" onClick={() => onRate(rate === 1 ? 1.5 : rate === 1.5 ? 2 : rate === 2 ? 0.5 : 1)}>
          {rate}×
        </button>
        <div className="st-row st-g8 st-mu st-sm" title={useVideo ? "Громкость" : "Звук — в собранном предпросмотре"}>
          <I n="vol" />
          <input
            type="range"
            className="st-vol"
            min={0}
            max={1}
            step={0.05}
            value={volume}
            aria-label="Громкость"
            onChange={(e) => onVolume(Number(e.target.value))}
          />
        </div>
      </div>
    </section>
  );
}

// ======================================================================
// Правая панель: субтитры + бит или свойства выбранного
function RightPanel({
  sel,
  doc,
  tl,
  words,
  meta,
  commit,
  setCaps,
  setEdit,
  onDeselect,
}: {
  sel: Sel;
  doc: Doc;
  tl: Timeline | null;
  words: TLWord[];
  meta: EditorMeta;
  commit: (fn: (d: Doc) => Doc) => void;
  setCaps: (p: Partial<CaptionStyle>) => void;
  setEdit: (p: Partial<ProjectEdit>) => void;
  onDeselect: () => void;
}) {
  const caps = doc.edit.captions;
  const [newKw, setNewKw] = useState<string | null>(null);
  const kws = caps.keywords_auto ? [...caps.keywords, ...(tl?.keywords_auto ?? []).filter((k) => !caps.keywords.includes(k))] : caps.keywords;

  if (sel.kind === "sticker") {
    const s = doc.edit.stickers.find((x) => x.id === sel.id);
    if (s) {
      const upd = (p: Partial<Sticker>) =>
        commit((d) => ({ ...d, edit: { ...d.edit, stickers: d.edit.stickers.map((x) => (x.id === s.id ? { ...x, ...p } : x)) } }));
      return (
        <div className="st-col">
          <PanelHead icon="sticker" title="Стикер" onClose={onDeselect} />
          <div className="st-col st-g8 st-pad">
            <div className="st-prop">
              <span>Текст</span>
              <input className="st-input" value={s.text} maxLength={24} onChange={(e) => upd({ text: e.target.value || " " })} />
            </div>
            <div className="st-prop">
              <span>Фон</span>
              <input type="color" value={s.color} onChange={(e) => upd({ color: e.target.value.toUpperCase() })} />
              <span className="st-num">{s.color}</span>
            </div>
            <div className="st-prop">
              <span>Цвет текста</span>
              <input type="color" value={s.fg} onChange={(e) => upd({ fg: e.target.value.toUpperCase() })} />
              <span className="st-num">{s.fg}</span>
            </div>
            <Slider label="По горизонтали" value={s.x} min={0} max={1} step={0.01} fmt={(v) => `${Math.round(v * 100)}%`} onChange={(v) => upd({ x: v })} />
            <Slider label="По вертикали" value={s.y} min={0} max={1} step={0.01} fmt={(v) => `${Math.round(v * 100)}%`} onChange={(v) => upd({ y: v })} />
            <Slider label="Наклон" value={s.rot} min={-30} max={30} step={1} fmt={(v) => `${v}°`} onChange={(v) => upd({ rot: v })} />
            <div className="st-prop">
              <span>Время</span>
              <span className="st-sm">
                {fmtTime(s.start)} – {fmtTime(s.end)}
              </span>
            </div>
            <div className="st-row st-g8 st-wrap">
              {meta.stickers
                .filter((p, i, arr) => arr.findIndex((x) => x.color === p.color) === i)
                .map((p) => (
                <button key={p.text} className="st-sw" title={p.text} style={{ background: p.color }} onClick={() => upd({ color: p.color, fg: p.fg })} />
              ))}
            </div>
          </div>
        </div>
      );
    }
  }

  if (sel.kind === "word" && words[sel.i]) {
    const w = words[sel.i];
    const upd = (p: Partial<TLWord>) => commit((d) => ({ ...d, words: (d.words ?? words).map((x, i) => (i === sel.i ? { ...x, ...p } : x)) }));
    return (
      <div className="st-col">
        <PanelHead icon="cap" title="Слово субтитров" onClose={onDeselect} />
        <div className="st-col st-g8 st-pad">
          <div className="st-prop">
            <span>Текст</span>
            <input className="st-input" value={w.text} maxLength={40} onChange={(e) => upd({ text: e.target.value || "…" })} />
          </div>
          <label className="st-row st-g8">
            <span className="st-sm st-f1">Ключевое слово (подсветка)</span>
            <Toggle label="Ключевое слово" on={w.key} onChange={(v) => upd({ key: v })} />
          </label>
          <div className="st-prop">
            <span>Начало</span>
            <input
              className="st-input"
              type="number"
              step={0.05}
              value={round2(w.start)}
              onChange={(e) => upd({ start: clamp(Number(e.target.value), 0, w.end - 0.05) })}
            />
          </div>
          <div className="st-prop">
            <span>Конец</span>
            <input
              className="st-input"
              type="number"
              step={0.05}
              value={round2(w.end)}
              onChange={(e) => upd({ end: Math.max(w.start + 0.05, Number(e.target.value)) })}
            />
          </div>
          {doc.words && (
            <button className="st-btn s gh" onClick={() => commit((d) => ({ ...d, words: null }))}>
              Вернуть авто-субтитры
            </button>
          )}
        </div>
      </div>
    );
  }

  if (sel.kind === "scene" && doc.script.scenes[sel.i]) {
    const s = doc.script.scenes[sel.i] as Script["scenes"][number] & { role?: RoleId | null };
    const info = tl?.scenes[sel.i];
    const upd = (p: Record<string, unknown>) =>
      commit((d) => ({
        ...d,
        script: { ...d.script, scenes: d.script.scenes.map((x, i) => (i === sel.i ? ({ ...x, ...p } as typeof x) : x)) },
        words: "voiceover" in p || "text" in p ? null : d.words,
      }));
    return (
      <div className="st-col">
        <PanelHead icon="film" title={`Сцена ${sel.i + 1}`} onClose={onDeselect} />
        <div className="st-col st-g8 st-pad">
          <div className="st-prop">
            <span>Роль</span>
            <select className="st-input" value={s.role ?? info?.role ?? ""} onChange={(e) => upd({ role: e.target.value || null })}>
              {meta.roles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          </div>
          <div className="st-col st-g4">
            <span className="st-sm st-mu">Текст на экране</span>
            <textarea className="st-input" rows={2} value={s.text} maxLength={160} onChange={(e) => upd({ text: e.target.value })} />
          </div>
          <div className="st-col st-g4">
            <span className="st-sm st-mu">Озвучка</span>
            <textarea
              className="st-input"
              rows={3}
              value={s.voiceover ?? ""}
              maxLength={600}
              onChange={(e) => upd({ voiceover: e.target.value || null })}
            />
          </div>
          <Slider
            label="Длительность"
            value={s.duration_s}
            min={1.5}
            max={15}
            step={0.1}
            fmt={(v) => `${v.toFixed(1)} с`}
            onChange={(v) => upd({ duration_s: v })}
          />
          {info && info.duration > s.duration_s + 0.05 && (
            <span className="st-xs st-mu">Сцена длится {info.duration.toFixed(1)} с — по длине озвучки{doc.edit.beat.enabled ? " и бита" : ""}.</span>
          )}
        </div>
      </div>
    );
  }

  // по умолчанию — субтитры и бит, как в макете
  const nWords = words.length;
  const music = tl?.music;
  return (
    <div className="st-col">
      <div className="st-row st-bb st-phead">
        <I n="cap" className="st-mu" />
        <span className="st-b st-f1">Авто-субтитры</span>
        <Toggle label="Авто-субтитры" on={caps.enabled} onChange={(v) => setCaps({ enabled: v })} />
      </div>
      <div className="st-col st-g8 st-pad" style={caps.enabled ? undefined : { opacity: 0.5 }}>
        <span className="st-xs st-mu">
          {doc.words ? "Слова отредактированы вручную" : "Разложены по озвучке сцен"} · {nWords} слов
        </span>
        <div className="st-h" style={{ marginTop: 4 }}>
          Стиль
        </div>
        <div className="st-cap">
          {(
            [
              ["word", <><b>ОДНО <span className="st-hl">СЛОВО</span></b>По одному слову</>],
              ["karaoke", <><b style={{ fontSize: 10 }}><span style={{ color: "#FFD43B" }}>Караоке</span> текст</b>Караоке</>],
              ["two_lines", <><b style={{ fontSize: 10, lineHeight: "12px", textAlign: "center" }}>Две строки<br />под голос</b>Две строки</>],
              ["plate", <><b style={{ fontSize: 10, background: "#fff", color: "#111", padding: "2px 5px", borderRadius: 3 }}>Плашка</b>Плашка</>],
            ] as [CaptionStyle["style"], JSX.Element][]
          ).map(([k, el]) => (
            <button key={k} className={caps.style === k ? "on" : ""} onClick={() => setCaps({ style: k })} aria-pressed={caps.style === k}>
              {el}
            </button>
          ))}
        </div>
        <div className="st-row st-g8" style={{ marginTop: 4 }}>
          <span className="st-sm st-f1">Регистр</span>
          <Seg
            width={170}
            value={caps.case}
            options={[
              ["upper", "АБВ"],
              ["title", "Абв"],
              ["lower", "абв"],
            ]}
            onChange={(v) => setCaps({ case: v })}
          />
        </div>
        <div className="st-row st-g8">
          <span className="st-sm st-f1">Позиция</span>
          <select
            className="st-input"
            style={{ width: 170 }}
            value={caps.position}
            onChange={(e) => setCaps({ position: e.target.value as CaptionStyle["position"] })}
          >
            {POSITION_LABEL.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </div>
        <div className="st-row st-g8">
          <span className="st-sm st-f1">Ключевые слова — авто</span>
          <label className="st-swc" title="Цвет подсветки" style={{ background: caps.highlight }}>
            <input type="color" value={caps.highlight} onChange={(e) => setCaps({ highlight: e.target.value.toUpperCase() })} />
          </label>
          <Toggle label="Ключевые слова авто" on={caps.keywords_auto} onChange={(v) => setCaps({ keywords_auto: v })} />
        </div>
        <div className="st-row st-g8 st-wrap">
          {kws.slice(0, 14).map((k) => {
            const own = caps.keywords.includes(k);
            return (
              <button
                key={k}
                className="st-chip on"
                title={own ? "Убрать" : "Авто — нажмите, чтобы закрепить"}
                onClick={() =>
                  setCaps({ keywords: own ? caps.keywords.filter((x) => x !== k) : [...caps.keywords, k] })
                }
              >
                {k}
                {own && <I n="close" size={10} />}
              </button>
            );
          })}
          {newKw === null ? (
            <button className="st-chip" onClick={() => setNewKw("")}>
              + слово
            </button>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (newKw.trim()) setCaps({ keywords: [...caps.keywords, newKw.trim().slice(0, 30)] });
                setNewKw(null);
              }}
            >
              <input
                autoFocus
                className="st-input st-kw"
                value={newKw}
                maxLength={30}
                onChange={(e) => setNewKw(e.target.value)}
                onBlur={() => setNewKw(null)}
                placeholder="слово"
              />
            </form>
          )}
        </div>
      </div>
      <div className="st-bt st-col st-g8 st-pad">
        <div className="st-row st-g8">
          <I n="beat" style={{ color: "var(--st-ac)" }} />
          <span className="st-m st-f1">Синхронизация с битом</span>
          <Toggle
            label="Синхронизация с битом"
            on={doc.edit.beat.enabled}
            onChange={(v) => setEdit({ beat: { ...doc.edit.beat, enabled: v } })}
          />
        </div>
        <div className="st-xs st-mu">
          {music
            ? `${music.name}${music.bpm ? ` · ${Math.round(music.bpm)} BPM` : " · темп не распознан"} — склейки сцен и стикеры встают на доли`
            : "Добавьте музыку в панели «Музыка» — склейки сцен и стикеры встанут на доли"}
        </div>
        <Slider
          label="Точность"
          accent
          value={doc.edit.beat.strength}
          min={0}
          max={1}
          step={0.05}
          fmt={(v) => `${Math.round(v * 100)}%`}
          onChange={(v) => setEdit({ beat: { ...doc.edit.beat, strength: v } })}
        />
        <div className="st-row st-g8">
          <span className="st-sm st-f1">Резать сцены по</span>
          <Seg
            width={170}
            value={doc.edit.beat.unit}
            options={[
              ["half", "1/2"],
              ["beat", "1 доле"],
              ["bar", "такту"],
            ]}
            onChange={(v) => setEdit({ beat: { ...doc.edit.beat, unit: v } })}
          />
        </div>
      </div>
    </div>
  );
}

function PanelHead({ icon, title, onClose }: { icon: string; title: string; onClose: () => void }) {
  return (
    <div className="st-row st-bb st-phead">
      <I n={icon} className="st-mu" />
      <span className="st-b st-f1">{title}</span>
      <button className="st-btn sq gh s" aria-label="Закрыть" onClick={onClose}>
        <I n="close" size={14} />
      </button>
    </div>
  );
}

function Slider({
  label,
  value,
  min,
  max,
  step,
  fmt,
  onChange,
  accent,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  fmt: (v: number) => string;
  onChange: (v: number) => void;
  accent?: boolean;
}) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <div className={"st-prop" + (accent ? " acc" : "")}>
      <span>{label}</span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={v}
        aria-label={label}
        onChange={(e) => setV(Number(e.target.value))}
        onPointerUp={() => v !== value && onChange(v)}
        onKeyUp={() => v !== value && onChange(v)}
        onBlur={() => v !== value && onChange(v)}
      />
      <span className="st-num">{fmt(v)}</span>
    </div>
  );
}

// ======================================================================
// Таймлайн
type Drag =
  | { kind: "scene-trim"; i: number; x0: number; d0: number; cur: number }
  | { kind: "scene-move"; i: number; x0: number; target: number }
  | { kind: "word"; i: number; edge: "l" | "r" | "m"; x0: number; a0: number; b0: number; a: number; b: number }
  | { kind: "sticker"; id: string; edge: "l" | "r" | "m"; x0: number; a0: number; b0: number; a: number; b: number }
  | { kind: "music"; x0: number; s0: number; s: number }
  | { kind: "playhead" };

function TimelineView({
  tl,
  doc,
  meta,
  project,
  chars,
  words,
  t,
  total,
  pps,
  snap,
  tool,
  sel,
  hidden,
  locked,
  muted,
  aiBusy,
  onPps,
  onSnap,
  onTool,
  onT,
  onSel,
  onDelete,
  onCut,
  onHidden,
  onLocked,
  onMuted,
  onDirector,
  commit,
  onMusicStart,
}: {
  tl: Timeline | null;
  doc: Doc;
  meta: EditorMeta;
  project: StudioProject;
  chars: Character[];
  words: TLWord[];
  t: number;
  total: number;
  pps: number;
  snap: boolean;
  tool: "select" | "cut";
  sel: Sel;
  hidden: Record<TrackId, boolean>;
  locked: Record<TrackId, boolean>;
  muted: Record<string, boolean>;
  aiBusy: string | null;
  onPps: (v: number) => void;
  onSnap: (v: boolean) => void;
  onTool: (v: "select" | "cut") => void;
  onT: (t: number) => void;
  onSel: (s: Sel) => void;
  onDelete: () => void;
  onCut: (t: number) => void;
  onHidden: (k: TrackId) => void;
  onLocked: (k: TrackId) => void;
  onMuted: (k: string) => void;
  onDirector: (a: string) => void;
  commit: (fn: (d: Doc) => Doc) => void;
  onMusicStart: (s: number) => void;
}) {
  const bodyRef = useRef<HTMLDivElement>(null);
  const [vw, setVw] = useState(1280);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [editWord, setEditWord] = useState<number | null>(null);

  useEffect(() => {
    const el = bodyRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setVw(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const fitPps = total > 0 ? Math.max(20, (vw - HEAD_W - 16) / total) : 80;
  const px = pps || fitPps;
  const X = (s: number) => s * px;
  const width = Math.max(vw - HEAD_W, X(total) + 24);
  const grid = tl?.beats.times ?? [];
  const scenes = tl?.scenes ?? [];

  // привязка: доли, склейки сцен и плейхед, в пределах 8 px
  const snapT = useCallback(
    (v: number, own?: number[]) => {
      if (!snap) return v;
      const cands = [...grid, ...scenes.map((s) => s.start), total, t].filter((c) => !own?.includes(c));
      let best = v;
      let bd = 8 / px;
      for (const c of cands) {
        const d = Math.abs(c - v);
        if (d < bd) {
          bd = d;
          best = c;
        }
      }
      return best;
    },
    [snap, grid, scenes, total, t, px],
  );

  const timeAt = (clientX: number) => {
    const el = bodyRef.current!;
    const r = el.getBoundingClientRect();
    return clamp((clientX - r.left - HEAD_W + el.scrollLeft) / px, 0, total);
  };

  // ---------- перетаскивание ----------
  useEffect(() => {
    if (!drag) return;
    const move = (e: PointerEvent) => {
      const dt = (e.clientX - ("x0" in drag ? drag.x0 : 0)) / px;
      if (drag.kind === "playhead") onT(snapT(timeAt(e.clientX)));
      else if (drag.kind === "scene-trim") setDrag({ ...drag, cur: clamp(drag.d0 + dt, 1.5, 15) });
      else if (drag.kind === "scene-move") {
        const at = timeAt(e.clientX);
        let target = scenes.findIndex((s) => at < s.start + s.duration / 2);
        if (target < 0) target = scenes.length;
        setDrag({ ...drag, target });
      } else if (drag.kind === "word" || drag.kind === "sticker") {
        let a = drag.a0;
        let b = drag.b0;
        const minLen = drag.kind === "word" ? 0.08 : 0.3;
        if (drag.edge === "m") {
          a = snapT(clamp(drag.a0 + dt, 0, total - (drag.b0 - drag.a0)), [drag.a0]);
          b = a + (drag.b0 - drag.a0);
        } else if (drag.edge === "l") a = snapT(clamp(drag.a0 + dt, 0, drag.b0 - minLen), [drag.a0]);
        else b = snapT(clamp(drag.b0 + dt, drag.a0 + minLen, total), [drag.b0]);
        setDrag({ ...drag, a, b });
      } else if (drag.kind === "music") {
        setDrag({ ...drag, s: clamp(drag.s0 - dt, 0, Math.max(0, (tl?.music?.duration ?? 600) - 1)) });
      }
    };
    const up = () => {
      const d = drag;
      setDrag(null);
      if (d.kind === "scene-trim" && Math.abs(d.cur - d.d0) > 0.04) {
        commit((doc0) => ({
          ...doc0,
          script: {
            ...doc0.script,
            scenes: doc0.script.scenes.map((s, i) => (i === d.i ? { ...s, duration_s: Math.round(d.cur * 10) / 10 } : s)),
          },
        }));
      } else if (d.kind === "scene-move" && d.target !== d.i && d.target !== d.i + 1) {
        commit((doc0) => {
          const sc = [...doc0.script.scenes];
          const [m] = sc.splice(d.i, 1);
          sc.splice(d.target > d.i ? d.target - 1 : d.target, 0, m);
          return { ...doc0, script: { ...doc0.script, scenes: sc }, words: null };
        });
      } else if (d.kind === "word" && (d.a !== d.a0 || d.b !== d.b0)) {
        commit((doc0) => ({
          ...doc0,
          words: (doc0.words ?? words).map((w, i) => (i === d.i ? { ...w, start: round2(d.a), end: round2(d.b) } : w)),
        }));
      } else if (d.kind === "sticker" && (d.a !== d.a0 || d.b !== d.b0)) {
        commit((doc0) => ({
          ...doc0,
          edit: {
            ...doc0.edit,
            stickers: doc0.edit.stickers.map((s) => (s.id === d.id ? { ...s, start: round2(d.a), end: round2(d.b) } : s)),
          },
        }));
      } else if (d.kind === "music" && Math.abs(d.s - d.s0) > 0.02) {
        onMusicStart(round2(d.s));
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up, { once: true });
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    // timeAt использует ref — безопасно
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drag, px, snapT, total, scenes, words, commit, onT, onMusicStart, tl]);

  const lane = (k: TrackId) => (hidden[k] ? " off" : "") + (locked[k] ? " locked" : "");
  const canEdit = (k: TrackId) => !locked[k] && !hidden[k];

  // временные длины сцен при подрезке
  const sceneView = scenes.map((s) => ({ ...s }));
  if (drag?.kind === "scene-trim") {
    const base = sceneView[drag.i];
    const delta = drag.cur - (doc.script.scenes[drag.i]?.duration_s ?? base.duration);
    const nd = Math.max(base.duration + delta, 0.5);
    const shift = nd - base.duration;
    base.duration = nd;
    for (let k = drag.i + 1; k < sceneView.length; k++) sceneView[k].start += shift;
  }

  const roleChips = scenes.map((s) => ({ ...s, color: ROLE_COLOR[s.role] ?? "#888" }));
  const selScene = sel.kind === "scene" ? sel.i : -1;
  const charName = chars.find((c) => c.id === project.character?.character_id)?.name ?? "Ведущий";
  const char2 = chars.find((c) => c.id === (project.character?.partner_id ?? doc.edit.character2_id))?.name ?? "Куб";
  const two = doc.edit.format === "split" || doc.edit.format === "dialog";

  const rulerMarks = [];
  const stepS = px >= 60 ? 1 : px >= 30 ? 2 : 5;
  for (let s = 0; s <= Math.ceil(total) + 1; s += stepS) rulerMarks.push(s);

  const heads: [TrackId, string, string, number, "eye" | "vol"][] = [
    ["scenes", "Сцены", "film", 44, "eye"],
    ["subs", "Субтитры", "cap", 30, "eye"],
    ["voice", "Голос", "mic", 32, "vol"],
    ["char", two ? "Персонажи" : "Персонаж", "user", 30, "eye"],
    ["music", "Музыка", "music", 32, "vol"],
    ["stickers", "Стикеры", "sticker", 30, "eye"],
  ];

  const onLaneDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    const at = timeAt(e.clientX);
    if (tool === "cut") onCut(at);
    else {
      onSel({ kind: "none" });
      onT(snapT(at));
      setDrag({ kind: "playhead" });
    }
  };

  return (
    <section className="st-tl" aria-label="Таймлайн">
      <div className="st-tlbar">
        <button className={"st-btn sq gh s" + (tool === "select" ? " on" : "")} title="Выбор (V)" onClick={() => onTool("select")}>
          <I n="cursor" size={14} />
        </button>
        <button className={"st-btn sq gh s" + (tool === "cut" ? " on" : "")} title="Разрезать сцену (C, S — под плейхедом)" onClick={() => onTool("cut")}>
          <I n="cut" size={14} />
        </button>
        <button className="st-btn sq gh s" title="Удалить выбранное (Delete)" disabled={sel.kind === "none"} onClick={onDelete}>
          <I n="trash" size={14} />
        </button>
        <span className="st-vsep" />
        <span className="st-xs st-mu" style={{ marginRight: 4 }}>
          Сцены от ИИ:
        </span>
        <div className="st-row st-g4 st-chips">
          {roleChips.map((s, i) => (
            <button
              key={i}
              className={"st-aichip" + (selScene === i ? " on" : "")}
              onClick={() => {
                onSel({ kind: "scene", i });
                onT(s.start + 0.01);
              }}
            >
              <span className="d" style={{ background: s.color }} />
              {s.role_name}
              {i === 0 ? ` · 0–${s.duration.toFixed(1).replace(".", ",")} с` : ""}
            </button>
          ))}
          <button className="st-aichip st-mu" disabled={!!aiBusy} onClick={() => onDirector("variant")}>
            <I n="spark" size={14} />
            {aiBusy === "variant" ? "Пишу…" : "Ещё вариант"}
          </button>
        </div>
        <div className="st-f1" />
        <button className={"st-btn s gh" + (snap ? " acc" : "")} onClick={() => onSnap(!snap)} aria-pressed={snap} title="Края клипов прилипают к долям, склейкам и плейхеду">
          <I n="mag" size={14} />
          Привязка к биту
        </button>
        <button className="st-btn sq gh s" aria-label="Уменьшить" onClick={() => onPps(Math.max(20, px / 1.3))}>
          <I n="zout" size={14} />
        </button>
        <input
          type="range"
          className="st-zoom"
          min={20}
          max={300}
          value={Math.round(px)}
          aria-label="Масштаб"
          onChange={(e) => onPps(Number(e.target.value))}
          onDoubleClick={() => onPps(0)}
        />
        <button className="st-btn sq gh s" aria-label="Увеличить" onClick={() => onPps(Math.min(300, px * 1.3))}>
          <I n="zin" size={14} />
        </button>
      </div>
      <div className={"st-tl-body" + (tool === "cut" ? " cut" : "")} ref={bodyRef}>
        <div style={{ width: HEAD_W + width, position: "relative" }}>
          {/* линейка */}
          <div className="st-ruler">
            <div className="st-th-blank" />
            <div className="st-ruler-lane" style={{ width }} onPointerDown={onLaneDown}>
              {rulerMarks.map((s) => (
                <div key={s} className="st-tick" style={{ left: X(s) }}>
                  {fmtTime(s).slice(0, 5)}
                </div>
              ))}
            </div>
          </div>
          {heads.map(([k, label, icon, h, kind]) => (
            <div key={k} className="st-trk" style={{ height: h }}>
              <div className="st-th">
                <I n={icon} size={14} />
                <span className="st-f1">{label}</span>
                {kind === "eye" ? (
                  <button className="st-ib" aria-label={hidden[k] ? "Показать" : "Скрыть"} onClick={() => onHidden(k)}>
                    <I n={hidden[k] ? "eyeoff" : "eye"} size={14} />
                  </button>
                ) : (
                  <button className="st-ib" aria-label={muted[k] ? "Включить звук" : "Без звука на таймлайне"} onClick={() => onMuted(k)}>
                    <I n="vol" size={14} style={muted[k] ? { opacity: 0.35 } : undefined} />
                  </button>
                )}
                <button className="st-ib" aria-label={locked[k] ? "Разблокировать" : "Заблокировать"} onClick={() => onLocked(k)}>
                  <I n={locked[k] ? "lock" : "unlock"} size={14} />
                </button>
              </div>
              <div className={"st-lane" + lane(k)} style={{ width }} onPointerDown={onLaneDown}>
                {k === "scenes" &&
                  sceneView.map((s, i) => {
                    const thumbs = Math.max(1, Math.round((X(s.duration) - 2) / 56));
                    const isSel = selScene === i;
                    return (
                      <div
                        key={i}
                        className={"st-clip scene" + (isSel ? " sel" : "") + (drag?.kind === "scene-move" && drag.i === i ? " ghost" : "")}
                        style={{ left: X(s.start) + 1, width: Math.max(4, X(s.duration) - 2) }}
                        onPointerDown={(e) => {
                          e.stopPropagation();
                          if (tool === "cut") return onCut(timeAt(e.clientX));
                          onSel({ kind: "scene", i });
                          if (canEdit("scenes")) setDrag({ kind: "scene-move", i, x0: e.clientX, target: i });
                        }}
                      >
                        <div className="st-thumbs">
                          {Array.from({ length: Math.min(thumbs, 24) }, (_, n) => (
                            <div key={n} />
                          ))}
                        </div>
                        <span className="st-lbl" style={{ boxShadow: `inset 3px 0 0 ${ROLE_COLOR[s.role] ?? "#888"}` }}>
                          {i + 1}. {s.role_name}
                        </span>
                        {canEdit("scenes") && (
                          <span
                            className="st-trim r"
                            title="Длительность сцены"
                            onPointerDown={(e) => {
                              e.stopPropagation();
                              onSel({ kind: "scene", i });
                              setDrag({ kind: "scene-trim", i, x0: e.clientX, d0: doc.script.scenes[i].duration_s, cur: doc.script.scenes[i].duration_s });
                            }}
                          />
                        )}
                      </div>
                    );
                  })}
                {k === "scenes" && drag?.kind === "scene-move" && drag.target !== drag.i && drag.target !== drag.i + 1 && (
                  <div className="st-insert" style={{ left: X(drag.target < sceneView.length ? sceneView[drag.target].start : total) }} />
                )}
                {k === "subs" &&
                  words.map((w, i) => {
                    const dd = drag?.kind === "word" && drag.i === i ? drag : null;
                    const a = dd ? dd.a : w.start;
                    const b = dd ? dd.b : w.end;
                    const isSel = sel.kind === "word" && sel.i === i;
                    return (
                      <div
                        key={i}
                        className={"st-w" + (w.key ? " k" : "") + (isSel ? " sel" : "")}
                        style={{ left: X(a), width: Math.max(3, X(b - a) - 2) }}
                        title={w.text}
                        onPointerDown={(e) => {
                          e.stopPropagation();
                          if (tool === "cut") return onCut(timeAt(e.clientX));
                          onSel({ kind: "word", i });
                          if (!canEdit("subs")) return;
                          const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
                          const edge = e.clientX - r.left < 5 ? "l" : r.right - e.clientX < 5 ? "r" : "m";
                          setDrag({ kind: "word", i, edge, x0: e.clientX, a0: w.start, b0: w.end, a: w.start, b: w.end });
                        }}
                        onDoubleClick={() => canEdit("subs") && setEditWord(i)}
                      >
                        {editWord === i ? (
                          <input
                            autoFocus
                            className="st-winput"
                            defaultValue={w.text}
                            maxLength={40}
                            onPointerDown={(e) => e.stopPropagation()}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                              if (e.key === "Escape") setEditWord(null);
                            }}
                            onBlur={(e) => {
                              const v = e.target.value.trim();
                              setEditWord(null);
                              if (v && v !== w.text)
                                commit((d) => ({ ...d, words: (d.words ?? words).map((x, j) => (j === i ? { ...x, text: v } : x)) }));
                            }}
                          />
                        ) : (
                          (doc.edit.captions.case === "upper" ? w.text.toUpperCase() : w.text)
                        )}
                      </div>
                    );
                  })}
                {k === "voice" &&
                  (tl?.voice ?? []).map((v, i) => (
                    <div key={i} className="st-clip voice" style={{ left: X(v.start), width: Math.max(4, X(v.end - v.start) - 1) }}>
                      <Wave seed={i + 3} w={X(v.end - v.start)} color="#8FD3A8" />
                      {i === 0 && <span className="st-lbl">{voiceLabel(project)}</span>}
                    </div>
                  ))}
                {k === "voice" && !(tl?.voice ?? []).length && (
                  <span className="st-empty-lane">Без озвучки — выберите голос в «Сценарии и озвучке»</span>
                )}
                {k === "char" &&
                  sceneView.map((s, i) => (
                    <div key={i} className="st-clip char" style={{ left: X(s.start) + 1, width: Math.max(4, X(s.duration) - 2) }}>
                      {doc.edit.format === "dialog"
                        ? `${i % 2 ? char2 : charName}: реплика`
                        : two
                          ? `${charName} · ${char2}: ${i === 0 ? "интерес" : s.role === "cta" ? "радость" : "реакция"}`
                          : doc.edit.format
                            ? `${charName}: говорит`
                            : project.character?.character_id
                              ? `${charName}`
                              : "Без персонажа"}
                    </div>
                  ))}
                {k === "music" && tl?.music && (
                  <div
                    className="st-clip music"
                    style={{ left: 0, width: X(total) }}
                    title="Перетащите, чтобы выбрать, с какого места звучит трек"
                    onPointerDown={(e) => {
                      e.stopPropagation();
                      if (!canEdit("music")) return;
                      const s0 = tl.music?.start_s ?? 0;
                      setDrag({ kind: "music", x0: e.clientX, s0, s: s0 });
                    }}
                  >
                    <Wave seed={9} w={X(total)} color="#8FB3E8" offset={drag?.kind === "music" ? drag.s : tl.music.start_s} px={px} />
                    <span className="st-lbl">
                      {tl.music.name}
                      {tl.music.license ? ` · ${tl.music.license}` : ""}
                      {(drag?.kind === "music" ? drag.s : tl.music.start_s) > 0
                        ? ` · с ${fmtTime(drag?.kind === "music" ? drag.s : tl.music.start_s).slice(0, 5)}`
                        : ""}
                    </span>
                  </div>
                )}
                {k === "music" && !tl?.music && <span className="st-empty-lane">Музыки нет — панель «Музыка» слева</span>}
                {k === "stickers" &&
                  doc.edit.stickers.map((s) => {
                    const dd = drag?.kind === "sticker" && drag.id === s.id ? drag : null;
                    const a = dd ? dd.a : s.start;
                    const b = dd ? dd.b : s.end;
                    const isSel = sel.kind === "sticker" && sel.id === s.id;
                    return (
                      <div
                        key={s.id}
                        className={"st-clip stick" + (isSel ? " sel" : "")}
                        style={{ left: X(a) + 1, width: Math.max(8, X(b - a) - 2) }}
                        onPointerDown={(e) => {
                          e.stopPropagation();
                          onSel({ kind: "sticker", id: s.id });
                          if (!canEdit("stickers")) return;
                          const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
                          const edge = e.clientX - r.left < 6 ? "l" : r.right - e.clientX < 6 ? "r" : "m";
                          setDrag({ kind: "sticker", id: s.id, edge, x0: e.clientX, a0: s.start, b0: s.end, a: s.start, b: s.end });
                        }}
                      >
                        <span className="st-stk sm" style={{ background: s.color, color: s.fg }}>
                          {s.text}
                        </span>
                      </div>
                    );
                  })}
              </div>
            </div>
          ))}
          {/* доли и плейхед поверх дорожек */}
          <div className="st-beats" style={{ left: HEAD_W, width }}>
            {grid
              .filter((g) => g <= total + 0.01)
              .map((g, i) => (
                <div key={i} className="st-beat" style={{ left: X(g) }} />
              ))}
          </div>
          <div
            className="st-ph"
            style={{ left: HEAD_W + X(t) }}
            onPointerDown={(e) => {
              e.stopPropagation();
              setDrag({ kind: "playhead" });
            }}
          />
        </div>
      </div>
      {tl?.estimated && (
        <div className="st-tl-note st-xs st-mu">
          Длины сцен — по оценке озвучки. Точные появятся после «Собрать предпросмотр».
          {meta.formats.length ? "" : ""}
        </div>
      )}
    </section>
  );
}

function round2(v: number) {
  return Math.round(v * 100) / 100;
}

function voiceLabel(p: StudioProject): string {
  const v = p.audio?.voice_id;
  if (v === "recorded") return "Своя запись";
  if (!v || v === "custom") return "Голос по умолчанию";
  return `Голос: ${v}`;
}

function Wave({ seed, w, color, offset = 0, px = 80 }: { seed: number; w: number; color: string; offset?: number; px?: number }) {
  const n = Math.max(4, Math.min(400, Math.floor(w / 4)));
  const sh = Math.round((offset * px) / 4);
  const bars = useMemo(() => wave(seed, n + 400), [seed, n]);
  return (
    <div className="st-wf" style={{ color }}>
      {bars.slice(sh % 400, (sh % 400) + n).map((h, i) => (
        <i key={i} style={{ height: `${Math.round(h * 100)}%` }} />
      ))}
    </div>
  );
}

// ======================================================================
function ExportDialog({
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

import { useEffect, useMemo, useState } from "react";
import type { Script } from "../../types";
import {
  type CaptionStyle,
  type FormatId,
  type ProjectEdit,
  type StudioProject,
  type TLWord,
} from "../../editorApi";
import { DEFAULT_MOTION } from "../../editorApi";

// ---------- иконки экрана (свои, чтобы не трогать общий icons.tsx) ----------
export const IP: Record<string, JSX.Element> = {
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
  image: (
    <>
      <rect x="2" y="2.5" width="12" height="11" rx="1.5" />
      <path d="m2.5 11 3.5-3.5 3 3 2-2 2.5 2.5" />
    </>
  ),
  bolt: <path d="M9 1.5 3.5 9H8l-1 5.5L12.5 7H8z" />,
  motion: <path d="M2 11.5c2.5 0 3-7 5.5-7S10 11.5 14 11.5M2 4.5h2M12 4.5h2" />,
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

export function I({ n, size = 16, style, className }: { n: string; size?: number; style?: React.CSSProperties; className?: string }) {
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
export function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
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

export function Seg<T extends string>({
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

export function wave(seed: number, n: number): number[] {
  // декоративная огибающая: настоящей формы волны ядро не отдаёт
  let x = seed * 9301 + 49297;
  const out: number[] = [];
  for (let i = 0; i < n; i++) {
    x = (x * 9301 + 49297) % 233280;
    out.push(0.25 + 0.75 * Math.abs(Math.sin(i * 0.37 + seed)) * (0.5 + (x / 233280) * 0.5));
  }
  return out;
}

export const FORMAT_PV: Record<FormatId, JSX.Element> = {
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

export const POSITION_LABEL: [CaptionStyle["position"], string][] = [
  ["auto", "Авто (по формату)"],
  ["seam", "На стыке сплита"],
  ["top", "Сверху"],
  ["center", "По центру"],
  ["bottom", "Снизу"],
];

export type PanelId =
  | "format"
  | "hook"
  | "cover"
  | "broll"
  | "templates"
  | "text"
  | "music"
  | "character"
  | "stickers"
  | "transitions"
  | "effects"
  | "motion";
export const RAIL: [PanelId, string, string][] = [
  ["format", "Формат", "layers"],
  ["hook", "Хук", "bolt"],
  ["cover", "Обложка", "image"],
  ["broll", "Вставки", "film"],
  ["templates", "Шаблоны", "tpl"],
  ["text", "Текст", "type"],
  ["music", "Музыка", "music"],
  ["character", "Персонаж", "user"],
  ["stickers", "Стикеры", "sticker"],
  ["transitions", "Переходы", "trans"],
  ["effects", "Эффекты", "fx"],
  ["motion", "Моушн", "motion"],
];

export type Sel =
  | { kind: "none" }
  | { kind: "scene"; i: number }
  | { kind: "word"; i: number }
  | { kind: "sticker"; id: string };

export interface Doc {
  edit: ProjectEdit;
  script: Script;
  words: TLWord[] | null; // null — авто из озвучки
}

export type TrackId = "scenes" | "subs" | "voice" | "char" | "music" | "stickers";

export const HEAD_W = 160;
export const MAX_SCENES = 12;

export function clamp(v: number, a: number, b: number) {
  return Math.max(a, Math.min(b, v));
}

export function sameJSON(a: unknown, b: unknown) {
  return JSON.stringify(a) === JSON.stringify(b);
}

export function speechOf(s: Script["scenes"][number]): string {
  // как core script.speech_text: без voiceover голос читает текст и пункты макета (шаги, карточки или items)
  const lines =
    s.template === "step_map" && s.steps?.length
      ? s.steps.map((x) => x.title)
      : s.template === "card_grid" && s.cards?.length
        ? s.cards.map((x) => x.title)
        : (s.items ?? []);
  return (s.voiceover || [s.text, ...lines].join(" ")).trim();
}

export function normEdit(e: Partial<ProjectEdit> | undefined): ProjectEdit {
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
    effects: { transition: "wipe", progress_bar: true, beat_pulse: false, hook_punch: false, ...(e?.effects ?? {}) },
    character2_id: e?.character2_id ?? null,
    voice2_id: e?.voice2_id ?? null,
    platform: e?.platform ?? null,
    broll: e?.broll ?? [],
    cover: { title: null, t: null, style: "plate", position: "center", ...(e?.cover ?? {}) },
    motion: { ...DEFAULT_MOTION, ...(e?.motion ?? {}) },
  };
}


export function PanelHead({ icon, title, onClose }: { icon: string; title: string; onClose: () => void }) {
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

export function Slider({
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


export function round2(v: number) {
  return Math.round(v * 100) / 100;
}

export function voiceLabel(p: StudioProject): string {
  const v = p.audio?.voice_id;
  if (v === "recorded") return "Своя запись";
  if (!v || v === "custom") return "Голос по умолчанию";
  return `Голос: ${v}`;
}

export function Wave({ seed, w, color, offset = 0, px = 80 }: { seed: number; w: number; color: string; offset?: number; px?: number }) {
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

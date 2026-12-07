import { useEffect, useRef, useState } from "react";
import { charApi } from "../../charApi";
import {
  EMOTION_ICON,
  PART_ICON,
  POSE_ICON,
  fmtSlider,
  type CatalogV2,
  type CharacterV2,
  type PartDef,
  type PartState,
} from "../../charTypes";
import {
  I,
  PathIcon,
  Slider,
  GradBar,
  mainColor,
  useDebounced,
  Toggle,
} from "./shared";

/* ---------------- категории правой панели ---------------- */
export type CatId =
  "face" | "eyes" | "hair" | "body" | "clothes" | "acc" | "colors" | "pose";

export const CATS: { id: CatId; name: string; icon: string }[] = [
  { id: "face", name: "Лицо", icon: "face" },
  { id: "eyes", name: "Глаза", icon: "eye" },
  { id: "hair", name: "Причёска", icon: "hair" },
  { id: "body", name: "Тело", icon: "paw" },
  { id: "clothes", name: "Одежда", icon: "shirt" },
  { id: "acc", name: "Аксессуары", icon: "gem" },
  { id: "colors", name: "Цвета", icon: "pal" },
  { id: "pose", name: "Поза", icon: "pose" },
];

const HUMAN: Partial<Record<CatId, string[]>> = {
  face: ["face", "skin", "nose", "mouth", "beard"],
  eyes: ["eyes", "brows"],
  hair: ["hair", "hair_fringe", "hair_back", "ponytail"],
  clothes: ["top", "jacket", "bottom", "shoes"],
  acc: [
    "hat",
    "glasses",
    "earrings",
    "headphones",
    "scarf",
    "neck",
    "bag",
    "backpack",
  ],
};
const ACC_IDS = ["scarf", "backpack", "shirt", "glasses", "headphones", "hat"];

/** Какие части вида попадают в категорию (у человека — по смыслу, у остальных — по группе каталога). */
export function partsByCat(
  cat: CatalogV2,
  ch: CharacterV2,
  parts: string[],
): Record<CatId, string[]> {
  const out: Record<CatId, string[]> = {
    face: [],
    eyes: [],
    hair: [],
    body: [],
    clothes: [],
    acc: [],
    colors: [],
    pose: [],
  };
  if (ch.kind === "human") {
    for (const [c, ids] of Object.entries(HUMAN) as [CatId, string[]][])
      out[c] = ids.filter((p) => parts.includes(p));
    return out;
  }
  for (const p of parts) {
    const g = cat.parts[p]?.group;
    if (p === "eyes" || p === "brows") out.eyes.push(p);
    else if (ACC_IDS.includes(p) || g === "accessories") out.acc.push(p);
    else if (g === "clothes") out.clothes.push(p);
    else if (g === "head") out.face.push(p);
    else out.body.push(p);
  }
  return out;
}

/** Где искать часть, выбранную кликом по персонажу. */
export function catOfPart(
  map: Record<CatId, string[]>,
  pid: string,
): CatId | null {
  for (const c of CATS) if (map[c.id].includes(pid)) return c.id;
  return null;
}

export function CategoryRail({
  cats,
  current,
  onPick,
}: {
  cats: { id: CatId; name: string; icon: string }[];
  current: CatId;
  onPick: (c: CatId) => void;
}) {
  return (
    <nav className="ce-rail" role="tablist" aria-label="Категории">
      {cats.map((c) => (
        <button
          key={c.id}
          role="tab"
          aria-selected={current === c.id}
          className={"ce-rail-it" + (current === c.id ? " on" : "")}
          onClick={() => onPick(c.id)}
        >
          <I n={c.icon} s={20} />
          <span>{c.name}</span>
        </button>
      ))}
    </nav>
  );
}

/* ---------------- цвета ---------------- */
/** Быстрые цвета одежды и аксессуаров (у кожи, волос и глаз — свои палитры из каталога). */
export const CLOTH_SWATCHES = [
  "#2a2b2f",
  "#f4efe6",
  "#4c7dff",
  "#1f3a5f",
  "#3fb5c9",
  "#2f8f86",
  "#6fcf97",
  "#5b7f3a",
  "#f2c94c",
  "#c96f2b",
  "#e2574c",
  "#b8343c",
  "#ff8fb1",
  "#8e6cf0",
  "#9aa0a8",
  "#8a5a32",
];

export function Swatches({
  label,
  colors,
  value,
  onPick,
}: {
  label: string;
  colors: string[];
  value: string | null;
  onPick: (c: string) => void;
}) {
  const v = (value ?? "").toLowerCase();
  return (
    <div className="ce-sw" role="group" aria-label={`Палитра: ${label}`}>
      {colors.map((c) => (
        <button
          key={c}
          className={"ce-swatch" + (v === c.toLowerCase() ? " on" : "")}
          style={{ background: c }}
          title={c.toUpperCase()}
          aria-label={`${label} ${c.toUpperCase()}`}
          aria-pressed={v === c.toLowerCase()}
          onClick={() => onPick(c)}
        />
      ))}
      <label className="ce-swatch ce-swatch-own" title="Свой цвет">
        <I n="plus" s={12} />
        <input
          type="color"
          value={value ?? "#888888"}
          aria-label={`${label}: свой цвет`}
          onChange={(e) => onPick(e.target.value)}
        />
      </label>
    </div>
  );
}

function paletteFor(cat: CatalogV2, c: { palette?: string }): string[] {
  return (c.palette && cat.palettes?.[c.palette]) || CLOTH_SWATCHES;
}

/* ---------------- часть: миниатюры форм, окрас, цвета, тонкая настройка ---------------- */
export function PartSection({
  cat,
  def,
  part,
  ch,
  selected,
  onChange,
  onReset,
}: {
  cat: CatalogV2;
  def: PartDef;
  part: PartState;
  ch: CharacterV2;
  selected: boolean;
  onChange: (p: Partial<PartState>) => void;
  onReset: () => void;
}) {
  const [thumbs, setThumbs] = useState<Record<string, string>>({});
  const shapes = Object.entries(def.shapes);
  const key = useDebounced(
    JSON.stringify({
      ...ch,
      parts: { ...ch.parts, [def.id]: { ...part, shape: "" } },
    }),
    300,
  );
  useEffect(() => {
    if (!shapes.length) return;
    let live = true;
    charApi
      .presets(JSON.parse(key) as CharacterV2, def.id)
      .then((r) => live && setThumbs(r.thumbs))
      .catch(() => undefined);
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, def.id]);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (selected)
      ref.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [selected]);

  const pats = Object.entries(def.patterns ?? {});
  const off = def.optional && !part.on;
  const fine =
    def.sliders.length > 0 || (def.gradient && def.colors.length > 1);
  return (
    <section
      ref={ref}
      className={"ce-part" + (selected ? " sel" : "")}
      aria-label={def.name}
    >
      <header className="ce-part-h">
        <I n={PART_ICON[def.icon] ?? "dots"} s={16} className="cc-mu" />
        <span className="ce-part-name">{def.name}</span>
        <div className="cc-f1" />
        {def.optional && (
          <Toggle
            label="Показать"
            on={part.on}
            onChange={(v) => onChange({ on: v })}
          />
        )}
        <button
          className="cc-btn gh sq s"
          title="Как было у вида"
          aria-label={`Сбросить: ${def.name}`}
          onClick={onReset}
        >
          <I n="rot" s={14} />
        </button>
      </header>
      {shapes.length > 0 && (
        <div
          className={"ce-grid" + (off ? " off" : "")}
          role="radiogroup"
          aria-label={`${def.name}: форма`}
        >
          {shapes.map(([id, name]) => {
            const on = part.shape === id && !off;
            return (
              <button
                key={id}
                role="radio"
                aria-checked={on}
                aria-label={name}
                title={name}
                className={"ce-tile" + (on ? " on" : "")}
                onClick={() =>
                  onChange(
                    def.optional ? { shape: id, on: true } : { shape: id },
                  )
                }
              >
                <span
                  className="ce-tile-img"
                  dangerouslySetInnerHTML={{ __html: thumbs[id] ?? "" }}
                />
                <span className="ce-tile-name">{name}</span>
              </button>
            );
          })}
        </div>
      )}
      {pats.length > 0 && (
        <div
          className="ce-chips"
          role="radiogroup"
          aria-label={`${def.name}: окрас`}
        >
          {pats.map(([id, n]) => (
            <button
              key={id}
              role="radio"
              aria-checked={part.pattern === id}
              className={"cc-chip" + (part.pattern === id ? " on" : "")}
              onClick={() => onChange({ pattern: id })}
            >
              {n}
            </button>
          ))}
        </div>
      )}
      {def.colors.map((c) => (
        <div key={c.key} className="ce-colorrow">
          <span className="cc-xs cc-mu">{c.label}</span>
          <Swatches
            label={def.colors.length > 1 ? `${def.name} · ${c.label}` : c.label}
            colors={paletteFor(cat, c)}
            value={part[c.key] ?? (c.key === "color" ? mainColor(ch) : null)}
            onPick={(v) => onChange({ [c.key]: v } as Partial<PartState>)}
          />
        </div>
      ))}
      {fine && (
        <details className="ce-fine">
          <summary>Тонкая настройка</summary>
          {def.sliders.map((s) => {
            const v = part.p[s.id] ?? s.default;
            return (
              <Slider
                key={s.id}
                label={s.label}
                min={s.min}
                max={s.max}
                value={v}
                text={fmtSlider(s, v)}
                onChange={(n) => onChange({ p: { ...part.p, [s.id]: n } })}
              />
            );
          })}
          {def.gradient && def.colors.length > 1 && (
            <GradBar
              a={part.color ?? mainColor(ch)}
              b={part.color2 ?? "#ffffff"}
              on={part.grad}
              at={part.grad_at}
              onChange={(grad, grad_at) => onChange({ grad, grad_at })}
            />
          )}
        </details>
      )}
    </section>
  );
}

/* ---------------- «Цвета»: все цвета персонажа в одном месте ---------------- */
export function ColorsPanel({
  cat,
  ch,
  parts,
  onPart,
}: {
  cat: CatalogV2;
  ch: CharacterV2;
  parts: string[];
  onPart: (pid: string, p: Partial<PartState>) => void;
}) {
  const rows = parts
    .filter(
      (p) =>
        cat.parts[p]?.colors.length &&
        ch.parts[p] &&
        (ch.parts[p].on || !cat.parts[p].optional),
    )
    .flatMap((p) => cat.parts[p].colors.map((c) => ({ p, c })));
  return (
    <div className="ce-colors">
      {rows.map(({ p, c }) => {
        const label =
          cat.parts[p].colors.length > 1
            ? `${cat.parts[p].name} · ${c.label}`
            : cat.parts[p].name;
        return (
          <div key={p + c.key} className="ce-colorrow">
            <span className="cc-xs cc-mu">{label}</span>
            <Swatches
              label={label}
              colors={paletteFor(cat, c)}
              value={
                ch.parts[p][c.key] ?? (c.key === "color" ? mainColor(ch) : null)
              }
              onPick={(v) => onPart(p, { [c.key]: v } as Partial<PartState>)}
            />
          </div>
        );
      })}
    </div>
  );
}

/* ---------------- «Поза»: поза, эмоция, анимация ---------------- */
export function PosePanel({
  cat,
  ch,
  onChange,
}: {
  cat: CatalogV2;
  ch: CharacterV2;
  onChange: (p: Partial<CharacterV2>) => void;
}) {
  return (
    <div className="ce-pose">
      <div className="cc-h">Поза</div>
      <div
        className="ce-grid ce-grid-icons"
        role="radiogroup"
        aria-label="Поза"
      >
        {cat.poses.map((p) => (
          <button
            key={p.id}
            role="radio"
            aria-checked={ch.pose === p.id}
            aria-label={p.name}
            className={"ce-tile" + (ch.pose === p.id ? " on" : "")}
            onClick={() => onChange({ pose: p.id })}
          >
            <span className="ce-tile-ic">
              <PathIcon d={POSE_ICON[p.id] ?? POSE_ICON.stand} s={30} />
            </span>
            <span className="ce-tile-name">{p.name}</span>
          </button>
        ))}
      </div>
      <div className="cc-h">Эмоция</div>
      <div
        className="ce-grid ce-grid-icons"
        role="radiogroup"
        aria-label="Эмоция"
      >
        {cat.emotions.map((e) => (
          <button
            key={e.id}
            role="radio"
            aria-checked={ch.emotion === e.id}
            aria-label={e.name}
            className={"ce-tile" + (ch.emotion === e.id ? " on" : "")}
            onClick={() => onChange({ emotion: e.id })}
          >
            <span className="ce-tile-ic">
              <svg
                className="cc-ic"
                width={30}
                height={30}
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <circle cx="12" cy="12" r="9" />
                <path
                  d={e.id === "wink" ? "M9 9.5h.01" : "M9 9.5h.01M15 9.5h.01"}
                />
                <path d={EMOTION_ICON[e.id] ?? EMOTION_ICON.neutral} />
              </svg>
            </span>
            <span className="ce-tile-name">{e.name}</span>
          </button>
        ))}
      </div>
      <div className="cc-h">В ролике</div>
      <div className="ce-toggles">
        <Toggle
          label="Моргание"
          on={ch.blink}
          onChange={(v) => onChange({ blink: v })}
        />
        <Toggle
          label="Рот под голос"
          on={ch.lipsync}
          onChange={(v) => onChange({ lipsync: v })}
        />
      </div>
    </div>
  );
}

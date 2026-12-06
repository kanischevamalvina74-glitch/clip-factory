import { useEffect, useRef, useState } from "react";
import {
  ICONS,
  type CharacterV2,
} from "../../charTypes";

/** Иконка набора макета (24×24, линия). */
export function I({ n, s = 16, className }: { n: string; s?: number; className?: string }) {
  return (
    <svg
      className={"cc-ic" + (className ? " " + className : "")}
      width={s}
      height={s}
      viewBox="0 0 24 24"
      aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: ICONS[n] ?? ICONS.dots ?? "" }}
    />
  );
}

export function PathIcon({ d, s = 24 }: { d: string; s?: number }) {
  return (
    <svg className="cc-ic" width={s} height={s} viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}

export const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;
export const pick = <T,>(a: T[]): T => a[Math.floor(Math.random() * a.length)];
export const HISTORY = 60;


export function shortName(n: string): string {
  return n.split(/ и | \/ /)[0];
}

export const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function Toggle({ label, on, onChange }: { label: string; on: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="cc-toggle">
      <span className="cc-sm">{label}</span>
      <button
        role="switch"
        aria-checked={on}
        aria-label={label}
        className={"cc-tg" + (on ? " on" : "")}
        onClick={() => onChange(!on)}
      />
    </label>
  );
}

/** Основной цвет вида — им рисуются части без своего цвета (хвост лисы = мех). */
export function mainColor(ch: CharacterV2): string {
  for (const p of ["fur", "head", "blob", "chassis", "vessel", "book", "phone", "ghost", "skin"]) {
    const c = ch.parts[p]?.color;
    if (c) return c;
  }
  return "#888888";
}

export function badgeGen(b: string): string {
  return { животное: "животного", маскот: "маскота", предмет: "предмета", фэнтези: "фэнтези" }[b] ?? b;
}

export function Slider({
  label,
  min,
  max,
  value,
  text,
  accent,
  onChange,
}: {
  label: string;
  min: number;
  max: number;
  value: number;
  text: string;
  accent?: boolean;
  onChange: (v: number) => void;
}) {
  const pct = ((value - min) / (max - min || 1)) * 100;
  return (
    <label className={"cc-sl" + (accent ? " a" : "")}>
      <span className="cc-ell">{label}</span>
      <input
        type="range"
        min={min}
        max={max}
        step={1}
        value={value}
        aria-label={label}
        style={{ ["--p" as string]: `${pct}%` }}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <span>{text}</span>
    </label>
  );
}

export function ColorField({
  label,
  value,
  showHex,
  onChange,
}: {
  label: string;
  value: string;
  showHex: boolean;
  onChange: (v: string) => void;
}) {
  return (
    <div className="cc-color">
      <span className="cc-sm cc-ell">{label}</span>
      <label className="cc-sw" style={{ background: value }} title="Выбрать цвет">
        <input type="color" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} />
      </label>
      {showHex && <span className="cc-xs cc-mu cc-mono">{value.toUpperCase()}</span>}
    </div>
  );
}

export function GradBar({
  a,
  b,
  on,
  at,
  onChange,
}: {
  a: string;
  b: string;
  on: boolean;
  at: number;
  onChange: (on: boolean, at: number) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const lo = Math.max(0, at - 6);
  const hi = Math.min(100, at + 6);
  const bg = on
    ? `linear-gradient(90deg, ${a} 0%, ${a} ${lo}%, ${b} ${hi}%, ${b} 100%)`
    : `linear-gradient(90deg, ${a} 0%, ${a} ${at}%, ${b} ${at}%, ${b} 100%)`;
  function set(e: React.PointerEvent) {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    onChange(on, Math.round(Math.max(0, Math.min(100, ((e.clientX - r.left) / r.width) * 100))));
  }
  return (
    <div className="cc-row cc-f1" style={{ gap: 8 }}>
      <div
        ref={ref}
        className="cc-grad cc-f1"
        style={{ background: bg }}
        title="Перетащите, чтобы сдвинуть границу цветов"
        onPointerDown={(e) => {
          (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
          set(e);
        }}
        onPointerMove={(e) => e.buttons && set(e)}
      >
        {on ? (
          <>
            <b style={{ left: `${lo}%` }} />
            <b style={{ left: `${hi}%` }} />
          </>
        ) : (
          <b style={{ left: `${at}%` }} />
        )}
      </div>
      <button
        className={"cc-chip" + (on ? " on" : "")}
        title="Плавный переход между цветами"
        onClick={() => onChange(!on, at)}
      >
        Плавно
      </button>
    </div>
  );
}

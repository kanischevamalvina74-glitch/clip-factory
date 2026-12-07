import { useEffect, useState } from "react";
import { charApi } from "../../charApi";
import {
  PART_ICON,
  fmtSlider,
  type CharacterV2,
  type PartDef,
  type PartState,
} from "../../charTypes";
import { I, useDebounced, mainColor, badgeGen, Slider, ColorField, GradBar } from "./shared";

/* ---------------- правая панель: только выбранная часть ---------------- */
export function PartPanel({
  def,
  badge,
  part,
  ch,
  speciesName,
  palettes,
  onChange,
  onReset,
}: {
  def: PartDef;
  badge: string | null;
  part: PartState;
  ch: CharacterV2;
  speciesName: string;
  palettes?: Record<string, string[]>;
  onChange: (p: Partial<PartState>) => void;
  onReset: () => void;
}) {
  const [thumbs, setThumbs] = useState<Record<string, string>>({});
  const thumbKey = useDebounced(JSON.stringify({ ...ch, parts: { ...ch.parts, [def.id]: { ...part, shape: "" } } }), 350);
  useEffect(() => {
    if (!Object.keys(def.shapes).length) return;
    let live = true;
    charApi
      .presets(JSON.parse(thumbKey) as CharacterV2, def.id)
      .then((r) => live && setThumbs(r.thumbs))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [thumbKey, def.id, def.shapes]);

  const shapes = Object.entries(def.shapes);
  const pats = Object.entries(def.patterns ?? {});
  const anims = def.anim ?? [];
  const off = !part.on;
  return (
    <aside className="cc-right">
      <div className="cc-ph">
        <I n={PART_ICON[def.icon] ?? "dots"} className="cc-ac" />
        <span className="cc-b cc-f1 cc-ell">{def.name}</span>
        {badge && <span className="cc-badge">часть {badgeGen(badge)}</span>}
        <button className="cc-icon" title="Сбросить часть" onClick={onReset}>
          <I n="rot" s={14} />
        </button>
      </div>
      <div className="cc-scroll">
        {def.optional && (
          <div className="cc-sec">
            <div className="cc-row" style={{ gap: 8 }}>
              <span className="cc-sm cc-f1">{off ? `У персонажа нет: ${def.name.toLowerCase()}` : "Часть добавлена"}</span>
              <button className={"cc-btn s" + (off ? " pr" : "")} onClick={() => onChange({ on: off })}>
                <I n={off ? "plus" : "trash"} s={14} /> {off ? "Добавить" : "Убрать"}
              </button>
            </div>
          </div>
        )}
        <div className={"cc-sec" + (off ? " dim" : "")}>
          {shapes.length > 0 && (
            <>
              <div className="cc-h">Форма</div>
              <div className="cc-tl6">
                {shapes.map(([id, n]) => (
                  <button
                    key={id}
                    className={"cc-th" + (part.shape === id ? " on" : "")}
                    onClick={() => onChange({ shape: id, on: true })}
                    title={n}
                  >
                    <span className="cc-thimg" dangerouslySetInnerHTML={{ __html: thumbs[id] ?? "" }} />
                    <span className="cc-ell">{n}</span>
                  </button>
                ))}
              </div>
            </>
          )}
          {def.sliders.length > 0 && (
            <>
              <div className="cc-h" style={{ marginTop: 8 }}>
                Настройка
              </div>
              {def.sliders.map((s, i) => {
                const v = part.p[s.id] ?? s.default;
                return (
                  <Slider
                    key={s.id}
                    label={s.label}
                    min={s.min}
                    max={s.max}
                    value={v}
                    accent={i === 0}
                    text={fmtSlider(s, v)}
                    onChange={(x) => onChange({ p: { ...part.p, [s.id]: x } })}
                  />
                );
              })}
            </>
          )}
          {(pats.length > 0 || def.colors.length > 0) && (
            <div className="cc-h" style={{ marginTop: 8 }}>
              {pats.length ? "Окрас" : "Цвет"}
            </div>
          )}
          {pats.length > 0 && (
            <div className="cc-row cc-wrap" style={{ gap: 8 }}>
              {pats.map(([id, n]) => (
                <button key={id} className={"cc-chip" + (part.pattern === id ? " on" : "")} onClick={() => onChange({ pattern: id })}>
                  {n}
                </button>
              ))}
            </div>
          )}
          {def.colors.length > 0 && (
            <div className="cc-colors">
              {def.colors.map((c) => (
                <ColorField
                  key={c.key}
                  label={c.label}
                  value={part[c.key] ?? (c.key === "color" ? mainColor(ch) : "#ffffff")}
                  showHex={def.colors.length === 1 || c.key === "color"}
                  onChange={(v) => onChange({ [c.key]: v } as Partial<PartState>)}
                />
              ))}
            </div>
          )}
          {def.colors
            .filter((c) => c.palette && palettes?.[c.palette]?.length)
            .map((c) => (
              <div key={c.key} className="cc-swatches" role="group" aria-label={`Палитра: ${c.label}`}>
                {palettes![c.palette!].map((col) => (
                  <button
                    key={col}
                    className={"cc-swatch" + (part[c.key] === col ? " on" : "")}
                    style={{ background: col }}
                    title={col.toUpperCase()}
                    aria-label={`${c.label} ${col.toUpperCase()}`}
                    onClick={() => onChange({ [c.key]: col } as Partial<PartState>)}
                  />
                ))}
              </div>
            ))}
          {def.gradient && def.colors.length > 1 && (
            <div className="cc-row" style={{ gap: 8 }}>
              <span className="cc-sm" style={{ width: 80 }}>
                Переход
              </span>
              <GradBar
                a={part.color ?? mainColor(ch)}
                b={part.color2 ?? "#ffffff"}
                on={part.grad}
                at={part.grad_at}
                onChange={(on, at) => onChange({ grad: on, grad_at: at })}
              />
            </div>
          )}
        </div>
        {anims.length > 0 && (
          <div className={"cc-sec cc-anim" + (off ? " dim" : "")}>
            <div className="cc-m" style={{ marginBottom: 4 }}>
              Анимация: {def.name.toLowerCase()}
            </div>
            {anims.map((a) =>
              a.type === "toggle" ? (
                <div key={a.id} className="cc-row" style={{ height: 24 }}>
                  <span className="cc-sm cc-f1">{a.label}</span>
                  <button
                    role="switch"
                    aria-checked={(part.anim[a.id] ?? a.default) > 0.5}
                    aria-label={a.label}
                    className={"cc-tg" + ((part.anim[a.id] ?? a.default) > 0.5 ? " on" : "")}
                    onClick={() => onChange({ anim: { ...part.anim, [a.id]: (part.anim[a.id] ?? a.default) > 0.5 ? 0 : 1 } })}
                  />
                </div>
              ) : (
                <Slider
                  key={a.id}
                  label={a.label}
                  min={a.min ?? 0}
                  max={a.max ?? 100}
                  value={part.anim[a.id] ?? a.default}
                  text={String(Math.round(part.anim[a.id] ?? a.default))}
                  onChange={(x) => onChange({ anim: { ...part.anim, [a.id]: x } })}
                />
              ),
            )}
          </div>
        )}
        {!shapes.length && !def.sliders.length && !def.colors.length && (
          <div className="cc-sec cc-xs cc-mu">У этой части {speciesName ? `(${speciesName})` : ""} нет настроек.</div>
        )}
      </div>
    </aside>
  );
}

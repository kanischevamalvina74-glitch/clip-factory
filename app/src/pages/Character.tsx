import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { Icon } from "../icons";
import type {
  AccessoryId,
  Character,
  CharCatalog,
  CharLayer,
  CharPose,
  CharStyle,
  CharSvg,
  LayerId,
  PhotoResult,
} from "../types";

type Sel = LayerId | "accessories";

const TREE: { id: Sel; icon: string; child?: boolean }[] = [
  { id: "head", icon: "head" },
  { id: "eyes", icon: "eyes", child: true },
  { id: "mouth", icon: "mouth", child: true },
  { id: "hair", icon: "hair" },
  { id: "body", icon: "body" },
  { id: "clothes", icon: "clothes" },
  { id: "accessories", icon: "accessories" },
];

const DEMO_LEN = 4.4;
const SPEECH = [0, 2, 3, 1, 2, 4, 3, 1, 0, 2, 3, 2, 1, 4, 2, 0];

/** Поза демо-анимации в момент t (как в ролике: моргание, речь, жест). */
function demoPose(t: number): CharPose {
  const blink = [0.9, 3.4].some((b) => t >= b && t <= b + 0.17);
  const speaking = t > 0.5 && t < 2.5;
  const mouth = speaking ? SPEECH[Math.floor((t - 0.5) * 8) % SPEECH.length] : 0;
  const wp = (t - 2.6) / 1.5;
  const k = wp > 0 && wp < 1 ? Math.min(1, Math.min(wp, 1 - wp) / 0.22) : 0;
  const ease = k * k * (3 - 2 * k);
  return {
    eye_open: blink ? 0 : 1,
    mouth,
    head_rot: speaking ? Math.sin(t * 7) * 1.5 : Math.sin(t) * 1,
    head_dy: Math.sin((t / 3.4) * Math.PI * 2) * 1.5,
    arm_r: {
      upper: 7 + 95 * ease,
      fore: -6 + (84 + 18 * Math.sin(t * 16)) * ease,
      hand: ease > 0.35 ? "open" : "rest",
    },
  };
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}

export default function CharacterPage() {
  const [cat, setCat] = useState<CharCatalog | null>(null);
  const [list, setList] = useState<Character[]>([]);
  const [ch, setCh] = useState<Character | null>(null);
  const [savedJson, setSavedJson] = useState<string>("");
  const [sel, setSel] = useState<Sel>("head");
  const [art, setArt] = useState<CharSvg | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [photoOpen, setPhotoOpen] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [playT, setPlayT] = useState(0);
  const [thumbs, setThumbs] = useState<Record<string, string>>({});

  const reloadList = useCallback(() => api.characters().then(setList).catch((e: Error) => setErr(e.message)), []);

  useEffect(() => {
    api
      .charCatalog()
      .then((c) => {
        setCat(c);
        return api.characters().then((l) => {
          setList(l);
          const first = l[0] ?? { ...c.default, name: "Мой персонаж" };
          setCh(first);
          setSavedJson(l[0] ? JSON.stringify(l[0]) : "");
        });
      })
      .catch((e: Error) => setErr(e.message));
  }, []);

  // миниатюры сохранённых персонажей
  useEffect(() => {
    list.forEach((c) => {
      const key = `${c.id}:${c.updated}`;
      if (!c.id || thumbs[key]) return;
      api
        .charSvg(c)
        .then((r) => setThumbs((t) => ({ ...t, [key]: r.svg })))
        .catch(() => undefined);
    });
  }, [list, thumbs]);

  const dch = useDebounced(ch, 50);
  useEffect(() => {
    if (!dch || playing) return;
    let live = true;
    api
      .charSvg(dch)
      .then((r) => live && setArt(r))
      .catch((e: Error) => live && setErr(e.message));
    return () => {
      live = false;
    };
  }, [dch, playing]);

  // демо-анимация: ~10 кадров/с, следующий запрос — после ответа на предыдущий
  useEffect(() => {
    if (!playing || !ch) return;
    let stop = false;
    const t0 = performance.now();
    const tick = () => {
      if (stop) return;
      const t = ((performance.now() - t0) / 1000) % DEMO_LEN;
      setPlayT(t);
      api
        .charSvg(ch, demoPose(t))
        .then((r) => !stop && setArt(r))
        .catch(() => undefined)
        .finally(() => !stop && window.setTimeout(tick, 60));
    };
    tick();
    return () => {
      stop = true;
    };
  }, [playing, ch]);

  const dirty = !!ch && JSON.stringify(ch) !== savedJson;

  async function save() {
    if (!ch) return;
    setSaving(true);
    try {
      const r = ch.id ? await api.saveCharacter(ch) : await api.createCharacter(ch);
      setCh(r);
      setSavedJson(JSON.stringify(r));
      setErr(null);
      await reloadList();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  function open(c: Character) {
    if (dirty && !window.confirm("Есть несохранённые изменения. Открыть другого персонажа?")) return;
    setCh(c);
    setSavedJson(JSON.stringify(c));
  }

  function create() {
    if (!cat) return;
    if (dirty && !window.confirm("Есть несохранённые изменения. Создать нового персонажа?")) return;
    setCh({ ...cat.default, id: null, name: `Персонаж ${list.length + 1}` });
    setSavedJson("");
    setSel("head");
  }

  async function remove() {
    if (!ch?.id || !window.confirm(`Удалить персонажа «${ch.name}»?`)) return;
    await api.deleteCharacter(ch.id).catch((e: Error) => setErr(e.message));
    const l = await api.characters();
    setList(l);
    if (l[0]) open(l[0]);
    else create();
  }

  if (!cat || !ch) return <div className="page pad">{err ?? "Загрузка…"}</div>;

  const setLayer = (id: LayerId, patch: Partial<CharLayer>) => setCh({ ...ch, [id]: { ...ch[id], ...patch } });

  return (
    <div className="cz">
      <header className="cz-head">
        <input
          className="cz-name"
          value={ch.name}
          maxLength={60}
          aria-label="Имя персонажа"
          onChange={(e) => setCh({ ...ch, name: e.target.value })}
        />
        <div className="head-sep" />
        <button className="btn ghost" onClick={create}>
          <Icon name="plus" /> Новый
        </button>
        <button
          className="btn ghost"
          onClick={() => {
            setCh({ ...ch, id: null, name: ch.name + " (копия)" });
            setSavedJson("");
          }}
        >
          <Icon name="duplicate" /> Копия
        </button>
        <button className="btn ghost" disabled={!ch.id} onClick={() => void remove()}>
          <Icon name="trash" /> Удалить
        </button>
        <div style={{ flex: 1 }} />
        <button className="btn outline" onClick={() => setPhotoOpen(true)}>
          <Icon name="camera" /> Создать по фото
        </button>
        <span className="save-state">{saving ? "Сохраняю…" : dirty ? "Не сохранено" : "Сохранено"}</span>
        <button className="btn primary" disabled={saving || (!dirty && !!ch.id)} onClick={() => void save()}>
          <Icon name="save" /> Сохранить
        </button>
      </header>
      {err && <div className="banner error">{err}</div>}
      <div className="cz-body">
        <aside className="cz-left">
          <div className="panel-head">
            Слои <span className="layer-meta">{cat.styles.find((s) => s.id === ch.style)?.name}</span>
          </div>
          <div className="scroll">
            {TREE.map((n) => {
              const label = n.id === "accessories" ? cat.catalog.accessories.name : cat.catalog[n.id].name;
              const meta =
                n.id === "accessories"
                  ? ch.accessories.length
                    ? String(ch.accessories.length)
                    : "нет"
                  : cat.catalog[n.id].variants[ch[n.id].variant];
              return (
                <button
                  key={n.id}
                  className={"layer" + (n.child ? " child" : "") + (sel === n.id ? " sel" : "")}
                  onClick={() => setSel(n.id)}
                >
                  <Icon name={n.icon} />
                  <span className="layer-name">{label}</span>
                  <span className="layer-meta">{meta}</span>
                </button>
              );
            })}
            <div className="panel-head" style={{ position: "static", marginTop: 8 }}>
              Мои персонажи <span className="layer-meta">{list.length}</span>
            </div>
            <div className="char-list">
              {list.length === 0 && <div className="muted small pad">Сохраните персонажа — он появится здесь.</div>}
              {list.map((c) => (
                <button key={c.id} className={"char-item" + (c.id === ch.id ? " sel" : "")} onClick={() => open(c)}>
                  <span
                    className="char-thumb"
                    dangerouslySetInnerHTML={{ __html: thumbs[`${c.id}:${c.updated}`] ?? "" }}
                  />
                  <span className="layer-name">{c.name}</span>
                  <span className="layer-meta">{cat.styles.find((s) => s.id === c.style)?.name}</span>
                </button>
              ))}
            </div>
          </div>
        </aside>

        <section className="cz-center">
          <div className="cz-toolbar">
            <span className="muted small">
              Холст {cat.canvas.w}×{cat.canvas.h} · прозрачный фон
            </span>
            <div style={{ flex: 1 }} />
            <span className="faint small" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              Перетащите слой, чтобы сдвинуть
            </span>
          </div>
          <Stage art={art} sel={sel} ch={ch} cat={cat} onMove={setLayer} />
          <DemoTimeline playing={playing} t={playT} onToggle={() => setPlaying(!playing)} />
        </section>

        <aside className="cz-right">
          <div className="panel-head">Свойства</div>
          <div className="scroll">
            <div className="section">
              <div className="section-title">Стиль</div>
              <div className="style-cards">
                {cat.styles
                  .filter((s) => s.available)
                  .map((s) => (
                    <button
                      key={s.id}
                      className={"style-card" + (ch.style === s.id ? " on" : "")}
                      title={s.description}
                      onClick={() => setCh({ ...ch, style: s.id as CharStyle })}
                    >
                      <b>{s.name}</b>
                      <small>{s.short}</small>
                    </button>
                  ))}
              </div>
            </div>
            {sel === "accessories" ? (
              <Accessories ch={ch} cat={cat} onChange={setCh} />
            ) : (
              <LayerProps id={sel} layer={ch[sel]} cat={cat} onChange={(p) => setLayer(sel, p)} />
            )}
          </div>
        </aside>
      </div>
      {photoOpen && (
        <PhotoDialog
          style={ch.style}
          onClose={() => setPhotoOpen(false)}
          onApply={(c) => {
            setCh({ ...c, id: ch.id, name: ch.name, created: ch.created, updated: ch.updated });
            setPhotoOpen(false);
          }}
        />
      )}
    </div>
  );
}

function Stage({
  art,
  sel,
  ch,
  cat,
  onMove,
}: {
  art: CharSvg | null;
  sel: Sel;
  ch: Character;
  cat: CharCatalog;
  onMove: (id: LayerId, p: Partial<CharLayer>) => void;
}) {
  const boardRef = useRef<HTMLDivElement>(null);
  const [boardH, setBoardH] = useState(0);
  const drag = useRef<{ x: number; y: number; dx: number; dy: number } | null>(null);
  useEffect(() => {
    const el = boardRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBoardH(el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const k = boardH / cat.canvas.h;
  const box = art?.boxes[sel === "accessories" ? "accessories" : sel];
  const label = sel === "accessories" ? cat.catalog.accessories.name : cat.catalog[sel].name;
  const movable = sel !== "accessories" && sel !== "clothes";
  const ticksH = useMemo(() => Array.from({ length: 6 }, (_, i) => i * 100), []);
  const ticksV = useMemo(() => Array.from({ length: 11 }, (_, i) => i * 100), []);

  function down(e: React.PointerEvent) {
    if (!movable || !k) return;
    const L = ch[sel as LayerId];
    drag.current = { x: e.clientX, y: e.clientY, dx: L.dx, dy: L.dy };
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }
  function move(e: React.PointerEvent) {
    const d = drag.current;
    if (!d || !k) return;
    const clamp = (v: number) => Math.max(-80, Math.min(80, Math.round(v)));
    const f = sel === "eyes" ? 2 : 1; // у глаз X — расстояние между ними
    onMove(sel as LayerId, { dx: clamp(d.dx + ((e.clientX - d.x) / k) * f), dy: clamp(d.dy + (e.clientY - d.y) / k) });
  }

  return (
    <div className="cz-canvas-wrap">
      <div className="ruler-corner" />
      <div className="ruler-h">
        {boardRef.current &&
          ticksH.map((v) => (
            <span key={v} style={{ left: boardRef.current!.offsetLeft - 20 + v * k + 16 }}>
              {v}
            </span>
          ))}
      </div>
      <div className="ruler-v">
        {boardRef.current &&
          ticksV.map((v) => (
            <span key={v} style={{ top: boardRef.current!.offsetTop - 20 + v * k + 16 }}>
              {v}
            </span>
          ))}
      </div>
      <div className="cz-stage">
        <div ref={boardRef} className="artboard checker">
          <div className="art" dangerouslySetInnerHTML={{ __html: art?.svg ?? "" }} />
          {box && k > 0 && (
            <>
              <div
                className="sel-box"
                style={{ left: box[0] * k - 4, top: box[1] * k - 4, width: box[2] * k + 8, height: box[3] * k + 8 }}
              >
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <span className="sel-tag">{label}</span>
              </div>
              {movable && (
                <div
                  className="drag-hit"
                  style={{ left: box[0] * k, top: box[1] * k, width: box[2] * k, height: box[3] * k }}
                  onPointerDown={down}
                  onPointerMove={move}
                  onPointerUp={() => (drag.current = null)}
                />
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function NumberProp({
  label,
  value,
  min,
  max,
  step,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
}) {
  return (
    <label className="prop" title={label}>
      <span>{label}</span>
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        value={Number(value.toFixed(2))}
        onChange={(e) => {
          const v = Number(e.target.value);
          if (!Number.isNaN(v)) onChange(Math.max(min, Math.min(max, v)));
        }}
      />
    </label>
  );
}

function ColorProp({
  label,
  value,
  presets,
  onChange,
}: {
  label: string;
  value: string;
  presets?: string[];
  onChange: (v: string) => void;
}) {
  return (
    <div className="stack gap-s">
      <div className="prop-row">
        <span>{label}</span>
        <div className="swatch-row">
          <input type="color" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} />
          <input value={value.toUpperCase()} onChange={(e) => /^#[0-9a-fA-F]{6}$/.test(e.target.value) && onChange(e.target.value.toLowerCase())} />
        </div>
      </div>
      {presets && (
        <div className="prop-row">
          <span />
          <div className="swatches">
            {presets.map((c) => (
              <button
                key={c}
                className={"swatch" + (c === value ? " on" : "")}
                style={{ background: c }}
                title={c}
                onClick={() => onChange(c)}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function LayerProps({
  id,
  layer,
  cat,
  onChange,
}: {
  id: LayerId;
  layer: CharLayer;
  cat: CharCatalog;
  onChange: (p: Partial<CharLayer>) => void;
}) {
  const c = cat.catalog[id];
  const presets = id === "head" ? cat.skin_tones : id === "hair" ? cat.hair_colors : undefined;
  return (
    <>
      <div className="section">
        <div className="section-title">
          {c.name}
          <button
            className="icon-btn"
            title="Сбросить размер и положение"
            onClick={() => onChange({ scale: 1, dx: 0, dy: 0 })}
          >
            <Icon name="reset" size={14} />
          </button>
        </div>
        <div className="variant-grid">
          {Object.entries(c.variants).map(([k, v]) => (
            <button key={k} className={"variant" + (layer.variant === k ? " on" : "")} title={v} onClick={() => onChange({ variant: k })}>
              {v}
            </button>
          ))}
        </div>
      </div>
      <div className="section">
        <div className="section-title">Цвет</div>
        <ColorProp label={c.color_label} value={layer.color} presets={presets} onChange={(v) => onChange({ color: v })} />
        {c.color2_label && (
          <ColorProp label={c.color2_label} value={layer.color2 ?? "#3a3d44"} onChange={(v) => onChange({ color2: v })} />
        )}
      </div>
      {(c.scale_label || c.dx_label) && (
        <div className="section">
          <div className="section-title">Размер и положение</div>
          {c.scale_label && (
            <div className="prop-row">
              <span>{c.scale_label}</span>
              <div className="row gap">
                <input
                  type="range"
                  min={0.6}
                  max={1.6}
                  step={0.02}
                  value={layer.scale}
                  onChange={(e) => onChange({ scale: Number(e.target.value) })}
                />
                <span className="faint small" style={{ width: 36, textAlign: "right" }}>
                  {Math.round(layer.scale * 100)}%
                </span>
              </div>
            </div>
          )}
          {c.dx_label && (
            <div className="prop-grid">
              <NumberProp label={c.dx_label} value={layer.dx} min={-80} max={80} step={1} onChange={(v) => onChange({ dx: v })} />
              <NumberProp label={c.dy_label ?? "Y"} value={layer.dy} min={-80} max={80} step={1} onChange={(v) => onChange({ dy: v })} />
            </div>
          )}
        </div>
      )}
    </>
  );
}

function Accessories({ ch, cat, onChange }: { ch: Character; cat: CharCatalog; onChange: (c: Character) => void }) {
  const items = cat.catalog.accessories.items;
  const has = (id: AccessoryId) => ch.accessories.find((a) => a.id === id);
  const toggle = (id: AccessoryId) => {
    if (has(id)) onChange({ ...ch, accessories: ch.accessories.filter((a) => a.id !== id) });
    else {
      // одни очки и один головной убор за раз
      const group = (x: string) => (x.startsWith("glasses") ? "g" : x === "beanie" || x === "cap" ? "h" : x);
      const rest = ch.accessories.filter((a) => group(a.id) !== group(id));
      const color = id === "earrings" ? "#d9b04a" : id === "beanie" ? "#2f6b55" : id === "cap" ? "#b8483a" : "#2a2b2f";
      onChange({ ...ch, accessories: [...rest, { id, color }] });
    }
  };
  return (
    <div className="section">
      <div className="section-title">{cat.catalog.accessories.name}</div>
      {(Object.keys(items) as AccessoryId[]).map((id) => {
        const a = has(id);
        return (
          <div key={id} className="acc-row">
            <label>
              <input type="checkbox" checked={!!a} onChange={() => toggle(id)} />
              {items[id]}
            </label>
            {a && (
              <input
                type="color"
                value={a.color}
                aria-label={`Цвет: ${items[id]}`}
                onChange={(e) =>
                  onChange({ ...ch, accessories: ch.accessories.map((x) => (x.id === id ? { ...x, color: e.target.value } : x)) })
                }
              />
            )}
          </div>
        );
      })}
    </div>
  );
}

function DemoTimeline({ playing, t, onToggle }: { playing: boolean; t: number; onToggle: () => void }) {
  const pct = (s: number) => `${(s / DEMO_LEN) * 100}%`;
  const rows: { name: string; spans: [number, number][]; keys: number[] }[] = [
    { name: "Моргание", spans: [], keys: [0.9, 3.4] },
    { name: "Речь", spans: [[0.5, 2.5]], keys: [0.5, 2.5] },
    { name: "Жест: привет", spans: [[2.6, 4.1]], keys: [2.6, 4.1] },
  ];
  return (
    <div className="cz-tl">
      <div className="tl-head">
        <span className="row gap">
          <button className="icon-btn" onClick={onToggle} title={playing ? "Пауза" : "Проиграть анимацию"}>
            <Icon name={playing ? "pause" : "play"} size={14} />
          </button>
          Анимация в ролике
        </span>
        <span className="faint small">В ролике рот двигается под озвучку, жесты — по сценам</span>
      </div>
      <div className="tl-grid">
        <div className="tl-labels">
          <div />
          {rows.map((r) => (
            <div key={r.name}>{r.name}</div>
          ))}
        </div>
        <div className="tl-lanes">
          <div className="ruler">
            {Array.from({ length: 5 }, (_, i) => (
              <span key={i} style={{ left: pct(i) }}>
                {i} с
              </span>
            ))}
          </div>
          {rows.map((r) => (
            <div key={r.name} className="track" style={{ position: "relative" }}>
              {r.spans.map(([a, b]) => (
                <div key={a} className="key-span" style={{ left: pct(a), width: pct(b - a) }} />
              ))}
              {r.keys.map((k) => (
                <div key={k} className={"key" + (playing && Math.abs(t - k) < 0.2 ? " on" : "")} style={{ left: `calc(${pct(k)} - 4px)` }} />
              ))}
            </div>
          ))}
          {playing && <div className="playhead" style={{ left: `calc(${pct(t)} + 8px)` }} />}
        </div>
      </div>
    </div>
  );
}

function PhotoDialog({
  style,
  onClose,
  onApply,
}: {
  style: CharStyle;
  onClose: () => void;
  onApply: (c: Character) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [res, setRes] = useState<PhotoResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url);
  }, [url]);

  async function analyze() {
    if (!file) return;
    setBusy(true);
    setErr(null);
    try {
      setRes(await api.charFromPhoto(file, style));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const f = res?.features;
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Создать по фото">
        <div className="modal-head">
          Создать по фото
          <button className="icon-btn" onClick={onClose} title="Закрыть">
            <Icon name="close" size={14} />
          </button>
        </div>
        <div className="modal-body">
          <p className="muted small">
            Фото разбирается только на этом компьютере и не сохраняется. Определяются форма лица, тон кожи, цвет и
            длина волос, очки — приблизительно, дальше всё можно поправить.
          </p>
          <div className="photo-drop">
            {url && <img className="photo-prev" src={url} alt="Выбранное фото" />}
            <label className="btn small">
              <Icon name="camera" size={14} /> {file ? "Другое фото" : "Выбрать фото"}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                hidden
                onChange={(e) => {
                  const x = e.target.files?.[0] ?? null;
                  setFile(x);
                  setRes(null);
                  if (url) URL.revokeObjectURL(url);
                  setUrl(x ? URL.createObjectURL(x) : null);
                }}
              />
            </label>
          </div>
          {res && !res.detected && <div className="form-error">{res.message}</div>}
          {f && (
            <dl className="feature-list">
              <dt>Форма лица</dt>
              <dd>{f.face_shape_label}</dd>
              <dt>Тон кожи</dt>
              <dd>
                <span className="feature-sw" style={{ background: f.skin }} /> {f.skin.toUpperCase()}
              </dd>
              <dt>Волосы</dt>
              <dd>
                {f.hair_color && <span className="feature-sw" style={{ background: f.hair_color }} />}
                {f.hair_length_label}
              </dd>
              <dt>Очки</dt>
              <dd>{f.glasses ? "есть" : "нет"}</dd>
            </dl>
          )}
          {err && <div className="form-error">{err}</div>}
        </div>
        <div className="modal-foot">
          <button className="btn ghost" onClick={onClose}>
            Отмена
          </button>
          {res?.character ? (
            <button className="btn primary" onClick={() => onApply(res.character!)}>
              Применить к персонажу
            </button>
          ) : (
            <button className="btn primary" disabled={!file || busy} onClick={() => void analyze()}>
              {busy ? "Анализ…" : "Анализировать"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { charApi } from "../charApi";
import {
  EMOTION_ICON,
  ICONS,
  KIND_ICON,
  PART_ICON,
  POSE_ICON,
  STYLE_TABS,
  fmtSlider,
  type Box,
  type CatalogV2,
  type CharacterV2,
  type CharView,
  type KindId,
  type PartDef,
  type PartState,
} from "../charTypes";
import type { CharStyle, PhotoResult } from "../types";
import "../character.css";

/** Иконка набора макета (24×24, линия). */
function I({ n, s = 16, className }: { n: string; s?: number; className?: string }) {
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

function PathIcon({ d, s = 24 }: { d: string; s?: number }) {
  return (
    <svg className="cc-ic" width={s} height={s} viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}

const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;
const pick = <T,>(a: T[]): T => a[Math.floor(Math.random() * a.length)];
const HISTORY = 60;

export default function CharacterPage() {
  const [cat, setCat] = useState<CatalogV2 | null>(null);
  const [list, setList] = useState<CharacterV2[]>([]);
  const [ch, setChRaw] = useState<CharacterV2 | null>(null);
  const [past, setPast] = useState<CharacterV2[]>([]);
  const [future, setFuture] = useState<CharacterV2[]>([]);
  const [savedJson, setSavedJson] = useState("");
  const [sel, setSel] = useState<string>("");
  const [art, setArt] = useState<CharView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [photoOpen, setPhotoOpen] = useState(false);
  const [listOpen, setListOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const lastRec = useRef(0);
  /** Изменение персонажа с записью в историю (undo/redo); частые правки (ползунок) — один шаг. */
  const setCh = (next: CharacterV2, record = true) => {
    const now = Date.now();
    if (record && ch && now - lastRec.current > 400) {
      setPast((p) => [...p.slice(-HISTORY + 1), ch]);
      setFuture([]);
    }
    if (record) lastRec.current = now;
    setChRaw(next);
  };

  const reloadList = useCallback(
    () =>
      charApi
        .list()
        .then(setList)
        .catch((e: Error) => setErr(e.message)),
    [],
  );

  useEffect(() => {
    Promise.all([charApi.catalog(), charApi.list()])
      .then(async ([c, l]) => {
        setCat(c);
        setList(l);
        const first = l[0] ?? (await charApi.byDefault("animal", "fox", "flat").then((d) => ({ ...d, name: "Рыжик" })));
        setChRaw(first);
        setSavedJson(l[0] ? JSON.stringify(l[0]) : "");
      })
      .catch((e: Error) => setErr(e.message));
  }, []);

  // выбранная часть всегда из частей вида
  const parts = useMemo(() => (cat && ch ? cat.species[ch.species]?.parts ?? Object.keys(ch.parts) : []), [cat, ch]);
  useEffect(() => {
    if (!ch || !parts.length) return;
    if (!sel || !parts.includes(sel)) setSel(parts.includes("tail") ? "tail" : parts[0]);
  }, [ch, parts, sel]);

  const dch = useDebounced(ch, 60);
  useEffect(() => {
    if (!dch) return;
    let live = true;
    charApi
      .view(dch)
      .then((r) => live && setArt(r))
      .catch((e: Error) => live && setErr(e.message));
    return () => {
      live = false;
    };
  }, [dch]);

  const undo = () => {
    if (!past.length || !ch) return;
    setFuture([ch, ...future]);
    setChRaw(past[past.length - 1]);
    setPast(past.slice(0, -1));
    lastRec.current = 0;
  };
  const redo = () => {
    if (!future.length || !ch) return;
    setPast([...past, ch]);
    setChRaw(future[0]);
    setFuture(future.slice(1));
    lastRec.current = 0;
  };
  const keys = useRef({ undo, redo });
  keys.current = { undo, redo };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || (e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) keys.current.redo();
        else keys.current.undo();
      } else if (e.key.toLowerCase() === "y") {
        e.preventDefault();
        keys.current.redo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const dirty = !!ch && JSON.stringify(ch) !== savedJson;

  async function save() {
    if (!ch) return;
    setSaving(true);
    try {
      const r = ch.id ? await charApi.save(ch) : await charApi.create(ch);
      setChRaw(r);
      setSavedJson(JSON.stringify(r));
      setErr(null);
      await reloadList();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  function confirmLeave(): boolean {
    return !dirty || window.confirm("Есть несохранённые изменения. Продолжить без сохранения?");
  }

  function open(c: CharacterV2) {
    if (!confirmLeave()) return;
    setChRaw(c);
    setSavedJson(JSON.stringify(c));
    setPast([]);
    setFuture([]);
    setListOpen(false);
  }

  async function create() {
    if (!ch || !confirmLeave()) return;
    const d = await charApi.byDefault(ch.kind, ch.species, ch.style).catch((e: Error) => setErr(e.message));
    if (!d) return;
    setChRaw({ ...d, name: `Персонаж ${list.length + 1}` });
    setSavedJson("");
    setPast([]);
    setFuture([]);
  }

  async function remove() {
    if (!ch?.id || !window.confirm(`Удалить персонажа «${ch.name}»?`)) return;
    await charApi.remove(ch.id).catch((e: Error) => setErr(e.message));
    const l = await charApi.list();
    setList(l);
    setSavedJson("");
    if (l[0]) open(l[0]);
    else void create();
  }

  async function switchSpecies(kind: KindId, species: string) {
    if (!ch || !cat) return;
    setBusy(true);
    try {
      const d = await charApi.byDefault(kind, species, ch.style);
      setCh({
        ...d,
        id: ch.id,
        name: ch.name,
        created: ch.created,
        updated: ch.updated,
        emotion: ch.emotion,
        pose: ch.pose,
        blink: ch.blink,
        lipsync: ch.lipsync,
      });
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function randomize() {
    if (!ch) return;
    setBusy(true);
    try {
      setCh(await charApi.random(ch.kind, ch.species, ch));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!cat || !ch) return <div className="cc-loading">{err ?? "Загрузка…"}</div>;

  const setPart = (pid: string, patch: Partial<PartState>) =>
    setCh({ ...ch, parts: { ...ch.parts, [pid]: { ...ch.parts[pid], ...patch } } });
  const resetPart = (pid: string) => {
    const d = cat.species[ch.species]?.defaults[pid];
    if (d) setPart(pid, clone(d));
  };
  const shufflePart = (pid: string) => {
    const def = cat.parts[pid];
    const shapes = Object.keys(def.shapes).filter((s) => s !== "style");
    const pats = Object.keys(def.patterns ?? {});
    setPart(pid, {
      on: true,
      shape: shapes.length ? pick(shapes) : ch.parts[pid].shape,
      pattern: pats.length ? pick(pats) : ch.parts[pid].pattern,
    });
  };

  const species = cat.species[ch.species];
  const kindSpecies = cat.kind_species[ch.kind] ?? [];
  const others = kindSpecies.filter((s) => s !== ch.species).map((s) => cat.species[s].name);

  return (
    <div className="cc">
      <header className="cc-top">
        <div className="cc-crumbs">
          <button className="cc-crumb" onClick={() => setListOpen(!listOpen)} title="Мои персонажи">
            Персонажи <I n="cd" s={12} />
          </button>
          <span className="cc-faint">/</span>
          <input
            className="cc-name"
            value={ch.name}
            maxLength={60}
            aria-label="Имя персонажа"
            onChange={(e) => setCh({ ...ch, name: e.target.value }, false)}
          />
          {listOpen && (
            <CharList
              list={list}
              cat={cat}
              current={ch.id ?? null}
              onOpen={open}
              onClose={() => setListOpen(false)}
            />
          )}
        </div>
        <div className="cc-row cc-g4">
          <button className="cc-btn gh s" onClick={() => void create()}>
            <I n="plus" s={14} /> Новый
          </button>
          <button
            className="cc-btn gh s"
            onClick={() => {
              setCh({ ...ch, id: null, name: ch.name + " (копия)", created: null, updated: null });
              setSavedJson("");
            }}
          >
            <I n="copy" s={14} /> Копия
          </button>
        </div>
        <div className="cc-row cc-g4">
          <button className="cc-btn gh sq" disabled={!past.length} onClick={undo} title="Отменить (Ctrl+Z)">
            <I n="undo" />
          </button>
          <button className="cc-btn gh sq" disabled={!future.length} onClick={redo} title="Повторить (Ctrl+Shift+Z)">
            <I n="redo" />
          </button>
        </div>
        <div className="cc-f1" />
        {ch.kind === "human" && (
          <button className="cc-btn gh s" onClick={() => setPhotoOpen(true)}>
            <I n="img" s={14} /> По фото
          </button>
        )}
        {ch.id && (
          <a className="cc-btn gh s" href={charApi.referenceUrl(ch.id)} download title="Картинка-референс для «Живых сцен»">
            <I n="dl" s={14} /> Референс PNG
          </a>
        )}
        <button className="cc-btn gh sq" disabled={!ch.id} onClick={() => void remove()} title="Удалить персонажа">
          <I n="trash" />
        </button>
        <span className="cc-state">
          {saving ? (
            "Сохраняю…"
          ) : dirty ? (
            "Не сохранено"
          ) : (
            <>
              <I n="check" s={14} /> Сохранено
            </>
          )}
        </span>
        <button className="cc-btn pr" disabled={saving || (!dirty && !!ch.id)} onClick={() => void save()}>
          <I n="check" s={14} /> Сохранить
        </button>
      </header>

      <div className="cc-sub">
        <div className="cc-seg" role="tablist" aria-label="Тип персонажа">
          {cat.kinds.map((k) => (
            <button
              key={k.id}
              role="tab"
              aria-selected={ch.kind === k.id}
              className={ch.kind === k.id ? "on" : ""}
              disabled={busy}
              onClick={() => ch.kind !== k.id && void switchSpecies(k.id, cat.default_species[k.id])}
            >
              <I n={KIND_ICON[k.id]} s={14} />
              {k.name}
            </button>
          ))}
        </div>
        {kindSpecies.length > 1 && (
          <label className="cc-field cc-species">
            <I n={KIND_ICON[ch.kind]} s={14} className="cc-mu" />
            <select
              value={ch.species}
              aria-label="Вид"
              onChange={(e) => void switchSpecies(ch.kind, e.target.value)}
            >
              {kindSpecies.map((s) => (
                <option key={s} value={s}>
                  {cat.species[s].name}
                </option>
              ))}
            </select>
            <I n="cd" s={14} className="cc-mu" />
          </label>
        )}
        {others.length > 0 && <span className="cc-xs cc-mu cc-ell">{others.join(" · ")}</span>}
        <div className="cc-f1" />
        <button className="cc-btn s" disabled={busy} onClick={() => void randomize()} title="Случайные формы и цвета">
          <I n="shuffle" s={14} /> Случайно
        </button>
        <div className="cc-seg" role="tablist" aria-label="Стиль">
          {STYLE_TABS.map((s) => (
            <button
              key={s.id}
              role="tab"
              aria-selected={ch.style === s.id}
              className={ch.style === s.id ? "on" : ""}
              onClick={() => setCh({ ...ch, style: s.id as CharStyle })}
            >
              {s.name}
            </button>
          ))}
        </div>
      </div>
      {err && (
        <div className="cc-err" onClick={() => setErr(null)}>
          {err}
        </div>
      )}

      <div className="cc-body">
        <PartTree cat={cat} ch={ch} parts={parts} sel={sel} onSel={setSel} onPart={setPart} />
        <section className="cc-center">
          <Stage
            art={art}
            cat={cat}
            ch={ch}
            parts={parts}
            sel={sel}
            onSel={setSel}
            onPart={setPart}
            onShuffle={shufflePart}
            onReset={resetPart}
          />
          <Strips cat={cat} ch={ch} onChange={(patch) => setCh({ ...ch, ...patch })} />
        </section>
        {sel && ch.parts[sel] && cat.parts[sel] && (
          <PartPanel
            key={sel}
            def={cat.parts[sel]}
            badge={cat.parts[sel].badge ? cat.badges[ch.kind] : null}
            part={ch.parts[sel]}
            ch={ch}
            speciesName={species?.name ?? ""}
            onChange={(p) => setPart(sel, p)}
            onReset={() => resetPart(sel)}
          />
        )}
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

/* ---------------- список сохранённых ---------------- */
function CharList({
  list,
  cat,
  current,
  onOpen,
  onClose,
}: {
  list: CharacterV2[];
  cat: CatalogV2;
  current: string | null;
  onOpen: (c: CharacterV2) => void;
  onClose: () => void;
}) {
  useEffect(() => {
    const t = window.setTimeout(() => window.addEventListener("click", onClose, { once: true }), 0);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("click", onClose);
    };
  }, [onClose]);
  return (
    <div className="cc-pop" onClick={(e) => e.stopPropagation()}>
      <div className="cc-h" style={{ padding: "4px 8px 8px" }}>
        Мои персонажи · {list.length}
      </div>
      {list.length === 0 && <div className="cc-xs cc-mu" style={{ padding: 8 }}>Сохраните персонажа — он появится здесь.</div>}
      {list.map((c) => (
        <button key={c.id} className={"cc-pop-it" + (c.id === current ? " on" : "")} onClick={() => onOpen(c)}>
          <I n={KIND_ICON[c.kind] ?? "user"} s={14} />
          <span className="cc-f1 cc-ell">{c.name}</span>
          <span className="cc-xs cc-mu">{cat.species[c.species]?.name}</span>
        </button>
      ))}
    </div>
  );
}

/* ---------------- дерево частей ---------------- */
function PartTree({
  cat,
  ch,
  parts,
  sel,
  onSel,
  onPart,
}: {
  cat: CatalogV2;
  ch: CharacterV2;
  parts: string[];
  sel: string;
  onSel: (p: string) => void;
  onPart: (pid: string, patch: Partial<PartState>) => void;
}) {
  const [q, setQ] = useState<string | null>(null);
  // у предметов сначала сам предмет, потом лицо и ручки
  const order = ch.kind === "object" ? ["thing", "head", "body", "clothes", "accessories"] : cat.groups.map((g) => g.id);
  const groups = [...cat.groups]
    .sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id))
    .map((g) => ({
      ...g,
      items: parts.filter(
        (p) =>
          cat.parts[p]?.group === g.id &&
          (!q || cat.parts[p].name.toLowerCase().includes(q.toLowerCase())),
      ),
    }))
    .filter((g) => g.items.length);
  return (
    <aside className="cc-left">
      <div className="cc-ph">
        {q === null ? (
          <span className="cc-b cc-f1">Части</span>
        ) : (
          <input
            autoFocus
            className="cc-search"
            placeholder="Найти часть"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setQ(null)}
          />
        )}
        <button className="cc-icon" onClick={() => setQ(q === null ? "" : null)} title="Поиск по частям">
          <I n={q === null ? "search" : "x"} s={14} />
        </button>
      </div>
      <div className="cc-tree">
        {groups.map((g) => (
          <div key={g.id}>
            <div className="cc-g">{g.name}</div>
            {g.items.map((pid) => {
              const def = cat.parts[pid];
              const pt = ch.parts[pid];
              const on = !!pt?.on && pt.shape !== "none";
              const isOptOff = def.optional && !pt?.on;
              const swatch = g.id === "clothes" || g.id === "accessories";
              return (
                <div
                  key={pid}
                  role="button"
                  tabIndex={0}
                  className={"cc-it" + (sel === pid ? " on" : "") + (isOptOff ? " off" : "")}
                  onClick={() => onSel(pid)}
                  onKeyDown={(e) => e.key === "Enter" && onSel(pid)}
                >
                  <I n={PART_ICON[def.icon] ?? "dots"} s={15} />
                  <span className="cc-ell">{def.name}</span>
                  {def.badge && cat.badges[ch.kind] && <span className="cc-badge">{cat.badges[ch.kind]}</span>}
                  <span className="cc-t">
                    {isOptOff ? (
                      <button
                        className="cc-icon"
                        title="Добавить часть"
                        onClick={(e) => {
                          e.stopPropagation();
                          onPart(pid, { on: true });
                          onSel(pid);
                        }}
                      >
                        <I n="plus" s={13} />
                      </button>
                    ) : (
                      <>
                        {swatch && on && pt.color && <span className="cc-sw sm" style={{ background: pt.color }} />}
                        {!(swatch && on) && (
                          <button
                            className="cc-icon"
                            title={pt?.on ? "Скрыть" : "Показать"}
                            onClick={(e) => {
                              e.stopPropagation();
                              onPart(pid, { on: !pt?.on });
                            }}
                          >
                            <I n={pt?.on ? "eye" : "hide"} s={13} />
                          </button>
                        )}
                      </>
                    )}
                  </span>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </aside>
  );
}

/* ---------------- холст ---------------- */
type Pin = { pid: string; x: number; y: number; left: boolean };

function Stage({
  art,
  cat,
  ch,
  parts,
  sel,
  onSel,
  onPart,
  onShuffle,
  onReset,
}: {
  art: CharView | null;
  cat: CatalogV2;
  ch: CharacterV2;
  parts: string[];
  sel: string;
  onSel: (p: string) => void;
  onPart: (pid: string, patch: Partial<PartState>) => void;
  onShuffle: (pid: string) => void;
  onReset: (pid: string) => void;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [zoom, setZoom] = useState(1);
  const [mode, setMode] = useState<"pick" | "pan">("pick");
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [hover, setHover] = useState<string | null>(null);
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const view = art?.view ?? [0, 0, 512, 1024];
  // кадр — по рамке всего персонажа; запоминается на вид и позу, чтобы правки не дёргали масштаб
  const fitKey = `${ch.species}:${ch.pose}`;
  const fitRef = useRef<{ key: string; box: Box } | null>(null);
  if (art) {
    const bs = Object.values(art.part_boxes);
    if (bs.length) {
      const x0 = Math.min(...bs.map((b) => b[0]));
      const y0 = Math.min(...bs.map((b) => b[1]));
      const x1 = Math.max(...bs.map((b) => b[0] + b[2]));
      const y1 = Math.max(...bs.map((b) => b[1] + b[3]));
      const nb: Box = [x0, y0, x1 - x0, y1 - y0];
      const old = fitRef.current;
      // мелкие правки не меняют кадр; другой вид, поза или крупная перемена формы — меняют
      const far = !old || nb.some((v, i) => Math.abs(v - old.box[i]) > Math.max(24, old.box[i % 2 ? 3 : 2] * 0.12));
      if (!old || old.key !== fitKey || far) fitRef.current = { key: fitKey, box: nb };
    }
  }
  const fit = fitRef.current?.box ?? [view[0], view[1], view[2], view[3]];
  const k = size.h > 0 ? Math.min((size.h - 40) / fit[3], (size.w - 48) / (fit[2] * 1.1)) * zoom : 0;
  const cx = fit[0] + fit[2] / 2;
  const cy = fit[1] + fit[3] / 2;
  const ox = size.w / 2 + (view[0] - cx) * k + pan.x;
  const oy = size.h / 2 + (view[1] - cy) * k + pan.y;
  const artW = view[2] * k;
  const artH = view[3] * k;
  const toPx = (b: Box): Box => [ox + (b[0] - view[0]) * k, oy + (b[1] - view[1]) * k, b[2] * k, b[3] * k];

  const visible = parts.filter((p) => ch.parts[p]?.on && art?.part_boxes[p]);
  // часть под курсором: самая маленькая рамка, в которую попали
  function hit(px: number, py: number): string | null {
    let best: string | null = null;
    let area = Infinity;
    for (const p of visible) {
      const [x, y, w, h] = toPx(art!.part_boxes[p]);
      if (px >= x && px <= x + w && py >= y && py <= y + h && w * h < area) {
        best = p;
        area = w * h;
      }
    }
    return best;
  }

  const pins: Pin[] = useMemo(() => {
    if (!art || !k) return [];
    const seen = new Set<string>();
    const out: Pin[] = [];
    const midX = size.w / 2 + pan.x;
    const sbx = art.part_boxes[sel] && ch.parts[sel]?.on ? toPx(art.part_boxes[sel]) : null;
    const inSel = (x: number, y: number) =>
      !!sbx && x > sbx[0] - 8 && x < sbx[0] + sbx[2] + 8 && y > sbx[1] - 8 && y < sbx[1] + sbx[3] + 8;
    const PRIO = ["ears", "eyes", "muzzle", "hair", "face", "screen", "antenna", "horns", "wings", "scarf", "backpack",
      "top", "jacket", "glasses", "hat", "headphones", "paws", "limbs", "lid", "steam", "sticker", "tail", "fur",
      "chassis", "legs", "vessel", "blob", "ghost", "book", "phone", "head", "mouth"];
    const ordered = [...visible].sort((a, b) => (PRIO.indexOf(a) + 1 || 99) - (PRIO.indexOf(b) + 1 || 99));
    for (const p of ordered) {
      if (p === sel) continue;
      const b = art.part_boxes[p];
      const key = b.map((v) => Math.round(v / 6)).join(",");
      if (seen.has(key)) continue;
      seen.add(key);
      const [x, y, w, h] = toPx(b);
      if (w * h > fit[2] * fit[3] * k * k * 0.5) continue; // всё тело — не подписываем
      const left = x + w / 2 < midX;
      const px = left ? x + Math.min(10, w * 0.2) : x + w - Math.min(10, w * 0.2);
      if (inSel(px, y + h / 2)) continue;
      if (out.some((o) => o.left === left && Math.hypot(o.x - px, o.y - (y + h / 2)) < 34)) continue;
      out.push({ pid: p, x: px, y: y + h / 2, left });
      if (out.length >= 7) break;
    }
    // разводим подписи по вертикали
    for (const side of [true, false]) {
      const col = out.filter((p) => p.left === side).sort((a, b) => a.y - b.y);
      for (let i = 1; i < col.length; i++) if (col[i].y - col[i - 1].y < 26) col[i].y = col[i - 1].y + 26;
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [art, k, ox, oy, sel, size.w, pan.x, visible.join(",")]);

  const selBox = art && sel && ch.parts[sel]?.on ? art.part_boxes[sel] : undefined;
  const sb = selBox && k ? toPx(selBox) : null;
  const hb = hover && hover !== sel && art?.part_boxes[hover] && k ? toPx(art.part_boxes[hover]) : null;
  const def = cat.parts[sel];
  const pt = ch.parts[sel];
  const layerIdx = art ? art.order.indexOf(sel) : -1;
  const bodyIdx = art ? Math.max(...["fur", "chassis", "blob", "ghost", "vessel", "book", "phone"].map((p) => art.order.indexOf(p))) : -1;
  const behind = ch.kind !== "human" && layerIdx >= 0 && bodyIdx > layerIdx;

  function down(e: React.PointerEvent) {
    if (mode === "pan" || e.button === 1) {
      drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y };
      (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    }
  }
  function move(e: React.PointerEvent) {
    const d = drag.current;
    const r = wrapRef.current?.getBoundingClientRect();
    if (d) {
      setPan({ x: d.px + e.clientX - d.x, y: d.py + e.clientY - d.y });
      return;
    }
    if (mode === "pick" && r) setHover(hit(e.clientX - r.left, e.clientY - r.top));
  }
  function up(e: React.PointerEvent) {
    if (drag.current) {
      drag.current = null;
      return;
    }
    const r = wrapRef.current?.getBoundingClientRect();
    if (mode === "pick" && r) {
      const p = hit(e.clientX - r.left, e.clientY - r.top);
      if (p) onSel(p);
    }
  }

  const tbTop = sb ? Math.min(size.h - 44, sb[1] + sb[3] + 10) : 0;
  const tbLeft = sb ? Math.max(8, Math.min(size.w - 260, sb[0])) : 0;

  return (
    <>
      <div className="cc-tools">
        <div className="cc-seg">
          <button className={mode === "pick" ? "on" : ""} onClick={() => setMode("pick")}>
            <I n="cursor" s={14} /> Выбор части
          </button>
          <button className={mode === "pan" ? "on" : ""} onClick={() => setMode("pan")}>
            <I n="hand" s={14} /> Рука
          </button>
        </div>
        <span className="cc-xs cc-mu cc-ell" style={{ marginLeft: 8 }}>
          {mode === "pick" ? "Наведите — часть подсветится, клик — откроется справа" : "Перетащите холст, чтобы сдвинуть вид"}
        </span>
        <div className="cc-f1" />
        <button className="cc-btn gh sq s" title="Уменьшить" onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.1).toFixed(2)))}>
          <I n="zout" s={14} />
        </button>
        <button
          className="cc-xs cc-zoom"
          title="Вписать"
          onClick={() => {
            setZoom(1);
            setPan({ x: 0, y: 0 });
          }}
        >
          {Math.round(zoom * 100)}%
        </button>
        <button className="cc-btn gh sq s" title="Увеличить" onClick={() => setZoom((z) => Math.min(2.5, +(z + 0.1).toFixed(2)))}>
          <I n="zin" s={14} />
        </button>
      </div>
      <div
        ref={wrapRef}
        className={"cc-canvas cc-checker" + (mode === "pan" ? " pan" : "") + (hover ? " hov" : "")}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerLeave={() => setHover(null)}
        onWheel={(e) => {
          if (!e.ctrlKey) return;
          setZoom((z) => Math.max(0.5, Math.min(2.5, +(z - Math.sign(e.deltaY) * 0.1).toFixed(2))));
        }}
      >
        {art && k > 0 && (
          <div
            className="cc-art"
            style={{ left: ox, top: oy, width: artW, height: artH }}
            dangerouslySetInnerHTML={{ __html: art.svg }}
          />
        )}
        {hb && <div className="cc-hl" style={{ left: hb[0] - 4, top: hb[1] - 4, width: hb[2] + 8, height: hb[3] + 8 }} />}
        {sb && (
          <div className="cc-selbox" style={{ left: sb[0] - 6, top: sb[1] - 6, width: sb[2] + 12, height: sb[3] + 12 }} />
        )}
        {mode === "pick" &&
          pins.map((p) => (
            <button
              key={p.pid}
              className={"cc-pin" + (p.left ? " l" : "")}
              style={{ left: p.x, top: p.y }}
              onPointerUp={(e) => e.stopPropagation()}
              onClick={() => onSel(p.pid)}
              onMouseEnter={() => setHover(p.pid)}
            >
              <i />
              <span>{shortName(cat.parts[p.pid].name)}</span>
            </button>
          ))}
        <div className="cc-chips">
          {sel && def && behind && (
            <span className="cc-chip">
              <I n="layers" s={14} /> {def.name} — за телом
            </span>
          )}
          {layerIdx >= 0 && art && (
            <span className="cc-chip">
              Слой {layerIdx + 1} из {art.order.length}
            </span>
          )}
        </div>
        {sb && def && pt && (
          <div
            className="cc-float"
            style={{ left: tbLeft, top: tbTop }}
            onPointerDown={(e) => e.stopPropagation()}
            onPointerUp={(e) => e.stopPropagation()}
          >
            <span className="cc-sm cc-m" style={{ padding: "0 8px" }}>
              {shortName(def.name)}
            </span>
            {Object.keys(def.shapes).length > 0 && (
              <>
                <span className="cc-vsep" />
                <label className="cc-btn gh s cc-selwrap">
                  <select value={pt.shape} onChange={(e) => onPart(sel, { shape: e.target.value })} aria-label="Форма">
                    {Object.entries(def.shapes).map(([id, n]) => (
                      <option key={id} value={id}>
                        {n}
                      </option>
                    ))}
                  </select>
                  <I n="cd" s={12} />
                </label>
              </>
            )}
            {def.colors.length > 0 && (
              <span
                className="cc-sw"
                style={{
                  width: 18,
                  height: 18,
                  background: pt.color2
                    ? `linear-gradient(90deg, ${pt.color ?? mainColor(ch)} 62%, ${pt.color2} 62%)`
                    : pt.color ?? mainColor(ch),
                }}
              />
            )}
            <button className="cc-btn gh sq s" title="Случайная форма" onClick={() => onShuffle(sel)}>
              <I n="shuffle" s={14} />
            </button>
            <button className="cc-btn gh sq s" title="Сбросить часть" onClick={() => onReset(sel)}>
              <I n="rot" s={14} />
            </button>
          </div>
        )}
      </div>
    </>
  );
}

function shortName(n: string): string {
  return n.split(/ и | \/ /)[0];
}

/* ---------------- ленты эмоций и поз ---------------- */
function Strips({
  cat,
  ch,
  onChange,
}: {
  cat: CatalogV2;
  ch: CharacterV2;
  onChange: (p: Partial<CharacterV2>) => void;
}) {
  const [tab, setTab] = useState<"pose" | "emotion">("pose");
  const animated = ["tail", "ears", "wings"].filter((p) => ch.parts[p]?.on).map((p) => cat.parts[p].name.toLowerCase());
  return (
    <div className="cc-strips">
      <div className="cc-row" style={{ gap: 12 }}>
        <div className="cc-tabs">
          <button className={tab === "pose" ? "on" : ""} onClick={() => setTab("pose")}>
            Позы
          </button>
          <button className={tab === "emotion" ? "on" : ""} onClick={() => setTab("emotion")}>
            Эмоции
          </button>
        </div>
        <span className="cc-xs cc-mu cc-ell cc-f1">
          {tab === "pose"
            ? animated.length
              ? `${capital(animated.join(" и "))} двигаются вместе с позой`
              : "Поза — основа анимации в ролике, жесты добавляются по сценам"
            : "Эмоция меняет глаза, брови и рот — и то, как двигаются хвост и уши"}
        </span>
        <Toggle label="Моргание" on={ch.blink} onChange={(v) => onChange({ blink: v })} />
        <Toggle label="Рот под голос" on={ch.lipsync} onChange={(v) => onChange({ lipsync: v })} />
      </div>
      <div className="cc-ps">
        {tab === "pose"
          ? cat.poses.map((p) => (
              <button key={p.id} className={ch.pose === p.id ? "on" : ""} onClick={() => onChange({ pose: p.id })}>
                <PathIcon d={POSE_ICON[p.id] ?? POSE_ICON.stand} />
                {p.name}
              </button>
            ))
          : cat.emotions.map((e) => (
              <button key={e.id} className={ch.emotion === e.id ? "on" : ""} onClick={() => onChange({ emotion: e.id })}>
                <svg className="cc-ic" width={24} height={24} viewBox="0 0 24 24" aria-hidden="true">
                  <circle cx="12" cy="12" r="9" />
                  <path d={e.id === "wink" ? "M9 9.5h.01" : "M9 9.5h.01M15 9.5h.01"} />
                  <path d={EMOTION_ICON[e.id] ?? EMOTION_ICON.neutral} />
                </svg>
                {e.name}
              </button>
            ))}
      </div>
    </div>
  );
}

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function Toggle({ label, on, onChange }: { label: string; on: boolean; onChange: (v: boolean) => void }) {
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

/* ---------------- правая панель: только выбранная часть ---------------- */
function PartPanel({
  def,
  badge,
  part,
  ch,
  speciesName,
  onChange,
  onReset,
}: {
  def: PartDef;
  badge: string | null;
  part: PartState;
  ch: CharacterV2;
  speciesName: string;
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

/** Основной цвет вида — им рисуются части без своего цвета (хвост лисы = мех). */
function mainColor(ch: CharacterV2): string {
  for (const p of ["fur", "head", "blob", "chassis", "vessel", "book", "phone", "ghost", "skin"]) {
    const c = ch.parts[p]?.color;
    if (c) return c;
  }
  return "#888888";
}

function badgeGen(b: string): string {
  return { животное: "животного", маскот: "маскота", предмет: "предмета", фэнтези: "фэнтези" }[b] ?? b;
}

function Slider({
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

function ColorField({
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

function GradBar({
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

/* ---------------- по фото (человек) ---------------- */
function PhotoDialog({
  style,
  onClose,
  onApply,
}: {
  style: CharStyle;
  onClose: () => void;
  onApply: (c: CharacterV2) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [res, setRes] = useState<PhotoResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );

  async function analyze() {
    if (!file) return;
    setBusy(true);
    setErr(null);
    try {
      setRes(await charApi.fromPhoto(file, style));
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
          <button className="cc-icon" onClick={onClose} title="Закрыть">
            <I n="x" s={14} />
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
              <I n="img" s={14} /> {file ? "Другое фото" : "Выбрать фото"}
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
            <button className="btn primary" onClick={() => onApply(res.character as CharacterV2)}>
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

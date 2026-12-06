import { useEffect, useMemo, useRef, useState } from "react";
import {
  EMOTION_ICON,
  POSE_ICON,
  type Box,
  type CatalogV2,
  type CharacterV2,
  type CharView,
  type PartState,
} from "../../charTypes";
import { I, PathIcon, shortName, capital, Toggle, mainColor } from "./shared";

/* ---------------- холст ---------------- */
export type Pin = { pid: string; x: number; y: number; left: boolean };

export function Stage({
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

/* ---------------- ленты эмоций и поз ---------------- */
export function Strips({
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

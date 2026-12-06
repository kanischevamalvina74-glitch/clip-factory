import { useCallback, useEffect, useRef, useState } from "react";
import type { Character } from "../../types";
import {
  ROLE_COLOR,
  fmtTime,
  type EditorMeta,
  type StudioProject,
  type TLWord,
  type Timeline,
} from "../../editorApi";
import { I, HEAD_W, clamp, round2, voiceLabel, Wave, type Sel, type Doc, type TrackId } from "./shared";

// ======================================================================
// Таймлайн
export type Drag =
  | { kind: "scene-trim"; i: number; x0: number; d0: number; cur: number }
  | { kind: "scene-move"; i: number; x0: number; target: number }
  | { kind: "word"; i: number; edge: "l" | "r" | "m"; x0: number; a0: number; b0: number; a: number; b: number }
  | { kind: "sticker"; id: string; edge: "l" | "r" | "m"; x0: number; a0: number; b0: number; a: number; b: number }
  | { kind: "music"; x0: number; s0: number; s: number }
  | { kind: "playhead" };

export function TimelineView({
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

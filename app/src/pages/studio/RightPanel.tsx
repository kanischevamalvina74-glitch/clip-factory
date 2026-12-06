import { useState } from "react";
import type { Script } from "../../types";
import {
  fmtTime,
  type CaptionStyle,
  type EditorMeta,
  type ProjectEdit,
  type RoleId,
  type Sticker,
  type TLWord,
  type Timeline,
} from "../../editorApi";
import { I, Toggle, Seg, POSITION_LABEL, clamp, PanelHead, Slider, round2, type Sel, type Doc } from "./shared";

// ======================================================================
// Правая панель: субтитры + бит или свойства выбранного
export function RightPanel({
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

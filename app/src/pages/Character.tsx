import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { charApi } from "../charApi";
import {
  KIND_ICON,
  STYLE_TABS,
  type CatalogV2,
  type CharacterV2,
  type CharView,
  type KindId,
  type PartState,
  type Portraits,
} from "../charTypes";
import type { CharStyle } from "../types";
import { I, useDebounced, clone, pick, HISTORY, Toggle } from "./character/shared";
import { CharList, PartTree } from "./character/sidebar";
import { Stage, Strips } from "./character/Stage";
import { PartPanel } from "./character/PartPanel";
import { PhotoDialog } from "./character/PhotoDialog";
import { GenPanel, PortraitPane, StageViewSwitch, type StageView } from "./character/GenPanel";
import "../character.css";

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
  const [right, setRight] = useState<"part" | "gen">("part");
  const [portraits, setPortraits] = useState<Portraits | null>(null);
  const [stageView, setStageView] = useState<StageView>("both");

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

  // сгенерированные варианты и «портрет» сохранённого персонажа
  const cid = ch?.id ?? null;
  useEffect(() => {
    setPortraits(null);
    if (!cid) return;
    let live = true;
    charApi
      .portraits(cid)
      .then((p) => live && setPortraits(p))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [cid]);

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
  const portrait = portraits?.selected ? portraits.variants.find((v) => v.id === portraits.selected) ?? null : null;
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
        <div className="cc-seg" role="tablist" aria-label="Правая панель">
          <button role="tab" aria-selected={right === "part"} className={right === "part" ? "on" : ""} onClick={() => setRight("part")}>
            <I n="sliders" s={14} /> Части
          </button>
          <button role="tab" aria-selected={right === "gen"} className={right === "gen" ? "on" : ""} onClick={() => setRight("gen")}>
            <I n="wand" s={14} /> Генерация
          </button>
        </div>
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
        <span title="Мягкие тени, блики на волосах и глазах, тень на земле. Выключите — будет прежний плоский рисунок">
          <Toggle label="Объём" on={ch.volume !== false} onChange={(v) => setCh({ ...ch, volume: v })} />
        </span>
      </div>
      {err && (
        <div className="cc-err" onClick={() => setErr(null)}>
          {err}
        </div>
      )}

      <div className="cc-body">
        <PartTree cat={cat} ch={ch} parts={parts} sel={sel} onSel={setSel} onPart={setPart} />
        <section className="cc-center">
          {portrait && (
            <div className="cc-viewbar">
              <StageViewSwitch view={stageView} onView={setStageView} />
            </div>
          )}
          <div className="cc-split">
            {(!portrait || stageView !== "portrait") && (
              <div className="cc-col">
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
              </div>
            )}
            {portrait && stageView !== "flat" && <PortraitPane v={portrait} />}
          </div>
          <Strips cat={cat} ch={ch} onChange={(patch) => setCh({ ...ch, ...patch })} />
        </section>
        {right === "gen" && (
          <GenPanel ch={ch} dirty={dirty} portraits={portraits} onPortraits={setPortraits} onSave={() => void save()} />
        )}
        {right === "part" && sel && ch.parts[sel] && cat.parts[sel] && (
          <PartPanel
            key={sel}
            def={cat.parts[sel]}
            badge={cat.parts[sel].badge ? cat.badges[ch.kind] : null}
            part={ch.parts[sel]}
            ch={ch}
            speciesName={species?.name ?? ""}
            palettes={cat.palettes}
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

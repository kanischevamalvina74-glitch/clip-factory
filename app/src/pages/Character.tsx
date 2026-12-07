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
import { I, useDebounced, clone, HISTORY, Toggle } from "./character/shared";
import { CharList } from "./character/sidebar";
import { PhotoDialog } from "./character/PhotoDialog";
import {
  GenPanel,
  PortraitPane,
  StageViewSwitch,
  type StageView,
} from "./character/GenPanel";
import {
  CATS,
  CategoryRail,
  ColorsPanel,
  PartSection,
  PosePanel,
  catOfPart,
  partsByCat,
  type CatId,
} from "./character/Categories";
import { Preview } from "./character/Preview";
import { UseInVideo } from "./character/UseInVideo";
import "../character.css";

type Mode = "generate" | "build";

export default function CharacterPage() {
  const [cat, setCat] = useState<CatalogV2 | null>(null);
  const [list, setList] = useState<CharacterV2[]>([]);
  const [ch, setChRaw] = useState<CharacterV2 | null>(null);
  const [past, setPast] = useState<CharacterV2[]>([]);
  const [future, setFuture] = useState<CharacterV2[]>([]);
  const [savedJson, setSavedJson] = useState("");
  const [art, setArt] = useState<CharView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [photoOpen, setPhotoOpen] = useState(false);
  const [listOpen, setListOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<Mode>("build");
  const [catId, setCatId] = useState<CatId>("hair");
  const [selPart, setSelPart] = useState<string | null>(null);
  const [portraits, setPortraits] = useState<Portraits | null>(null);
  const [stageView, setStageView] = useState<StageView>("both");
  const [styleThumbs, setStyleThumbs] = useState<Record<string, string>>({});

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
        const first =
          l[0] ??
          (await charApi
            .byDefault("animal", "fox", "flat")
            .then((d) => ({ ...d, name: "Рыжик" })));
        setChRaw(first);
        setSavedJson(l[0] ? JSON.stringify(l[0]) : "");
      })
      .catch((e: Error) => setErr(e.message));
  }, []);

  // варианты «Генерации» и выбранный «портрет» сохранённого персонажа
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

  // миниатюры стилей: текущий вид в каждом из четырёх стилей
  const speciesId = ch?.species;
  useEffect(() => {
    if (!speciesId) return;
    let live = true;
    Promise.all(
      STYLE_TABS.map((s) =>
        charApi
          .speciesThumb(speciesId, s.id)
          .then((r) => [s.id, r.svg] as const),
      ),
    )
      .then((rows) => live && setStyleThumbs(Object.fromEntries(rows)))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [speciesId]);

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
      const tag = (e.target as HTMLElement)?.tagName;
      if (!(e.ctrlKey || e.metaKey) || tag === "INPUT" || tag === "TEXTAREA")
        return;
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

  const parts = useMemo(
    () =>
      cat && ch
        ? (cat.species[ch.species]?.parts ?? Object.keys(ch.parts))
        : [],
    [cat, ch],
  );
  const byCat = useMemo(
    () => (cat && ch ? partsByCat(cat, ch, parts) : null),
    [cat, ch, parts],
  );
  const cats = useMemo(
    () =>
      byCat
        ? CATS.filter(
            (c) =>
              c.id === "colors" || c.id === "pose" || byCat[c.id].length > 0,
          )
        : [],
    [byCat],
  );
  // у другого вида категории может не быть (у лисы нет «Одежды») — тогда первая из доступных
  useEffect(() => {
    if (cats.length && !cats.some((c) => c.id === catId)) setCatId(cats[0].id);
  }, [cats, catId]);

  const dirty = !!ch && JSON.stringify(ch) !== savedJson;

  async function save(): Promise<CharacterV2 | null> {
    if (!ch) return null;
    setSaving(true);
    try {
      const r = ch.id ? await charApi.save(ch) : await charApi.create(ch);
      setChRaw(r);
      setSavedJson(JSON.stringify(r));
      setErr(null);
      await reloadList();
      return r;
    } catch (e) {
      setErr((e as Error).message);
      return null;
    } finally {
      setSaving(false);
    }
  }

  function confirmLeave(): boolean {
    return (
      !dirty ||
      window.confirm("Есть несохранённые изменения. Продолжить без сохранения?")
    );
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
    const d = await charApi
      .byDefault(ch.kind, ch.species, ch.style)
      .catch((e: Error) => setErr(e.message));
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
        volume: ch.volume,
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

  if (!cat || !ch || !byCat)
    return <div className="cc-loading">{err ?? "Загрузка…"}</div>;

  const setPart = (pid: string, patch: Partial<PartState>) =>
    setCh({
      ...ch,
      parts: { ...ch.parts, [pid]: { ...ch.parts[pid], ...patch } },
    });
  const resetPart = (pid: string) => {
    const d = cat.species[ch.species]?.defaults[pid];
    if (d) setPart(pid, clone(d));
  };
  const pickPart = (pid: string) => {
    const c = catOfPart(byCat, pid);
    if (!c) return;
    setMode("build");
    setCatId(c);
    setSelPart(pid);
  };

  const kindSpecies = cat.kind_species[ch.kind] ?? [];
  const portrait = portraits?.selected
    ? (portraits.variants.find((v) => v.id === portraits.selected) ?? null)
    : null;
  const showFlat = !portrait || stageView !== "portrait";
  const showPortrait = !!portrait && stageView !== "flat";
  const catName = CATS.find((c) => c.id === catId)?.name ?? "";

  return (
    <div className="cc ce">
      {/* ---------- верхняя полоса ---------- */}
      <header className="ce-top">
        <div className="cc-crumbs">
          <button
            className="cc-crumb"
            onClick={() => setListOpen(!listOpen)}
            title="Мои персонажи"
          >
            <I n="user" s={14} /> Персонажи <I n="cd" s={12} />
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
        <div className="cc-f1" />
        <div className="ce-tools">
          <button
            className="cc-btn gh sq"
            disabled={!past.length}
            onClick={undo}
            title="Отменить (Ctrl+Z)"
            aria-label="Отменить"
          >
            <I n="undo" />
          </button>
          <button
            className="cc-btn gh sq"
            disabled={!future.length}
            onClick={redo}
            title="Повторить (Ctrl+Shift+Z)"
            aria-label="Повторить"
          >
            <I n="redo" />
          </button>
          <span className="ce-vsep" />
          <button
            className="cc-btn ce-dice"
            disabled={busy}
            onClick={() => void randomize()}
            title="Случайные формы и цвета"
          >
            <I n="dice" s={16} /> Случайно
          </button>
          <span className="ce-vsep" />
          <button className="cc-btn gh s" onClick={() => void create()}>
            <I n="plus" s={14} /> Новый
          </button>
          <button
            className="cc-btn gh s"
            onClick={() => {
              setCh({
                ...ch,
                id: null,
                name: ch.name + " (копия)",
                created: null,
                updated: null,
              });
              setSavedJson("");
            }}
          >
            <I n="copy" s={14} /> Копия
          </button>
          {ch.id && (
            <a
              className="cc-btn gh s"
              href={charApi.referenceUrl(ch.id)}
              download
              title="Картинка-референс для «Живых сцен»"
            >
              <I n="dl" s={14} /> PNG
            </a>
          )}
          <button
            className="cc-btn gh sq"
            disabled={!ch.id}
            onClick={() => void remove()}
            title="Удалить персонажа"
            aria-label="Удалить персонажа"
          >
            <I n="trash" />
          </button>
        </div>
      </header>
      {err && (
        <div className="cc-err" role="alert" onClick={() => setErr(null)}>
          {err}
        </div>
      )}

      <div className="ce-body">
        {/* ---------- слева: режим ---------- */}
        <aside className="ce-left">
          <div className="ce-modes" role="tablist" aria-label="Режим редактора">
            <button
              role="tab"
              aria-selected={mode === "generate"}
              className={mode === "generate" ? "on" : ""}
              onClick={() => setMode("generate")}
            >
              <I n="spark" s={16} /> Сгенерировать
            </button>
            <button
              role="tab"
              aria-selected={mode === "build"}
              className={mode === "build" ? "on" : ""}
              onClick={() => setMode("build")}
            >
              <I n="layers" s={16} /> Собрать вручную
            </button>
          </div>
          {mode === "generate" ? (
            <GenPanel
              ch={ch}
              dirty={dirty}
              portraits={portraits}
              onPortraits={setPortraits}
              onSave={() => void save()}
            />
          ) : (
            <div className="ce-left-scroll">
              <section className="ce-block">
                <div className="cc-h">Кто это</div>
                <div
                  className="ce-kinds"
                  role="radiogroup"
                  aria-label="Тип персонажа"
                >
                  {cat.kinds.map((k) => (
                    <button
                      key={k.id}
                      role="radio"
                      aria-checked={ch.kind === k.id}
                      className={"ce-kind" + (ch.kind === k.id ? " on" : "")}
                      disabled={busy}
                      onClick={() =>
                        ch.kind !== k.id &&
                        void switchSpecies(k.id, cat.default_species[k.id])
                      }
                    >
                      <I n={KIND_ICON[k.id]} s={20} />
                      <span>{k.name}</span>
                    </button>
                  ))}
                </div>
                {kindSpecies.length > 1 && (
                  <label className="cc-field ce-species">
                    <span className="cc-mu">Вид</span>
                    <select
                      value={ch.species}
                      aria-label="Вид"
                      onChange={(e) =>
                        void switchSpecies(ch.kind, e.target.value)
                      }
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
              </section>
              <section className="ce-block">
                <div className="cc-h">Стиль рисунка</div>
                <div className="ce-styles" role="radiogroup" aria-label="Стиль">
                  {STYLE_TABS.map((s) => (
                    <button
                      key={s.id}
                      role="radio"
                      aria-checked={ch.style === s.id}
                      aria-label={s.name}
                      className={"ce-style" + (ch.style === s.id ? " on" : "")}
                      onClick={() => setCh({ ...ch, style: s.id as CharStyle })}
                    >
                      <span
                        className="ce-style-img"
                        dangerouslySetInnerHTML={{
                          __html: styleThumbs[s.id] ?? "",
                        }}
                      />
                      <span>{s.name}</span>
                    </button>
                  ))}
                </div>
                <div className="ce-volume">
                  <Toggle
                    label="Объём"
                    on={ch.volume !== false}
                    onChange={(v) => setCh({ ...ch, volume: v })}
                  />
                  <span className="cc-xs cc-mu">
                    Мягкие тени, блики и тень на земле
                  </span>
                </div>
              </section>
              {ch.kind === "human" && (
                <section className="ce-block">
                  <div className="cc-h">Быстрый старт</div>
                  <button
                    className="cc-btn ce-wide"
                    onClick={() => setPhotoOpen(true)}
                  >
                    <I n="img" s={14} /> Подобрать по фото
                  </button>
                  <button
                    className="cc-btn ce-wide"
                    onClick={() => setMode("generate")}
                  >
                    <I n="spark" s={14} /> Нарисовать нейросетью
                  </button>
                </section>
              )}
            </div>
          )}
        </aside>

        {/* ---------- сцена ---------- */}
        <main className="ce-stage">
          {portrait && (
            <div className="ce-stage-bar">
              <StageViewSwitch view={stageView} onView={setStageView} />
            </div>
          )}
          <div className="ce-stage-row">
            {showFlat && (
              <Preview
                art={art}
                cat={cat}
                ch={ch}
                parts={parts}
                onPick={pickPart}
              />
            )}
            {showPortrait && portrait && <PortraitPane v={portrait} />}
          </div>
          <div className="ce-stage-hint cc-xs cc-mu">
            {cat.species[ch.species]?.name} ·{" "}
            {STYLE_TABS.find((s) => s.id === ch.style)?.name}
            {mode === "build"
              ? " · нажмите на часть персонажа, чтобы её настроить"
              : ""}
          </div>
        </main>

        {/* ---------- справа: категории ---------- */}
        <aside className="ce-right">
          <CategoryRail
            cats={cats}
            current={catId}
            onPick={(c) => {
              setCatId(c);
              setSelPart(null);
              setMode("build");
            }}
          />
          <div className="ce-panel" role="tabpanel" aria-label={catName}>
            <div className="ce-panel-h">{catName}</div>
            <div className="ce-panel-scroll">
              {catId === "colors" ? (
                <ColorsPanel cat={cat} ch={ch} parts={parts} onPart={setPart} />
              ) : catId === "pose" ? (
                <>
                  <PosePanel
                    cat={cat}
                    ch={ch}
                    onChange={(patch) => setCh({ ...ch, ...patch })}
                  />
                  {parts.includes("body") && ch.kind === "human" && (
                    <PartSection
                      cat={cat}
                      def={cat.parts.body}
                      part={ch.parts.body}
                      ch={ch}
                      selected={selPart === "body"}
                      onChange={(p) => setPart("body", p)}
                      onReset={() => resetPart("body")}
                    />
                  )}
                </>
              ) : (
                byCat[catId]
                  .filter((pid) => cat.parts[pid] && ch.parts[pid])
                  .map((pid) => (
                    <PartSection
                      key={pid}
                      cat={cat}
                      def={cat.parts[pid]}
                      part={ch.parts[pid]}
                      ch={ch}
                      selected={selPart === pid}
                      onChange={(p) => setPart(pid, p)}
                      onReset={() => resetPart(pid)}
                    />
                  ))
              )}
            </div>
          </div>
        </aside>
      </div>

      {/* ---------- нижняя полоса ---------- */}
      <footer className="ce-bottom">
        <span className="cc-state" aria-live="polite">
          {saving ? (
            "Сохраняю…"
          ) : note ? (
            note
          ) : dirty ? (
            "Есть несохранённые изменения"
          ) : (
            <>
              <I n="check" s={14} /> Сохранено
            </>
          )}
        </span>
        <div className="cc-f1" />
        <UseInVideo
          characterId={ch.id ?? null}
          beforeUse={async () =>
            dirty || !ch.id ? ((await save())?.id ?? null) : (ch.id ?? null)
          }
          onDone={(title) => {
            setNote(`Персонаж добавлен в ролик «${title}»`);
            window.setTimeout(() => setNote(null), 4000);
          }}
          onError={setErr}
        />
        <button
          className="cc-btn pr ce-btn-lg"
          disabled={saving || (!dirty && !!ch.id)}
          onClick={() => void save()}
        >
          <I n="check" s={16} /> Сохранить
        </button>
      </footer>

      {photoOpen && (
        <PhotoDialog
          style={ch.style}
          onClose={() => setPhotoOpen(false)}
          onApply={(c) => {
            setCh({
              ...c,
              id: ch.id,
              name: ch.name,
              created: ch.created,
              updated: ch.updated,
            });
            setPhotoOpen(false);
          }}
        />
      )}
    </div>
  );
}

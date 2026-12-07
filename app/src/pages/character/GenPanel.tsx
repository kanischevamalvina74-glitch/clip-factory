import { useEffect, useRef, useState } from "react";
import { charApi } from "../../charApi";
import type {
  CharacterV2,
  GenFraming,
  GenJob,
  GenMode,
  GenOptions,
  GenReference,
  GenStyleId,
  Portraits,
  PortraitVariant,
} from "../../charTypes";
import { I } from "./shared";
import { StyleThumb } from "./StyleThumb";

const POLL_MS = 1000;

function eta(s: number | null): string {
  if (s == null) return "";
  if (s < 60) return `≈${Math.max(1, Math.round(s))} с`;
  return `≈${Math.round(s / 60)} мин`;
}

/* ---------------- правая панель «Генерация» ---------------- */
export function GenPanel({
  ch,
  dirty,
  portraits,
  onPortraits,
  onSave,
}: {
  ch: CharacterV2;
  dirty: boolean;
  portraits: Portraits | null;
  onPortraits: (p: Portraits) => void;
  onSave: () => void;
}) {
  const [opts, setOpts] = useState<GenOptions | null>(null);
  const [desc, setDesc] = useState("");
  const [style, setStyle] = useState<GenStyleId>("photoreal");
  const [custom, setCustom] = useState("");
  const [count, setCount] = useState(4);
  const [seed, setSeed] = useState("");
  const [mode, setModeRaw] = useState<GenMode>("description");
  const [framing, setFraming] = useState<GenFraming>("full");
  const [ref, setRef] = useState<GenReference>("character");
  const [photo, setPhoto] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [job, setJob] = useState<GenJob | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const seen = useRef(0);

  useEffect(() => {
    charApi
      .genOptions()
      .then((o) => {
        setOpts(o);
        setStyle(o.default_style);
        setCount(o.default_count);
        setFraming(o.default_framing);
      })
      .catch((e: Error) => setErr(e.message));
  }, []);

  // задача идёт — опрашиваем; новые варианты сразу появляются в сетке
  // превью селфи (адрес blob: освобождается при смене фото)
  useEffect(() => {
    if (!photo || typeof URL.createObjectURL !== "function") {
      setPreview(null);
      return;
    }
    const u = URL.createObjectURL(photo);
    setPreview(u);
    return () => URL.revokeObjectURL(u);
  }, [photo]);

  /** «Из фото» обычно — аватар крупным планом, «По описанию» — лист персонажа в полный рост. */
  const setMode = (m: GenMode) => {
    setModeRaw(m);
    setFraming(m === "photo" ? "head" : (opts?.default_framing ?? "full"));
  };

  const cid = ch.id;
  useEffect(() => {
    if (!job || job.status !== "running") return;
    const t = window.setInterval(() => {
      charApi
        .genJob(job.id)
        .then((j) => {
          setJob(j);
          if (cid && j.variants.length !== seen.current) {
            seen.current = j.variants.length;
            charApi
              .portraits(cid)
              .then(onPortraits)
              .catch(() => undefined);
          }
        })
        .catch((e: Error) => setErr(e.message));
    }, POLL_MS);
    return () => window.clearInterval(t);
  }, [job, cid, onPortraits]);

  const av = opts?.availability;
  const running = job?.status === "running";
  const isPhoto = mode === "photo";
  const reference: GenReference = isPhoto ? "photo" : ref;
  // сходство держит только своя видеокарта; в облаке — по признакам лица
  const approx = isPhoto && !!av && !av.local_images && av.cloud_images;

  async function start() {
    if (!ch.id) return;
    setErr(null);
    setStarting(true);
    try {
      const n = seed.trim() === "" ? null : Number(seed);
      const j = await charApi.generate(ch.id, {
        description: desc,
        mode,
        framing,
        style,
        customStyle: custom.trim(),
        count,
        seed:
          n != null && Number.isFinite(n) ? Math.max(0, Math.floor(n)) : null,
        reference,
        photo: isPhoto ? photo : null,
      });
      seen.current = j.variants.length;
      setJob(j);
      if (j.status !== "running") onPortraits(await charApi.portraits(ch.id));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  async function act(fn: () => Promise<Portraits>) {
    try {
      onPortraits(await fn());
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  const variants = [...(portraits?.variants ?? [])].reverse();
  return (
    <aside className="ce-genpanel" aria-label="Генерация персонажа">
      <div className="cc-ph">
        <I n="wand" className="cc-ac" />
        <span className="cc-b cc-f1 cc-ell">Генерация</span>
        {av && (
          <span className="cc-xs cc-mu" title={av.reasons.join(" ")}>
            {av.cloud_images
              ? "облако NVIDIA"
              : av.local_images
                ? "своя видеокарта"
                : "недоступна"}
          </span>
        )}
      </div>
      <div className="cc-scroll">
        {!ch.id ? (
          <div className="cc-sec">
            <span className="cc-sm">
              Сначала сохраните персонажа — варианты хранятся вместе с ним.
            </span>
            <button className="cc-btn pr" onClick={onSave}>
              <I n="check" s={14} /> Сохранить
            </button>
          </div>
        ) : (
          <>
            {av && !av.available && (
              <div className="cc-sec cc-gen-warn" role="note">
                <span className="cc-b">Рисовать сейчас нечем</span>
                {av.reasons.map((r) => (
                  <span key={r} className="cc-xs">
                    {r}
                  </span>
                ))}
                <span className="cc-xs cc-mu">
                  Подойдёт ключ NVIDIA (бесплатный, «Настройки» → «Облачные
                  сервисы») или своя видеокарта NVIDIA от 4 ГБ с модулем «Живые
                  сцены».
                </span>
              </div>
            )}
            <div className="cc-sec">
              <div
                className="cc-seg cc-gen-modes"
                role="tablist"
                aria-label="Режим генерации"
              >
                {(opts?.modes ?? []).map((m) => (
                  <button
                    key={m.id}
                    role="tab"
                    aria-selected={mode === m.id}
                    className={mode === m.id ? "on" : ""}
                    onClick={() => setMode(m.id)}
                  >
                    <I n={m.id === "photo" ? "img" : "chat"} s={14} /> {m.name}
                  </button>
                ))}
              </div>
              {isPhoto && (
                <label className="cc-gen-drop">
                  {preview ? (
                    <img src={preview} alt="Ваше фото" />
                  ) : (
                    <span className="cc-gen-dropin">
                      <I n="img" s={22} />
                      <span>Загрузите селфи</span>
                      <span className="cc-xs cc-mu">
                        Лицо анфас, хороший свет. JPG, PNG или WEBP до 15 МБ
                      </span>
                    </span>
                  )}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    aria-label="Фото для опоры"
                    onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
                  />
                </label>
              )}
              {isPhoto && (
                <span className="cc-xs cc-mu">
                  Фото не сохраняется.{" "}
                  {approx
                    ? "Сейчас доступно только облако NVIDIA: оно рисует по тексту, поэтому сходство приблизительное (форма лица, тон кожи, волосы, очки). Настоящее сходство — на своей видеокарте NVIDIA."
                    : "На своей видеокарте фото задаёт лицо персонажа (IP-Adapter / FLUX.2 klein)."}
                </span>
              )}
              <span className="cc-h">
                {isPhoto ? "Дополнительно (необязательно)" : "Описание"}
              </span>
              <textarea
                className="cc-gen-text"
                aria-label="Описание персонажа"
                rows={isPhoto ? 2 : 3}
                maxLength={600}
                value={desc}
                placeholder={
                  isPhoto
                    ? "Например: в костюме космонавта, с улыбкой"
                    : "Например: весёлая бабушка в зелёном вязаном свитере и очках"
                }
                onChange={(e) => setDesc(e.target.value)}
              />
              <span className="cc-h">Кадр</span>
              <div className="cc-seg" role="radiogroup" aria-label="Кадр">
                {(opts?.framings ?? []).map((f) => (
                  <button
                    key={f.id}
                    role="radio"
                    aria-checked={framing === f.id}
                    className={framing === f.id ? "on" : ""}
                    onClick={() => setFraming(f.id)}
                  >
                    {f.name}
                  </button>
                ))}
              </div>
              <span className="cc-h">Стиль</span>
              <div
                className="cc-gen-styles"
                role="radiogroup"
                aria-label="Стиль генерации"
              >
                {(opts?.style_groups ?? []).map((g) => (
                  <div key={g} className="cc-gen-group">
                    <span className="cc-xs cc-mu">{g}</span>
                    <div className="cc-gen-gallery">
                      {(opts?.styles ?? [])
                        .filter((s) => s.group === g)
                        .map((s) => (
                          <button
                            key={s.id}
                            role="radio"
                            aria-checked={style === s.id}
                            aria-label={s.name}
                            className={
                              "cc-gen-style" + (style === s.id ? " on" : "")
                            }
                            onClick={() => setStyle(s.id)}
                          >
                            <StyleThumb s={s} size={56} />
                            <span>{s.name}</span>
                          </button>
                        ))}
                    </div>
                  </div>
                ))}
              </div>
              <input
                className="cc-gen-text cc-gen-custom"
                aria-label="Свой стиль"
                maxLength={opts?.custom_style_max ?? 200}
                value={custom}
                placeholder="Свой стиль (необязательно): например, мягкий пастельный свет, винтаж 70-х"
                onChange={(e) => setCustom(e.target.value)}
              />
              {!isPhoto && (
                <>
                  <span className="cc-h">Опора</span>
                  <div className="cc-seg" role="radiogroup" aria-label="Опора">
                    {(opts?.references ?? [])
                      .filter((r) => r.id !== "photo")
                      .map((r) => (
                        <button
                          key={r.id}
                          role="radio"
                          aria-checked={ref === r.id}
                          className={ref === r.id ? "on" : ""}
                          onClick={() => setRef(r.id)}
                        >
                          {r.name}
                        </button>
                      ))}
                  </div>
                  {ref === "character" && dirty && (
                    <span className="cc-xs cc-mu">
                      Опора — сохранённая версия персонажа: сохраните правки,
                      чтобы учесть их.
                    </span>
                  )}
                </>
              )}
              <div className="cc-row cc-g4">
                <label className="cc-field">
                  <span className="cc-mu">Вариантов</span>
                  <select
                    aria-label="Число вариантов"
                    value={count}
                    onChange={(e) => setCount(Number(e.target.value))}
                  >
                    {Array.from(
                      { length: opts?.max_count ?? 8 },
                      (_, i) => i + 1,
                    ).map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="cc-field">
                  <span className="cc-mu">Seed</span>
                  <input
                    className="cc-gen-seed"
                    aria-label="Seed"
                    inputMode="numeric"
                    placeholder="случайно"
                    value={seed}
                    onChange={(e) =>
                      setSeed(e.target.value.replace(/\D/g, "").slice(0, 10))
                    }
                  />
                </label>
              </div>
              <div className="cc-row cc-g4">
                <button
                  className="cc-btn pr"
                  disabled={
                    running || starting || !av?.available || (isPhoto && !photo)
                  }
                  onClick={() => void start()}
                >
                  <I n="spark" s={14} /> Сгенерировать
                </button>
                {running && job && (
                  <button
                    className="cc-btn gh s"
                    onClick={() => void charApi.genCancel(job.id).then(setJob)}
                  >
                    Остановить
                  </button>
                )}
              </div>
              {job && running && (
                <div
                  className="cc-gen-prog"
                  role="progressbar"
                  aria-valuenow={Math.round(job.progress * 100)}
                >
                  <div className="cc-gen-bar">
                    <i
                      style={{ width: `${Math.round(job.progress * 100)}%` }}
                    />
                  </div>
                  <span className="cc-xs cc-mu">
                    {job.stage ?? "Генерация"} · {job.variants.length} из{" "}
                    {job.count}
                    {job.eta_s != null ? ` · осталось ${eta(job.eta_s)}` : ""}
                  </span>
                </div>
              )}
              {job?.status === "cancelled" && (
                <span className="cc-xs cc-mu">
                  Остановлено. Готовые варианты сохранены.
                </span>
              )}
              {job?.error && <div className="cc-gen-err">{job.error}</div>}
              {err && <div className="cc-gen-err">{err}</div>}
              {job && job.notices.length > 0 && (
                <ul className="cc-gen-notes">
                  {job.notices.map((n) => (
                    <li key={n} className="cc-xs cc-mu">
                      {n}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="cc-sec">
              <span className="cc-h">Варианты</span>
              {!variants.length && (
                <span className="cc-xs cc-mu">
                  Здесь появятся сгенерированные картинки.
                </span>
              )}
              <div className="cc-gen-grid">
                {variants.map((v) => (
                  <VariantCard
                    key={v.id}
                    v={v}
                    selected={portraits?.selected === v.id}
                    onSelect={() =>
                      void act(() => charApi.selectPortrait(ch.id!, v.id))
                    }
                    onUnselect={() =>
                      void act(() => charApi.selectPortrait(ch.id!, null))
                    }
                    onDelete={() =>
                      void act(() => charApi.deletePortrait(ch.id!, v.id))
                    }
                  />
                ))}
              </div>
              <span className="cc-xs cc-mu">
                «Портрет» — картинка персонажа для «Живых сцен»: по ней рисуются
                кадры вместо плоского рисунка.
              </span>
            </div>
          </>
        )}
      </div>
    </aside>
  );
}

function VariantCard({
  v,
  selected,
  onSelect,
  onUnselect,
  onDelete,
}: {
  v: PortraitVariant;
  selected: boolean;
  onSelect: () => void;
  onUnselect: () => void;
  onDelete: () => void;
}) {
  return (
    <figure className={"cc-gen-card" + (selected ? " on" : "")}>
      <img
        src={charApi.imageUrl(v.url)}
        alt={`Вариант: ${v.style_name}${v.custom_style ? ` + ${v.custom_style}` : ""}, seed ${v.seed}`}
        title={v.prompt}
      />
      {selected && <span className="cc-badge cc-gen-badge">Портрет</span>}
      <figcaption className="cc-row cc-g4">
        {selected ? (
          <button className="cc-btn s" onClick={onUnselect}>
            Снять
          </button>
        ) : (
          <button className="cc-btn s" onClick={onSelect}>
            Сделать портретом
          </button>
        )}
        <div className="cc-f1" />
        <button
          className="cc-btn gh sq s"
          title="Удалить вариант"
          aria-label="Удалить вариант"
          onClick={onDelete}
        >
          <I n="trash" s={14} />
        </button>
      </figcaption>
    </figure>
  );
}

/* ---------------- портрет на сцене редактора ---------------- */
export type StageView = "flat" | "portrait" | "both";

export function StageViewSwitch({
  view,
  onView,
}: {
  view: StageView;
  onView: (v: StageView) => void;
}) {
  const items: [StageView, string][] = [
    ["flat", "Плоский"],
    ["both", "Рядом"],
    ["portrait", "Портрет"],
  ];
  return (
    <div className="cc-seg" role="tablist" aria-label="Вид на сцене">
      {items.map(([id, name]) => (
        <button
          key={id}
          role="tab"
          aria-selected={view === id}
          className={view === id ? "on" : ""}
          onClick={() => onView(id)}
        >
          {name}
        </button>
      ))}
    </div>
  );
}

export function PortraitPane({ v }: { v: PortraitVariant }) {
  return (
    <div className="cc-portrait cc-checker">
      <img src={charApi.imageUrl(v.url)} alt="Портрет персонажа" />
      <span className="cc-chip cc-portrait-chip">Портрет · {v.style_name}</span>
    </div>
  );
}

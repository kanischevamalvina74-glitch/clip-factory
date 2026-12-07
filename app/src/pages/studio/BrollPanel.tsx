import { useEffect, useState } from "react";
import {
  editorApi,
  type BrollClip,
  type BrollStatus,
  type StockItem,
  type StockProvider,
  type StudioProject,
} from "../../editorApi";
import { I, Seg } from "./shared";

const STOP = new Set(
  "и в на с по к из за о об от до не а но что как это ты вы мы я он она они твой ваш свой у для или ли же бы так все всё его её их почему зачем когда где кто есть быть".split(
    " ",
  ),
);

/** Запрос к стоку из текста сцены — как scene_query на сервере. */
export function sceneQuery(text: string): string {
  const out: string[] = [];
  for (const w of text.match(/[A-Za-zА-Яа-яЁё-]{3,}/g) ?? []) {
    const lw = w.toLowerCase().replace(/^-+|-+$/g, "");
    if (lw && !STOP.has(lw) && !out.includes(lw)) out.push(lw);
  }
  return out.slice(0, 6).join(" ");
}

/** Стоковые видеовставки фоном сцены: Pexels и Pixabay, бесплатно и для коммерческих роликов. */
export function BrollPanel({
  id,
  scene,
  sceneText,
  scenes,
  clips,
  beforeChange,
  onServer,
  onClips,
}: {
  id: string;
  scene: number;
  sceneText: string;
  scenes: number;
  clips: BrollClip[];
  beforeChange: () => Promise<void>;
  onServer: (p: StudioProject) => void;
  onClips: (c: BrollClip[]) => void;
}) {
  const [status, setStatus] = useState<BrollStatus | null>(null);
  const [provider, setProvider] = useState<StockProvider>("pexels");
  const [key, setKey] = useState("");
  const [q, setQ] = useState(() => sceneQuery(sceneText));
  const [items, setItems] = useState<StockItem[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    editorApi
      .brollStatus()
      .then(setStatus)
      .catch((e: Error) => setErr(e.message));
  }, []);
  useEffect(() => {
    setQ(sceneQuery(sceneText));
    setItems(null);
  }, [scene, sceneText]);

  const prov = status?.providers.find((p) => p.id === provider);
  const clip = clips.find((c) => c.scene === scene);
  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label);
    setErr(null);
    setNote(null);
    try {
      await fn();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  const saveKey = () =>
    run("key", async () => {
      setStatus(await editorApi.brollKey(provider, key.trim()));
      setKey("");
    });
  const search = () =>
    run("search", async () => {
      setItems((await editorApi.brollSearch(q, provider)).items);
    });
  const pick = (item: StockItem) =>
    run(`pick-${item.id}`, async () => {
      await beforeChange();
      onServer(await editorApi.brollAdd(id, scene, item));
    });
  const remove = () =>
    run("remove", async () => {
      await beforeChange();
      onServer(await editorApi.brollRemove(id, scene));
    });
  const auto = () =>
    run("auto", async () => {
      await beforeChange();
      const r = await editorApi.brollAuto(id, provider);
      onServer(r.project);
      setNote(
        r.added.length
          ? `Подобрано для сцен: ${r.added.map((x) => x.scene + 1).join(", ")}` +
              (r.missed.length
                ? `. Не нашлось: ${r.missed.map((x) => x.scene + 1).join(", ")}`
                : "")
          : r.missed.length
            ? `Ничего не нашлось для сцен: ${r.missed.map((x) => x.scene + 1).join(", ")}`
            : "У всех сцен уже есть вставки",
      );
    });
  const patchClip = (patch: Partial<BrollClip>) =>
    onClips(clips.map((c) => (c.scene === scene ? { ...c, ...patch } : c)));

  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Видеовставки</span>
        <span className="st-xs st-mu">
          Сцена {scene + 1} из {scenes}
        </span>
      </div>
      <Seg
        value={provider}
        options={[
          ["pexels", "Pexels"],
          ["pixabay", "Pixabay"],
        ]}
        onChange={(v) => {
          setProvider(v);
          setItems(null);
        }}
      />
      {err && <div className="st-banner">{err}</div>}
      {note && <span className="st-sm">{note}</span>}
      {status && prov && !prov.key_set ? (
        <div className="st-col st-g8">
          <span className="st-sm">
            Нужен бесплатный ключ {prov.name}: зарегистрируйтесь на{" "}
            {prov.key_page} и вставьте его сюда. Ключ хранится только на этом
            компьютере.
          </span>
          <div className="st-row st-g8">
            <input
              className="st-input"
              aria-label={`Ключ ${prov.name}`}
              value={key}
              placeholder="Ключ API"
              onChange={(e) => setKey(e.target.value)}
            />
            <button
              className="st-btn s"
              disabled={!key.trim() || !!busy}
              onClick={() => void saveKey()}
            >
              Сохранить
            </button>
          </div>
        </div>
      ) : (
        <>
          {clip ? (
            <div className="st-col st-g8">
              <span className="st-sm">
                Вставка: {clip.provider === "pexels" ? "Pexels" : "Pixabay"}
                {clip.author ? ` · ${clip.author}` : ""} ·{" "}
                {Math.round(clip.duration)} с
              </span>
              <div className="st-prop">
                <span>Затемнение</span>
                <input
                  type="range"
                  aria-label="Затемнение"
                  min={0}
                  max={0.85}
                  step={0.05}
                  value={clip.dim}
                  onChange={(e) => patchClip({ dim: Number(e.target.value) })}
                />
                <span className="st-num">{Math.round(clip.dim * 100)}%</span>
              </div>
              <div className="st-prop">
                <span>С секунды</span>
                <input
                  type="range"
                  aria-label="С секунды"
                  min={0}
                  max={Math.max(0, Math.floor(clip.duration - 1))}
                  step={0.5}
                  value={clip.start_s}
                  onChange={(e) =>
                    patchClip({ start_s: Number(e.target.value) })
                  }
                />
                <span className="st-num">{clip.start_s.toFixed(1)}</span>
              </div>
              <button
                className="st-btn s gh"
                disabled={!!busy}
                onClick={() => void remove()}
              >
                <I n="trash" size={14} />
                Убрать вставку
              </button>
            </div>
          ) : (
            <span className="st-sm st-mu">У этой сцены обычный фон.</span>
          )}
          <div className="st-row st-g8">
            <input
              className="st-input"
              aria-label="Что искать"
              value={q}
              placeholder="Что на видео: кофе, город, океан…"
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && q.trim() && void search()}
            />
            <button
              className="st-btn s"
              disabled={!q.trim() || !!busy}
              onClick={() => void search()}
            >
              {busy === "search" ? "Ищу…" : "Найти"}
            </button>
          </div>
          {items && items.length === 0 && (
            <span className="st-sm st-mu">
              Ничего не нашлось — попробуйте другие слова.
            </span>
          )}
          {items && items.length > 0 && (
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(3, 1fr)",
                gap: 6,
              }}
            >
              {items.map((it) => (
                <button
                  key={it.id}
                  className="st-btn gh"
                  style={{
                    padding: 0,
                    height: "auto",
                    position: "relative",
                    overflow: "hidden",
                  }}
                  title={`${it.author || "Автор не указан"} · ${Math.round(it.duration)} с`}
                  aria-label={`Вставить ролик ${it.id}`}
                  disabled={!!busy}
                  onClick={() => void pick(it)}
                >
                  <img
                    src={it.thumb ? editorApi.brollThumb(it.thumb) : undefined}
                    alt=""
                    style={{
                      width: "100%",
                      aspectRatio: "9 / 16",
                      objectFit: "cover",
                      display: "block",
                    }}
                  />
                  <span
                    className="st-xs"
                    style={{ position: "absolute", right: 4, bottom: 2 }}
                  >
                    {busy === `pick-${it.id}`
                      ? "…"
                      : `${Math.round(it.duration)} с`}
                  </span>
                </button>
              ))}
            </div>
          )}
          <button
            className="st-btn s"
            disabled={!!busy}
            onClick={() => void auto()}
          >
            {busy === "auto" ? "Подбираю…" : "Подобрать для всех сцен"}
          </button>
          <span className="st-xs st-mu">
            Ролики Pexels и Pixabay бесплатны и разрешены в коммерческих
            роликах, указывать автора не обязательно.
          </span>
        </>
      )}
    </div>
  );
}

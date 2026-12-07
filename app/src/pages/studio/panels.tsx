import { useEffect, useRef, useState } from "react";
import { api } from "../../api";
import type { Character, CharacterUse, MusicTrack, Settings, VoicesInfo } from "../../types";
import {
  editorApi,
  fmtTime,
  loadFavorites,
  saveFavorites,
  type CaptionStyle,
  type EditorMeta,
  type FormatId,
  type ProjectEdit,
  type Sticker,
  type StudioProject,
  type StudioSettings,
  type Timeline,
  type WebTrack,
} from "../../editorApi";
import { voiceLang } from "../../lib/langs";
import { I, Toggle, Seg, FORMAT_PV } from "./shared";

// ======================================================================
// Левые панели
export function FormatPanel({
  meta,
  value,
  onChange,
  settings,
  aiReply,
  aiBusy,
  onDirector,
}: {
  meta: EditorMeta;
  value: FormatId | null;
  onChange: (f: FormatId | null) => void;
  settings: Settings | null;
  aiReply: string | null;
  aiBusy: string | null;
  onDirector: (action: string, extra?: string) => void;
}) {
  const [ask, setAsk] = useState("");
  const local = settings?.llm.provider === "ollama";
  const llmLabel = !settings
    ? "—"
    : local
      ? "Ollama · локально"
      : settings.llm.provider === "groq"
        ? "Groq · облако"
        : settings.llm.provider === "nvidia"
          ? "NVIDIA · облако"
          : "API";
  const [more, setMore] = useState(false);
  const main = ["hook", "numbers", "minus10"];
  const quick = meta.director.filter((d) => (more ? d.id !== "variant" : main.includes(d.id)));
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Формат ролика</span>
        <span className="st-xs st-mu">меняет раскладку всех сцен</span>
      </div>
      <div className="st-col st-g8" role="radiogroup" aria-label="Формат ролика">
        {meta.formats.map((f) => (
          <button
            key={f.id}
            role="radio"
            aria-checked={value === f.id}
            className={"st-fm" + (value === f.id ? " on" : "")}
            onClick={() => onChange(value === f.id ? null : f.id)}
          >
            <div className="st-fm-pv">{FORMAT_PV[f.id]}</div>
            <div className="st-col st-f1">
              <span className="st-m">{f.name}</span>
              <span className="st-xs st-mu">{f.short}</span>
            </div>
            {value === f.id && <I n="check" style={{ color: "var(--st-ac)" }} />}
          </button>
        ))}
      </div>
      <div className="st-card st-col st-g8">
        <div className="st-row st-g8">
          <I n="spark" style={{ color: "var(--st-ac)" }} />
          <span className="st-m st-f1">ИИ-режиссёр</span>
          <span className="st-xs st-mu st-row st-g4">
            <span className="st-dot" style={{ background: settings ? "#5BD08A" : "#6E7077" }} />
            {llmLabel}
          </span>
        </div>
        <span className="st-xs st-mu">
          {aiBusy && !aiBusy.startsWith("tpl:")
            ? "Переписываю сценарий…"
            : aiReply ?? "Быстрые правки сценария: сцены идут как Хук → Проблема → Демонстрация → Поворот → Призыв."}
        </span>
        <div className="st-row st-g8 st-wrap">
          {quick.map((d) => (
            <button key={d.id} className="st-chip" disabled={!!aiBusy} onClick={() => onDirector(d.id)}>
              {aiBusy === d.id ? "…" : d.label}
            </button>
          ))}
          <button className="st-chip" onClick={() => setMore((m) => !m)} aria-expanded={more}>
            {more ? "Меньше" : "Ещё…"}
          </button>
        </div>
        <form
          className="st-row st-g8"
          onSubmit={(e) => {
            e.preventDefault();
            if (ask.trim()) {
              onDirector("custom", ask.trim());
              setAsk("");
            }
          }}
        >
          <input
            className="st-input st-f1"
            placeholder="Своя просьба: «добавь шутку в конец»"
            value={ask}
            maxLength={800}
            onChange={(e) => setAsk(e.target.value)}
          />
          <button className="st-btn s" disabled={!ask.trim() || !!aiBusy}>
            Применить
          </button>
        </form>
      </div>
    </div>
  );
}

export function TemplatesPanel({
  meta,
  current,
  busy,
  onApply,
}: {
  meta: EditorMeta;
  current: string | null;
  busy: string | null;
  onApply: (tid: string, rewrite: boolean) => void;
}) {
  const [cat, setCat] = useState<string>("all");
  const [rewrite, setRewrite] = useState(false);
  const list = meta.templates.filter((g) => cat === "all" || g.category === cat);
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Шаблоны</span>
        <span className="st-xs st-mu">{meta.templates.length} основ ролика</span>
      </div>
      <div className="st-row st-g4 st-wrap">
        <button className={"st-chip" + (cat === "all" ? " on" : "")} onClick={() => setCat("all")}>
          Все
        </button>
        {Object.entries(meta.categories).map(([k, v]) => (
          <button key={k} className={"st-chip" + (cat === k ? " on" : "")} onClick={() => setCat(k)}>
            {v}
          </button>
        ))}
      </div>
      <label className="st-row st-g8 st-sm">
        <input type="checkbox" checked={rewrite} onChange={(e) => setRewrite(e.target.checked)} />
        Переписать тексты под шаблон (ИИ-режиссёр)
      </label>
      <div className="st-tgrid">
        {list.map((g) => (
          <button
            key={g.id}
            className={"st-tcard" + (current === g.id ? " on" : "")}
            disabled={!!busy}
            onClick={() => onApply(g.id, rewrite)}
            title={`Применить «${g.name}»`}
          >
            <div className="st-tthumb">
              <img src={editorApi.templatePreviewUrl(g.id)} alt="" loading="lazy" />
              {g.new && <span className="st-new">NEW</span>}
              {busy === "tpl:" + g.id && <span className="st-tbusy">Применяю…</span>}
            </div>
            <span className="st-m st-sm st-ellip">{g.name}</span>
            <span className="st-xs st-mu st-ellip">{g.short}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function TextPanel({ caps, onCaps }: { caps: CaptionStyle; onCaps: (p: Partial<CaptionStyle>) => void }) {
  return (
    <div className="st-col st-g12">
      <span className="st-b">Текст субтитров</span>
      <div className="st-prop">
        <span>Шрифт</span>
        <select className="st-input" value={caps.font} onChange={(e) => onCaps({ font: e.target.value as CaptionStyle["font"] })}>
          <option value="montserrat">Montserrat Bold</option>
          <option value="montserrat_black">Montserrat Black</option>
          <option value="system">Системный</option>
        </select>
      </div>
      <div className="st-prop">
        <span>Размер</span>
        <input
          type="range"
          min={0.6}
          max={1.6}
          step={0.05}
          value={caps.size}
          onChange={(e) => onCaps({ size: Number(e.target.value) })}
        />
        <span className="st-num">{Math.round(caps.size * 100)}%</span>
      </div>
      <div className="st-prop">
        <span>Цвет</span>
        <input type="color" value={caps.color} onChange={(e) => onCaps({ color: e.target.value.toUpperCase() })} />
        <span className="st-num">{caps.color}</span>
      </div>
      <div className="st-prop">
        <span>Подсветка</span>
        <input type="color" value={caps.highlight} onChange={(e) => onCaps({ highlight: e.target.value.toUpperCase() })} />
        <span className="st-num">{caps.highlight}</span>
      </div>
      <div className="st-prop">
        <span>Обводка</span>
        <input type="range" min={0} max={16} step={1} value={caps.outline} onChange={(e) => onCaps({ outline: Number(e.target.value) })} />
        <span className="st-num">{caps.outline}</span>
      </div>
      <label className="st-row st-g8">
        <span className="st-sm st-f1">Тень</span>
        <Toggle label="Тень" on={caps.shadow} onChange={(v) => onCaps({ shadow: v })} />
      </label>
      <div className="st-row st-g8">
        <span className="st-sm st-f1">Появление</span>
        <Seg
          width={200}
          value={caps.animation}
          options={[
            ["pop", "Поп"],
            ["bounce", "Прыжок"],
            ["fade", "Плавно"],
            ["none", "Нет"],
          ]}
          onChange={(v) => onCaps({ animation: v })}
        />
      </div>
      <span className="st-xs st-mu">Сами слова правятся на дорожке «Субтитры»: двойной щелчок — текст, края — время.</span>
    </div>
  );
}

export function MusicPanel({
  id,
  project,
  settings,
  timeline,
  onProject,
  onError,
}: {
  id: string;
  project: StudioProject;
  settings: StudioSettings | null;
  timeline: Timeline | null;
  onProject: (p: StudioProject) => Promise<void>;
  onError: (e: string) => void;
}) {
  const [tab, setTab] = useState<"lib" | "web" | "fav">("lib");
  const [lib, setLib] = useState<MusicTrack[] | null>(null);
  const [q, setQ] = useState("");
  const [src, setSrc] = useState<"openverse" | "jamendo">("openverse");
  const [res, setRes] = useState<WebTrack[] | null>(null);
  const [query, setQuery] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [fav, setFav] = useState<WebTrack[]>(loadFavorites);
  const [playingUrl, setPlayingUrl] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const audio = project.audio ?? {};

  useEffect(() => {
    api
      .music()
      .then(setLib)
      .catch((e: Error) => onError(e.message));
  }, [onError]);

  useEffect(() => () => audioRef.current?.pause(), []);

  const listen = (url: string) => {
    if (playingUrl === url) {
      audioRef.current?.pause();
      setPlayingUrl(null);
      return;
    }
    audioRef.current?.pause();
    const a = new Audio(url);
    a.volume = 0.7;
    void a.play().catch(() => undefined);
    a.onended = () => setPlayingUrl(null);
    audioRef.current = a;
    setPlayingUrl(url);
  };

  const search = async () => {
    if (!q.trim()) return;
    setBusy("search");
    try {
      const r = await editorApi.webSearch(q.trim(), src);
      setRes(r.results);
      setQuery(r.query);
    } catch (e) {
      onError((e as Error).message);
      setRes([]);
    } finally {
      setBusy(null);
    }
  };

  const applyWebTrack = async (t: WebTrack) => {
    setBusy(t.id);
    try {
      await onProject(await editorApi.webImport(id, t));
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const applyLibTrack = async (t: MusicTrack) => {
    setBusy(t.id);
    try {
      if (!t.installed) {
        await api.downloadTrack(t.id);
        for (let i = 0; i < 120; i++) {
          const l = await api.music();
          setLib(l);
          const x = l.find((m) => m.id === t.id);
          if (x?.installed) break;
          if (x?.download.status === "error") throw new Error(x.download.error || "Трек не скачался");
          await new Promise((r) => setTimeout(r, 1000));
        }
      }
      await onProject(await editorApi.saveAudio(id, { ...audio, music_source: "library", music_id: t.id }));
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const toggleFav = (t: WebTrack) => {
    const has = fav.some((f) => f.id === t.id);
    const next = has ? fav.filter((f) => f.id !== t.id) : [t, ...fav];
    setFav(next);
    saveFavorites(next);
  };

  const webRow = (t: WebTrack) => (
    <div key={t.id} className="st-mrow">
      <button className="st-btn sq gh s" aria-label="Послушать" onClick={() => listen(t.audio_url)}>
        <I n={playingUrl === t.audio_url ? "pause" : "play"} size={14} />
      </button>
      <div className="st-col st-f1">
        <span className="st-sm st-m st-ellip" title={t.title}>
          {t.title}
        </span>
        <span className="st-xs st-mu st-ellip">
          {t.creator || "Автор не указан"} · {Math.round(t.duration_s)} с
        </span>
        <span className="st-xs st-row st-g4">
          <a className={"st-lic" + (t.personal_only ? " nc" : "")} href={t.license_url || undefined} target="_blank" rel="noreferrer">
            {t.license_name}
          </a>
          {t.personal_only && <span className="st-xs" style={{ color: "#D6A03A" }}>только личное</span>}
          {t.page && (
            <a className="st-xs st-mu" href={t.page} target="_blank" rel="noreferrer">
              источник
            </a>
          )}
        </span>
      </div>
      <button
        className={"st-btn sq gh s" + (fav.some((f) => f.id === t.id) ? " fav" : "")}
        aria-label="В избранное"
        onClick={() => toggleFav(t)}
      >
        <I n="star" size={14} />
      </button>
      <button className="st-btn s" disabled={!!busy} onClick={() => void applyWebTrack(t)}>
        {busy === t.id ? "…" : "В ролик"}
      </button>
    </div>
  );

  const cur = timeline?.music;
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Музыка</span>
        <button className="st-btn s" onClick={() => fileRef.current?.click()}>
          <I n="upload" size={14} />
          Свой файл
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".mp3,.wav,.ogg,.m4a,.aac,.flac,audio/*"
          hidden
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            setBusy("upload");
            try {
              await onProject((await api.uploadMusic(id, f)) as unknown as StudioProject);
            } catch (er) {
              onError((er as Error).message);
            } finally {
              setBusy(null);
            }
          }}
        />
      </div>
      {cur ? (
        <div className="st-card st-col st-g4">
          <div className="st-row st-g8">
            <I n="music" style={{ color: "#8FB3E8" }} />
            <span className="st-sm st-m st-f1 st-ellip">{cur.name}</span>
            <button
              className="st-btn sq gh s"
              aria-label="Убрать музыку"
              onClick={async () => {
                try {
                  await onProject((await api.removeMusic(id)) as unknown as StudioProject);
                } catch (e) {
                  onError((e as Error).message);
                }
              }}
            >
              <I n="close" size={14} />
            </button>
          </div>
          <span className="st-xs st-mu">
            {cur.license ? `Лицензия: ${cur.license}` : "Свой файл — права на музыку за вами"}
            {cur.bpm ? ` · ${Math.round(cur.bpm)} BPM` : ""}
          </span>
          {cur.attribution && <span className="st-xs st-mu st-attr">{cur.attribution}</span>}
          <div className="st-prop">
            <span>Громкость</span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.02}
              value={audio.music_volume ?? 0.18}
              onChange={async (e) => {
                try {
                  await onProject(await editorApi.saveAudio(id, { ...audio, music_volume: Number(e.target.value) }));
                } catch (er) {
                  onError((er as Error).message);
                }
              }}
            />
            <span className="st-num">{Math.round((audio.music_volume ?? 0.18) * 100)}%</span>
          </div>
        </div>
      ) : (
        <span className="st-xs st-mu">Музыки пока нет — выберите трек ниже или загрузите свой файл.</span>
      )}
      <Seg
        value={tab}
        options={[
          ["lib", "Библиотека"],
          ["web", "Из интернета"],
          ["fav", `Избранное${fav.length ? ` · ${fav.length}` : ""}`],
        ]}
        onChange={setTab}
      />
      {tab === "lib" && (
        <div className="st-col st-g4">
          {!lib && <span className="st-xs st-mu">Загрузка…</span>}
          {lib?.map((t) => (
            <div key={t.id} className="st-mrow">
              <button className="st-btn sq gh s" aria-label="Послушать" onClick={() => listen(api.trackPreviewUrl(t.id))}>
                <I n={playingUrl === api.trackPreviewUrl(t.id) ? "pause" : "play"} size={14} />
              </button>
              <div className="st-col st-f1">
                <span className="st-sm st-m st-ellip">{t.title}</span>
                <span className="st-xs st-mu st-ellip">
                  {t.author} · {t.mood} · <span className="st-lic">{t.license}</span>
                </span>
              </div>
              <button
                className={"st-btn s" + (audio.music_source === "library" && audio.music_id === t.id ? " on" : "")}
                disabled={!!busy}
                onClick={() => void applyLibTrack(t)}
              >
                {busy === t.id ? (t.installed ? "…" : "Скачиваю…") : audio.music_source === "library" && audio.music_id === t.id ? "В ролике" : "В ролик"}
              </button>
            </div>
          ))}
        </div>
      )}
      {tab === "web" && (
        <div className="st-col st-g8">
          <form
            className="st-row st-g8"
            onSubmit={(e) => {
              e.preventDefault();
              void search();
            }}
          >
            <div className="st-input st-row st-g8 st-f1">
              <I n="search" size={14} className="st-mu" />
              <input
                className="st-bare"
                placeholder="Настроение или жанр: «спокойное пианино»"
                value={q}
                maxLength={100}
                onChange={(e) => setQ(e.target.value)}
              />
            </div>
            <button className="st-btn s" disabled={busy === "search" || !q.trim()}>
              {busy === "search" ? "…" : "Найти"}
            </button>
          </form>
          <Seg
            value={src}
            options={[
              ["openverse", "Openverse"],
              ["jamendo", "Jamendo"],
            ]}
            onChange={setSrc}
          />
          {src === "jamendo" && !settings?.music_web?.jamendo_client_id && (
            <span className="st-xs" style={{ color: "#D6A03A" }}>
              Для Jamendo нужен бесплатный client_id (developer.jamendo.com) — поле в «Настройках».
            </span>
          )}
          <span className="st-xs st-mu">
            Только треки под свободными лицензиями (CC0, CC BY, CC BY-SA). Атрибуция попадёт в описание при экспорте.
            {query && query !== q.trim() ? ` Ищу по тегам: «${query}».` : ""}
          </span>
          {res && res.length === 0 && <span className="st-xs st-mu">Ничего не нашлось — попробуйте другое настроение.</span>}
          <div className="st-col st-g4">{res?.map(webRow)}</div>
        </div>
      )}
      {tab === "fav" && (
        <div className="st-col st-g4">
          {!fav.length && <span className="st-xs st-mu">Звёздочка у трека «Из интернета» добавит его сюда.</span>}
          {fav.map(webRow)}
        </div>
      )}
    </div>
  );
}

export function CharacterPanel({
  project,
  edit,
  chars,
  onEdit,
  onUse,
  onCharacter,
  onScript,
}: {
  project: StudioProject;
  edit: ProjectEdit;
  chars: Character[];
  onEdit: (p: Partial<ProjectEdit>) => void;
  onUse: (p: Partial<CharacterUse>) => void;
  onCharacter: () => void;
  onScript: () => void;
}) {
  const [voices, setVoices] = useState<VoicesInfo | null>(null);
  useEffect(() => {
    api
      .voices()
      .then(setVoices)
      .catch(() => undefined);
  }, []);
  const main = chars.find((c) => c.id === project.character?.character_id);
  const two = edit.format === "split" || edit.format === "dialog";
  const partnerId = project.character?.partner_id ?? edit.character2_id ?? "";
  const first = project.character?.first_speaker ?? "main";
  return (
    <div className="st-col st-g12">
      <span className="st-b">Персонаж</span>
      <div className="st-card st-col st-g4">
        <span className="st-xs st-mu">Главный персонаж</span>
        <span className="st-m">{main ? main.name : "Встроенный ведущий"}</span>
        <div className="st-row st-g8">
          <button className="st-btn s" onClick={onScript}>
            Выбрать в «Сценарии»
          </button>
          <button className="st-btn s gh" onClick={onCharacter}>
            Редактор персонажа
            <I n="ext" size={12} />
          </button>
        </div>
      </div>
      <div className="st-card st-col st-g8" style={two ? undefined : { opacity: 0.6 }}>
        <span className="st-xs st-mu">Второй персонаж — для «Сплит-экрана» и «Диалога»</span>
        <select
          className="st-input"
          value={partnerId}
          onChange={(e) => {
            // единый источник правды — персонаж проекта (partner_id); старое поле монтажа очищаем
            onUse({ partner_id: e.target.value || null });
            if (edit.character2_id) onEdit({ character2_id: null });
          }}
        >
          <option value="">Встроенный (Куб)</option>
          {chars.filter((c) => !!c.id).map((c) => (
            <option key={c.id} value={c.id ?? ""}>
              {c.name}
            </option>
          ))}
        </select>
        {edit.format === "dialog" && (
          <>
            <span className="st-xs st-mu">Кто начинает диалог</span>
            <select
              className="st-input"
              value={first}
              onChange={(e) => onUse({ first_speaker: e.target.value as "main" | "partner" })}
            >
              <option value="main">Главный персонаж</option>
              <option value="partner">Второй персонаж</option>
            </select>
          </>
        )}
        <span className="st-xs st-mu">Второй голос — реплики второго персонажа в «Диалоге»</span>
        <select className="st-input" value={edit.voice2_id ?? ""} onChange={(e) => onEdit({ voice2_id: e.target.value || null })}>
          <option value="">Тот же голос</option>
          {voices?.catalog
            .filter((v) => v.installed && voiceLang(v) === (edit.lang || "ru"))
            .map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
                {v.personal_only ? " (только личное)" : ""}
              </option>
            ))}
        </select>
        {voices && !voices.catalog.some((v) => v.installed) && (
          <span className="st-xs st-mu">Скачайте голоса в разделе «Голоса».</span>
        )}
      </div>
    </div>
  );
}

export function StickersPanel({
  meta,
  stickers,
  onAdd,
  onAuto,
  onSelect,
}: {
  meta: EditorMeta;
  stickers: Sticker[];
  onAdd: (p: { text: string; color: string; fg: string }) => void;
  onAuto: () => void;
  onSelect: (id: string) => void;
}) {
  const [text, setText] = useState("");
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Стикеры</span>
        <button className="st-btn s" onClick={onAuto}>
          <I n="spark" size={14} />
          Авто по сценарию
        </button>
      </div>
      <span className="st-xs st-mu">Щелчок добавляет стикер под плейхед. Время и место — на дорожке и справа.</span>
      <div className="st-sgrid">
        {meta.stickers.map((p) => (
          <button key={p.text} className="st-sbtn" onClick={() => onAdd(p)}>
            <span className="st-stk" style={{ background: p.color, color: p.fg }}>
              {p.text}
            </span>
          </button>
        ))}
      </div>
      <form
        className="st-row st-g8"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) {
            onAdd({ text: text.trim().toUpperCase().slice(0, 24), color: "#FFD43B", fg: "#111111" });
            setText("");
          }
        }}
      >
        <input className="st-input st-f1" placeholder="Свой текст стикера" value={text} maxLength={24} onChange={(e) => setText(e.target.value)} />
        <button className="st-btn s" disabled={!text.trim()}>
          Добавить
        </button>
      </form>
      {stickers.length > 0 && (
        <div className="st-col st-g4">
          <span className="st-h">В ролике</span>
          {stickers.map((s) => (
            <button key={s.id} className="st-mrow st-click" onClick={() => onSelect(s.id)}>
              <span className="st-stk" style={{ background: s.color, color: s.fg }}>
                {s.text}
              </span>
              <span className="st-xs st-mu st-f1" style={{ textAlign: "right" }}>
                {fmtTime(s.start)} – {fmtTime(s.end)}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

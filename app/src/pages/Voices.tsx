import { Fragment, useEffect, useState } from "react";
import { api } from "../api";
import { langName, voiceLang } from "../lib/langs";
import { formatMb, playUrl, speedLabel, SPEED_MAX, SPEED_MIN, useVoices } from "../audio";
import type { CatalogVoice, Settings, TTSSettings } from "../types";
import { Field } from "../ui";
import { Icon } from "../icons";
import { ModuleInstallCard, moduleNeedsAttention, modulesFor, useModuleInstaller } from "../moduleInstall";

export default function VoicesPage({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const { info, err, reload } = useVoices();
  const [tts, setTts] = useState<TTSSettings | null>(settings?.tts ?? null);
  const [msg, setMsg] = useState<string | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const [fGender, setFGender] = useState<"all" | "f" | "m">("all");
  const [fEngine, setFEngine] = useState<"all" | "piper" | "silero">("all");
  const [fLic, setFLic] = useState<"all" | "free" | "personal">("all");
  const [fLang, setFLang] = useState("ru");
  // после установки модуля (или перезапуска ядра) голоса Silero появляются без перехода по экранам
  const mods = useModuleInstaller(() => void reload());
  useEffect(() => {
    if (settings && !tts) setTts(settings.tts);
  }, [settings, tts]);
  if (!tts) return <div className="page pad">{err ?? "Нет связи с ядром"}</div>;

  const piper = info?.engines.find((e) => e.id === "piper");
  const silero = info?.engines.find((e) => e.id === "silero");
  const catalog = info?.catalog ?? [];
  // модуль для Silero: показываем, если его нет (или он ставится / ждёт перезапуска)
  const sileroMod = modulesFor(mods.st, "Silero").find(
    (m) => (silero?.torch === false && !m.installed) || moduleNeedsAttention(m, mods.inst),
  );
  const myvoiceMods = modulesFor(mods.st, "Мой голос");
  const voiceMods = [...new Map([...(sileroMod ? [sileroMod] : []), ...myvoiceMods].map((m) => [m.id, m])).values()]
    .filter((m) => moduleNeedsAttention(m, mods.inst));
  // подсказка про torch заменяется карточкой установки; другие (silero-stress) остаются текстом
  // (пока список модулей грузится, команду тоже не показываем — чтобы не мигала)
  const torchCard = silero?.torch === false && (!!sileroMod || (!mods.st && !mods.err));
  const sileroHint = silero?.hint && !torchCard ? silero.hint : null;
  const shown = catalog.filter(
    (v) =>
      (fGender === "all" || (fGender === "f" ? v.gender.includes("жен") : v.gender.includes("муж"))) &&
      (fEngine === "all" || (v.engine ?? "piper") === fEngine) &&
      (fLic === "all" || (fLic === "free" ? !v.personal_only : !!v.personal_only)) &&
      (fLang === "all" || voiceLang(v) === fLang),
  );
  const firstSilero = shown.find((v) => v.engine === "silero")?.id;
  const seg = <T extends string>(val: T, set: (x: T) => void, opts: [T, string][]) => (
    <div className="segmented">
      {opts.map(([k, l]) => (
        <button key={k} className={val === k ? "on" : ""} onClick={() => set(k)}>
          {l}
        </button>
      ))}
    </div>
  );
  const save = (patch: Partial<TTSSettings>) =>
    api
      .saveSettings({ tts: patch })
      .then((s) => {
        setTts(s.tts);
        onSaved(s);
        void reload();
      })
      .catch((e: Error) => setMsg(e.message));
  const run = (p: Promise<unknown>) =>
    p.then(() => reload()).catch((e: Error) => setMsg(e.message));

  return (
    <div className="page pad">
      <h1>Голоса</h1>
      <p className="lead">
        Озвучка работает только локально (Piper и Silero) — текст не уходит в облако. Скачайте голос, прослушайте и
        выберите голос по умолчанию. В каждом ролике голос и скорость можно поменять в редакторе.
      </p>
      {piper && !piper.binary_found && (
        <div className="banner error">Piper не найден: установите piper.exe или пакет piper-tts (pip install piper-tts).</div>
      )}
      {voiceMods.map((m) => (
        <ModuleInstallCard
          key={m.id}
          m={m}
          ctl={mods}
          compact
          text={`Для ${voiceUsers(m.used_by)} нужен модуль «${m.name}».`}
        />
      ))}
      {sileroHint && <div className="notice">Голоса Silero: {sileroHint}</div>}
      <div className="row gap-s wrap">
        {seg(fGender, setFGender, [["all", "Пол: все"], ["f", "Женский"], ["m", "Мужской"]])}
        {seg(fEngine, setFEngine, [["all", "Движок: все"], ["piper", "Piper"], ["silero", "Silero"]])}
        {seg(fLic, setFLic, [["all", "Лицензия: все"], ["free", "Свободная"], ["personal", "Только личное"]])}
        <select aria-label="Язык голоса" value={fLang} onChange={(e) => setFLang(e.target.value)}>
          <option value="all">Язык: все</option>
          {[...new Set(catalog.map(voiceLang))].map((l) => (
            <option key={l} value={l}>
              {langName(l)}
            </option>
          ))}
        </select>
        <span className="muted small">
          {shown.length} из {catalog.length}
        </span>
      </div>
      <div className="voice-grid">
        {shown.map((v) => (
          <Fragment key={v.id}>
          {v.id === firstSilero && sileroMod && (
            <div className="voice-grid-wide">
              <ModuleInstallCard
                m={sileroMod}
                ctl={mods}
                title="Голоса Silero"
                text={`Голосам Silero нужен модуль «${sileroMod.name}» — он ставится один раз, без командной строки`}
              />
            </div>
          )}
          <VoiceCard
            v={v}
            hideNeeds={v.engine === "silero" && !!silero?.hint}
            isDefault={tts.engine === "piper" && tts.default_voice === v.id}
            playing={playing === v.id}
            onDownload={() => run(api.downloadVoice(v.id))}
            onDelete={() => {
              const n = catalog.filter((x) => x.model && x.model === v.model).length;
              const what = v.engine === "silero" && n > 1 ? `модель Silero с ${n} голосами` : `голос «${v.name}»`;
              if (window.confirm(`Удалить ${what} (${formatMb(v.size_bytes)})?`)) run(api.deleteVoice(v.id));
            }}
            onDefault={() => void save({ engine: "piper", default_voice: v.id })}
            onPlay={() => {
              setPlaying(v.id);
              playUrl(api.voicePreviewUrl(v.id, tts.default_speed))
                .catch((e: Error) => setMsg(e.message))
                .finally(() => setPlaying(null));
            }}
          />
          </Fragment>
        ))}
      </div>
      {msg && <div className="form-error">{msg}</div>}

      <div className="narrow stack">
        <h3>По умолчанию</h3>
        <div className="segmented">
          <button className={tts.engine === "none" ? "on" : ""} onClick={() => void save({ engine: "none" })}>
            Без озвучки
          </button>
          <button className={tts.engine === "piper" ? "on" : ""} onClick={() => void save({ engine: "piper" })}>
            Озвучивать
          </button>
        </div>
        <Field label={`Скорость речи: ${speedLabel(tts.default_speed)}`}>
          <input
            type="range"
            min={SPEED_MIN}
            max={SPEED_MAX}
            step={0.05}
            value={tts.default_speed}
            onChange={(e) => setTts({ ...tts, default_speed: Number(e.target.value) })}
            onMouseUp={() => void save({ default_speed: tts.default_speed })}
            onKeyUp={() => void save({ default_speed: tts.default_speed })}
            onTouchEnd={() => void save({ default_speed: tts.default_speed })}
          />
        </Field>
        <Field label={`Громкость музыки по умолчанию: ${Math.round(tts.music_volume * 100)}%`}>
          <input
            type="range"
            min={0}
            max={1}
            step={0.02}
            value={tts.music_volume}
            onChange={(e) => setTts({ ...tts, music_volume: Number(e.target.value) })}
            onMouseUp={() => void save({ music_volume: tts.music_volume })}
            onKeyUp={() => void save({ music_volume: tts.music_volume })}
          />
        </Field>
        <details>
          <summary>Свой голос и путь к Piper</summary>
          <div className="stack">
            <Field label="Путь к piper" hint="piper.exe на Windows, /путь/к/piper на Linux или просто piper, если он в PATH. Без него используется пакет piper-tts">
              <input value={tts.piper_path} onChange={(e) => setTts({ ...tts, piper_path: e.target.value })} />
            </Field>
            <Field
              label="Свой файл голоса (.onnx)"
              hint="Рядом должен лежать .onnx.json. Используется, если голос по умолчанию не выбран из каталога"
            >
              <input value={tts.piper_model} onChange={(e) => setTts({ ...tts, piper_model: e.target.value })} />
            </Field>
            <div className="row gap">
              <button
                className="btn primary"
                onClick={() => void save({ piper_path: tts.piper_path, piper_model: tts.piper_model })}
              >
                Сохранить
              </button>
              {tts.default_voice && (
                <button className="btn ghost" onClick={() => void save({ default_voice: "" })}>
                  Использовать свой файл по умолчанию
                </button>
              )}
            </div>
          </div>
        </details>
      </div>
    </div>
  );
}

/** «голосов Silero и «Мой голос»» из used_by модуля. */
function voiceUsers(usedBy: string[]): string {
  const names = usedBy
    .filter((u) => u.includes("Silero") || u.includes("Мой голос"))
    .map((u) => (u.includes("Silero") ? "голосов Silero" : "«Мой голос»"));
  return names.length ? names.join(" и ") : "голосов";
}

function VoiceCard({
  v,
  isDefault,
  playing,
  onDownload,
  onDelete,
  onDefault,
  onPlay,
  hideNeeds = false,
}: {
  v: CatalogVoice;
  hideNeeds?: boolean;
  isDefault: boolean;
  playing: boolean;
  onDownload: () => void;
  onDelete: () => void;
  onDefault: () => void;
  onPlay: () => void;
}) {
  const d = v.download;
  const downloading = d.status === "downloading";
  return (
    <div className={"voice-card" + (isDefault ? " default" : "")}>
      <div className="voice-avatar">{v.name[0]}</div>
      <div className="stack grow">
        <div className="row between">
          <span className="voice-name">{v.name}</span>
          {isDefault && <span className="pill pill-done inline">По умолчанию</span>}
        </div>
        <div className="row gap-s wrap">
          <span className="pill inline">{v.engine === "silero" ? "Silero" : "Piper"}</span>
          {v.personal_only ? (
            <span className="pill inline" title={v.license}>
              {v.license_kind === "unknown" ? "лицензия не указана" : "только для личного использования"}
            </span>
          ) : (
            <span className="pill pill-done inline" title={v.license}>
              свободная лицензия
            </span>
          )}
          {v.accent && <span className="pill inline">может быть акцент</span>}
        </div>
        <div className="muted small">
          {v.gender} · {formatMb(v.size_bytes)} · {v.license}
          {v.note ? ` · ${v.note}` : ""}
        </div>
        {downloading && (
          <div className="stack gap-s">
            <div className="bar">
              <div style={{ width: `${Math.round(d.progress * 100)}%` }} />
            </div>
            <span className="muted small">Скачивание… {Math.round(d.progress * 100)}%</span>
          </div>
        )}
        {d.status === "error" && <div className="form-error small">{d.error}</div>}
        {v.needs && !hideNeeds && <div className="muted small">{v.needs}</div>}
        <div className="row gap-s wrap">
          {!v.installed && !downloading && (
            <button className="btn primary small" onClick={onDownload}>
              Скачать
            </button>
          )}
          {v.installed && (
            <>
              <button className="btn ghost small" disabled={playing} onClick={onPlay}>
                {playing ? "Синтез…" : (<><Icon name="play" size={14} /> Прослушать</>)}
              </button>
              {!isDefault && (
                <button className="btn ghost small" onClick={onDefault}>
                  По умолчанию
                </button>
              )}
              <button className="btn ghost small" onClick={onDelete}>
                Удалить
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

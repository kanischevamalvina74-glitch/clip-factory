// «Новый ролик» — один понятный путь: тема → шаблон → голос → готово.
// У каждого шага есть разумный выбор по умолчанию, поэтому ролик можно запустить за три нажатия:
// написать тему, «Создать сразу» (или «Дальше» ×3 и «Создать ролик»). Редкое спрятано в «Ещё настройки».
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { playUrl, stopAudio, useVoices } from "../audio";
import { editorApi, type EditorMeta } from "../editorApi";
import { Icon } from "../icons";
import { voiceLang } from "../lib/langs";
import { modelName } from "../lib/modelLabel";
import type { Character, Settings } from "../types";
import { defaultLength } from "./Templates";
import { StoryboardDialog } from "./StoryboardImport";

type VideoTemplate = EditorMeta["templates"][number];

export const COUNTS = [1, 3, 5, 10];
export const LENGTHS = [15, 30, 45, 60];
const STEPS = ["Тема", "Шаблон", "Голос", "Готово"] as const;

const IDEAS = [
  "3 факта о сне, которые удивят",
  "Как начать бегать с нуля",
  "Лайфхаки для продуктивного утра",
  "История одной ошибки на работе",
];

function stored(key: string, list: number[], dflt: number): number {
  const v = Number(window.localStorage.getItem(key));
  return list.includes(v) ? v : dflt;
}

export default function CreatePage({
  settings,
  onCreated,
  onOpen,
}: {
  settings: Settings | null;
  onCreated: () => void;
  onOpen: (id: string) => void;
}) {
  const [step, setStep] = useState(0);
  const [theme, setTheme] = useState("");
  const [tpl, setTpl] = useState<string>(""); // "" — ИИ подберёт оформление сам
  const [voice, setVoice] = useState<string>(""); // "" — голос по умолчанию из настроек
  const [count, setCountRaw] = useState(() => stored("cf.create.count", COUNTS, 1));
  const [length, setLengthRaw] = useState<number | null>(null); // null — по шаблону или 30 с
  const [charId, setCharId] = useState("");
  const [autoRender, setAutoRender] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [storyboard, setStoryboard] = useState(false);
  const sent = useRef(false);

  const [meta, setMeta] = useState<EditorMeta | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const { info: voicesInfo } = useVoices(false);
  useEffect(() => {
    editorApi.meta().then(setMeta).catch(() => undefined);
    api.characters().then(setChars).catch(() => undefined);
    return () => stopAudio();
  }, []);

  const templates = meta?.templates ?? [];
  const tplObj = templates.find((g) => g.id === tpl) ?? null;
  const len = length ?? (tplObj ? defaultLength(tplObj.short) : 30);
  const setCount = (n: number) => {
    setCountRaw(n);
    window.localStorage.setItem("cf.create.count", String(n));
  };
  const voices = (voicesInfo?.catalog ?? []).filter((v) => v.installed && voiceLang(v) === "ru");
  const defVoice = voicesInfo?.catalog.find((v) => v.id === voicesInfo.default_voice);
  const voiceText =
    voice === "none" ? "Без голоса" : voice ? (voices.find((v) => v.id === voice)?.name ?? voice) : defVoice ? `${defVoice.name} (по умолчанию)` : "Голос по умолчанию";
  const ok = theme.trim().length >= 2;

  async function create() {
    if (!ok || sent.current) return; // защита от двойного запуска (Ctrl+↵ и кнопка)
    sent.current = true;
    setBusy(true);
    setErr(null);
    try {
      await api.createSeries({
        theme: theme.trim(),
        count,
        length_s: len,
        voice: voice || undefined,
        character: charId ? { character_id: charId } : undefined,
        template_id: tpl || undefined,
        auto_render: autoRender || undefined,
      });
      onCreated();
    } catch (e) {
      setErr((e as Error).message);
      sent.current = false;
      setBusy(false);
    }
  }

  const next = () => (step < 3 ? setStep(step + 1) : void create());

  return (
    <div className="wizard">
      <header>
        <h1>Новый ролик</h1>
      </header>
      <ol className="wz-steps" aria-label="Шаги">
        {STEPS.map((s, i) => (
          <li key={s} className={i === step ? "on" : i < step ? "past" : ""}>
            <button disabled={i > 0 && !ok} onClick={() => setStep(i)} aria-current={i === step ? "step" : undefined}>
              <span className="num">{i < step ? <Icon name="check" size={14} /> : i + 1}</span>
              <span className="lbl">{s}</span>
            </button>
          </li>
        ))}
      </ol>

      {step === 0 && (
        <section className="wz-step" aria-label="Тема">
          <h2>О чём ролик?</h2>
          <p className="hint">Пара слов или готовый текст — ИИ напишет сценарий, подберёт сцены и озвучит.</p>
          <textarea
            className="topic"
            autoFocus
            value={theme}
            aria-label="Тема ролика"
            placeholder="Например: 5 привычек, которые помогают учить Python каждый день"
            onChange={(e) => setTheme(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void create();
            }}
          />
          <div className="ideas" aria-label="Идеи">
            {IDEAS.map((t) => (
              <button key={t} className="chip" onClick={() => setTheme(t)}>
                <Icon name="sparkle" size={14} />
                {t}
              </button>
            ))}
          </div>
          <details className="more">
            <summary>Ещё настройки</summary>
            <div className="more-body">
              <div className="opt-row" role="group" aria-label="Сколько роликов">
                <span className="opt-label">Сколько роликов</span>
                {COUNTS.map((n) => (
                  <button key={n} className={"chip" + (count === n ? " on" : "")} aria-pressed={count === n} onClick={() => setCount(n)}>
                    {n}
                  </button>
                ))}
              </div>
              <div className="opt-row" role="group" aria-label="Длина">
                <span className="opt-label">Длина</span>
                {LENGTHS.map((n) => (
                  <button key={n} className={"chip" + (len === n ? " on" : "")} aria-pressed={len === n} onClick={() => setLengthRaw(n)}>
                    {n} сек
                  </button>
                ))}
              </div>
              <label className="opt-row">
                <span className="opt-label">Персонаж</span>
                <select value={charId} onChange={(e) => setCharId(e.target.value)} aria-label="Персонаж" style={{ maxWidth: 280 }}>
                  <option value="">Без персонажа</option>
                  {chars.map((c) => (
                    <option key={c.id} value={c.id ?? ""}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="check-row">
                <input type="checkbox" checked={autoRender} onChange={(e) => setAutoRender(e.target.checked)} />
                Сразу собрать видео (иначе — только сценарий, видео соберёте в монтаже)
              </label>
              <div className="row gap wrap">
                <button className="btn" onClick={() => setStoryboard(true)} title="Ролик по готовой таблице «секунды | визуал | действие | озвучка | титр»">
                  <Icon name="storyboard" size={14} />
                  Вставить раскадровку
                </button>
                <span className="faint small">Сценарии пишет: {modelName(settings)}</span>
              </div>
            </div>
          </details>
        </section>
      )}

      {step === 1 && (
        <section className="wz-step" aria-label="Шаблон">
          <h2>Как будет выглядеть?</h2>
          <p className="hint">Выберите оформление. Не уверены — оставьте «Подберу сама»: сменить можно в монтаже.</p>
          <div className="pick-grid">
            <button className={"pick" + (tpl === "" ? " on" : "")} aria-pressed={tpl === ""} onClick={() => setTpl("")}>
              <div className="pick-thumb auto">
                <Icon name="sparkle" size={40} />
              </div>
              <div className="pick-body">
                <span className="pick-name">Подберу сама</span>
                <span className="faint small">ИИ выберет сцены под тему</span>
              </div>
            </button>
            {templates.map((g: VideoTemplate) => (
              <button key={g.id} className={"pick" + (tpl === g.id ? " on" : "")} aria-pressed={tpl === g.id} onClick={() => setTpl(g.id)}>
                <div className="pick-thumb">
                  <img src={editorApi.templatePreviewUrl(g.id)} alt="" loading="lazy" />
                </div>
                <div className="pick-body">
                  <span className="pick-name">{g.name}</span>
                  <span className="faint small">{g.short}</span>
                </div>
              </button>
            ))}
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="wz-step" aria-label="Голос">
          <h2>Кто озвучит?</h2>
          <p className="hint">Нажмите ▶, чтобы послушать. Новые голоса — в «Мой стиль → Голоса».</p>
          <div className="voice-list">
            <VoiceOption
              id=""
              name={defVoice ? `${defVoice.name} — по умолчанию` : "Голос по умолчанию"}
              note={defVoice ? "Как в настройках" : "Голоса ещё не скачаны — ролик будет без озвучки"}
              on={voice === ""}
              onPick={setVoice}
              sample={defVoice?.id}
            />
            {voices
              .filter((v) => v.id !== defVoice?.id)
              .map((v) => (
                <VoiceOption key={v.id} id={v.id} name={v.name} note={v.gender === "female" ? "Женский" : v.gender === "male" ? "Мужской" : ""} on={voice === v.id} onPick={setVoice} sample={v.id} />
              ))}
            <VoiceOption id="none" name="Без голоса" note="Только титры и музыка" on={voice === "none"} onPick={setVoice} />
          </div>
        </section>
      )}

      {step === 3 && (
        <section className="wz-step" aria-label="Готово">
          <h2>Всё готово к запуску</h2>
          <div className="summary">
            <Row k="Тема" v={theme.trim()} onEdit={() => setStep(0)} />
            <Row k="Шаблон" v={tplObj?.name ?? "Подберу сама"} onEdit={() => setStep(1)} />
            <Row k="Голос" v={voiceText} onEdit={() => setStep(2)} />
            <Row k="Ролики" v={`${count} × ${len} сек${autoRender ? " · видео соберу сразу" : " · только сценарий"}`} onEdit={() => setStep(0)} />
          </div>
        </section>
      )}

      {err && <div className="form-error">{err}</div>}
      <div className="wizard-foot">
        <button className="btn ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>
          <Icon name="back" />
          Назад
        </button>
        <div className="row">
          {step === 0 && (
            <button className="btn" disabled={busy || !ok} onClick={() => void create()} title="Шаблон и голос — по умолчанию">
              Создать сразу
            </button>
          )}
          {step < 3 ? (
            <button className="btn primary big" disabled={!ok} onClick={next}>
              Дальше
              <Icon name="send" />
            </button>
          ) : (
            <button className="btn primary big" disabled={busy || !ok} onClick={() => void create()}>
              <Icon name="sparkle" />
              {busy ? "Создаю…" : count > 1 ? `Создать ${count} ролика` : "Создать ролик"}
            </button>
          )}
        </div>
      </div>
      {storyboard && <StoryboardDialog onClose={() => setStoryboard(false)} onCreated={(p) => onOpen(p.id)} />}
    </div>
  );
}

function Row({ k, v, onEdit }: { k: string; v: string; onEdit: () => void }) {
  return (
    <div className="summary-row">
      <span className="k">{k}</span>
      <span className="v">{v}</span>
      <button className="btn ghost small" onClick={onEdit} aria-label={`Изменить: ${k}`}>
        Изменить
      </button>
    </div>
  );
}

function VoiceOption({
  id,
  name,
  note,
  on,
  onPick,
  sample,
}: {
  id: string;
  name: string;
  note: string;
  on: boolean;
  onPick: (id: string) => void;
  sample?: string;
}) {
  const [playing, setPlaying] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div
      role="radio"
      aria-checked={on}
      tabIndex={0}
      className={"voice-opt" + (on ? " on" : "")}
      onClick={() => onPick(id)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") onPick(id);
      }}
    >
      {sample ? (
        <button
          className={"play-btn" + (playing ? " playing" : "")}
          aria-label={`Послушать: ${name}`}
          onClick={(e) => {
            e.stopPropagation();
            setErr(null);
            setPlaying(true);
            playUrl(api.voicePreviewUrl(sample, 1))
              .catch((x: Error) => setErr(x.message))
              .finally(() => window.setTimeout(() => setPlaying(false), 1500));
          }}
        >
          <Icon name="play" size={16} />
        </button>
      ) : (
        <span className="play-btn" aria-hidden>
          <Icon name="close" size={16} />
        </span>
      )}
      <span className="grow">
        <b>{name}</b>
        <span className="faint small">{err ?? note}</span>
      </span>
    </div>
  );
}

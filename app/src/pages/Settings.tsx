// Настройки в два слоя: «Основные» — то, что нужно каждому, простыми словами;
// «Для опытных» (свёрнуто) — адреса, ключи, модули, моушн, распознавание речи, журналы.
import { useEffect, useState } from "react";
import { api } from "../api";
import { playUrl, useVoices } from "../audio";
import { Icon } from "../icons";
import { voiceLang } from "../lib/langs";
import { getTheme, setTheme, type ThemeChoice } from "../lib/theme";
import type { LLMSettings, MotionSettings, Settings } from "../types";
import { Field } from "../ui";
import { AsrSection, DataFolderSection, ModulesSection, UpdatesSection } from "./Modules";
import { RemoteAccessSection } from "../remoteUi";
import { CloudSection, LiveModulesSection } from "../live";
import { MotionSection } from "../motion";
import { liveApi } from "../liveApi";

const PROVIDERS: { id: LLMSettings["provider"]; title: string; hint: string }[] = [
  { id: "ollama", title: "На этом компьютере", hint: "Бесплатно и без интернета. Нужна программа Ollama" },
  { id: "groq", title: "Groq, в облаке", hint: "Быстро. Нужен бесплатный ключ Groq" },
  { id: "nvidia", title: "NVIDIA, в облаке", hint: "Бесплатный ключ для личных проб" },
  { id: "openai-compatible", title: "Другой сервис", hint: "OpenRouter и похожие — по ключу доступа" },
];

const THEMES: { id: ThemeChoice; title: string; hint: string }[] = [
  { id: "auto", title: "Как в системе", hint: "Сама переключится днём и ночью" },
  { id: "light", title: "Светлая", hint: "Светлый фон" },
  { id: "dark", title: "Тёмная", hint: "Тёмный ультрафиолет" },
];

export default function SettingsPage({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const [llm, setLlm] = useState<LLMSettings | null>(settings?.llm ?? null);
  const [models, setModels] = useState<string[]>([]);
  const [status, setStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [advStatus, setAdvStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [cloudModels, setCloudModels] = useState<string[]>([]);
  const [cloudErr, setCloudErr] = useState<string | null>(null);
  const [theme, setThemeState] = useState<ThemeChoice>(getTheme);

  useEffect(() => {
    if (settings && !llm) setLlm(settings.llm);
  }, [settings, llm]);

  useEffect(() => {
    if (llm?.provider === "ollama")
      api
        .ollamaModels(llm.ollama_base_url)
        .then((r) => setModels(r.models))
        .catch(() => setModels([]));
  }, [llm?.provider, llm?.ollama_base_url]);

  useEffect(() => {
    if (llm?.provider !== "groq" && llm?.provider !== "nvidia") return;
    setCloudModels([]);
    setCloudErr(null);
    (llm.provider === "groq" ? liveApi.groqModels() : liveApi.nvidiaModels())
      .then((r) => setCloudModels(r.models.map((m) => m.id)))
      .catch((e: Error) => setCloudErr(e.message));
  }, [llm?.provider]);

  if (!llm) return <div className="page pad">Нет связи с ядром</div>;
  const set = (p: Partial<LLMSettings>) => setLlm({ ...llm, ...p });

  async function save(report = setStatus) {
    if (!llm) return;
    setBusy(true);
    setStatus(null);
    setAdvStatus(null);
    try {
      const s = await api.saveSettings({ llm });
      onSaved(s);
      setLlm(s.llm);
      report({ ok: true, message: "Сохранено" });
    } catch (e) {
      report({ ok: false, message: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    if (!llm) return;
    setBusy(true);
    setStatus(null);
    try {
      const r = await api.testSettings({ llm });
      setStatus(r);
      if (r.models) setModels(r.models);
    } catch (e) {
      setStatus({ ok: false, message: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  const buttons = (
    <>
      <div className="row gap wrap">
        <button className="btn ghost" disabled={busy} onClick={() => void test()}>
          Проверить подключение
        </button>
        <button className="btn primary" disabled={busy} onClick={() => void save()}>
          Сохранить
        </button>
      </div>
      {status && <div className={status.ok ? "ok-msg" : "form-error"}>{status.message}</div>}
    </>
  );

  return (
    <div className="settings">
      <h1>Настройки</h1>
      <p className="lead">Самое нужное — здесь. Всё техническое спрятано ниже, в «Для опытных».</p>

      <section className="s-card" aria-label="Кто пишет сценарии">
        <h3>
          <span className="s-ico">
            <Icon name="brain" size={18} />
          </span>
          Кто пишет сценарии
        </h3>
        <div className="hint">Искусственный интеллект, который придумывает текст роликов.</div>
        <div className="choice-grid" role="radiogroup" aria-label="Кто пишет сценарии">
          {PROVIDERS.map((p) => (
            <button
              key={p.id}
              role="radio"
              aria-checked={llm.provider === p.id}
              className={"choice" + (llm.provider === p.id ? " on" : "")}
              onClick={() => set({ provider: p.id })}
            >
              <b>{p.title}</b>
              <span>{p.hint}</span>
            </button>
          ))}
        </div>
        {(llm.provider === "groq" || llm.provider === "nvidia") && (
          <>
            <Field
              label="Модель"
              hint={
                llm.provider === "groq"
                  ? "«Автоматически» — подберу актуальную бесплатную сама. Ключ Groq — в «Для опытных → Облачные сервисы»."
                  : "Бесплатный ключ: около 40 запросов в минуту. Ключ — в «Для опытных → Облачные сервисы»."
              }
            >
              <select
                value={(llm.provider === "groq" ? llm.groq_model : llm.nvidia_model) ?? ""}
                onChange={(e) => set(llm.provider === "groq" ? { groq_model: e.target.value } : { nvidia_model: e.target.value })}
              >
                {llm.provider === "groq" && <option value="">Автоматически</option>}
                {llm.provider === "nvidia" && llm.nvidia_model && !cloudModels.includes(llm.nvidia_model) && (
                  <option value={llm.nvidia_model}>{llm.nvidia_model}</option>
                )}
                {cloudModels.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </Field>
            {cloudErr && <div className="faint small">{cloudErr}</div>}
          </>
        )}
        {llm.provider === "ollama" && (
          <>
            <Field label="Модель" hint="Советуем qwen2.5:7b. Скачать её: в терминале команда ollama pull qwen2.5:7b">
              <input list="ollama-models" value={llm.ollama_model} onChange={(e) => set({ ollama_model: e.target.value })} />
              <datalist id="ollama-models">
                {models.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </Field>
            {models.length > 0 && <div className="muted small">Уже скачаны: {models.join(", ")}</div>}
          </>
        )}
        {llm.provider === "openai-compatible" && (
          <>
            <Field label="Адрес сервиса" hint="Например, https://openrouter.ai/api/v1">
              <input value={llm.api_base_url} onChange={(e) => set({ api_base_url: e.target.value })} />
            </Field>
            <Field label="Ключ доступа" hint={llm.api_key_set ? "Ключ сохранён. Введите новый, чтобы заменить." : "Хранится только на этом компьютере"}>
              <input type="password" autoComplete="off" value={llm.api_key} placeholder="sk-…" onChange={(e) => set({ api_key: e.target.value })} />
            </Field>
            <Field label="Модель" hint="Название модели у этого сервиса">
              <input value={llm.api_model} onChange={(e) => set({ api_model: e.target.value })} />
            </Field>
          </>
        )}
        {buttons}
      </section>

      <DefaultVoiceCard settings={settings} onSaved={onSaved} />

      <section className="s-card" aria-label="Оформление">
        <h3>
          <span className="s-ico">
            <Icon name="palette" size={18} />
          </span>
          Оформление
        </h3>
        <div className="choice-grid" role="radiogroup" aria-label="Тема">
          {THEMES.map((t) => (
            <button
              key={t.id}
              role="radio"
              aria-checked={theme === t.id}
              className={"choice" + (theme === t.id ? " on" : "")}
              onClick={() => {
                setTheme(t.id);
                setThemeState(t.id);
              }}
            >
              <b>{t.title}</b>
              <span>{t.hint}</span>
            </button>
          ))}
        </div>
      </section>

      {settings?.motion && <QualityCard motion={settings.motion} onSaved={onSaved} />}

      <section className="s-card s-desktop">
        <DataFolderSection />
      </section>
      <section className="s-card">
        <RemoteAccessSection />
      </section>
      <section className="s-card s-desktop">
        <UpdatesSection />
      </section>

      <details className="advanced">
        <summary>
          <span className="s-ico">
            <Icon name="wrench" size={18} />
          </span>
          Для опытных
          <span className="faint small">ключи, адреса, модули, анимации, распознавание речи</span>
        </summary>
        <div className="adv-body">
          <section className="adv-group" aria-label="Подключение модели">
            <h3>Подключение модели</h3>
            {llm.provider === "ollama" && (
              <Field label="Адрес Ollama" hint="Менять, только если Ollama запущена на другом компьютере">
                <input value={llm.ollama_base_url} onChange={(e) => set({ ollama_base_url: e.target.value })} />
              </Field>
            )}
            <Field label={`Фантазия модели: ${llm.temperature.toFixed(1)}`} hint="0 — строго и предсказуемо, 1.5 — смело и неожиданно">
              <input
                type="range"
                min={0}
                max={1.5}
                step={0.1}
                value={llm.temperature}
                onChange={(e) => set({ temperature: Number(e.target.value) })}
              />
            </Field>
            <div className="row gap">
              <button className="btn" disabled={busy} onClick={() => void save(setAdvStatus)}>
                Сохранить подключение
              </button>
              {advStatus && <span className={advStatus.ok ? "ok-msg" : "form-error"}>{advStatus.message}</span>}
            </div>
          </section>
          <section className="adv-group">
            <CloudSection />
          </section>
          <section className="adv-group">
            <AsrSection />
          </section>
          <section className="adv-group">
            <ModulesSection />
          </section>
          <section className="adv-group">
            <LiveModulesSection />
          </section>
          <section className="adv-group">
            <MotionSection />
          </section>
        </div>
      </details>
    </div>
  );
}

/** Голос по умолчанию: тот, что озвучит новые ролики, если в мастере не выбран другой. */
function DefaultVoiceCard({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const { info, reload } = useVoices(false);
  const [err, setErr] = useState<string | null>(null);
  if (!info || !settings) return null;
  const voices = info.catalog.filter((v) => v.installed);
  const ru = voices.filter((v) => voiceLang(v) === "ru");
  const other = voices.filter((v) => voiceLang(v) !== "ru");
  const cur = info.engine === "piper" ? info.default_voice : "";
  async function pick(id: string) {
    setErr(null);
    try {
      const s = await api.saveSettings({ tts: id ? { engine: "piper", default_voice: id } : { default_voice: "" } });
      onSaved(s);
      await reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <section className="s-card" aria-label="Голос по умолчанию">
      <h3>
        <span className="s-ico">
          <Icon name="voice" size={18} />
        </span>
        Голос по умолчанию
      </h3>
      <div className="hint">Им озвучиваются новые ролики. Скачать другие голоса — «Мой стиль → Голоса».</div>
      <div className="row gap">
        <select aria-label="Голос по умолчанию" value={cur} onChange={(e) => void pick(e.target.value)} style={{ maxWidth: 360 }}>
          <option value="">Не выбран</option>
          {ru.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
          {other.length > 0 && (
            <optgroup label="Другие языки">
              {other.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </optgroup>
          )}
        </select>
        {cur && (
          <button
            className="play-btn"
            aria-label="Послушать голос по умолчанию"
            onClick={() => void playUrl(api.voicePreviewUrl(cur, info.default_speed || 1)).catch((e: Error) => setErr(e.message))}
          >
            <Icon name="play" />
          </button>
        )}
      </div>
      {voices.length === 0 && <div className="faint small">Голоса ещё не скачаны — откройте «Мой стиль → Голоса».</div>}
      {err && <div className="form-error">{err}</div>}
    </section>
  );
}

/** Качество анимированных вставок (моушн): обычное или быстрый черновик. */
function QualityCard({ motion, onSaved }: { motion: MotionSettings; onSaved: (s: Settings) => void }) {
  const [q, setQ] = useState(motion.quality);
  const [err, setErr] = useState<string | null>(null);
  async function pick(quality: MotionSettings["quality"]) {
    setQ(quality);
    setErr(null);
    try {
      onSaved(await api.saveSettings({ motion: { ...motion, quality } }));
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <section className="s-card" aria-label="Качество анимаций">
      <h3>
        <span className="s-ico">
          <Icon name="gauge" size={18} />
        </span>
        Качество анимаций
      </h3>
      <div className="hint">Для анимированных вставок в роликах. Черновик собирается быстрее.</div>
      <div className="choice-grid" role="radiogroup" aria-label="Качество анимаций">
        {(
          [
            ["standard", "Обычное", "Чисто и плавно"],
            ["draft", "Быстрый черновик", "Чтобы быстрее посмотреть"],
          ] as const
        ).map(([id, t, h]) => (
          <button key={id} role="radio" aria-checked={q === id} className={"choice" + (q === id ? " on" : "")} onClick={() => void pick(id)}>
            <b>{t}</b>
            <span>{h}</span>
          </button>
        ))}
      </div>
      {err && <div className="form-error">{err}</div>}
    </section>
  );
}

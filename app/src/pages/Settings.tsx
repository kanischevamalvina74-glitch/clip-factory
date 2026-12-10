import { useEffect, useState } from "react";
import { api } from "../api";
import type { LLMSettings, Settings } from "../types";
import { Field } from "../ui";
import DesktopSettings from "./Modules";
import { RemoteAccessSection } from "../remoteUi";
import { CloudSection } from "../live";
import { liveApi } from "../liveApi";

export default function SettingsPage({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const [llm, setLlm] = useState<LLMSettings | null>(settings?.llm ?? null);
  const [models, setModels] = useState<string[]>([]);
  const [status, setStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [cloudModels, setCloudModels] = useState<string[]>([]);
  const [cloudErr, setCloudErr] = useState<string | null>(null);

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

  async function save() {
    if (!llm) return;
    setBusy(true);
    try {
      const s = await api.saveSettings({ llm });
      onSaved(s);
      setLlm(s.llm);
      setStatus({ ok: true, message: "Сохранено" });
    } catch (e) {
      setStatus({ ok: false, message: (e as Error).message });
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

  return (
    <div className="page pad narrow">
      <h1>Настройки</h1>
      <h3>Модель для сценариев</h3>
      <div className="segmented">
        <button className={llm.provider === "ollama" ? "on" : ""} onClick={() => set({ provider: "ollama" })}>
          Ollama · локально
        </button>
        <button
          className={llm.provider === "openai-compatible" ? "on" : ""}
          onClick={() => set({ provider: "openai-compatible" })}
        >
          API (OpenAI-совместимый)
        </button>
        <button className={llm.provider === "groq" ? "on" : ""} onClick={() => set({ provider: "groq" })}>
          Groq
        </button>
        <button className={llm.provider === "nvidia" ? "on" : ""} onClick={() => set({ provider: "nvidia" })}>
          NVIDIA
        </button>
      </div>
      {(llm.provider === "groq" || llm.provider === "nvidia") && (
        <>
          <Field
            label="Модель"
            hint={
              llm.provider === "groq"
                ? "Список — из вашего аккаунта Groq. Пусто — подберу актуальную бесплатную сама. Ключ — ниже, в «Облачных сервисах»."
                : "Бесплатный ключ NVIDIA: ≈40 запросов в минуту, только для личных проб. Ключ — ниже."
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
      {llm.provider === "groq" || llm.provider === "nvidia" ? null : llm.provider === "ollama" ? (
        <>
          <Field label="Адрес Ollama">
            <input value={llm.ollama_base_url} onChange={(e) => set({ ollama_base_url: e.target.value })} />
          </Field>
          <Field label="Модель" hint="Скачать: ollama pull qwen2.5:7b">
            <input list="ollama-models" value={llm.ollama_model} onChange={(e) => set({ ollama_model: e.target.value })} />
            <datalist id="ollama-models">
              {models.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </Field>
          {models.length > 0 && <div className="muted small">Найдено моделей: {models.join(", ")}</div>}
        </>
      ) : (
        <>
          <Field label="Base URL" hint="Например, https://openrouter.ai/api/v1">
            <input value={llm.api_base_url} onChange={(e) => set({ api_base_url: e.target.value })} />
          </Field>
          <Field label="API-ключ" hint={llm.api_key_set ? "Ключ сохранён. Введите новый, чтобы заменить." : "Хранится только на этом компьютере"}>
            <input
              type="password"
              autoComplete="off"
              value={llm.api_key}
              placeholder="sk-…"
              onChange={(e) => set({ api_key: e.target.value })}
            />
          </Field>
          <Field label="Модель">
            <input value={llm.api_model} onChange={(e) => set({ api_model: e.target.value })} />
          </Field>
        </>
      )}
      <Field label={`Температура: ${llm.temperature.toFixed(1)}`}>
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
        <button className="btn ghost" disabled={busy} onClick={() => void test()}>
          Проверить подключение
        </button>
        <button className="btn primary" disabled={busy} onClick={() => void save()}>
          Сохранить
        </button>
      </div>
      {status && <div className={status.ok ? "ok-msg" : "form-error"}>{status.message}</div>}
      <CloudSection />
      <RemoteAccessSection />
      <DesktopSettings />
    </div>
  );
}

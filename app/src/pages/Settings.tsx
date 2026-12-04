import { useEffect, useState } from "react";
import { api } from "../api";
import type { LLMSettings, Settings } from "../types";
import { Field } from "../ui";
import DesktopSettings from "./Modules";

export default function SettingsPage({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const [llm, setLlm] = useState<LLMSettings | null>(settings?.llm ?? null);
  const [models, setModels] = useState<string[]>([]);
  const [status, setStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (settings && !llm) setLlm(settings.llm);
  }, [settings, llm]);

  useEffect(() => {
    if (llm?.provider === "ollama")
      api
        .ollamaModels(llm.ollama_base_url)
        .then((r) => setModels(r.models))
        .catch(() => setModels([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [llm?.provider, llm?.ollama_base_url]);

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
      </div>
      {llm.provider === "ollama" ? (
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
      <DesktopSettings />
    </div>
  );
}

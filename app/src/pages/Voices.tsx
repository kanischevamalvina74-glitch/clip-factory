import { useEffect, useState } from "react";
import { api } from "../api";
import type { Settings, TTSSettings } from "../types";
import { Field } from "../ui";

export default function VoicesPage({ settings, onSaved }: { settings: Settings | null; onSaved: (s: Settings) => void }) {
  const [tts, setTts] = useState<TTSSettings | null>(settings?.tts ?? null);
  const [info, setInfo] = useState<string>("");
  useEffect(() => {
    if (settings && !tts) setTts(settings.tts);
  }, [settings, tts]);
  const check = () =>
    api
      .voices()
      .then((v) => {
        const p = v.engines.find((e) => e.id === "piper");
        setInfo(p?.available ? "Piper и голос найдены" : p?.binary_found ? "Piper найден, но не найден файл голоса .onnx" : "Piper не найден");
      })
      .catch((e: Error) => setInfo(e.message));
  useEffect(() => {
    void check();
  }, []);
  if (!tts) return <div className="page pad">Нет связи с ядром</div>;
  const set = (p: Partial<TTSSettings>) => setTts({ ...tts, ...p });
  return (
    <div className="page pad narrow">
      <h1>Голоса</h1>
      <p className="muted">
        Озвучка работает только локально через Piper. Облачные голоса не используются.
      </p>
      <div className="segmented">
        <button className={tts.engine === "none" ? "on" : ""} onClick={() => set({ engine: "none" })}>
          Без озвучки
        </button>
        <button className={tts.engine === "piper" ? "on" : ""} onClick={() => set({ engine: "piper" })}>
          Piper
        </button>
      </div>
      <Field label="Путь к piper" hint="piper.exe на Windows или просто piper, если он в PATH">
        <input value={tts.piper_path} onChange={(e) => set({ piper_path: e.target.value })} />
      </Field>
      <Field label="Файл голоса (.onnx)" hint="Например, ru_RU-irina-medium.onnx (рядом должен лежать .onnx.json)">
        <input value={tts.piper_model} onChange={(e) => set({ piper_model: e.target.value })} />
      </Field>
      <Field label={`Громкость музыки: ${Math.round(tts.music_volume * 100)}%`}>
        <input type="range" min={0} max={1} step={0.02} value={tts.music_volume} onChange={(e) => set({ music_volume: Number(e.target.value) })} />
      </Field>
      <div className="row gap">
        <button className="btn primary" onClick={() => void api.saveSettings({ tts }).then((s) => { onSaved(s); void check(); })}>
          Сохранить
        </button>
        <button className="btn ghost" onClick={() => void check()}>
          Проверить
        </button>
      </div>
      {info && <div className="muted small">{info}</div>}
    </div>
  );
}

// Мастер первого запуска: модель для сценариев, голос, тестовый ролик.
// Показывается, пока ядро отвечает done=false (нет отметки и нет ни одной серии).
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { PullState, SetupStatus } from "../types";

const TEST_THEME = "Три удивительных факта о космосе";
const OLLAMA_URL = "https://ollama.com/download";

const pct = (x: number) => `${Math.round(x * 100)}%`;
const mb = (b: number) => `${Math.round(b / 1_000_000)} МБ`;

function Bar({ value }: { value: number }) {
  return (
    <div className="bar big">
      <div style={{ width: pct(value) }} />
    </div>
  );
}

function Step({ n, title, ok, children }: { n: number; title: string; ok: boolean; children: React.ReactNode }) {
  return (
    <div className="card">
      <div className="card-body">
        <div className="card-title">
          {ok ? "✓" : `${n}.`} {title}
        </div>
        <div className="small" style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 6 }}>
          {children}
        </div>
      </div>
    </div>
  );
}

export default function FirstRun({
  onClose,
  onSettings,
  onCreated,
}: {
  onClose: () => void;
  onSettings: () => void;
  onCreated: () => void;
}) {
  const [st, setSt] = useState<SetupStatus | null>(null);
  const [pull, setPull] = useState<PullState | null>(null);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const refresh = useCallback(async (checkLlm = true) => {
    if (checkLlm) setChecking(true);
    try {
      setSt(await api.setupStatus(checkLlm));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      if (checkLlm) setChecking(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // пока что-то качается, опрашиваем раз в секунду
  const voiceDl = st?.voice.recommended?.download.status === "downloading";
  const pulling = pull?.status === "downloading";
  useEffect(() => {
    if (!voiceDl && !pulling) return;
    const id = window.setInterval(() => {
      if (pulling) {
        void api.ollamaPullState().then((p) => {
          setPull(p);
          if (p.status === "done") void refresh();
        });
      }
      if (voiceDl) void refresh(false);
    }, 1000);
    return () => window.clearInterval(id);
  }, [voiceDl, pulling, refresh]);

  // голос докачался — делаем его голосом по умолчанию
  const rec = st?.voice.recommended;
  useEffect(() => {
    if (rec?.installed && st && !st.voice.default_voice) {
      void api.saveSettings({ tts: { engine: "piper", default_voice: rec.id } }).then(() => refresh(false));
    }
  }, [rec?.installed, rec?.id, st, refresh]);

  async function finish() {
    try {
      await api.setupDone();
    } catch {
      /* не критично: мастер просто покажется ещё раз */
    }
    onClose();
  }

  async function startPull() {
    setErr("");
    try {
      setPull(await api.ollamaPull());
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  async function downloadVoice() {
    if (!rec) return;
    setErr("");
    try {
      await api.downloadVoice(rec.id);
      await refresh(false);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  async function testClip() {
    setBusy(true);
    setErr("");
    try {
      const voice = st?.voice.default_voice || st?.voice.installed[0];
      await api.createSeries({ theme: TEST_THEME, count: 1, length_s: 20, voice: voice || undefined });
      await api.setupDone();
      onCreated();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }

  const llm = st?.llm;
  const llmOk = !!llm?.ok;
  const ollama = llm?.provider === "ollama";
  const ollamaUp = ollama && Array.isArray(llm?.models);
  const voiceOk = !!st && st.voice.installed.length > 0;

  return (
    <div className="modal-back">
      <div className="modal" role="dialog" aria-label="Первый запуск" style={{ width: 520 }}>
        <div className="modal-head">Добро пожаловать в Clip Factory</div>
        <div className="modal-body">
          <p className="muted small">Три шага, и можно делать ролики. Всё это потом меняется в настройках.</p>
          {!st && !err && <div className="muted small">Проверяю…</div>}
          {st && (
            <>
              <Step n={1} title="Модель для сценариев" ok={llmOk}>
                {llmOk && <span className="muted">{llm?.message}</span>}
                {!llmOk && ollama && !ollamaUp && (
                  <>
                    <span>
                      Ollama не запущена. Установите её с{" "}
                      <a href={OLLAMA_URL} target="_blank" rel="noreferrer">
                        ollama.com
                      </a>{" "}
                      и запустите, или подключите облачную модель.
                    </span>
                    <div className="row gap">
                      <button className="btn ghost" disabled={checking} onClick={() => void refresh()}>
                        {checking ? "Проверяю…" : "Проверить снова"}
                      </button>
                      <button className="btn ghost" onClick={onSettings}>
                        Облачная модель
                      </button>
                    </div>
                  </>
                )}
                {!llmOk && ollamaUp && (
                  <>
                    <span>
                      Ollama работает, но модели <b>{llm?.model}</b> нет (около 4–5 ГБ).
                    </span>
                    {pull?.status === "downloading" ? (
                      <>
                        <Bar value={pull.progress} />
                        <span className="muted">
                          {pull.message} {pull.progress > 0 && pct(pull.progress)}
                        </span>
                      </>
                    ) : (
                      <div className="row gap">
                        <button className="btn primary" onClick={() => void startPull()}>
                          Скачать модель
                        </button>
                        <button className="btn ghost" onClick={onSettings}>
                          Другая модель
                        </button>
                      </div>
                    )}
                    {pull?.status === "error" && <div className="form-error">{pull.error}</div>}
                  </>
                )}
                {!llmOk && !ollama && (
                  <>
                    <span>{llm?.message || "Облачная модель не отвечает"}</span>
                    <div className="row gap">
                      <button className="btn ghost" onClick={onSettings}>
                        Открыть настройки
                      </button>
                      <button className="btn ghost" disabled={checking} onClick={() => void refresh()}>
                        {checking ? "Проверяю…" : "Проверить снова"}
                      </button>
                    </div>
                  </>
                )}
              </Step>

              <Step n={2} title="Голос" ok={voiceOk}>
                {voiceOk && <span className="muted">Голос скачан, можно озвучивать.</span>}
                {!voiceOk && rec && rec.download.status === "downloading" && (
                  <>
                    <Bar value={rec.download.progress} />
                    <span className="muted">Скачиваю «{rec.name}»… {pct(rec.download.progress)}</span>
                  </>
                )}
                {!voiceOk && rec && rec.download.status !== "downloading" && (
                  <>
                    <span>
                      Голос «{rec.name}», {mb(rec.size_bytes)}, свободная лицензия. Другие — в разделе «Голоса».
                    </span>
                    <div className="row gap">
                      <button className="btn primary" onClick={() => void downloadVoice()}>
                        Скачать голос
                      </button>
                    </div>
                    {rec.download.status === "error" && <div className="form-error">{rec.download.error}</div>}
                  </>
                )}
              </Step>

              <Step n={3} title="Тестовый ролик" ok={false}>
                <span>
                  Серия из одного ролика на 20 секунд: «{TEST_THEME}».
                  {!voiceOk && " Без голоса ролик будет без озвучки."}
                </span>
                <div className="row gap">
                  <button className="btn primary" disabled={!llmOk || busy} onClick={() => void testClip()}>
                    {busy ? "Создаю…" : "Создать тестовый ролик"}
                  </button>
                </div>
                {!llmOk && <span className="muted">Сначала нужна модель для сценариев.</span>}
              </Step>
              {!st.ffmpeg && <div className="form-error">Не найден ffmpeg: без него ролики не соберутся.</div>}
            </>
          )}
          {err && <div className="form-error">{err}</div>}
        </div>
        <div className="modal-foot">
          <button className="btn ghost" onClick={() => void finish()}>
            {llmOk ? "Готово" : "Пропустить"}
          </button>
        </div>
      </div>
    </div>
  );
}

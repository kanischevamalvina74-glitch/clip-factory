import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { formatMb, playUrl } from "./audio";
import type { MyVoiceStatus, Project, Recordings, Script } from "./types";
import { Field } from "./ui";
import { Icon } from "./icons";
import { ModuleInstallCard, moduleNeedsAttention, modulesFor, useModuleInstaller } from "./moduleInstall";

/** Запись с микрофона через MediaRecorder. Возвращает Blob (обычно webm/ogg) — ядро само переводит в WAV. */
export function useRecorder() {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const timer = useRef<number | null>(null);
  const done = useRef<((b: Blob, name: string) => void) | null>(null);

  const start = useCallback(async (onDone: (b: Blob, name: string) => void) => {
    setErr(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      const chunks: BlobPart[] = [];
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const type = mr.mimeType || "audio/webm";
        const ext = type.includes("ogg") ? "ogg" : type.includes("mp4") ? "m4a" : "webm";
        done.current?.(new Blob(chunks, { type }), `mic.${ext}`);
      };
      done.current = onDone;
      rec.current = mr;
      mr.start();
      setSeconds(0);
      setRecording(true);
      const t0 = Date.now();
      timer.current = window.setInterval(() => setSeconds(Math.round((Date.now() - t0) / 1000)), 250);
    } catch {
      setErr("Нет доступа к микрофону — разрешите его или загрузите файл");
    }
  }, []);

  const stop = useCallback(() => {
    rec.current?.stop();
    rec.current = null;
    if (timer.current) window.clearInterval(timer.current);
    setRecording(false);
  }, []);

  return { recording, seconds, err, start, stop };
}

/** Кнопки «Записать / Стоп / Загрузить файл» для одного фрагмента. */
export function RecordControl({
  onBlob,
  label = "Записать",
  busy = false,
}: {
  onBlob: (b: Blob, name: string) => void;
  label?: string;
  busy?: boolean;
}) {
  const r = useRecorder();
  const file = useRef<HTMLInputElement | null>(null);
  return (
    <div className="row gap-s wrap">
      {!r.recording ? (
        <button className="btn ghost small" disabled={busy} onClick={() => void r.start(onBlob)}>
          <Icon name="record" size={14} className="rec-dot" /> {label}
        </button>
      ) : (
        <button className="btn primary small" onClick={r.stop}>
          <Icon name="stop" size={14} /> Стоп · {r.seconds} с
        </button>
      )}
      <button className="btn ghost small" disabled={busy || r.recording} onClick={() => file.current?.click()}>
        Загрузить файл
      </button>
      <input
        ref={file}
        type="file"
        accept="audio/*,.wav,.mp3,.ogg,.webm,.m4a,.flac,.opus"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onBlob(f, f.name);
          e.target.value = "";
        }}
      />
      {r.err && <span className="form-error small">{r.err}</span>}
    </div>
  );
}

/** Своя озвучка в редакторе: на весь ролик или по сценам. */
export function RecordingEditor({
  project,
  script,
  onProject,
}: {
  project: Project;
  script: Script;
  onProject: (p: Project) => void;
}) {
  const [recs, setRecs] = useState<Recordings | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [bust, setBust] = useState(0);
  const mode = project.audio?.recording_mode ?? "scenes";
  useEffect(() => {
    api.recordings(project.id).then(setRecs).catch((e: Error) => setErr(e.message));
  }, [project.id]);
  const upload = (key: string) => (b: Blob, name: string) => {
    setBusy(key);
    api
      .uploadRecording(project.id, key, b, name)
      .then((r) => {
        setRecs(r.recordings);
        onProject(r.project);
        setBust(Date.now());
        setErr(null);
      })
      .catch((e: Error) => setErr(e.message))
      .finally(() => setBusy(null));
  };
  const setMode = (m: "full" | "scenes") =>
    api.saveAudio(project.id, { recording_mode: m }).then(onProject).catch((e: Error) => setErr(e.message));
  const row = (key: string, title: string, dur: number | null | undefined) => (
    <div key={key} className="stack gap-s">
      <span className="small">{title}</span>
      <div className="row gap-s wrap">
        <RecordControl onBlob={upload(key)} busy={busy === key} label={dur ? "Перезаписать" : "Записать"} />
        {dur ? (
          <>
            <button className="btn ghost small" onClick={() => void playUrl(api.recordingUrl(project.id, key, bust))}>
              <Icon name="play" size={14} /> {dur.toFixed(1)} с
            </button>
            <button
              className="btn ghost small"
              onClick={() => api.deleteRecording(project.id, key).then(setRecs).catch((e: Error) => setErr(e.message))}
            >
              Удалить
            </button>
          </>
        ) : null}
        {busy === key && <span className="muted small">Сохраняю…</span>}
      </div>
    </div>
  );
  return (
    <div className="stack">
      <div className="segmented">
        <button className={mode === "full" ? "on" : ""} onClick={() => void setMode("full")}>
          Весь сценарий одной записью
        </button>
        <button className={mode === "scenes" ? "on" : ""} onClick={() => void setMode("scenes")}>
          По сценам
        </button>
      </div>
      <div className="muted small">
        Сцены растягиваются под длину записи. Для записи на весь ролик длительность делится между сценами по длине
        их текста.
      </div>
      {mode === "full"
        ? row("full", "Озвучка всего ролика", recs?.full)
        : script.scenes.map((s, i) => row(String(i), `${i + 1}. ${s.voiceover || s.text}`, recs?.scenes[String(i)]))}
      {err && <div className="form-error">{err}</div>}
    </div>
  );
}

export function useMyVoice(poll = true) {
  const [st, setSt] = useState<MyVoiceStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const reload = useCallback(
    () =>
      api
        .myvoice()
        .then((s) => {
          setSt(s);
          setErr(null);
        })
        .catch((e: Error) => setErr(e.message)),
    [],
  );
  useEffect(() => {
    void reload();
  }, [reload]);
  const downloading = st?.download.status === "downloading";
  useEffect(() => {
    if (!poll || !downloading) return;
    const t = window.setInterval(() => void reload(), 800);
    return () => window.clearInterval(t);
  }, [poll, downloading, reload]);
  return { st, err, reload, setSt };
}

/** Страница «Мой голос»: модель переноса тембра, профили голоса. */
export default function MyVoicePage() {
  const { st, err, reload, setSt } = useMyVoice();
  const [name, setName] = useState("Мой голос");
  const [consent, setConsent] = useState(false);
  const [sample, setSample] = useState<{ b: Blob; name: string } | null>(null);
  const [dir, setDir] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  // после установки PyTorch статус обновляется сам
  const mods = useModuleInstaller(() => void reload());
  if (!st) return <div className="page pad">{err ?? "Нет связи с ядром"}</div>;
  const d = st.download;
  const cloneMod = modulesFor(mods.st, "Мой голос").find(
    (m) => (!!st.needs && !m.installed) || moduleNeedsAttention(m, mods.inst),
  );
  const create = () => {
    if (!sample) return;
    setBusy(true);
    api
      .createProfile(name, consent, sample.b, sample.name)
      .then(() => {
        setSample(null);
        setConsent(false);
        setMsg("Профиль создан. Выберите его в редакторе: «Голос» → «Тембр».");
        return reload();
      })
      .catch((e: Error) => setMsg(e.message))
      .finally(() => setBusy(false));
  };
  return (
    <div className="page pad">
      <h1>Мой голос</h1>
      <p className="lead">
        Два способа: записать озвучку своим голосом прямо в редакторе (шаг «Озвучка» → голос «Моя запись») или создать
        профиль голоса — тогда любой голос Piper или Silero будет звучать вашим тембром. Всё работает локально,
        образцы и профили хранятся только на этом компьютере.
      </p>
      {cloneMod ? (
        <ModuleInstallCard
          m={cloneMod}
          ctl={mods}
          title="Перенос тембра"
          text={`Для профилей голоса нужен модуль «${cloneMod.name}» — он ставится один раз, без командной строки`}
        />
      ) : (
        st.needs && <div className="notice error">Перенос тембра: {st.needs}</div>
      )}

      <div className="mv-grid">
      <section className="panel">
        <div className="panel-head">Модель переноса тембра · OpenVoice V2, MIT</div>
        <div className="panel-body mv-body">
        <div className="muted small">
          {formatMb(st.model_size_bytes)} · папка: {st.models_dir} · устройство: {st.device === "cuda" ? "видеокарта" : "процессор"}
        </div>
        {d.status === "downloading" && (
          <div className="bar">
            <div style={{ width: `${Math.round(d.progress * 100)}%` }} />
          </div>
        )}
        {d.status === "error" && <div className="form-error small">{d.error}</div>}
        <div className="row gap-s wrap">
          {!st.model_installed && d.status !== "downloading" && (
            <button className="btn primary small" onClick={() => api.myvoiceDownload().then(reload)}>
              Скачать модель
            </button>
          )}
          {st.model_installed && (
            <button
              className="btn ghost small"
              onClick={() => window.confirm("Удалить модель переноса тембра?") && api.myvoiceDeleteModel().then(setSt)}
            >
              Удалить модель
            </button>
          )}
          {st.cuda && (
            <label className="row gap-s small">
              <input
                type="checkbox"
                checked={st.use_gpu}
                onChange={(e) => void api.myvoiceSettings({ use_gpu: e.target.checked }).then(setSt)}
              />
              Использовать видеокарту (CUDA)
            </label>
          )}
        </div>
        <Field label="Папка для моделей" hint="Можно выбрать диск побольше, например D:\ClipFactoryModels. Модель нужно будет скачать заново.">
          <div className="row gap-s">
            <input value={dir ?? st.models_dir} onChange={(e) => setDir(e.target.value)} />
            <button
              className="btn ghost small"
              onClick={() =>
                api
                  .myvoiceSettings({ models_dir: (dir ?? st.models_dir) === st.default_models_dir ? "" : dir ?? "" })
                  .then((s) => {
                    setSt(s);
                    setDir(null);
                  })
                  .catch((e: Error) => setMsg(e.message))
              }
            >
              Сохранить
            </button>
          </div>
        </Field>
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">Профили голоса</div>
        <div className="panel-body mv-body">
        {st.profiles.length === 0 && <div className="muted small">Профилей пока нет.</div>}
        {st.profiles.map((p) => (
          <div key={p.id} className="row gap-s wrap mv-profile">
            <span className="voice-name">{p.name}</span>
            <span className="muted small">образец {p.sample_s} с</span>
            <button className="btn ghost small" onClick={() => void playUrl(api.profileSampleUrl(p.id))}>
              <Icon name="play" size={14} /> Образец
            </button>
            <button
              className="btn ghost small"
              onClick={() => window.confirm(`Удалить профиль «${p.name}»?`) && api.deleteProfile(p.id).then(reload)}
            >
              Удалить
            </button>
          </div>
        ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">Новый профиль</div>
        <div className="panel-body mv-body">
        <div className="muted small">
          Запишите или загрузите {st.sample_min_s}–{st.sample_max_s} секунд спокойной речи без музыки и шума.
        </div>
        <Field label="Название">
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <RecordControl onBlob={(b, n) => setSample({ b, name: n })} label="Записать образец" busy={busy} />
        {sample && <div className="muted small">Образец готов: {sample.name}</div>}
        <label className="row gap-s mv-consent">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          {st.consent_text}
        </label>
        <button
          className="btn primary"
          disabled={!sample || !consent || busy || !st.model_installed || !!st.needs}
          onClick={create}
        >
          {busy ? "Создаю…" : "Создать профиль"}
        </button>
        {!st.model_installed && <div className="muted small">Сначала скачайте модель.</div>}
        {msg && <div className="muted">{msg}</div>}
        </div>
      </section>
      </div>
    </div>
  );
}

// «Живые сцены»: выбор стиля ролика в инспекторе, ход рендера с этапами, облако и модули.
import { useEffect, useState } from "react";
import type { Project } from "./types";
import { Field } from "./ui";
import "./live.css";
import {
  LIVE_DEFAULT,
  WEB_OK,
  eta,
  gb,
  liveApi,
  type CloudStatus,
  type LiveJob,
  type LiveStatus,
  type ProjectLive,
} from "./liveApi";

type WithLive = Project & { live?: Partial<ProjectLive> };

const BACKENDS: [ProjectLive["backend"], string][] = [
  ["auto", "Авто: облако, если нет — локально"],
  ["local", "Локально (видеокарта)"],
  ["nvidia", "Облако NVIDIA"],
];
const LOOKS: [ProjectLive["look"], string][] = [
  ["character", "Как у персонажа"],
  ["cinematic", "Кино (реализм)"],
  ["anime", "Аниме"],
  ["cartoon3d", "3D-мультфильм"],
];

export function useLiveStatus(): [LiveStatus | null, () => void] {
  const [st, setSt] = useState<LiveStatus | null>(null);
  const load = () => void liveApi.status().then(setSt).catch(() => setSt(null));
  useEffect(load, []);
  return [st, load];
}

/** Инспектор → «Стиль ролика». */
export function LiveSection({ project, onProject }: { project: WithLive; onProject: (p: Project) => void }) {
  const [st] = useLiveStatus();
  const [err, setErr] = useState<string | null>(null);
  const live: ProjectLive = { ...LIVE_DEFAULT, ...(project.live ?? {}) };
  const save = (patch: Partial<ProjectLive>) =>
    liveApi
      .saveProjectLive(project.id, { ...live, ...patch })
      .then((p) => {
        onProject(p);
        setErr(null);
      })
      .catch((e: Error) => setErr(e.message));
  const can = !!st?.available;
  const backendOk = (b: ProjectLive["backend"]) =>
    !st ? false : b === "local" ? st.local_images : b === "nvidia" ? st.cloud_images : st.available;
  return (
    <div className="section">
      <div className="section-title">Стиль ролика</div>
      <div className="segmented">
        <button className={live.mode === "classic" ? "on" : ""} onClick={() => void save({ mode: "classic" })}>
          Обычный
        </button>
        <button
          className={live.mode === "live" ? "on" : ""}
          disabled={!can && live.mode !== "live"}
          title={can ? "Кадры с персонажем и губы под голос" : st?.reasons.join(" ") ?? "Проверяю…"}
          onClick={() => void save({ mode: "live" })}
        >
          Живые сцены
        </button>
      </div>
      {!can && st && (
        <div className="faint small">
          Недоступно: {st.reasons.join(" ")} Подробнее — «Настройки» → «Модули».
        </div>
      )}
      {live.mode === "live" && (
        <>
          <Field label="Где рисовать кадры">
            <select value={live.backend} onChange={(e) => void save({ backend: e.target.value as ProjectLive["backend"] })}>
              {BACKENDS.map(([k, v]) => (
                <option key={k} value={k} disabled={!backendOk(k)}>
                  {v}
                  {backendOk(k) ? "" : " — недоступно"}
                </option>
              ))}
            </select>
          </Field>
          {live.backend !== "nvidia" && <EngineField st={st} live={live} save={save} />}
          <Field label="Вид кадров">
            <select value={live.look} onChange={(e) => void save({ look: e.target.value as ProjectLive["look"] })}>
              {LOOKS.map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
          <label className="check-row" title={st?.local_lipsync ? "" : st?.lipsync_reason}>
            <input
              type="checkbox"
              checked={live.lipsync && !!st?.local_lipsync}
              disabled={!st?.local_lipsync}
              onChange={(e) => void save({ lipsync: e.target.checked })}
            />
            Губы под голос (MuseTalk, на своей видеокарте)
          </label>
          {!st?.local_lipsync && st && <div className="faint small">{st.lipsync_reason}</div>}
          <label className="check-row">
            <input type="checkbox" checked={live.captions} onChange={(e) => void save({ captions: e.target.checked })} />
            Субтитры по словам
          </label>
          <div className="faint small">
            Персонаж для кадров — из раздела выше. Кадры кэшируются: смена голоса или музыки их не перерисовывает.
            {live.backend !== "local" && " Облако NVIDIA по бесплатному ключу — только для личных проб, не для платной веб-версии."}
          </div>
        </>
      )}
      {err && <div className="form-error">{err}</div>}
    </div>
  );
}

const ENGINE_FALLBACK: Record<ProjectLive["engine"], string> = {
  sd15: "Быстро — SD 1.5",
  flux2_klein: "Высокое качество — FLUX.2 klein",
};

/** Движок кадров на своей видеокарте: размер скачивания и насколько медленнее. */
function EngineField({
  st,
  live,
  save,
}: {
  st: LiveStatus | null;
  live: ProjectLive;
  save: (p: Partial<ProjectLive>) => Promise<void>;
}) {
  const engines = st?.engines ?? [];
  const cur = engines.find((e) => e.id === live.engine);
  return (
    <>
      <Field label="Качество кадров (своя видеокарта)">
        <select value={live.engine} onChange={(e) => void save({ engine: e.target.value as ProjectLive["engine"] })}>
          {(engines.length ? engines.map((e) => e.id) : (["sd15", "flux2_klein"] as const)).map((id) => {
            const e = engines.find((x) => x.id === id);
            return (
              <option key={id} value={id}>
                {e?.name ?? ENGINE_FALLBACK[id]}
                {e ? ` · ${e.installed ? "скачано" : "скачать " + gb(e.size_bytes)}` : ""}
              </option>
            );
          })}
        </select>
      </Field>
      {cur && (
        <div className="faint small">
          {cur.quality}. {cur.speed}.{cur.memory ? ` ${cur.memory}.` : ""}
          {!cur.installed && ` Веса ≈${gb(cur.size_bytes)} — «Настройки» → «Модули».`}
        </div>
      )}
      {cur && !cur.available && cur.reason && (
        <div className="notice small">
          {cur.id === "flux2_klein"
            ? `Сейчас недоступно: ${cur.reason} Пока ролик будет нарисован в режиме «Быстро» (SD 1.5), если он скачан.`
            : cur.reason}
        </div>
      )}
    </>
  );
}

/** Шаг «Рендер»: этап, оценка времени, отмена, пояснение о запасном варианте. */
export function RenderProgress({ project, onChange }: { project: Project; onChange: () => void }) {
  const job = (project.job ?? null) as LiveJob | null;
  const [busy, setBusy] = useState(false);
  if (!job) return null;
  const running = job.status === "rendering" || job.status === "queued";
  return (
    <>
      {running && (job.stage || job.eta_s != null) && (
        <div className="muted small">
          {job.stage ?? "Рендер"}
          {job.eta_s != null ? ` · осталось ${eta(job.eta_s)} (оценка)` : ""}
        </div>
      )}
      {running && (
        <div className="row gap">
          <button
            className="btn ghost small"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              void liveApi
                .cancelJob(job.id)
                .then(onChange)
                .finally(() => setBusy(false));
            }}
          >
            Отменить
          </button>
        </div>
      )}
      {job.status === "cancelled" && <div className="muted small">Рендер отменён.</div>}
      {job.notice && !running && <div className="notice small">{job.notice}</div>}
    </>
  );
}

function Terms({ t }: { t: { license: string; license_url: string; web_ok: string; note: string } }) {
  return (
    <div className="faint small">
      <a href={t.license_url} target="_blank" rel="noreferrer">
        {t.license}
      </a>{" "}
      · <b className={t.web_ok === "no" ? "warn-text" : ""}>{WEB_OK[t.web_ok]}</b>. {t.note}
    </div>
  );
}

/** «Настройки» → «Облачные сервисы»: ключи Groq и NVIDIA, проверка моделей. */
export function CloudSection() {
  const [st, setSt] = useState<CloudStatus | null>(null);
  const [groq, setGroq] = useState("");
  const [nv, setNv] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    liveApi
      .cloud()
      .then(setSt)
      .catch(() => setSt(null));
  }, []);
  if (!st) return null;

  async function run(f: () => Promise<CloudStatus>, ok: string) {
    setBusy(true);
    setMsg(null);
    try {
      setSt(await f());
      setMsg({ ok: true, text: ok });
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }
  const storage =
    st.storage === "keyring"
      ? navigator.userAgent.includes("Linux")
        ? "в системном хранилище ключей (Secret Service)"
        : "в «Диспетчере учётных данных» Windows"
      : st.storage === "dpapi-file"
        ? "в зашифрованном файле (Windows DPAPI)"
        : "в локальном файле с доступом только для вас";
  return (
    <>
      <h3>Облачные сервисы (ключи)</h3>
      <div className="muted small">Ключи хранятся только на этом компьютере {storage} и уходят только своему сервису.</div>
      <Field label="Groq — ключ" hint={st.groq.key_set ? "Ключ сохранён. Введите новый, чтобы заменить." : "console.groq.com → API Keys"}>
        <input type="password" autoComplete="off" value={groq} placeholder={st.groq.key_set ? "••••••••" : "gsk_…"} onChange={(e) => setGroq(e.target.value)} />
      </Field>
      <div className="row gap">
        <button className="btn ghost small" disabled={busy || !groq.trim()} onClick={() => void run(() => liveApi.saveKeys({ groq: groq.trim() }), "Ключ Groq сохранён").then(() => setGroq(""))}>
          Сохранить
        </button>
        {st.groq.key_set && (
          <button className="btn ghost small" disabled={busy} onClick={() => void run(() => liveApi.saveKeys({ groq: "" }), "Ключ Groq удалён")}>
            Удалить ключ
          </button>
        )}
      </div>
      <label className="check-row">
        <input
          type="checkbox"
          checked={st.whisper_captions}
          disabled={!st.groq.key_set}
          onChange={(e) =>
            void liveApi.saveCloudSettings({ whisper_captions: e.target.checked }).then(() => liveApi.cloud().then(setSt))
          }
        />
        Groq Whisper: точное время слов для субтитров «Живых сцен» (звук сцен отправляется в Groq)
      </label>
      <Terms t={st.groq.terms} />

      <Field label="NVIDIA (build.nvidia.com) — ключ" hint={st.nvidia.key_set ? "Ключ сохранён. Введите новый, чтобы заменить." : "build.nvidia.com → Get API Key"}>
        <input type="password" autoComplete="off" value={nv} placeholder={st.nvidia.key_set ? "••••••••" : "nvapi-…"} onChange={(e) => setNv(e.target.value)} />
      </Field>
      <div className="row gap">
        <button className="btn ghost small" disabled={busy || !nv.trim()} onClick={() => void run(() => liveApi.saveKeys({ nvidia: nv.trim() }), "Ключ NVIDIA сохранён").then(() => setNv(""))}>
          Сохранить
        </button>
        <button className="btn small" disabled={busy || !st.nvidia.key_set} onClick={() => void run(() => liveApi.nvidiaCheck(), "Проверка завершена")}>
          {busy ? "Проверяю…" : "Проверить ключ"}
        </button>
        {st.nvidia.key_set && (
          <button className="btn ghost small" disabled={busy} onClick={() => void run(() => liveApi.saveKeys({ nvidia: "" }), "Ключ NVIDIA удалён")}>
            Удалить ключ
          </button>
        )}
      </div>
      <div className="stack">
        {st.nvidia.image_models.map((m) => (
          <label key={m.id} className="nv-row">
            <input
              type="radio"
              name="nv-image"
              disabled={!m.available}
              checked={st.nvidia.image_model === m.id}
              onChange={() =>
                void liveApi.saveCloudSettings({ nvidia_image_model: m.id }).then(() => liveApi.cloud().then(setSt))
              }
            />
            <span>
              {m.name}{" "}
              <span className={"pill " + (m.available ? "pill-done" : m.available === false ? "pill-error" : "")}>
                {m.available ? "отвечает" : m.available === false ? "недоступна" : "не проверена"}
              </span>
              {m.error && <span className="faint small"> {m.error}</span>}
            </span>
          </label>
        ))}
      </div>
      <Terms t={st.nvidia.terms} />
      {msg && <div className={msg.ok ? "ok-msg" : "form-error"}>{msg.text}</div>}
    </>
  );
}

/** «Модули»: видеокарта и наборы весов «Живых сцен». */
export function LiveModulesSection() {
  const [st, load] = useLiveStatus();
  const [err, setErr] = useState<string | null>(null);
  const downloading = st?.packs_detail.some((p) => p.download.status === "downloading");
  useEffect(() => {
    if (!downloading) return;
    const t = window.setInterval(load, 1500);
    return () => window.clearInterval(t);
  }, [downloading, load]);
  if (!st) return null;
  const g = st.gpu_profile;
  return (
    <>
      <h3>Видеокарта</h3>
      <div className="card">
        <div className="card-body">
          <div className="row gap" style={{ justifyContent: "space-between" }}>
            <span className="card-title">{g.gpu.name || "NVIDIA не найдена"}</span>
            <span className={"pill " + (g.local_ok ? "pill-done" : "pill-queued")}>
              {g.id === "none" ? "без локальных «Живых сцен»" : g.id === "4gb" ? "профиль 4 ГБ" : "профиль 6 ГБ+"}
            </span>
          </div>
          <div className="card-meta">
            {g.title}
            {g.gpu.driver ? ` · драйвер ${g.gpu.driver}` : ""}
          </div>
          <ul className="small muted" style={{ margin: "4px 0 0 18px", padding: 0 }}>
            {g.works.map((s) => (
              <li key={s}>{s}</li>
            ))}
            {g.limits.map((s) => (
              <li key={s} className="faint">
                {s}
              </li>
            ))}
            {g.speed.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
          {g.warnings.map((w) => (
            <div key={w} className="notice small">
              {w}
            </div>
          ))}
          <div className="row gap">
            <button className="btn ghost small" onClick={() => void liveApi.gpu(true).then(load)}>
              Определить заново
            </button>
          </div>
        </div>
      </div>
      <h3>Веса «Живых сцен»</h3>
      <div className="muted small">
        Качаются по требованию в папку данных: {st.models_dir}. Загрузка продолжается с места обрыва, файлы сверяются по
        sha256. {st.deps ? "" : "Сначала установите модуль «Живые сцены» выше."}
      </div>
      {st.packs_detail.map((p) => {
        const d = p.download;
        const busy = d.status === "downloading";
        return (
          <div key={p.id} className="card" style={{ marginTop: 8 }}>
            <div className="card-body">
              <div className="row gap" style={{ justifyContent: "space-between" }}>
                <span className="card-title">{p.name}</span>
                <span className={"pill " + (p.installed ? "pill-done" : "pill-queued")}>
                  {p.installed ? "Скачано" : busy ? `${Math.round(d.progress * 100)}%` : gb(p.size_bytes)}
                </span>
              </div>
              <div className="card-meta">{p.purpose}</div>
              {busy && (
                <>
                  <div className="bar">
                    <div style={{ width: `${Math.round(d.progress * 100)}%` }} />
                  </div>
                  <div className="faint small">
                    {gb(d.done_bytes ?? 0)} из {gb(d.total_bytes || p.size_bytes)}
                    {d.speed_bps ? ` · ${gb(d.speed_bps)}/с` : ""}
                    {d.eta_s != null ? ` · осталось ${eta(d.eta_s)}` : " · оцениваю время…"}
                  </div>
                </>
              )}
              {d.status === "cancelled" && !p.installed && (
                <div className="faint small">Загрузка остановлена — скачанное сохранено, можно продолжить.</div>
              )}
              {d.status === "error" && <div className="form-error">{d.error} — нажмите «Продолжить загрузку».</div>}
              <table className="small lic-table">
                <tbody>
                  {p.models.map((m) => (
                    <tr key={m.id}>
                      <td>{m.name}</td>
                      <td className="faint">{gb(m.size_bytes)}</td>
                      <td>
                        <a href={m.license_url} target="_blank" rel="noreferrer">
                          {m.license}
                        </a>
                      </td>
                      <td className={m.web_ok === "no" ? "warn-text" : "faint"} title={m.note}>
                        {WEB_OK[m.web_ok]}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="row gap">
                {!p.installed && (
                  <button
                    className="btn small"
                    disabled={busy}
                    onClick={() =>
                      void liveApi
                        .download(p.id)
                        .then(() => {
                          setErr(null);
                          load();
                        })
                        .catch((e: Error) => setErr(e.message))
                    }
                  >
                    {p.have_bytes > 0 ? `Продолжить загрузку (${gb(p.size_bytes - p.have_bytes)})` : `Скачать ${gb(p.size_bytes)}`}
                  </button>
                )}
                {busy && (
                  <button
                    className="btn ghost small"
                    onClick={() =>
                      void liveApi
                        .cancelDownload(p.id)
                        .then(load)
                        .catch((e: Error) => setErr(e.message))
                    }
                  >
                    Отменить
                  </button>
                )}
                {(p.installed || p.have_bytes > 0) && !busy && (
                  <button className="btn ghost small" onClick={() => void liveApi.remove(p.id).then(load)}>
                    Удалить
                  </button>
                )}
              </div>
            </div>
          </div>
        );
      })}
      {st.cloud_terms.map((t) => (
        <div key={t.name} className="faint small" style={{ marginTop: 8 }}>
          <b>{t.name}:</b> <Terms t={t} />
        </div>
      ))}
      {err && <div className="form-error">{err}</div>}
    </>
  );
}

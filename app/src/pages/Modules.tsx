// Разделы настроек для приложения на Windows и Linux: «Обновления», «Папка данных» и «Модули».
// Отдельный файл, чтобы не мешать редизайну страницы настроек.
import { useEffect, useState } from "react";
import { desktop, examplePath, isDesktop, type DesktopInfo, type UpdateCheck } from "../desktop";
import { ModuleInstallBody, ModulePill, useModuleInstaller } from "../moduleInstall";
import { api } from "../api";
import type { AsrStatus } from "../types";
import { Field } from "../ui";
import { LiveModulesSection } from "../live";
import { MotionSection } from "../motion";

export function UpdatesSection() {
  const [info, setInfo] = useState<DesktopInfo | null>(null);
  const [check, setCheck] = useState<UpdateCheck | null>(null);
  const [busy, setBusy] = useState<"check" | "install" | null>(null);
  const [error, setError] = useState("");

  async function runCheck() {
    setBusy("check");
    setError("");
    try {
      setCheck(await desktop.checkUpdate());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  useEffect(() => {
    if (!isDesktop()) return;
    desktop
      .info()
      .then((i) => {
        setInfo(i);
        if (i.updates_configured) void runCheck();
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  if (!isDesktop()) return null;

  async function install() {
    setBusy("install");
    setError("");
    try {
      await desktop.installUpdate(); // при успехе программа перезапустится сама
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  }

  return (
    <>
      <h3>Обновления</h3>
      <div className="muted small">
        Версия <b>{info?.version ?? "…"}</b>
        {info && !info.updates_configured && " · обновления в этой сборке не настроены"}
      </div>
      {check?.available && (
        <div className="ok-msg">
          Доступна версия {check.version}
          {check.notes ? `: ${check.notes}` : ""}
        </div>
      )}
      {check && !check.available && <div className="muted small">Установлена последняя версия.</div>}
      {check?.available && info?.self_update === false && (
        <div className="muted small">
          Пакет .deb обновляется новым пакетом: скачайте его со страницы релизов и выполните{" "}
          <code>sudo apt install ./clip-factory_{check.version}_amd64.deb</code>
        </div>
      )}
      {info?.updates_configured && (
        <div className="row gap">
          {check?.available && info.self_update !== false ? (
            <button className="btn primary" disabled={!!busy} onClick={() => void install()}>
              {busy === "install" ? "Скачиваю и ставлю…" : "Обновить и перезапустить"}
            </button>
          ) : (
            <button className="btn ghost" disabled={!!busy} onClick={() => void runCheck()}>
              {busy === "check" ? "Проверяю…" : "Проверить обновления"}
            </button>
          )}
        </div>
      )}
      {busy === "install" && (
        <div className="muted small">Проекты и настройки сохранятся: обновляется только программа.</div>
      )}
      {error && <div className="form-error">{error}</div>}
    </>
  );
}

export function AsrSection() {
  const [st, setSt] = useState<AsrStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () =>
    api
      .asr()
      .then(setSt)
      .catch((e: Error) => setErr(e.message));
  useEffect(() => {
    void load();
  }, []);
  async function save(patch: Partial<Pick<AsrStatus, "local" | "model">>) {
    if (!st) return;
    setErr(null);
    try {
      await api.saveSettings({ asr: { local: st.local, model: st.model, ...patch } });
      await load();
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <>
      <h3>Субтитры по словам</h3>
      <div className="muted small">
        Точное время каждого слова: речь распознаётся на компьютере, на экран идут слова сценария. Без интернета и
        ключей; иначе время рассчитывается по длине слов (или через Groq, если он включён в «Облачных сервисах»).
      </div>
      {err && <div className="form-error">{err}</div>}
      {st && (
        <>
          <label className="row gap small" style={{ alignItems: "center" }}>
            <input
              type="checkbox"
              checked={st.local}
              disabled={!st.installed && !st.local}
              onChange={(e) => void save({ local: e.target.checked })}
            />
            Распознавать речь на компьютере (Whisper)
          </label>
          {!st.installed && (
            <div className="faint small">Сначала установите модуль «Whisper на компьютере» в разделе «Модули».</div>
          )}
          <Field label="Модель" hint="Скачивается сама при первом ролике. «small» точнее, «base» быстрее и легче.">
            <select
              value={st.model}
              onChange={(e) => void save({ model: e.target.value as AsrStatus["model"] })}
            >
              {st.models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.id} · {m.size}
                  {m.downloaded ? " · скачана" : ""}
                </option>
              ))}
            </select>
          </Field>
        </>
      )}
    </>
  );
}

export function DataFolderSection() {
  const [info, setInfo] = useState<DesktopInfo | null>(null);
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!isDesktop()) return;
    desktop
      .info()
      .then((i) => {
        setInfo(i);
        setPath(i.custom_data_dir ? i.data_dir : "");
      })
      .catch((e: Error) => setMsg({ ok: false, text: e.message }));
  }, []);

  if (!isDesktop()) return null;

  async function apply(p: string | null) {
    setBusy(true);
    setMsg({ ok: true, text: "Перезапускаю ядро…" });
    try {
      const i = await desktop.setDataDir(p);
      setInfo(i);
      setMsg({ ok: true, text: "Готово. Обновляю окно…" });
      setTimeout(() => window.location.reload(), 600);
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h3>Папка с роликами и проектами</h3>
      <div className="muted small">
        Проекты, ролики, голоса, музыка и модули. Сейчас: <b>{info?.data_dir ?? "…"}</b>
      </div>
      <Field
        label="Своя папка"
        hint={`Пусто — по умолчанию (${info?.default_data_dir ?? "…"}). ${info?.os === "linux" ? "Можно выбрать другой диск или раздел." : "Для маленького SSD выберите диск D:."} Старые данные не переносятся сами — скопируйте папку вручную.`}
      >
        <input value={path} placeholder={examplePath(info)} onChange={(e) => setPath(e.target.value)} />
      </Field>
      <div className="row gap">
        <button className="btn primary" disabled={busy} onClick={() => void apply(path.trim() || null)}>
          Применить
        </button>
        {info?.custom_data_dir && (
          <button className="btn ghost" disabled={busy} onClick={() => void apply(null)}>
            По умолчанию
          </button>
        )}
        <button className="btn ghost" onClick={() => void desktop.openFolder("data")}>
          Открыть папку
        </button>
        <button className="btn ghost" onClick={() => void desktop.openFolder("logs")}>
          Журналы
        </button>
      </div>
      {msg && <div className={msg.ok ? "ok-msg" : "form-error"}>{msg.text}</div>}
    </>
  );
}

/** Понятные названия и одна строка «что даёт и что нужно» для известных модулей; технические подробности — под «Подробнее». */
const FRIENDLY: Record<string, { title: string; line: string }> = {
  torch: { title: "Нейросетевые голоса", line: "Голоса Silero и «Мой голос». Работает на процессоре, ≈1 ГБ." },
  whisper: { title: "Точные субтитры", line: "Распознаёт речь на компьютере, без интернета. ≈120 МБ + модель до 465 МБ." },
  live: {
    title: "Живые сцены",
    line: "Кадры рисует видеокарта NVIDIA — нужна видеокарта от 4 ГБ. ≈3 ГБ + модели ≈4–5 ГБ.",
  },
  "live-hq": { title: "Живые сцены — высокое качество", line: "Красивее, но медленнее. Нужен модуль «Живые сцены», ≈5 ГБ." },
  "motion-hyperframes": { title: "Анимированные вставки", line: "Моушн-графика в роликах (HyperFrames). ≈250 МБ с браузером." },
  "motion-remotion": { title: "Анимированные вставки (Remotion)", line: "Другой движок моушн-графики. ≈350 МБ с браузером." },
};

export function ModulesSection() {
  const ctl = useModuleInstaller();
  const { st, err } = ctl;

  return (
    <>
      <h3>Дополнения (модули)</h3>
      <div className="muted small">
        Тяжёлые дополнения не входят в установщик и ставятся отдельно. Папка модулей: {st?.modules_dir ?? "…"}
      </div>
      {err && <div className="form-error">{err}</div>}
      {st?.modules.map((m) => {
        const f = FRIENDLY[m.id];
        return (
          <div key={m.id} className="card module-card" style={{ marginTop: 8 }}>
            <div className="card-body">
              <div className="row gap" style={{ justifyContent: "space-between" }}>
                <span className="card-title">{f?.title ?? m.name}</span>
                <ModulePill m={m} inst={ctl.inst} />
              </div>
              <div className="muted">{f?.line ?? `${m.purpose}${m.size_hint ? ` · ${m.size_hint}` : ""}`}</div>
              {f && (
                <details className="tech">
                  <summary>Подробнее</summary>
                  <div className="faint small">
                    {m.name}. {m.purpose}
                    {m.size_hint ? ` · ${m.size_hint}` : ""}
                  </div>
                  {m.notes?.map((n) => (
                    <div key={n} className="faint small">
                      {n}
                    </div>
                  ))}
                </details>
              )}
              {!f &&
                m.notes?.map((n) => (
                  <div key={n} className="faint small">
                    {n}
                  </div>
                ))}
              <ModuleInstallBody m={m} ctl={ctl} showError={false} />
            </div>
          </div>
        );
      })}
      <div className="row gap" style={{ marginTop: 8 }}>
        <button className="btn ghost small" onClick={() => void ctl.load(true)}>
          Проверить снова
        </button>
        {isDesktop() && (
          <button
            className="btn ghost small"
            onClick={() =>
              void desktop
                .restartCore()
                .then(() => ctl.load())
                .catch((e: Error) => ctl.setErr(e.message))
            }
          >
            Перезапустить ядро
          </button>
        )}
      </div>
    </>
  );
}

export default function DesktopSettings() {
  return (
    <>
      <UpdatesSection />
      <DataFolderSection />
      <AsrSection />
      <ModulesSection />
      <MotionSection />
      <LiveModulesSection />
    </>
  );
}

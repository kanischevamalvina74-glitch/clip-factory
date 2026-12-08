// Разделы настроек для приложения на Windows: «Обновления», «Папка данных» и «Модули».
// Отдельный файл, чтобы не мешать редизайну страницы настроек.
import { useEffect, useState } from "react";
import {
  cancelModuleInstall,
  desktop,
  fetchModules,
  installModule,
  isDesktop,
  moduleInstallState,
  type DesktopInfo,
  type ModuleInfo,
  type ModuleInstallState,
  type ModulesStatus,
  type UpdateCheck,
} from "../desktop";
import { api } from "../api";
import type { AsrStatus } from "../types";
import { Field } from "../ui";
import { LiveModulesSection } from "../live";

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
      {info?.updates_configured && (
        <div className="row gap">
          {check?.available ? (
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
        ключей; иначе время рассчитывается по длине слов (или через Groq, если он включён в «Облаке»).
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

function InstallState({
  m,
  inst,
  onRestart,
}: {
  m: ModuleInfo;
  inst: ModuleInstallState | null;
  onRestart?: () => void;
}) {
  const restartBtn = onRestart && (
    <button className="btn small primary" onClick={onRestart}>
      Перезапустить
    </button>
  );
  // скачан в отдельную папку (файлы были заняты) — закончится при перезапуске
  if (inst?.module === m.id && inst.status === "restart")
    return (
      <div className="row gap" style={{ alignItems: "center" }}>
        <span className="ok-msg">{inst.message}</span>
        {restartBtn}
      </div>
    );
  if (m.pending_restart && (!inst || inst.module !== m.id || inst.status === "idle"))
    return (
      <div className="row gap" style={{ alignItems: "center" }}>
        <span className="ok-msg">Модуль скачан. Перезапустите Clip Factory, чтобы закончить установку.</span>
        {restartBtn}
      </div>
    );
  if (!inst || inst.module !== m.id || inst.status === "idle") return null;
  const last = inst.log[inst.log.length - 1];
  if (inst.status === "running")
    return (
      <div className="small muted">
        {inst.steps > 1 && `Шаг ${inst.step} из ${inst.steps}. `}
        {inst.message}
        {last && last !== inst.message && <div className="faint" style={{ wordBreak: "break-all" }}>{last}</div>}
      </div>
    );
  if (inst.status === "error") return <div className="form-error">{inst.error}</div>;
  if (inst.status === "cancelled") return <div className="small muted">Установка отменена.</div>;
  return (
    <div className="ok-msg">
      {inst.message}.
      {inst.needs_restart && (
        <>
          {" "}
          Перезапустите ядро, чтобы модуль подхватился.{" "}
          {onRestart && (
            <button className="btn small ghost" onClick={onRestart}>
              Перезапустить ядро
            </button>
          )}
        </>
      )}
    </div>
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
      <h3>Папка данных</h3>
      <div className="muted small">
        Проекты, ролики, голоса, музыка и модули. Сейчас: <b>{info?.data_dir ?? "…"}</b>
      </div>
      <Field
        label="Своя папка"
        hint={`Пусто — по умолчанию (${info?.default_data_dir ?? "…"}). Для маленького SSD выберите диск D:. Старые данные не переносятся сами — скопируйте папку вручную.`}
      >
        <input value={path} placeholder="D:\ClipFactory\data" onChange={(e) => setPath(e.target.value)} />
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

export function ModulesSection() {
  const [st, setSt] = useState<ModulesStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [inst, setInst] = useState<ModuleInstallState | null>(null);
  const running = inst?.status === "running";

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => {
      void moduleInstallState()
        .then((s) => {
          setInst(s);
          if (s.status !== "running") void load();
        })
        .catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(id);
  }, [running]);

  async function install(id: string) {
    setErr(null);
    try {
      setInst(await installModule(id));
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  async function restartCore() {
    try {
      await desktop.restartCore();
      setInst(null);
      await load();
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  const load = (refresh = false) =>
    fetchModules(refresh)
      .then((s) => {
        setSt(s);
        if (s.install && s.install.status !== "idle") setInst((cur) => cur ?? s.install!);
        setErr(null);
      })
      .catch((e: Error) => setErr(e.message));

  useEffect(() => {
    void load();
  }, []);

  async function copy(id: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(id);
      setTimeout(() => setCopied(null), 1500);
    } catch {
      /* буфер обмена недоступен — команду можно выделить вручную */
    }
  }

  return (
    <>
      <h3>Модули</h3>
      <div className="muted small">
        Тяжёлые дополнения не входят в установщик и ставятся отдельно. Папка модулей: {st?.modules_dir ?? "…"}
      </div>
      {err && <div className="form-error">{err}</div>}
      {st?.modules.map((m) => (
        <div key={m.id} className="card" style={{ marginTop: 8 }}>
          <div className="card-body">
            <div className="row gap" style={{ justifyContent: "space-between" }}>
              <span className="card-title">{m.name}</span>
              {m.pending_restart || (inst?.module === m.id && inst.status === "restart") ? (
                <span className="pill pill-rendering">Нужен перезапуск</span>
              ) : (
                <span className={"pill " + (m.installed ? "pill-done" : "pill-queued")}>
                  {m.installed ? "Установлен" : "Не установлен"}
                </span>
              )}
            </div>
            <div className="card-meta">
              {m.purpose}
              {m.size_hint ? ` · ${m.size_hint}` : ""}
            </div>
            {m.notes?.map((n) => (
              <div key={n} className="faint small">
                {n}
              </div>
            ))}
            <InstallState m={m} inst={inst} onRestart={isDesktop() ? () => void restartCore() : undefined} />
            {!m.installed && !m.pending_restart && m.install?.auto_install && (
              <div className="row gap">
                <button
                  className="btn small primary"
                  disabled={running}
                  onClick={() => void install(m.id)}
                >
                  Установить{m.size_hint ? ` (${m.size_hint})` : ""}
                </button>
                {running && inst?.module === m.id && (
                  <button className="btn small ghost" onClick={() => void cancelModuleInstall().then(setInst)}>
                    Отменить
                  </button>
                )}
              </div>
            )}
            {!m.installed && !m.pending_restart && m.install && !m.install.auto_install && (
              <>
                <ol className="small muted" style={{ margin: "4px 0 0 18px", padding: 0 }}>
                  {m.install.steps.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ol>
                {/* по одной команде на строку: « && » не работает в Windows PowerShell 5.1 */}
                <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  {(m.install.commands?.length ? m.install.commands : m.install.command.split("\n")).map((c, i) => (
                    <code
                      key={i}
                      style={{ userSelect: "text", whiteSpace: "pre-wrap", wordBreak: "break-all", fontSize: 12, display: "block" }}
                    >
                      {c}
                    </code>
                  ))}
                </div>
                <div className="row gap">
                  <button className="btn small ghost" onClick={() => void copy(m.id, m.install!.command)}>
                    {copied === m.id
                      ? "Скопировано"
                      : (m.install.commands?.length ?? 1) > 1
                        ? "Скопировать команды"
                        : "Скопировать команду"}
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      ))}
      <div className="row gap" style={{ marginTop: 8 }}>
        <button className="btn ghost small" onClick={() => void load(true)}>
          Проверить снова
        </button>
        {isDesktop() && (
          <button
            className="btn ghost small"
            onClick={() =>
              void desktop
                .restartCore()
                .then(() => load())
                .catch((e: Error) => setErr(e.message))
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
      <LiveModulesSection />
    </>
  );
}

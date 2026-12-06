// Разделы настроек для приложения на Windows: «Папка данных» и «Модули».
// Отдельный файл, чтобы не мешать редизайну страницы настроек.
import { useEffect, useState } from "react";
import { desktop, fetchModules, isDesktop, type DesktopInfo, type ModulesStatus } from "../desktop";
import { Field } from "../ui";
import { LiveModulesSection } from "../live";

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

  const load = () =>
    fetchModules()
      .then((s) => {
        setSt(s);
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
              <span className={"pill " + (m.installed ? "pill-done" : "pill-queued")}>
                {m.installed ? "Установлен" : "Не установлен"}
              </span>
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
            {!m.installed && m.install && (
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
        <button className="btn ghost small" onClick={() => void load()}>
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
      <DataFolderSection />
      <ModulesSection />
      <LiveModulesSection />
    </>
  );
}

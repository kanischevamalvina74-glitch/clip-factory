// Установка модулей одной кнопкой: общий хук и карточка. Используется на экранах «Модули», «Голоса» и «Мой голос».
// Ядро ставит один модуль за раз, поэтому состояние установки общее для всех карточек на экране.
import { useCallback, useEffect, useRef, useState } from "react";
import {
  cancelModuleInstall,
  desktop,
  fetchModules,
  installModule,
  isDesktop,
  moduleInstallState,
  type ModuleInfo,
  type ModuleInstallState,
  type ModulesStatus,
} from "./desktop";

export interface ModuleInstaller {
  st: ModulesStatus | null;
  inst: ModuleInstallState | null;
  err: string | null;
  /** Для какого модуля ошибка (null — ошибка загрузки списка). */
  errModule: string | null;
  running: boolean;
  install: (id: string) => Promise<void>;
  cancel: () => Promise<void>;
  /** Перезапуск ядра через оболочку Tauri; в браузере недоступен. */
  restart?: () => void;
  load: (refresh?: boolean) => Promise<void>;
  setErr: (e: string | null) => void;
}

/**
 * Список модулей и ход установки. onChange вызывается, когда установка закончилась (успешно или нет)
 * и после перезапуска ядра — экран может обновить свои данные (например, список голосов).
 */
export function useModuleInstaller(onChange?: () => void): ModuleInstaller {
  const [st, setSt] = useState<ModulesStatus | null>(null);
  const [err, setErrState] = useState<string | null>(null);
  const [errModule, setErrModule] = useState<string | null>(null);
  const [inst, setInst] = useState<ModuleInstallState | null>(null);
  const running = inst?.status === "running";
  const changed = useRef(onChange);
  changed.current = onChange;

  const errFor = useRef<string | null>(null);
  const setErr = useCallback((e: string | null, mod: string | null = null) => {
    errFor.current = e ? mod : null;
    setErrState(e);
    setErrModule(e ? mod : null);
  }, []);

  const load = useCallback(
    (refresh = false) =>
      fetchModules(refresh)
        .then((s) => {
          setSt(s);
          if (s.install && s.install.status !== "idle")
            setInst((cur) => cur ?? s.install!);
          // ошибку запуска установки оставляем видимой, пропавшую ошибку списка — убираем
          if (errFor.current === null) setErr(null);
        })
        .catch((e: Error) => setErr(e.message)),
    [setErr],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => {
      void moduleInstallState()
        .then((s) => {
          setInst(s);
          if (s.status !== "running") {
            void load();
            changed.current?.();
          }
        })
        .catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(id);
  }, [running, load]);

  async function install(id: string) {
    setErr(null);
    try {
      setInst(await installModule(id));
    } catch (e) {
      setErr((e as Error).message, id);
      // например, Python пропал: ядро заново ищет его и отдаёт команду для ручной установки
      void load(true);
    }
  }

  async function cancel() {
    try {
      setInst(await cancelModuleInstall());
    } catch (e) {
      setErr((e as Error).message, inst?.module ?? null);
    }
  }

  async function restartCore() {
    try {
      await desktop.restartCore();
      setInst(null);
      await load();
      changed.current?.();
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return {
    st,
    inst,
    err,
    errModule,
    running,
    install,
    cancel,
    restart: isDesktop() ? () => void restartCore() : undefined,
    load,
    setErr: (e) => setErr(e),
  };
}

/** Модуль скачан в отдельную папку и ждёт перезапуска. */
export function waitsRestart(
  m: ModuleInfo,
  inst: ModuleInstallState | null,
): boolean {
  return (
    !!m.pending_restart || (inst?.module === m.id && inst.status === "restart")
  );
}

/** Модуль нужно показать на экране функции: не установлен, ставится или ждёт перезапуска. */
export function moduleNeedsAttention(
  m: ModuleInfo,
  inst: ModuleInstallState | null,
): boolean {
  if (!m.installed || waitsRestart(m, inst)) return true;
  if (inst?.module !== m.id) return false;
  // установлен и работает без перезапуска — карточка больше не нужна; иначе показываем, что делать дальше
  return (
    inst.status !== "idle" && !(inst.status === "done" && !inst.needs_restart)
  );
}

export function ModulePill({
  m,
  inst,
}: {
  m: ModuleInfo;
  inst: ModuleInstallState | null;
}) {
  if (waitsRestart(m, inst))
    return <span className="pill pill-rendering">Нужен перезапуск</span>;
  return (
    <span className={"pill " + (m.installed ? "pill-done" : "pill-queued")}>
      {m.installed ? "Установлен" : "Не установлен"}
    </span>
  );
}

/** Ход установки, ошибка, готово, «нужен перезапуск». */
export function ModuleInstallProgress({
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
  if (
    m.pending_restart &&
    (!inst || inst.module !== m.id || inst.status === "idle")
  )
    return (
      <div className="row gap" style={{ alignItems: "center" }}>
        <span className="ok-msg">
          Модуль скачан. Перезапустите Clip Factory, чтобы закончить установку.
        </span>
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
        {last && last !== inst.message && (
          <div className="faint" style={{ wordBreak: "break-all" }}>
            {last}
          </div>
        )}
      </div>
    );
  if (inst.status === "error")
    return <div className="form-error">{inst.error}</div>;
  if (inst.status === "cancelled")
    return <div className="small muted">Установка отменена.</div>;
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

/** Кнопка «Установить» с отменой или, если Python не найден, команда для ручной установки с копированием. */
export function ModuleInstallActions({
  m,
  ctl,
  withName = false,
}: {
  m: ModuleInfo;
  ctl: ModuleInstaller;
  /** «Установить PyTorch (CPU) (≈1 ГБ)» вместо «Установить (≈1 ГБ)». */
  withName?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const { inst, running } = ctl;
  if (m.installed || m.pending_restart || !m.install) return null;
  const ins = m.install;

  async function copy() {
    try {
      await navigator.clipboard.writeText(ins.command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* буфер обмена недоступен — команду можно выделить вручную */
    }
  }

  if (ins.auto_install)
    return (
      <div className="row gap">
        <button
          className="btn small primary"
          disabled={running}
          onClick={() => void ctl.install(m.id)}
        >
          Установить{withName ? ` ${m.name}` : ""}
          {m.size_hint ? ` (${shortSize(m.size_hint)})` : ""}
        </button>
        {running && inst?.module === m.id && (
          <button className="btn small ghost" onClick={() => void ctl.cancel()}>
            Отменить
          </button>
        )}
      </div>
    );

  const commands = ins.commands?.length
    ? ins.commands
    : ins.command.split("\n");
  return (
    <>
      <ol
        className="small muted"
        style={{ margin: "4px 0 0 18px", padding: 0 }}
      >
        {ins.steps.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ol>
      {/* по одной команде на строку: « && » не работает в Windows PowerShell 5.1 */}
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        {commands.map((c, i) => (
          <code
            key={i}
            style={{
              userSelect: "text",
              whiteSpace: "pre-wrap",
              wordBreak: "break-all",
              fontSize: 12,
              display: "block",
            }}
          >
            {c}
          </code>
        ))}
      </div>
      <div className="row gap">
        <button className="btn small ghost" onClick={() => void copy()}>
          {copied
            ? "Скопировано"
            : commands.length > 1
              ? "Скопировать команды"
              : "Скопировать команду"}
        </button>
      </div>
    </>
  );
}

/** Состояние + действия одного модуля (без рамки карточки). */
export function ModuleInstallBody({
  m,
  ctl,
  withName = false,
  showError = true,
}: {
  m: ModuleInfo;
  ctl: ModuleInstaller;
  withName?: boolean;
  /** Показывать ошибку запуска установки этого модуля внутри карточки. */
  showError?: boolean;
}) {
  return (
    <>
      <ModuleInstallProgress m={m} inst={ctl.inst} onRestart={ctl.restart} />
      {showError && ctl.err && ctl.errModule === m.id && (
        <div className="form-error">{ctl.err}</div>
      )}
      <ModuleInstallActions m={m} ctl={ctl} withName={withName} />
    </>
  );
}

/**
 * Карточка модуля для экрана функции: зачем он нужен, кнопка установки, ход, перезапуск.
 * compact — узкая плашка вверху экрана.
 */
export function ModuleInstallCard({
  m,
  ctl,
  title,
  text,
  compact = false,
}: {
  m: ModuleInfo;
  ctl: ModuleInstaller;
  title?: string;
  text?: string;
  compact?: boolean;
}) {
  if (compact)
    return (
      <div className="notice module-banner" role="status">
        <div
          className="row gap"
          style={{ justifyContent: "space-between", alignItems: "center" }}
        >
          <span>{text ?? `Нужен модуль «${m.name}».`}</span>
          <ModulePill m={m} inst={ctl.inst} />
        </div>
        <ModuleInstallBody m={m} ctl={ctl} withName />
      </div>
    );
  return (
    <div className="card module-card">
      <div className="card-body">
        <div className="row gap" style={{ justifyContent: "space-between" }}>
          <span className="card-title">{title ?? m.name}</span>
          <ModulePill m={m} inst={ctl.inst} />
        </div>
        <div className="card-meta">
          {text ?? m.purpose}
          {m.size_hint ? ` · ${m.size_hint}` : ""}
        </div>
        <ModuleInstallBody m={m} ctl={ctl} withName />
      </div>
    </div>
  );
}

/** Модули, без которых не работает функция: по полю used_by («Голоса Silero», «Мой голос»…). */
export function modulesFor(
  st: ModulesStatus | null,
  feature: string,
): ModuleInfo[] {
  return (
    st?.modules.filter((m) => m.used_by.some((u) => u.includes(feature))) ?? []
  );
}

/** Короткий размер для кнопки: «≈3 ГБ (PyTorch с CUDA) + веса…» → «≈3 ГБ». Полный — в описании модуля. */
export function shortSize(hint: string): string {
  return hint.split(/\s\+\s|\s\(/)[0].trim();
}

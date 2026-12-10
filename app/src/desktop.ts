// Связь с оболочкой Tauri (установщик Windows, AppImage и .deb для Linux). В браузере всё это просто недоступно.
import { CORE_URL } from "./api";
import { IS_REMOTE } from "./remote";

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function tauriInvoke(): Invoke | null {
  const t = (window as unknown as { __TAURI__?: { core?: { invoke?: Invoke } } }).__TAURI__;
  return t?.core?.invoke ?? null;
}

// Android-«пульт» тоже приложение Tauri, но ядра у него нет: разделы ПК (папка данных, обновления) не показываем.
export const isDesktop = (): boolean => tauriInvoke() !== null && !IS_REMOTE;

export interface DesktopInfo {
  version: string;
  data_dir: string;
  default_data_dir: string;
  custom_data_dir: boolean;
  logs_dir: string;
  core_log: string;
  port: number;
  /** В сборку зашит ключ подписи обновлений. */
  updates_configured?: boolean;
  /** Система оболочки: "windows", "linux", "macos" (старые сборки поле не присылают). */
  os?: string;
  /** Может ли сборка поставить обновление сама: Windows и AppImage — да, .deb — нет (обновляется через apt). */
  self_update?: boolean;
}

/** Пример пути для поля «Своя папка» под систему оболочки. */
export function examplePath(info: DesktopInfo | null): string {
  return info?.os === "linux" ? "/home/user/ClipFactory" : "D:\\ClipFactory\\data";
}

export interface UpdateCheck {
  available: boolean;
  current: string;
  version?: string;
  notes?: string | null;
  date?: string | null;
}

async function call<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const inv = tauriInvoke();
  if (!inv) throw new Error("Доступно только в приложении Clip Factory (Windows или Linux)");
  try {
    return (await inv(cmd, args)) as T;
  } catch (e) {
    throw new Error(typeof e === "string" ? e : (e as Error).message ?? String(e));
  }
}

export const desktop = {
  info: () => call<DesktopInfo>("desktop_info"),
  setDataDir: (path: string | null) => call<DesktopInfo>("set_data_dir", { path }),
  restartCore: () => call<DesktopInfo>("restart_core"),
  openFolder: (which: "data" | "logs") => call<void>("open_folder", { which }),
  checkUpdate: () => call<UpdateCheck>("check_update"),
  installUpdate: () => call<void>("install_update"),
};

export interface ModuleInstall {
  command: string;
  steps: string[];
  target_dir: string;
  python_version: string;
  auto_install: boolean;
  /** Команды по одной на строку (в cmd и PowerShell выполняются по очереди). */
  commands?: string[];
  /** Почему кнопкой поставить нельзя (например, нет Node.js для «Моушн»). */
  blocked?: string | null;
}

export interface ModuleInfo {
  id: string;
  name: string;
  purpose: string;
  installed: boolean;
  missing: string[];
  size_hint: string;
  used_by: string[];
  docs_url: string;
  notes?: string[];
  install?: ModuleInstall;
  /** Скачан в python.pending: установка закончится при перезапуске ядра. */
  pending_restart?: boolean;
}

export interface ModuleInstallState {
  /** restart — модуль скачан в отдельную папку (файлы были заняты), нужен перезапуск. */
  status: "idle" | "running" | "done" | "error" | "cancelled" | "restart";
  module: string | null;
  step: number;
  steps: number;
  message: string;
  error: string | null;
  needs_restart: boolean;
  /** Установка шла в python.pending, а не в папку модулей. */
  staged?: boolean;
  log: string[];
}

export interface ModulesStatus {
  modules_dir: string;
  frozen: boolean;
  python_version: string;
  modules: ModuleInfo[];
  missing: string[];
  install?: ModuleInstallState;
  /** id модулей, которые ждут перезапуска. */
  pending_restart?: string[];
}

async function coreJson<T>(path: string, method = "GET"): Promise<T> {
  const r = await fetch(CORE_URL + path, { method });
  if (!r.ok) {
    let msg = `Модули: ${r.status}`;
    try {
      const j = (await r.json()) as { detail?: unknown };
      if (typeof j.detail === "string") msg = j.detail;
    } catch {
      /* пусто */
    }
    throw new Error(msg);
  }
  return (await r.json()) as T;
}

export const fetchModules = (refresh = false): Promise<ModulesStatus> =>
  coreJson<ModulesStatus>("/api/modules" + (refresh ? "?refresh=true" : ""));
export const fetchModule = (id: string, refresh = false): Promise<ModuleInfo> =>
  coreJson<ModuleInfo>(`/api/modules/${id}` + (refresh ? "?refresh=true" : ""));
export const installModule = (id: string) => coreJson<ModuleInstallState>(`/api/modules/${id}/install`, "POST");
export const moduleInstallState = () => coreJson<ModuleInstallState>("/api/modules/install");
export const cancelModuleInstall = () => coreJson<ModuleInstallState>("/api/modules/install/cancel", "POST");

// Связь с оболочкой Tauri (установщик Windows). В браузере всё это просто недоступно.
import { CORE_URL } from "./api";

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function tauriInvoke(): Invoke | null {
  const t = (window as unknown as { __TAURI__?: { core?: { invoke?: Invoke } } }).__TAURI__;
  return t?.core?.invoke ?? null;
}

export const isDesktop = (): boolean => tauriInvoke() !== null;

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
  if (!inv) throw new Error("Доступно только в приложении для Windows");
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
}

export interface ModulesStatus {
  modules_dir: string;
  frozen: boolean;
  python_version: string;
  modules: ModuleInfo[];
  missing: string[];
}

export async function fetchModules(): Promise<ModulesStatus> {
  const r = await fetch(CORE_URL + "/api/modules");
  if (!r.ok) throw new Error(`Модули: ${r.status}`);
  return (await r.json()) as ModulesStatus;
}

// «Живые сцены», видеокарта и облачные ключи (Groq, NVIDIA). Отдельный файл, чтобы не мешать api.ts.
import { CORE_URL } from "./api";
import type { DownloadState, Job, Project } from "./types";

export interface ProjectLive {
  mode: "classic" | "live";
  backend: "local" | "nvidia" | "auto";
  look: "character" | "cinematic" | "anime" | "cartoon3d";
  /** Движок кадров на своей видеокарте: «Быстро» (SD 1.5) или «Высокое качество» (FLUX.2 klein). */
  engine: "sd15" | "flux2_klein";
  lipsync: boolean;
  captions: boolean;
  seed?: number | null;
}

export const LIVE_DEFAULT: ProjectLive = {
  mode: "classic",
  backend: "auto",
  look: "character",
  engine: "sd15",
  lipsync: true,
  captions: true,
  seed: null,
};

export interface GpuProfile {
  id: "none" | "4gb" | "6gb+";
  title: string;
  works: string[];
  limits: string[];
  speed: string[];
  warnings: string[];
  local_ok: boolean;
  gpu: { vendor: string; name: string; vram_mb: number; driver: string; cuda_torch: boolean | null; fp16_risky: boolean };
}

export interface LiveModelInfo {
  id: string;
  name: string;
  role: string;
  size_bytes: number;
  license: string;
  license_url: string;
  web_ok: "yes" | "check" | "no";
  personal_only: boolean;
  note: string;
  installed: boolean;
}

export interface LivePack {
  id: "images" | "lipsync" | "flux";
  name: string;
  purpose: string;
  size_bytes: number;
  have_bytes: number;
  installed: boolean;
  download: Omit<DownloadState, "status"> & {
    status: DownloadState["status"] | "cancelled";
    done_bytes?: number;
    total_bytes?: number;
    eta_s?: number | null;
    speed_bps?: number | null;
  };
  models: LiveModelInfo[];
}

export interface Terms {
  name: string;
  license: string;
  license_url: string;
  web_ok: "yes" | "check" | "no";
  note: string;
}

export interface LiveStatus {
  profile: GpuProfile["id"];
  gpu: string;
  deps: boolean;
  packs: { images: boolean; lipsync: boolean; flux?: boolean };
  flux?: { available: boolean; reason: string; pack: boolean; ram_mb: number };
  engines?: LiveEngine[];
  local_images: boolean;
  local_lipsync: boolean;
  cloud_images: boolean;
  cloud_model: string | null;
  available: boolean;
  reasons: string[];
  local_reason: string;
  cloud_reason: string;
  lipsync_reason: string;
  gpu_profile: GpuProfile;
  packs_detail: LivePack[];
  models_dir: string;
  cloud_terms: Terms[];
}

export interface LiveEngine {
  id: ProjectLive["engine"];
  name: string;
  pack: LivePack["id"];
  size_bytes: number;
  installed: boolean;
  available: boolean;
  speed: string;
  quality: string;
  memory?: string;
  reason: string;
}

export interface ImageModelRow {
  id: string;
  name: string;
  available: boolean | null;
  error: string | null;
  verified_schema?: boolean;
}

export interface CloudStatus {
  storage: string;
  groq: { key_set: boolean; terms: Terms };
  nvidia: { key_set: boolean; terms: Terms; image_models: ImageModelRow[]; image_model: string };
  whisper_captions: boolean;
}

export interface LiveJob extends Omit<Job, "status"> {
  status: Job["status"] | "cancelled";
  stage?: string | null;
  eta_s?: number | null;
  notice?: string | null;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(CORE_URL + path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  } catch {
    throw new Error("Ядро не запущено");
  }
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* пусто */
    }
    throw new Error(msg);
  }
  return (await r.json()) as T;
}

export const liveApi = {
  status: () => req<LiveStatus>("/api/live/status"),
  gpu: (refresh = false) => req<GpuProfile>(`/api/gpu${refresh ? "?refresh=true" : ""}`),
  download: (pack: string) => req<DownloadState>(`/api/live/models/${pack}/download`, { method: "POST" }),
  cancelDownload: (pack: string) => req<DownloadState>(`/api/live/models/${pack}/cancel`, { method: "POST" }),
  remove: (pack: string) => req<{ ok: boolean }>(`/api/live/models/${pack}`, { method: "DELETE" }),
  saveProjectLive: (id: string, live: Partial<ProjectLive>) =>
    req<Project & { live?: Partial<ProjectLive> }>(`/api/projects/${id}`, { method: "PUT", body: JSON.stringify({ live }) }),
  cancelJob: (jid: string) => req<LiveJob>(`/api/jobs/${jid}/cancel`, { method: "POST" }),
  cloud: () => req<CloudStatus>("/api/cloud"),
  saveKeys: (keys: { groq?: string; nvidia?: string }) =>
    req<CloudStatus>("/api/cloud/keys", { method: "PUT", body: JSON.stringify(keys) }),
  groqModels: () => req<{ models: { id: string }[] }>("/api/cloud/groq/models"),
  nvidiaModels: () => req<{ models: { id: string }[] }>("/api/cloud/nvidia/models"),
  nvidiaCheck: () => req<CloudStatus>("/api/cloud/nvidia/check", { method: "POST" }),
  saveCloudSettings: (cloud: { whisper_captions?: boolean; nvidia_image_model?: string }) =>
    req<unknown>("/api/settings", { method: "PUT", body: JSON.stringify({ cloud }) }),
};

export function gb(bytes: number): string {
  return bytes >= 1e9
    ? `${(bytes / 1e9).toFixed(1).replace(".", ",")} ГБ`
    : `${Math.max(1, Math.round(bytes / 1e6))} МБ`;
}

export function eta(s?: number | null): string {
  if (s == null) return "";
  if (s < 60) return "меньше минуты";
  const m = Math.round(s / 60);
  return m < 60 ? `≈${m} мин` : `≈${Math.floor(m / 60)} ч ${m % 60} мин`;
}

export const WEB_OK: Record<string, string> = {
  yes: "можно и в веб-версии",
  check: "веб-версия: проверить условия",
  no: "только личное использование",
};

import type {
  Character,
  CharacterUse,
  CharCatalog,
  CharPose,
  CharSvg,
  DownloadState,
  Job,
  MusicTrack,
  PhotoResult,
  Project,
  ProjectAudio,
  Script,
  Series,
  Settings,
  VoicesInfo,
} from "./types";

export const CORE_URL: string = (import.meta.env.VITE_CORE_URL as string | undefined) ?? "http://127.0.0.1:8790";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(CORE_URL + path, {
      ...init,
      headers: init?.body instanceof FormData ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("Ядро не запущено: запустите core (python -m clipfactory)");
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

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  health: () => req<{ ok: boolean; version: string; provider: string; model: string }>("/api/health"),
  settings: () => req<Settings>("/api/settings"),
  saveSettings: (patch: Partial<Record<keyof Settings, unknown>>) =>
    req<Settings>("/api/settings", { method: "PUT", body: json(patch) }),
  testSettings: (patch: Partial<Record<keyof Settings, unknown>>) =>
    req<{ ok: boolean; message: string; models?: string[] }>("/api/settings/test", { method: "POST", body: json(patch) }),
  ollamaModels: (base?: string) =>
    req<{ models: string[] }>("/api/llm/models" + (base ? `?base_url=${encodeURIComponent(base)}` : "")),
  templates: () => req<{ id: string; description: string }[]>("/api/templates"),
  voices: () => req<VoicesInfo>("/api/voices"),
  downloadVoice: (id: string) => req<DownloadState>(`/api/voices/${id}/download`, { method: "POST" }),
  deleteVoice: (id: string) => req<{ ok: boolean }>(`/api/voices/${id}`, { method: "DELETE" }),
  voicePreviewUrl: (id: string, speed: number) =>
    `${CORE_URL}/api/voices/${id}/preview.wav?speed=${speed.toFixed(2)}`,
  music: () => req<MusicTrack[]>("/api/music"),
  downloadTrack: (id: string) => req<DownloadState>(`/api/music/${id}/download`, { method: "POST" }),
  trackPreviewUrl: (id: string) => `${CORE_URL}/api/music/${id}/preview`,
  saveAudio: (id: string, audio: ProjectAudio) =>
    req<Project>(`/api/projects/${id}`, { method: "PUT", body: json({ audio }) }),
  series: () => req<Series[]>("/api/series"),
  createSeries: (b: {
    theme: string;
    count: number;
    length_s: number;
    voice?: string;
    character?: Partial<CharacterUse>;
    auto_render?: boolean;
  }) =>
    req<Series>("/api/series", { method: "POST", body: json(b) }),
  project: (id: string) => req<Project>(`/api/projects/${id}`),
  saveProject: (id: string, b: { title?: string; script?: Script }) =>
    req<Project>(`/api/projects/${id}`, { method: "PUT", body: json(b) }),
  chat: (id: string, message: string) =>
    req<{ reply: string; project: Project }>(`/api/projects/${id}/chat`, { method: "POST", body: json({ message }) }),
  render: (id: string) => req<Job>(`/api/projects/${id}/render`, { method: "POST" }),
  jobs: () => req<Job[]>("/api/jobs"),
  uploadMusic: (id: string, f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    return req<Project>(`/api/projects/${id}/music`, { method: "POST", body: fd });
  },
  removeMusic: (id: string) => req<Project>(`/api/projects/${id}/music`, { method: "DELETE" }),
  uploadLogo: (f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    return req<Settings>("/api/brand/logo", { method: "POST", body: fd });
  },
  removeLogo: () => req<Settings>("/api/brand/logo", { method: "DELETE" }),
  previewUrl: (id: string, idx: number, bust: number) =>
    `${CORE_URL}/api/projects/${id}/scenes/${idx}/preview.png?scale=0.4&v=${bust}`,
  videoUrl: (id: string, bust: number) => `${CORE_URL}/api/projects/${id}/video?v=${bust}`,
  // персонажи
  charCatalog: () => req<CharCatalog>("/api/character/catalog"),
  charSvg: (character: Character, pose: CharPose = {}) =>
    req<CharSvg>("/api/character/svg", { method: "POST", body: json({ character, pose }) }),
  characters: () => req<Character[]>("/api/characters"),
  createCharacter: (c: Character) => req<Character>("/api/characters", { method: "POST", body: json(c) }),
  saveCharacter: (c: Character) => req<Character>(`/api/characters/${c.id}`, { method: "PUT", body: json(c) }),
  deleteCharacter: (id: string) => req<{ ok: boolean }>(`/api/characters/${id}`, { method: "DELETE" }),
  charFromPhoto: (f: File, style: string, name?: string) => {
    const fd = new FormData();
    fd.append("file", f);
    const q = new URLSearchParams({ style, ...(name ? { name } : {}) });
    return req<PhotoResult>(`/api/character/from-photo?${q}`, { method: "POST", body: fd });
  },
  saveProjectCharacter: (id: string, character: Partial<CharacterUse>) =>
    req<Project>(`/api/projects/${id}`, { method: "PUT", body: json({ character }) }),
};
